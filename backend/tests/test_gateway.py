"""Model gateway: routing, failover, health, adapters' translation, the
ledger, the admin view, and the chat agent running through it.

Providers are replaced by scripted fake adapters; nothing leaves the
machine."""

from __future__ import annotations

import json
import time
from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx
import pytest

from app.gateway.core import (
    BadRequest,
    QuotaExhausted,
    RateLimited,
    Request,
    ToolUseRejected,
    Unavailable,
)
from app.gateway.core.adapters import AdapterEnd, anthropic_sdk, openai_compat
from app.gateway.core.catalogue import (
    CHAT,
    TOOLS,
    Catalogue,
    Provider,
    Route,
    RouteEntry,
    Target,
)
from app.gateway.core.errors import EmptyReply, TargetBroken, TooLarge
from app.gateway.core.health import FallbackStore, Health, MemoryStore
from app.gateway.core.router import Gateway
from app.gateway.core.types import Usage

CAPS = frozenset({TOOLS, CHAT})


def _catalogue(
    *ids: str, first_until: dict[str, date] | None = None, **target_kw: Any
) -> Catalogue:
    providers = {"fake": Provider("fake", "fake")}
    targets = {
        i: Target(
            i, "fake", f"model-{i}", CAPS, price_in=1.0, price_out=2.0, **target_kw.get(i, {})
        )
        for i in ids
    }
    entries = tuple(RouteEntry(i, (first_until or {}).get(i)) for i in ids)
    return Catalogue(
        providers, targets, {"chat.agent": Route("chat.agent", TOOLS, entries, time_budget_s=10)}
    )


class Script:
    """A fake adapter: per target, a list of steps, one per call. A step is
    an exception to raise, or a list of ("text", s) / ("tool_calls", [...])
    events."""

    def __init__(self, steps: dict[str, list[Any]]) -> None:
        self.steps = {k: list(v) for k, v in steps.items()}
        self.calls: list[str] = []

    def _next(self, target: Target) -> Any:
        self.calls.append(target.id)
        return self.steps[target.id].pop(0)

    async def stream(self, provider, target, creds, req, timeout):  # noqa: ANN001
        step = self._next(target)
        text, calls = [], []
        for kind, value in step if isinstance(step, list) else []:
            if isinstance(value, Exception):
                raise value
            if kind == "text":
                text.append(value)
                yield ("text", value)
            else:
                calls = value
        if isinstance(step, Exception):
            raise step
        yield ("end", AdapterEnd(text="".join(text), tool_calls=calls, usage=Usage(1000, 100)))

    async def complete(self, provider, target, creds, req, timeout):  # noqa: ANN001
        step = self._next(target)
        if isinstance(step, Exception):
            raise step
        text = "".join(v for k, v in step if k == "text")
        return AdapterEnd(text=text, usage=Usage(1000, 100))


def _gw(script: Script, cat: Catalogue, records: list[Any] | None = None) -> Gateway:
    def sink(req: Request, att: Any) -> None:
        if records is not None:
            records.append(att)

    return Gateway(
        cat, Health(MemoryStore()), {"fake": script}, keys=lambda p, r: {"api_key": "k"}, sink=sink
    )


def _req(**kw: Any) -> Request:
    return Request(route="chat.agent", messages=[{"role": "user", "content": "hi"}], **kw)


def _later(s: float = 30) -> datetime:
    return datetime.now(UTC) + timedelta(seconds=s)


async def _collect(gw: Gateway, req: Request) -> list[tuple[str, Any]]:
    return [e async for e in gw.stream(req)]


# --- routing and failover ------------------------------------------------------


async def test_a_429_moves_to_the_next_target_and_cools_the_first() -> None:
    script = Script(
        {"a": [RateLimited("busy", _later()), [("text", "x")]], "b": [[("text", "from b")]]}
    )
    records: list[Any] = []
    gw = _gw(script, _catalogue("a", "b"), records)
    result = await gw.complete(_req())
    assert result.text == "from b"
    assert result.target == "b"
    assert [a.outcome for a in result.attempts] == ["rate_limited", "ok"]
    assert [r.outcome for r in records] == ["rate_limited", "ok"]
    blk = await gw.health.block("a")
    assert blk is not None and blk.reason == "rate_limited"
    # The next call skips the cooling target without calling it.
    script.steps["b"].append([("text", "again")])
    assert (await gw.complete(_req())).target == "b"
    assert script.calls == ["a", "b", "b"]


