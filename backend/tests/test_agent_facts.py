"""What the user asks the chat agent to keep in mind (D4, PR 2): the
remember and forget tools, the fact check after a turn, the KEPT IN MIND
prompt block and the routes that list and delete notes."""

from __future__ import annotations

import json
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from app.agent import fact_check
from app.services import fact_service
from tests.test_agent import _call, _events, _script_rounds


async def _turn(client: Any, text: str, session_id: str | None = None) -> tuple[str, list]:
    body: dict[str, Any] = {"content": text}
    if session_id:
        body["session_id"] = session_id
    resp = await client.post("/api/v1/agent/messages", json=body)
    events = _events(resp.text)
    sid = next(d["session_id"] for n, d in events if n == "message.created")
    return sid, events


def _no_check(monkeypatch: Any, found: fact_check.Found | None = None) -> list[str]:
    """Replace the fact check's model call; returns the messages it saw."""
    seen: list[str] = []

    async def fake(agent_line, user_text, facts, *, user_id, turn_id):
        seen.append(user_text)
        return found

    monkeypatch.setattr(fact_check, "check", fake)
    return seen


@pytest.mark.asyncio
async def test_remember_keeps_a_note_that_every_later_prompt_shows(
    auth_client, monkeypatch
) -> None:
    client, _ = auth_client
    _no_check(monkeypatch)
    sent = _script_rounds(
        monkeypatch,
        [
            [_call("remember", {"text": "Goa trip set-aside is 3,000", "kind": "plan"})],
            [("text", "I'll keep that in mind.")],
            [("text", "You set aside 3,000.")],
        ],
    )
    sid, events = await _turn(client, "I'm setting aside 3,000 for a Goa trip, keep that in mind")
    assert "remember" in [d.get("name") for n, d in events if n == "tool.start"]
    await _turn(client, "how much did I set aside for Goa?", sid)

    prompt = sent[2]["messages"][0]["content"]
    assert "KEPT IN MIND" in prompt
    assert "Goa trip set-aside is 3,000" in prompt
    names = [t["function"]["name"] for t in sent[0]["tools"]]
    assert "remember" in names and "forget" in names

    facts = (await client.get(f"/api/v1/agent/sessions/{sid}/facts")).json()
    assert [f["text"] for f in facts] == ["Goa trip set-aside is 3,000"]
    assert facts[0]["every_chat"] is False


@pytest.mark.asyncio
async def test_a_correction_replaces_the_note_it_corrects(auth_client, monkeypatch) -> None:
    client, _ = auth_client
    _no_check(monkeypatch)
    _script_rounds(
        monkeypatch,
        [
            [_call("remember", {"text": "Goa set-aside 3,000", "kind": "plan"})],
            [("text", "Noted.")],
        ],
    )
    sid, _ = await _turn(client, "keep 3,000 aside for Goa")
    old = (await client.get(f"/api/v1/agent/sessions/{sid}/facts")).json()[0]

    sent = _script_rounds(
        monkeypatch,
        [
            [
                _call(
                    "remember",
                    {
                        "text": "Goa set-aside is 3,500, not 3,000",
                        "kind": "correction",
                        "replaces": old["id"].replace("-", "")[:8],
                    },
                )
            ],
            [("text", "Updated.")],
            [("text", "3,500.")],
        ],
    )
    await _turn(client, "actually make it 3,500", sid)
    facts = (await client.get(f"/api/v1/agent/sessions/{sid}/facts")).json()
    assert [f["text"] for f in facts] == ["Goa set-aside is 3,500, not 3,000"]
    await _turn(client, "how much for Goa?", sid)
    prompt = sent[2]["messages"][0]["content"]
    assert "3,500, not 3,000" in prompt and "Goa set-aside 3,000" not in prompt


@pytest.mark.asyncio
async def test_the_fact_check_keeps_what_the_agent_did_not(auth_client, monkeypatch) -> None:
    client, _ = auth_client
    seen = _no_check(
        monkeypatch, fact_check.Found("rule", "leave rent out of spending", None, False)
    )
    _script_rounds(monkeypatch, [[("text", "Sure.")]])
    sid, events = await _turn(client, "when you tell me my spending, always leave out rent")
    assert seen == ["when you tell me my spending, always leave out rent"]
    kept = [d for n, d in events if n == "fact.kept"]
    assert [k["text"] for k in kept] == ["leave rent out of spending"]
    facts = (await client.get(f"/api/v1/agent/sessions/{sid}/facts")).json()
    assert [f["text"] for f in facts] == ["leave rent out of spending"]


@pytest.mark.asyncio
async def test_the_fact_check_gives_way_when_the_agent_kept_a_note(
    auth_client, monkeypatch
) -> None:
    client, _ = auth_client
    _no_check(monkeypatch, fact_check.Found("plan", "a second copy", None, False))
    _script_rounds(
        monkeypatch,
        [[_call("remember", {"text": "gift fund 500", "kind": "plan"})], [("text", "Noted.")]],
    )
    sid, events = await _turn(client, "keep 500 aside for a gift")
    assert not [d for n, d in events if n == "fact.kept"]
    facts = (await client.get(f"/api/v1/agent/sessions/{sid}/facts")).json()
    assert [f["text"] for f in facts] == ["gift fund 500"]


