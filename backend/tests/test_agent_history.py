"""The chat model's view of earlier turns (app/agent/history.py)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from app.agent import history


@dataclass
class R:
    role: str
    content: str
    tool_uses: list[dict[str, Any]] | None = None
    tool_results: list[dict[str, Any]] | None = None


def lookup(n: int, *, round_: int | None = 0, result: Any = None) -> R:
    use: dict[str, Any] = {
        "tool_use_id": f"toolu_{n}",
        "name": "monthly_summary",
        "args": {"month": "2026-12"},
    }
    if round_ is not None:
        use["round"] = round_
    return R(
        "assistant",
        f"reply {n}",
        tool_uses=[use],
        tool_results=[
            {
                "tool_use_id": f"toolu_{n}",
                "result": result or {"ok": True, "spent": 100 + n},
                "ok": True,
            }
        ],
    )


def chat(turns: int) -> list[R]:
    rows: list[R] = []
    for n in range(turns):
        rows += [R("user", f"question {n}"), lookup(n)]
    return [*rows, R("user", "now")]


def test_recent_turns_keep_their_tool_calls_and_results() -> None:
    out = history.messages(chat(2))
    assert [m["role"] for m in out] == [
        "user", "assistant", "tool", "assistant",
        "user", "assistant", "tool", "assistant",
        "user",
    ]  # fmt: skip
    call = out[1]["tool_calls"][0]
    assert call["function"]["name"] == "monthly_summary"
    assert json.loads(call["function"]["arguments"]) == {"month": "2026-12"}
    assert out[2]["tool_call_id"] == call["id"]
    assert json.loads(out[2]["content"]) == {"ok": True, "spent": 100}
    assert out[3] == {"role": "assistant", "content": "reply 0"}
    assert out[-1] == {"role": "user", "content": "now"}


def test_older_turns_keep_the_call_but_not_its_figures() -> None:
    out = history.messages(chat(history.FULL_TURNS + 2))
    tools = [m for m in out if m["role"] == "tool"]
    assert [t["content"] == history.EARLIER_RESULT for t in tools] == [
        True,
        True,
        False,
        False,
        False,
    ]
    # The call itself, and the reply that followed, are still there.
    assert sum(1 for m in out if m.get("tool_calls")) == history.FULL_TURNS + 2
    assert {"role": "assistant", "content": "reply 0"} in out


def test_ids_stay_unique_when_providers_reuse_them() -> None:
    rows = [R("user", "a"), lookup(0), R("user", "b"), lookup(0), R("user", "c")]
    ids = [m["tool_call_id"] for m in history.messages(rows) if m["role"] == "tool"]
    assert len(set(ids)) == 2
    assert all(i.replace("_", "").isalnum() for i in ids)


def test_rounds_become_separate_assistant_messages() -> None:
    reply = R(
        "assistant",
        "done",
        tool_uses=[
            {"tool_use_id": "a", "name": "search_merchants", "args": {}, "round": 0},
            {"tool_use_id": "b", "name": "list_transactions", "args": {}, "round": 1},
            {"tool_use_id": "c", "name": "monthly_summary", "args": {}, "round": 1},
        ],
        tool_results=[{"tool_use_id": x, "result": {"ok": True}, "ok": True} for x in "abc"],
    )
    out = history.messages([R("user", "q"), reply, R("user", "next")])
    assert [m["role"] for m in out] == [
        "user",
        "assistant",
        "tool",
        "assistant",
        "tool",
        "tool",
        "assistant",
        "user",
    ]
    assert len(out[3]["tool_calls"]) == 2


def test_rows_stored_before_rounds_were_recorded_still_replay() -> None:
    out = history.messages([R("user", "q"), lookup(0, round_=None), R("user", "next")])
    assert [m["role"] for m in out] == ["user", "assistant", "tool", "assistant", "user"]


def test_a_failed_turn_leaves_two_user_messages_in_a_row() -> None:
    out = history.messages([R("user", "q"), R("user", "again"), lookup(1), R("user", "next")])
    assert [m["role"] for m in out][:2] == ["user", "user"]


def test_long_results_are_cut_down_with_a_count() -> None:
    rows = [{"merchant": f"Shop {i}", "amount": i} for i in range(400)]
    s = history.trim({"ok": True, "transactions": rows})
    assert len(s) <= history.RESULT_CHARS
    data = json.loads(s)
    assert data["ok"] is True
    assert len(data["transactions"]) + data["transactions_left_out"] == 400


def test_a_result_with_no_list_to_shorten_is_cut_as_text() -> None:
    s = history.trim({"note": "x" * 5000})
    assert len(s) <= history.RESULT_CHARS
    assert "cut short" in json.loads(s)["note"]


def test_oldest_turns_drop_out_past_the_budget() -> None:
    big = {"ok": True, "rows": ["y" * 1900]}
    rows: list[R] = []
    for n in range(40):
        rows += [R("user", f"question {n} " + "z" * 600), lookup(n, result=big)]
    out = history.messages([*rows, R("user", "now")])
    said = [m["content"] for m in out if m["role"] == "user"]
    assert said[-1] == "now"
    assert "question 0 " not in " ".join(said)
    assert said[-2].startswith("question 39")
    assert history._tokens([out]) <= history.BUDGET_TOKENS


def test_texts_leaves_out_tool_traffic() -> None:
    out = history.messages(chat(1))
    assert history.texts(out) == ["question 0", "reply 0", "now"]


def test_a_window_that_opens_mid_turn_starts_at_the_next_user_message() -> None:
    """The rows are read newest first with a limit, so the oldest one can
    be a reply. A history opening on a tool call is not one providers take."""
    out = history.messages([lookup(0), R("user", "q"), lookup(1), R("user", "now")])
    assert out[0] == {"role": "user", "content": "q"}


def test_reused_ids_within_a_turn_each_keep_their_own_result() -> None:
    reply = R(
        "assistant",
        "done",
        tool_uses=[
            {"tool_use_id": "call_0", "name": "list_budgets", "args": {}, "round": 0},
            {"tool_use_id": "call_0", "name": "list_accounts", "args": {}, "round": 1},
        ],
        tool_results=[
            {"tool_use_id": "call_0", "result": {"ok": True, "which": "budgets"}, "ok": True},
            {"tool_use_id": "call_0", "result": {"ok": True, "which": "accounts"}, "ok": True},
        ],
    )
    out = history.messages([R("user", "q"), reply, R("user", "next")])
    tools = [m for m in out if m["role"] == "tool"]
    assert [json.loads(t["content"])["which"] for t in tools] == ["budgets", "accounts"]
    assert len({t["tool_call_id"] for t in tools}) == 2


def test_an_earlier_draft_says_where_to_see_if_it_was_saved() -> None:
    draft = {"ok": True, "summary": "Drafted", "proposals": [{"proposal_id": "p1"}]}
    out = history.messages([R("user", "log 50 chai"), lookup(0, result=draft), R("user", "next")])
    tool = next(m for m in out if m["role"] == "tool")
    assert json.loads(tool["content"])["note"] == history.DRAFT_NOTE


def test_a_default_page_of_transactions_goes_in_whole() -> None:
    rows = [
        {
            "id": "6f1c2d3e-4b5a-4c6d-8e7f-90a1b2c3d4e5",
            "merchant": "BigBasket groceries",
            "amount": "1240.00",
            "category": "Food & Dining",
            "occurred_at": "2026-12-24T15:10:00+00:00",
            "payment_method": "upi",
        }
    ] * 20
    s = history.trim({"ok": True, "summary": "Found 20", "items": rows})
    assert len(json.loads(s)["items"]) == 20


def test_text_cut_of_quote_heavy_json_stays_within_the_limit() -> None:
    s = history.trim({"note": 'a "quoted" \\ value ' * 600})
    assert len(s) <= history.RESULT_CHARS


def test_rendered_history_converts_for_claude() -> None:
    """Every rendered shape goes through the Anthropic adapter as
    alternating turns, tool results first in their user message."""
    from app.gateway.core.adapters.anthropic_sdk import convert_messages

    rows = [lookup(0, round_=None), R("user", "a"), lookup(1)]
    rows += [R("user", "b"), R("user", "b again"), lookup(2)]
    for n in range(3, 8):
        rows += [R("user", f"q{n}"), lookup(n)]
    _, out = convert_messages(history.messages([*rows, R("user", "now")]))
    assert out[0]["role"] == "user"
    roles = [m["role"] for m in out]
    assert all(x != y for x, y in zip(roles, roles[1:], strict=False))
    uses = [b["id"] for m in out for b in m["content"] if b["type"] == "tool_use"]
    results = [b["tool_use_id"] for m in out for b in m["content"] if b["type"] == "tool_result"]
    assert uses == results and len(set(uses)) == len(uses)