async def test_cost_comes_from_the_catalogue_price() -> None:
    gw = _gw(Script({"a": [[("text", "ok")]]}), _catalogue("a"))
    result = await gw.complete(_req())
    # 1000 in at $1/M + 100 out at $2/M
    assert result.cost == pytest.approx(0.0012)


async def test_every_target_rate_limited_raises_rate_limited_with_the_earliest_retry() -> None:
    soon, later = _later(10), _later(50)
    gw = _gw(
        Script({"a": [RateLimited("x", later)], "b": [RateLimited("x", soon)]}),
        _catalogue("a", "b"),
    )
    with pytest.raises(RateLimited) as err:
        await gw.complete(_req())
    assert not isinstance(err.value, QuotaExhausted)
    assert err.value.retry_at is not None
    assert abs((err.value.retry_at - soon).total_seconds()) < 2


async def test_all_quotas_used_raises_quota_exhausted() -> None:
    gw = _gw(
        Script({"a": [QuotaExhausted("day", _later())], "b": [QuotaExhausted("day", _later())]}),
        _catalogue("a", "b"),
    )
    with pytest.raises(QuotaExhausted):
        await gw.complete(_req())


async def test_a_bad_request_is_not_retried_elsewhere() -> None:
    script = Script({"a": [BadRequest("400")], "b": [[("text", "never")]]})
    with pytest.raises(BadRequest):
        await _gw(script, _catalogue("a", "b")).complete(_req())
    assert script.calls == ["a"]


async def test_an_empty_reply_is_tried_once_more_then_the_next_target() -> None:
    script = Script({"a": [EmptyReply("e"), EmptyReply("e")], "b": [[("text", "b")]]})
    result = await _gw(script, _catalogue("a", "b")).complete(_req())
    assert script.calls == ["a", "a", "b"]
    assert result.target == "b"


async def test_a_dropped_connection_is_retried_once_on_the_same_target() -> None:
    script = Script({"a": [Unavailable("transport: ConnectError"), [("text", "ok")]]})
    result = await _gw(script, _catalogue("a")).complete(_req())
    assert script.calls == ["a", "a"]
    assert result.text == "ok"


async def test_a_broken_target_is_skipped_for_ten_minutes() -> None:
    script = Script({"a": [TargetBroken("401")], "b": [[("text", "b")], [("text", "b2")]]})
    gw = _gw(script, _catalogue("a", "b"))
    await gw.complete(_req())
    await gw.complete(_req())
    assert script.calls == ["a", "b", "b"]
    blk = await gw.health.block("a")
    assert blk is not None and blk.until is not None and blk.until - time.time() > 500


async def test_a_request_too_large_for_a_target_moves_on_without_benching_it() -> None:
    """A long chat can be over a free tier's per-request limit. The next
    target takes it, and smaller requests still go to the first one: a
    cooldown here would take that target away from every user."""
    script = Script({"a": [TooLarge("413"), [("text", "a")]], "b": [[("text", "b")]]})
    gw = _gw(script, _catalogue("a", "b"))
    assert (await gw.complete(_req())).target == "b"
    assert await gw.health.block("a") is None
    assert (await gw.complete(_req())).target == "a"
    assert script.calls == ["a", "b", "a"]


async def test_three_errors_in_a_minute_pause_a_target() -> None:
    gw = _gw(Script({}), _catalogue("a"))
    for _ in range(3):
        await gw.health.failure("a")
    blk = await gw.health.block("a")
    assert blk is not None and blk.reason == "failing"


async def test_nothing_answers_raises_unavailable() -> None:
    script = Script({"a": [Unavailable("timeout"), Unavailable("500")]})
    with pytest.raises(Unavailable):
        await _gw(script, _catalogue("a")).complete(_req())


async def test_prefer_goes_first_and_pin_allows_only_that_target() -> None:
    script = Script({"a": [], "b": [[("text", "b")], Unavailable("down")]})
    gw = _gw(script, _catalogue("a", "b"))
    assert (await gw.complete(_req(prefer="b"))).target == "b"
    with pytest.raises(Unavailable):
        await gw.complete(_req(pin="b"))
    assert script.calls == ["b", "b"]