@pytest.mark.asyncio
async def test_small_talk_skips_the_fact_check(auth_client, monkeypatch) -> None:
    client, _ = auth_client
    seen = _no_check(monkeypatch)
    _script_rounds(monkeypatch, [[("text", "You're welcome!")]])
    await _turn(client, "thanks!")
    assert seen == []


@pytest.mark.asyncio
async def test_a_note_for_every_chat_shows_in_a_new_chat(auth_client, monkeypatch) -> None:
    client, _ = auth_client
    _no_check(monkeypatch)
    _script_rounds(
        monkeypatch,
        [
            [
                _call(
                    "remember", {"text": "keep answers short", "kind": "rule", "every_chat": True}
                )
            ],
            [("text", "Will do.")],
        ],
    )
    await _turn(client, "from now on, always keep answers short")
    sent = _script_rounds(monkeypatch, [[("text", "Hi.")]])
    sid, _ = await _turn(client, "hello there")
    assert "keep answers short" in sent[0]["messages"][0]["content"]
    facts = (await client.get(f"/api/v1/agent/sessions/{sid}/facts")).json()
    assert facts[0]["every_chat"] is True


@pytest.mark.asyncio
async def test_a_note_can_be_deleted_by_its_owner_only(auth_client, monkeypatch) -> None:
    client, _ = auth_client
    _no_check(monkeypatch)
    _script_rounds(
        monkeypatch,
        [[_call("remember", {"text": "gift fund 500", "kind": "plan"})], [("text", "Noted.")]],
    )
    sid, _ = await _turn(client, "keep 500 aside for a gift")
    fact = (await client.get(f"/api/v1/agent/sessions/{sid}/facts")).json()[0]

    other = await client.post("/api/v1/auth/demo")
    token = other.json()["access_token"]
    resp = await client.delete(
        f"/api/v1/agent/facts/{fact['id']}", headers={"Authorization": f"Bearer {token}"}
    )
    assert resp.status_code == 404

    assert (await client.delete(f"/api/v1/agent/facts/{fact['id']}")).status_code == 204
    assert (await client.get(f"/api/v1/agent/sessions/{sid}/facts")).json() == []


@pytest.mark.asyncio
async def test_forget_drops_a_note(auth_client, monkeypatch) -> None:
    client, _ = auth_client
    _no_check(monkeypatch)
    _script_rounds(
        monkeypatch,
        [[_call("remember", {"text": "gift fund 500", "kind": "plan"})], [("text", "Noted.")]],
    )
    sid, _ = await _turn(client, "keep 500 aside for a gift")
    fact = (await client.get(f"/api/v1/agent/sessions/{sid}/facts")).json()[0]
    _script_rounds(
        monkeypatch,
        [[_call("forget", {"fact_id": fact["id"][:8]})], [("text", "Dropped.")]],
    )
    _, events = await _turn(client, "forget the gift thing", sid)
    result = next(d for n, d in events if n == "tool.result")
    assert result["ok"] is True
    assert (await client.get(f"/api/v1/agent/sessions/{sid}/facts")).json() == []


def test_the_prompt_block_lists_notes_with_their_ids() -> None:
    from datetime import UTC, datetime
    from uuid import uuid4

    from app.models.chat_fact import ChatFact

    f = ChatFact(
        id=uuid4(),
        user_id=uuid4(),
        session_id=uuid4(),
        kind="correction",
        text="Goa set-aside is 3,500, not 3,000",
        source="tool",
        active=True,
        created_at=datetime(2026, 12, 24, 20, 0, tzinfo=UTC),
    )
    block = fact_service.prompt_block([f], ZoneInfo("Asia/Kolkata"))
    assert f"[{f.id.hex[:8]}] 25 Dec, this chat, correction: Goa set-aside is 3,500" in block
    assert fact_service.prompt_block([], ZoneInfo("UTC")) == ""


@pytest.mark.asyncio
async def test_the_fact_check_reads_its_model_answer(monkeypatch) -> None:
    from app import gateway

    async def fake(req, *, stub=None):
        assert req.route == fact_check.ROUTE and req.json_mode
        return gateway.Result(
            text=json.dumps(
                {"keep": True, "kind": "plan", "text": "  gift  fund 500 ", "replaces": None}
            )
        )

    monkeypatch.setattr(gateway, "complete", fake)
    found = await fact_check.check("", "keep 500 for a gift", [], user_id="u", turn_id="t")
    assert found == fact_check.Found("plan", "gift fund 500", None, False)

    async def nothing(req, *, stub=None):
        return gateway.Result(text='{"keep": false}')

    monkeypatch.setattr(gateway, "complete", nothing)
    assert await fact_check.check("", "how much?", [], user_id="u", turn_id="t") is None

    async def broken(req, *, stub=None):
        return gateway.Result(text="not json")

    monkeypatch.setattr(gateway, "complete", broken)
    assert await fact_check.check("", "x y z", [], user_id="u", turn_id="t") is None