async def test_first_until_puts_a_target_first_only_before_its_date() -> None:
    cat = _catalogue("a", "h", first_until={"h": date(2026, 12, 10)})
    assert [t.id for t in cat.order("chat.agent", date(2026, 12, 5))] == ["h", "a"]
    assert [t.id for t in cat.order("chat.agent", date(2026, 12, 10))] == ["a", "h"]


async def test_a_daily_budget_skips_the_target_at_ninety_percent() -> None:
    cat = _catalogue("a", "b", a={"daily_budget_usd": 1.0})
    script = Script({"a": [], "b": [[("text", "b")]]})
    gw = _gw(script, cat)
    await gw.health.count("a", 0.95)
    assert (await gw.complete(_req())).target == "b"
    assert script.calls == ["b"]


async def test_the_off_switch_skips_a_target_until_switched_on() -> None:
    script = Script({"a": [[("text", "a")]], "b": [[("text", "b")]]})
    gw = _gw(script, _catalogue("a", "b"))
    await gw.health.switch("a", "off")
    assert (await gw.complete(_req())).target == "b"
    await gw.health.switch("a", "on")
    assert (await gw.complete(_req())).target == "a"


async def test_a_target_without_a_key_is_left_out() -> None:
    gw = Gateway(
        _catalogue("a", "b"),
        Health(MemoryStore()),
        {"fake": Script({"b": [[("text", "b")]]})},
        keys=lambda p, r: None,
    )
    with pytest.raises(Unavailable, match="no target configured"):
        await gw.complete(_req())


# --- streaming ---------------------------------------------------------------------


async def test_stream_fails_over_before_any_text_and_names_the_target() -> None:
    script = Script({"a": [Unavailable("500")], "b": [[("text", "he"), ("text", "llo")]]})
    events = await _collect(_gw(script, _catalogue("a", "b")), _req(stream=True))
    assert [e for e in events if e[0] == "text"] == [("text", "he"), ("text", "llo")]
    assert events[-1][0] == "done" and events[-1][1].target == "b"


async def test_stream_does_not_fail_over_after_text_was_shown() -> None:
    script = Script(
        {"a": [[("text", "half"), ("text", Unavailable("cut"))]], "b": [[("text", "b")]]}
    )
    gw = _gw(script, _catalogue("a", "b"))
    shown = []
    with pytest.raises(Unavailable):
        async for kind, _value in gw.stream(_req(stream=True)):
            shown.append(kind)
    assert shown == ["text"]
    assert script.calls == ["a"]


async def test_held_text_may_fail_over_with_a_reset_event() -> None:
    script = Script(
        {"a": [[("text", "half"), ("text", Unavailable("cut"))]], "b": [[("text", "whole")]]}
    )
    events = await _collect(
        _gw(script, _catalogue("a", "b")), _req(stream=True, failover_after_text=True)
    )
    assert [k for k, _ in events] == ["text", "reset", "text", "done"]
    assert events[2] == ("text", "whole")


async def test_stream_tool_calls_come_after_text() -> None:
    call = {"id": "c1", "name": "list_budgets", "arguments": "{}"}
    script = Script({"a": [[("text", "checking"), ("tool_calls", [call])]]})
    events = await _collect(_gw(script, _catalogue("a")), _req(stream=True))
    assert [k for k, _ in events] == ["text", "tool_calls", "done"]
    assert events[1][1] == [call]


async def test_a_refused_tool_call_that_came_back_is_still_returned() -> None:
    call = {"id": "", "name": "list_budgets", "arguments": "{}"}
    script = Script({"a": [ToolUseRejected("refused", call)]})
    events = await _collect(_gw(script, _catalogue("a")), _req(stream=True))
    assert events[0] == ("tool_calls", [call])
    assert events[-1][1].attempts[0].outcome == "tool_use_recovered"


# --- state store -------------------------------------------------------------------


class _BrokenRedis:
    async def get(self, key: str) -> str | None:
        raise ConnectionError("redis down")

    set = incr = delete = get  # type: ignore[assignment]


async def test_state_falls_back_to_memory_when_redis_is_down() -> None:
    store = FallbackStore(_BrokenRedis())  # type: ignore[arg-type]
    health = Health(store)
    await health.cool("a", 30, "rate_limited")
    blk = await health.block("a")
    assert blk is not None and blk.reason == "rate_limited"


# --- adapters: translation and error mapping -----------------------------------------


def test_anthropic_translation_of_a_tool_turn() -> None:
    messages = [
        {"role": "system", "content": "rules"},
        {"role": "user", "content": "log 250 lunch"},
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {
                    "id": "fc.1",
                    "type": "function",
                    "function": {
                        "name": "propose_create_transaction",
                        "arguments": '{"amount": 250}',
                    },
                }
            ],
        },
        {"role": "tool", "tool_call_id": "fc.1", "content": '{"ok": true}'},
        {"role": "user", "content": "(Answer now)"},
    ]
    system, out = anthropic_sdk.convert_messages(messages)
    assert system == "rules"
    assert [m["role"] for m in out] == ["user", "assistant", "user"]
    assert out[1]["content"] == [
        {
            "type": "tool_use",
            "id": "fc_1",
            "name": "propose_create_transaction",
            "input": {"amount": 250},
        }
    ]
    assert out[2]["content"][0] == {
        "type": "tool_result",
        "tool_use_id": "fc_1",
        "content": '{"ok": true}',
    }
    assert out[2]["content"][1] == {"type": "text", "text": "(Answer now)"}
    tools = anthropic_sdk.convert_tools(
        [
            {
                "type": "function",
                "function": {"name": "t", "description": "d", "parameters": {"type": "object"}},
            }
        ]
    )
    assert tools == [{"name": "t", "description": "d", "input_schema": {"type": "object"}}]


def test_anthropic_translation_of_an_image() -> None:
    _, out = anthropic_sdk.convert_messages(
        [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "read"},
                    {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}},
                ],
            }
        ]
    )
    assert out[0]["content"][1] == {
        "type": "image",
        "source": {"type": "base64", "media_type": "image/png", "data": "AAAA"},
    }


def _resp(status: int, body: str, headers: dict[str, str] | None = None) -> httpx.Response:
    return httpx.Response(status, text=body, headers=headers or {})


def test_openai_compat_maps_provider_errors() -> None:
    e = openai_compat._error(
        _resp(429, "Rate limit reached ... tokens per day (TPD) ... try again in 7m12s"),
        "Rate limit reached tokens per day (TPD) try again in 7m12s",
    )
    assert isinstance(e, QuotaExhausted)
    assert e.retry_at is not None and 400 < (e.retry_at - datetime.now(UTC)).total_seconds() < 450
    e = openai_compat._error(_resp(429, "x", {"retry-after": "3"}), "x")
    assert type(e) is RateLimited
    body = json.dumps(
        {
            "error": {
                "code": "tool_use_failed",
                "failed_generation": json.dumps({"name": "list_budgets", "arguments": {}}),
            }
        }
    )
    e = openai_compat._error(_resp(400, body), body)
    assert isinstance(e, ToolUseRejected) and e.call == {
        "id": "",
        "name": "list_budgets",
        "arguments": "{}",
    }
    assert isinstance(openai_compat._error(_resp(413, "too large"), "too large"), TooLarge)
    assert isinstance(openai_compat._error(_resp(503, "down"), "down"), Unavailable)
    assert isinstance(openai_compat._error(_resp(400, "bad"), "bad"), BadRequest)


def test_openai_compat_reads_gemini_retry_delay() -> None:
    body = '{"error": {"details": [{"retryDelay": "41s"}]}}'
    assert openai_compat._retry_seconds(_resp(429, body), body) == 41


def test_duration_parsing() -> None:
    assert openai_compat._duration("2m30.5s") == 150.5
    assert openai_compat._duration("1h2m3s") == 3723
    assert openai_compat._duration("850ms") == 0.85
    assert openai_compat._duration("12") == 12


def test_fivo_catalogue_is_valid() -> None:
    from app.gateway.catalogue import CATALOGUE

    CATALOGUE.validate()
    # Haiku leads chat and calls on any day: the plan's API credit pays for it.
    # Chat lets it think first; a call can't wait for that.
    assert CATALOGUE.order("chat.agent", date(2027, 1, 20))[0].id == "anthropic/haiku-5-5-thinking"
    assert CATALOGUE.order("voice.agent", date(2027, 1, 20))[0].id == "anthropic/haiku-5-5"
    thinking = CATALOGUE.targets["anthropic/haiku-5-5-thinking"]
    assert thinking.extra["thinking"] == {"type": "adaptive"}
    assert CATALOGUE.targets["anthropic/haiku-5-5"].extra["thinking"] == {"type": "disabled"}


# --- Fivo wiring: ledger, admin view, the agent on the gateway -----------------------


async def test_each_attempt_writes_an_llm_calls_row(auth_client) -> None:
    from sqlalchemy import select

    from app import gateway
    from app.core.database import async_session_factory
    from app.gateway.core.types import Attempt
    from app.models.llm_call import LLMCall

    _, user = auth_client
    turn = f"t-{time.time_ns()}"
    req = Request(
        route="chat.agent", messages=[], user_id=user["id"], surface="chat", turn_id=turn
    )
    att = Attempt(
        target="groq/gpt-oss-120b",
        provider="groq",
        model="openai/gpt-oss-120b",
        attempt=1,
        outcome="ok",
        latency_ms=420,
        first_token_ms=180,
        usage=Usage(1662, 40, 12),
        cost=0.0,
        list_cost=0.0003,
    )
    await gateway._write(req, att, "abcd1234")
    async with async_session_factory() as s:
        row = (await s.execute(select(LLMCall).where(LLMCall.turn_id == turn))).scalar_one()
    assert str(row.user_id) == user["id"]
    assert (row.tokens_in, row.tokens_out, row.tokens_reasoning) == (1662, 40, 12)
    assert row.outcome == "ok" and row.request_id == "abcd1234"
    assert float(row.list_cost) == pytest.approx(0.0003)


async def test_admin_view_needs_the_admin_token(client, monkeypatch) -> None:
    from app.config import settings

    monkeypatch.setattr(settings, "admin_token", "")
    assert (await client.get("/api/v1/admin/gateway")).status_code == 404
    monkeypatch.setattr(settings, "admin_token", "s3cret-admin")
    assert (
        await client.get("/api/v1/admin/gateway", headers={"X-Admin-Token": "nope"})
    ).status_code == 401


async def test_admin_view_lists_targets_and_switches_one_off(client, monkeypatch) -> None:
    from app import gateway
    from app.config import settings
    from app.gateway.catalogue import CATALOGUE

    monkeypatch.setattr(settings, "admin_token", "s3cret-admin")
    gw = Gateway(CATALOGUE, Health(MemoryStore()), {}, keys=lambda p, r: {"api_key": "k"})
    gateway.set_for_tests(gw)
    try:
        h = {"X-Admin-Token": "s3cret-admin"}
        body = (await client.get("/api/v1/admin/gateway", headers=h)).json()
        ids = {t["id"]: t for t in body["targets"]}
        assert ids["groq/gpt-oss-120b"]["state"] == "healthy"
        assert "chat.agent" in body["routes"]
        r = await client.post(
            "/api/v1/admin/gateway/targets/groq/gpt-oss-120b/switch",
            json={"state": "off"},
            headers=h,
        )
        assert r.status_code == 200
        body = (await client.get("/api/v1/admin/gateway", headers=h)).json()
        assert {t["id"]: t for t in body["targets"]}["groq/gpt-oss-120b"]["state"] == "off"
    finally:
        gateway.set_for_tests(None)


async def test_agent_turn_runs_through_the_gateway_and_fails_over(
    auth_client, monkeypatch
) -> None:
    from app import gateway

    client, _ = auth_client
    script = Script({"a": [RateLimited("busy", _later())], "b": [[("text", "Hello from b.")]]})
    gateway.set_for_tests(_gw(script, _catalogue("a", "b")))
    try:
        resp = await client.post("/api/v1/agent/messages", json={"content": "hi"})
    finally:
        gateway.set_for_tests(None)
    names = []
    shown = ""
    for block in resp.text.split("\n\n"):
        lines = block.splitlines()
        name = next((ln[6:].strip() for ln in lines if ln.startswith("event:")), "")
        data = "".join(ln[5:].strip() for ln in lines if ln.startswith("data:"))
        if name:
            names.append(name)
            if name == "text.delta":
                shown += json.loads(data)["delta"]
    assert shown == "Hello from b."
    assert "error" not in names
    assert script.calls == ["a", "b"]


async def test_agent_turn_reports_busy_when_every_target_is_limited(
    auth_client, monkeypatch
) -> None:
    from app import gateway

    client, _ = auth_client
    script = Script({"a": [RateLimited("busy", _later())], "b": [RateLimited("busy", _later())]})
    gateway.set_for_tests(_gw(script, _catalogue("a", "b")))
    try:
        resp = await client.post("/api/v1/agent/messages", json={"content": "hi"})
    finally:
        gateway.set_for_tests(None)
    assert '"code": "model_rate_limited"' in resp.text


async def test_agent_with_gateway_on_and_no_keys_uses_the_dev_stub(
    auth_client, monkeypatch
) -> None:
    from app import gateway
    from app.gateway.catalogue import CATALOGUE

    client, _ = auth_client
    gateway.set_for_tests(Gateway(CATALOGUE, Health(MemoryStore()), {}, keys=lambda p, r: None))
    try:
        resp = await client.post("/api/v1/agent/messages", json={"content": "say hi please"})
    finally:
        gateway.set_for_tests(None)
    assert "[dev-stub]" in resp.text


# --- Gemini thought signatures ------------------------------------------------------

_GEMINI = Provider("gemini", "openai_compat", thought_signatures=True)
_GROQ = Provider("groq", "openai_compat")


def _assistant(*calls: dict[str, Any]) -> dict[str, Any]:
    return {"role": "assistant", "content": "", "tool_calls": list(calls)}


def _tc(i: str, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    call: dict[str, Any] = {
        "id": i,
        "type": "function",
        "function": {"name": "t", "arguments": "{}"},
    }
    if extra:
        call["extra_content"] = extra
    return call


def test_gemini_gets_a_placeholder_signature_on_another_models_call() -> None:
    out = openai_compat._messages(_GEMINI, [_assistant(_tc("a"), _tc("b"))])
    calls = out[0]["tool_calls"]
    assert calls[0]["extra_content"] == {
        "google": {"thought_signature": openai_compat.FOREIGN_SIGNATURE}
    }
    assert "extra_content" not in calls[1]  # only the first call carries one


def test_gemini_keeps_its_own_signature() -> None:
    own = {"google": {"thought_signature": "sig-A"}}
    out = openai_compat._messages(_GEMINI, [_assistant(_tc("a", own))])
    assert out[0]["tool_calls"][0]["extra_content"] == own


def test_other_providers_never_see_the_signature_field() -> None:
    msgs = [
        {"role": "user", "content": "hi"},
        _assistant(_tc("a", {"google": {"thought_signature": "sig"}})),
    ]
    out = openai_compat._messages(_GROQ, msgs)
    assert out[0] == msgs[0]
    assert "extra_content" not in out[1]["tool_calls"][0]
    assert "extra_content" in msgs[1]["tool_calls"][0]  # the caller's list is untouched


def test_streamed_tool_calls_keep_the_signature() -> None:
    calls: dict[int, dict[str, Any]] = {}
    openai_compat._merge_tool_call(
        calls,
        {
            "index": 0,
            "id": "c1",
            "extra_content": {"google": {"thought_signature": "s"}},
            "function": {"name": "t", "arguments": "{}"},
        },
    )
    assert calls[0]["extra_content"] == {"google": {"thought_signature": "s"}}


def test_a_400_keeps_the_providers_message() -> None:
    msg = "Function call is missing a thought_signature in functionCall parts."
    body = json.dumps([{"error": {"code": 400, "message": msg}}])
    e = openai_compat._error(_resp(400, body), body)
    assert isinstance(e, BadRequest)
    assert "missing a thought_signature" in str(e)


# --- routes and the Cloudflare /ai/run adapter ----------------------------------------


def test_every_route_has_a_second_provider_to_fall_back_to() -> None:
    from app.gateway.catalogue import CATALOGUE

    for route in CATALOGUE.routes.values():
        providers = {CATALOGUE.targets[e.target].provider for e in route.entries}
        assert len(route.entries) >= 2, route.id
        assert len(providers) >= 2, f"{route.id} depends on one provider"


async def test_a_target_can_use_its_own_adapter() -> None:
    providers = {"fake": Provider("fake", "fake")}
    target = Target("a", "fake", "m", CAPS, adapter="other")
    cat = Catalogue(
        providers, {"a": target}, {"chat.agent": Route("chat.agent", TOOLS, (RouteEntry("a"),))}
    )
    other = Script({"a": [[("text", "via other")]]})
    gw = Gateway(
        cat,
        Health(MemoryStore()),
        {"fake": Script({}), "other": other},
        keys=lambda p, r: {"api_key": "k"},
    )
    assert (await gw.complete(_req())).text == "via other"


async def test_cloudflare_run_transcribes(monkeypatch) -> None:
    from app.gateway.core.adapters import cloudflare_run

    seen: dict[str, Any] = {}

    class FakeClient:
        def __init__(self, *a: Any, **kw: Any) -> None: ...
        async def __aenter__(self) -> FakeClient:
            return self

        async def __aexit__(self, *a: Any) -> bool:
            return False

        async def post(
            self, url: str, json: dict[str, Any], headers: dict[str, str]
        ) -> httpx.Response:
            seen["url"], seen["body"] = url, json
            body = {
                "result": {
                    "text": " I spent 250. ",
                    "transcription_info": {"language": "en", "duration": 3.4},
                }
            }
            return httpx.Response(200, json=body)

    monkeypatch.setattr(cloudflare_run.httpx, "AsyncClient", FakeClient)
    target = Target(
        "cloudflare/whisper",
        "cloudflare",
        "@cf/openai/whisper-large-v3-turbo",
        frozenset({"audio"}),
        adapter="cloudflare_run",
    )
    req = Request(route="audio.transcribe", messages=[], audio=("a.wav", b"RIFF", "audio/wav"))
    end = await cloudflare_run.transcribe(
        Provider("cloudflare", "openai_compat"),
        target,
        {"api_key": "k", "account_id": "acct"},
        req,
        30,
    )
    assert seen["url"].endswith("/accounts/acct/ai/run/@cf/openai/whisper-large-v3-turbo")
    assert seen["body"]["audio"] == "UklGRg=="
    assert end.text == "I spent 250."
    assert end.extra == {"language": "en", "duration": 3.4}


# --- calls the caller walks away from ----------------------------------------------


async def test_a_stream_dropped_part_way_is_still_recorded_and_counted() -> None:
    """A guard that replaces the reply stops reading the model's stream.
    The provider was called all the same: the attempt goes to the ledger
    as abandoned, with estimated tokens, and counts toward the daily cap."""
    from contextlib import aclosing

    records: list[Any] = []
    cat = _catalogue("a")
    gw = _gw(
        Script({"a": [[("text", "Why did the cat "), ("text", "sit on the laptop?")]]}),
        cat,
        records,
    )

    async with aclosing(gw.stream(_req(stream=True))) as events:
        async for kind, _value in events:
            if kind == "text":
                break  # the caller has seen enough

    assert [(r.outcome, r.target) for r in records] == [("abandoned", "a")]
    att = records[0]
    assert att.usage.tokens_in > 0 and att.usage.tokens_out == len("Why did the cat ") // 4
    assert att.cost > 0
    today = await gw.health.today("a")
    assert today["requests"] == 1 and today["spend_usd"] > 0


async def test_a_stream_read_to_the_end_is_recorded_once() -> None:
    from contextlib import aclosing

    records: list[Any] = []
    gw = _gw(Script({"a": [[("text", "All of it.")]]}), _catalogue("a"), records)

    async with aclosing(gw.stream(_req(stream=True))) as events:
        async for kind, _value in events:
            if kind == "done":
                break  # closing after the result must not count it again

    assert [r.outcome for r in records] == ["ok"]


async def test_a_cancelled_call_is_still_recorded() -> None:
    """The guards stop waiting for a slow classifier by cancelling it."""
    import asyncio

    records: list[Any] = []

    class Slow(Script):
        async def complete(self, provider, target, creds, req, timeout):  # noqa: ANN001
            await asyncio.sleep(5)
            return await super().complete(provider, target, creds, req, timeout)

    gw = _gw(Slow({"a": [[("text", "late")]]}), _catalogue("a"), records)
    with pytest.raises(TimeoutError):
        await asyncio.wait_for(gw.complete(_req()), timeout=0.05)

    assert [(r.outcome, r.usage.tokens_out) for r in records] == [("abandoned", 0)]
