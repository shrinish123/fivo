"""Voice-call agent: Bolna tool endpoints, webhook ingest, scheduler.

Bolna itself is never contacted — ``bolna_client.start_call`` is
monkeypatched wherever a dial would happen.
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, time
from typing import Any

import pytest
from sqlalchemy import select

from app.config import settings
from app.core.database import async_session_factory
from app.models.chat import ChatMessage
from app.models.transaction import Transaction
from app.models.user import User
from app.models.voice_call import VoiceCall
from app.services import bolna_client, call_scheduler, voice_call_service

TOKEN = "test-bolna-token"
TOOLS = "/api/v1/voice-agent/tools"


@pytest.fixture(autouse=True)
def _bolna_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "bolna_tool_token", TOKEN)


def _bolna_headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {TOKEN}"}


async def _make_account(client) -> None:
    resp = await client.post(
        "/api/v1/accounts",
        json={"name": "Main", "account_type": "bank", "balance": 1000.0},
    )
    assert resp.status_code == 201, resp.text


async def _new_call(user_id: str) -> str:
    async with async_session_factory() as session:
        user = await session.get(User, uuid.UUID(user_id))
        assert user is not None
        call = await voice_call_service.create_call(session, user, trigger="manual")
        await session.commit()
        return str(call.id)


async def _tool(client, name: str, body: dict[str, Any]) -> dict[str, Any]:
    # Bolna sends its own Authorization header; drop the user JWT so the
    # test exercises the same path.
    resp = await client.post(f"{TOOLS}/{name}", json=body, headers=_bolna_headers())
    assert resp.status_code == 200, resp.text
    return resp.json()


# --- auth --------------------------------------------------------------------


@pytest.mark.asyncio
async def test_tools_reject_missing_or_wrong_token(client) -> None:
    body = {"fivo_call_id": str(uuid.uuid4())}
    assert (await client.post(f"{TOOLS}/get_today_context", json=body)).status_code == 401
    wrong = {"Authorization": "Bearer nope"}
    resp = await client.post(f"{TOOLS}/get_today_context", json=body, headers=wrong)
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_tools_reject_everything_when_token_unset(
    client, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "bolna_tool_token", "")
    resp = await client.post(
        f"{TOOLS}/get_today_context",
        json={"fivo_call_id": str(uuid.uuid4())},
        headers={"Authorization": "Bearer "},
    )
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_unknown_call_id_is_a_spoken_error(auth_client) -> None:
    client, _ = auth_client
    for bad in (str(uuid.uuid4()), "{fivo_call_id}"):
        out = await _tool(client, "get_today_context", {"fivo_call_id": bad})
        assert out["ok"] is False
        assert "Unknown call" in out["error"]


# --- user settings -----------------------------------------------------------


@pytest.mark.asyncio
async def test_user_can_set_call_preferences(auth_client) -> None:
    client, _ = auth_client
    resp = await client.patch(
        "/api/v1/users/me",
        json={
            "phone_number": "+919876543210",
            "call_language": "hi",
            "daily_call_enabled": True,
            "daily_call_time": "21:30",
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["phone_number"] == "+919876543210"
    assert body["call_language"] == "hi"
    assert body["daily_call_enabled"] is True
    assert body["daily_call_time"] == "21:30:00"

    # Spaces and dashes as people type them are fine; they're stripped.
    spaced = await client.patch("/api/v1/users/me", json={"phone_number": "+91 98765-43210"})
    assert spaced.json()["phone_number"] == "+919876543210"

    bad = await client.patch("/api/v1/users/me", json={"phone_number": "98765"})
    assert bad.status_code == 422
    assert "international format" in bad.json()["detail"][0]["msg"]
    bad = await client.patch("/api/v1/users/me", json={"call_language": "xx"})
    assert bad.status_code == 422


@pytest.mark.asyncio
async def test_phone_number_taken_is_409(auth_client, make_user) -> None:
    client, _ = auth_client
    _, other = await make_user()
    async with async_session_factory() as session:
        row = await session.get(User, uuid.UUID(other["id"]))
        assert row is not None
        row.phone_number = "+919811111111"
        await session.commit()

    resp = await client.patch("/api/v1/users/me", json={"phone_number": "+919811111111"})
    assert resp.status_code == 409
    assert "another Fivo account" in resp.json()["detail"]["message"]
    # Re-saving your own number is not a conflict.
    mine = await client.patch("/api/v1/users/me", json={"phone_number": "+919822222222"})
    assert mine.status_code == 200
    again = await client.patch("/api/v1/users/me", json={"phone_number": "+919822222222"})
    assert again.status_code == 200


# --- stage → discard → confirm ------------------------------------------------


@pytest.mark.asyncio
async def test_stage_discard_confirm_flow(auth_client) -> None:
    client, user = auth_client
    await _make_account(client)
    call_id = await _new_call(user["id"])

    expenses = [
        {"merchant": "Auto", "amount": 240, "category": "Transport", "payment_method": "cash"},
        {"merchant": "Chai", "amount": 180},
        {"merchant": "Swiggy", "amount": 450, "category": "Food"},
    ]
    out = await _tool(
        client,
        "stage_expenses",
        {"fivo_call_id": call_id, "expenses": json.dumps(expenses)},
    )
    assert out["ok"] is True, out
    assert [s["merchant"] for s in out["staged"]] == ["Auto", "Chai", "Swiggy"]
    assert "Not saved" in out["summary"] or "not saved" in out["summary"]

    # Nothing is written until confirmation.
    async with async_session_factory() as session:
        count = (
            await session.execute(
                select(Transaction).where(Transaction.user_id == uuid.UUID(user["id"]))
            )
        ).all()
        assert count == []

    out = await _tool(client, "discard_staged", {"fivo_call_id": call_id, "which": "2"})
    assert out["ok"] is True, out
    assert [s["merchant"] for s in out["staged"]] == ["Auto", "Swiggy"]
    assert out["staged"][1]["number"] == 2  # renumbered after the discard

    out = await _tool(client, "confirm_staged", {"fivo_call_id": call_id})
    assert out["ok"] is True, out
    assert out["saved"] == ["Auto 240", "Swiggy 450"]
    assert out["spent_today"] == 690

    ctx = await _tool(client, "get_today_context", {"fivo_call_id": call_id})
    assert ctx["ok"] is True
    assert ctx["staged"] == []
    assert {t["merchant"] for t in ctx["logged_today"]} == {"Auto", "Swiggy"}
    assert "Already logged today" in ctx["summary"]

    summary = await _tool(client, "spending_summary", {"fivo_call_id": call_id, "period": "today"})
    assert summary["ok"] is True
    assert summary["total"] == 690


@pytest.mark.asyncio
async def test_stage_rejects_bad_payloads(auth_client) -> None:
    client, user = auth_client
    await _make_account(client)
    call_id = await _new_call(user["id"])
    for payload in ("not json", "[]", json.dumps([{"merchant": "X", "amount": -5}])):
        out = await _tool(client, "stage_expenses", {"fivo_call_id": call_id, "expenses": payload})
        assert out["ok"] is False, payload


@pytest.mark.asyncio
async def test_stage_accepts_single_object_and_yesterday(auth_client) -> None:
    client, user = auth_client
    await _make_account(client)
    call_id = await _new_call(user["id"])
    out = await _tool(
        client,
        "stage_expenses",
        {
            "fivo_call_id": call_id,
            "expenses": json.dumps({"merchant": "Petrol", "amount": 500, "day": "yesterday"}),
        },
    )
    assert out["ok"] is True, out
    await _tool(client, "confirm_staged", {"fivo_call_id": call_id})
    ctx = await _tool(client, "get_today_context", {"fivo_call_id": call_id})
    assert ctx["logged_today"] == []  # landed on yesterday


@pytest.mark.asyncio
async def test_discard_out_of_range_number(auth_client) -> None:
    client, user = auth_client
    await _make_account(client)
    call_id = await _new_call(user["id"])
    await _tool(
        client,
        "stage_expenses",
        {"fivo_call_id": call_id, "expenses": json.dumps([{"merchant": "A", "amount": 1}])},
    )
    out = await _tool(client, "discard_staged", {"fivo_call_id": call_id, "which": "5"})
    assert out["ok"] is False


@pytest.mark.asyncio
async def test_confirming_twice_saves_once(auth_client) -> None:
    client, user = auth_client
    await _make_account(client)
    call_id = await _new_call(user["id"])
    await _tool(
        client,
        "stage_expenses",
        {"fivo_call_id": call_id, "expenses": "merchant:Auto|amount:240; merchant:Chai|amount:30"},
    )

    first = await _tool(client, "confirm_staged", {"fivo_call_id": call_id, "which": "all"})
    assert first["saved"] == ["Auto 240", "Chai 30"]
    again = await _tool(client, "confirm_staged", {"fivo_call_id": call_id, "which": "all"})
    assert again["ok"] is True
    assert again["saved"] == []
    assert again["summary"] == "Already saved. Nothing new to save."

    async with async_session_factory() as session:
        saved = (
            (
                await session.execute(
                    select(Transaction).where(Transaction.user_id == uuid.UUID(user["id"]))
                )
            )
            .scalars()
            .all()
        )
    assert sorted(t.merchant_name for t in saved) == ["Auto", "Chai"]


@pytest.mark.asyncio
async def test_confirm_with_nothing_staged_and_bad_numbers(auth_client) -> None:
    client, user = auth_client
    await _make_account(client)
    call_id = await _new_call(user["id"])

    none = await _tool(client, "confirm_staged", {"fivo_call_id": call_id})
    assert none["summary"] == "Nothing was staged, so nothing to save."

    await _tool(
        client, "stage_expenses", {"fivo_call_id": call_id, "expenses": "merchant:Auto|amount:240"}
    )
    for which in ("two", "1,x", "3"):
        out = await _tool(client, "confirm_staged", {"fivo_call_id": call_id, "which": which})
        assert out["ok"] is False, which
        assert "No staged expense number" in out["error"]
    ctx = await _tool(client, "get_today_context", {"fivo_call_id": call_id})
    assert ctx["logged_today"] == [] and len(ctx["staged"]) == 1


@pytest.mark.asyncio
async def test_staged_order_holds_across_requests(auth_client) -> None:
    """The read-back numbers drafts in the order they were spoken, within
    one request and across several."""
    client, user = auth_client
    await _make_account(client)
    call_id = await _new_call(user["id"])

    await _tool(
        client,
        "stage_expenses",
        {
            "fivo_call_id": call_id,
            "expenses": "; ".join(f"merchant:M{i}|amount:{i}" for i in range(1, 7)),
        },
    )
    out = await _tool(
        client,
        "stage_expenses",
        {"fivo_call_id": call_id, "expenses": "merchant:M7|amount:7; merchant:M8|amount:8"},
    )
    assert [s["merchant"] for s in out["staged"]] == [f"M{i}" for i in range(1, 9)]
    assert [s["number"] for s in out["staged"]] == list(range(1, 9))
    # Bolna's model reads the whole reply: no draft payloads in it.
    assert set(out) == {"ok", "summary", "staged"}
    assert out["summary"].startswith(
        "Staged, not saved yet. Read back and ask to confirm: 1. M1 1; 2. M2 2;"
    )

    out = await _tool(client, "confirm_staged", {"fivo_call_id": call_id, "which": "8, 2"})
    assert out["saved"] == ["M8 8", "M2 2"]


@pytest.mark.asyncio
async def test_more_items_than_one_draft_call_takes_are_all_staged(auth_client) -> None:
    """A long list on a call is staged whole: the registry tool takes ten
    items a call, the endpoint as many as were spoken."""
    client, user = auth_client
    await _make_account(client)
    call_id = await _new_call(user["id"])

    out = await _tool(
        client,
        "stage_expenses",
        {
            "fivo_call_id": call_id,
            "expenses": "; ".join(f"merchant:M{i}|amount:{i}" for i in range(1, 24)),
        },
    )
    assert out["ok"] is True, out
    assert [s["merchant"] for s in out["staged"]] == [f"M{i}" for i in range(1, 24)]
    saved = await _tool(client, "confirm_staged", {"fivo_call_id": call_id})
    assert len(saved["saved"]) == 23


@pytest.mark.asyncio
async def test_a_yes_after_a_discard_is_not_already_saved(auth_client) -> None:
    """Earlier expenses were saved, then one more was staged and dropped: a
    confirm now has nothing to save, and must not say it was saved."""
    client, user = auth_client
    await _make_account(client)
    call_id = await _new_call(user["id"])

    await _tool(
        client, "stage_expenses", {"fivo_call_id": call_id, "expenses": "merchant:Auto|amount:240"}
    )
    await _tool(client, "confirm_staged", {"fivo_call_id": call_id})
    await _tool(
        client, "stage_expenses", {"fivo_call_id": call_id, "expenses": "merchant:Chai|amount:30"}
    )
    await _tool(client, "discard_staged", {"fivo_call_id": call_id, "which": "1"})

    out = await _tool(client, "confirm_staged", {"fivo_call_id": call_id})
    assert out["summary"] == "Nothing was staged, so nothing to save."
    ctx = await _tool(client, "get_today_context", {"fivo_call_id": call_id})
    assert [t["merchant"] for t in ctx["logged_today"]] == ["Auto"]


@pytest.mark.asyncio
async def test_a_digit_int_cannot_read_is_a_spoken_error(auth_client) -> None:
    client, user = auth_client
    await _make_account(client)
    call_id = await _new_call(user["id"])
    await _tool(
        client, "stage_expenses", {"fivo_call_id": call_id, "expenses": "merchant:Auto|amount:240"}
    )
    for name in ("confirm_staged", "discard_staged"):
        out = await _tool(client, name, {"fivo_call_id": call_id, "which": "²"})
        assert out == {"ok": False, "error": "No staged expense number ²"}


# --- the registry, on the voice_call surface -----------------------------------


async def _on_call(call_id: str, name: str, args: dict[str, Any], **overrides: Any) -> dict:
    from app.agent import tool_registry

    async with async_session_factory() as session:
        call, user = await voice_call_service.resolve_call(session, call_id)
        context: dict[str, Any] = {
            "session": session,
            "user_id": user.id,
            "session_id": call.session_id,
            "surface": tool_registry.VOICE_CALL,
            "call": call,
            **overrides,
        }
        result = await tool_registry.dispatch(name, args, **context)
        await session.commit()
        return result


@pytest.mark.asyncio
async def test_a_call_reads_back_every_draft_and_saves_the_ones_named(auth_client) -> None:
    """The tools a call uses, straight from the registry: an expense and a
    budget are both drafts, read back by number, saved after a yes."""
    client, user = auth_client
    await _make_account(client)
    call_id = await _new_call(user["id"])

    # A budget is drafted on a call only while the user's setting is on.
    off = await _on_call(call_id, "propose_set_budget", {"category": "food", "amount": 8000})
    assert off == {
        "ok": False,
        "error": "Changing budgets on calls is off. They can turn it on in Settings, Fivo calls.",
    }
    resp = await client.patch("/api/v1/users/me", json={"call_budget_edits": True})
    assert resp.status_code == 200

    drafted = await _on_call(
        call_id,
        "propose_create_transaction",
        {"items": [{"merchant": "Auto", "amount": 240, "category": "Transport"}]},
    )
    assert drafted["ok"] is True, drafted
    assert drafted["summary"] == (
        "Staged, not saved yet. Read back and ask to confirm: 1. Auto 240 (Transport)"
    )

    budget = await _on_call(call_id, "propose_set_budget", {"category": "food", "amount": 8000})
    assert budget["summary"].endswith(
        "1. Auto 240 (Transport); 2. Food & Dining budget 8000 a month"
    )
    assert [(s["number"], s["kind"]) for s in budget["staged"]] == [
        (1, "transaction"),
        (2, "budget"),
    ]

    saved = await _on_call(call_id, "confirm_proposals", {"numbers": [2]})
    assert saved["saved"] == ["Food & Dining budget 8000 a month"]
    ctx = await _tool(client, "get_today_context", {"fivo_call_id": call_id})
    assert [s["merchant"] for s in ctx["staged"]] == ["Auto"]  # still waiting for its yes
    assert ctx["logged_today"] == []

    dropped = await _on_call(call_id, "discard_proposals", {"numbers": []})
    assert dropped["summary"] == "Discarded. Still staged: Nothing staged."


@pytest.mark.asyncio
async def test_call_tools_need_the_call(auth_client) -> None:
    client, user = auth_client
    await _make_account(client)
    call_id = await _new_call(user["id"])

    for name, args in (
        ("confirm_proposals", {}),
        ("spending_summary", {"period": "today"}),
        ("mark_due_paid", {"which": 1}),
    ):
        out = await _on_call(call_id, name, args, call=None)
        assert out == {"ok": False, "error": f"tool '{name}' runs only on a call"}
        out = await _on_call(call_id, name, args, surface="chat")
        assert out["ok"] is False and out["error"].startswith(f"unknown tool '{name}'")

    # A chat-only tool doesn't exist on a call.
    out = await _on_call(call_id, "list_transactions", {})
    assert out["ok"] is False and out["error"].startswith("unknown tool 'list_transactions'")
    assert "confirm_proposals" in out["error"]


@pytest.mark.asyncio
async def test_set_budget_on_a_call_leaves_staged_expenses_alone(auth_client) -> None:
    """Bolna's set_budget drafts and saves in one request; an expense
    waiting for its yes must not be saved along with it."""
    client, user = auth_client
    await _make_account(client)
    resp = await client.patch("/api/v1/users/me", json={"call_budget_edits": True})
    assert resp.status_code == 200
    call_id = await _new_call(user["id"])

    await _tool(
        client, "stage_expenses", {"fivo_call_id": call_id, "expenses": "merchant:Auto|amount:240"}
    )
    made = await _tool(
        client, "set_budget", {"fivo_call_id": call_id, "category": "food", "amount": "3000"}
    )
    assert made == {
        "ok": True,
        "budget": "Food & Dining budget",
        "amount": 3000.0,
        "previous": None,
        "summary": "Food & Dining budget set to 3000 a month.",
    }
    ctx = await _tool(client, "get_today_context", {"fivo_call_id": call_id})
    assert [s["merchant"] for s in ctx["staged"]] == ["Auto"]
    assert ctx["logged_today"] == []


# --- webhook -----------------------------------------------------------------


@pytest.mark.asyncio
async def test_webhook_stores_result_and_transcript_once(auth_client) -> None:
    client, user = auth_client
    call_id = await _new_call(user["id"])
    async with async_session_factory() as session:
        call = await session.get(VoiceCall, uuid.UUID(call_id))
        assert call is not None
        call.bolna_execution_id = "exec-123"
        await session.commit()

    payload = {
        "id": "exec-123",
        "status": "completed",
        "conversation_duration": 42.4,
        "total_cost": 3.23,
        "transcript": "assistant: Hi, aaj kya kharcha hua?\nuser: auto 240\nassistant: Saved.",
        "telephony_data": {"recording_url": "https://example.com/rec.mp3"},
    }
    url = f"/api/v1/voice-agent/webhook?token={TOKEN}"
    assert (await client.post(url, json=payload)).json() == {"matched": True}
    assert (await client.post(url, json=payload)).json() == {"matched": True}

    async with async_session_factory() as session:
        call = await session.get(VoiceCall, uuid.UUID(call_id))
        assert call is not None
        assert call.status == "completed"
        assert call.duration_seconds == 42
        assert call.recording_url == "https://example.com/rec.mp3"
        messages = (
            (
                await session.execute(
                    select(ChatMessage)
                    .where(ChatMessage.session_id == call.session_id)
                    .order_by(ChatMessage.created_at)
                )
            )
            .scalars()
            .all()
        )
        assert [(m.role, m.content) for m in messages] == [
            ("assistant", "Hi, aaj kya kharcha hua?"),
            ("user", "auto 240"),
            ("assistant", "Saved."),
        ]


@pytest.mark.asyncio
async def test_webhook_matches_by_user_data_before_execution_id_lands(auth_client) -> None:
    client, user = auth_client
    call_id = await _new_call(user["id"])
    payload = {
        "id": "exec-race",
        "status": "in-progress",
        "context_details": {"recipient_data": {"fivo_call_id": call_id}},
    }
    resp = await client.post(f"/api/v1/voice-agent/webhook?token={TOKEN}", json=payload)
    assert resp.json() == {"matched": True}
    async with async_session_factory() as session:
        call = await session.get(VoiceCall, uuid.UUID(call_id))
        assert call is not None
        assert call.bolna_execution_id == "exec-race"


@pytest.mark.asyncio
async def test_webhook_rejects_bad_token(client) -> None:
    resp = await client.post("/api/v1/voice-agent/webhook?token=nope", json={})
    assert resp.status_code == 401


# --- call me now + scheduler -------------------------------------------------


@pytest.mark.asyncio
async def test_call_me_now_requires_phone(auth_client) -> None:
    client, _ = auth_client
    resp = await client.post("/api/v1/voice-agent/calls")
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_call_me_now_dials_with_call_id_and_language(
    auth_client, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, _ = auth_client
    dialed: list[dict[str, Any]] = []

    async def fake_start_call(**kwargs: Any) -> str:
        dialed.append(kwargs)
        return "exec-manual"

    monkeypatch.setattr(bolna_client, "is_configured", lambda: True)
    monkeypatch.setattr(bolna_client, "start_call", fake_start_call)
    await client.patch(
        "/api/v1/users/me", json={"phone_number": "+919800000001", "call_language": "hi"}
    )

    resp = await client.post("/api/v1/voice-agent/calls")
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["status"] == "dialing"
    assert dialed[0]["recipient_phone_number"] == "+919800000001"
    assert dialed[0]["language"] == "hi"
    assert dialed[0]["user_data"]["fivo_call_id"] == body["id"]
    # Streak is on by default, so its line follows.
    assert dialed[0]["user_data"]["today_context"].startswith("Nothing logged yet today.")

    listed = await client.get("/api/v1/voice-agent/calls")
    assert [c["id"] for c in listed.json()] == [body["id"]]


@pytest.mark.asyncio
async def test_call_me_now_records_bolna_failure(
    auth_client, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, _ = auth_client

    async def failing_start_call(**_: Any) -> str:
        raise bolna_client.BolnaError("Bolna 400: invalid language")

    monkeypatch.setattr(bolna_client, "is_configured", lambda: True)
    monkeypatch.setattr(bolna_client, "start_call", failing_start_call)
    await client.patch("/api/v1/users/me", json={"phone_number": "+919800000002"})

    body = (await client.post("/api/v1/voice-agent/calls")).json()
    assert body["status"] == "error"
    assert "invalid language" in body["error"]


@pytest.mark.asyncio
async def test_scheduler_calls_once_per_day_inside_window(
    auth_client, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, _ = auth_client
    dialed: list[str] = []

    async def fake_start_call(**kwargs: Any) -> str:
        dialed.append(kwargs["recipient_phone_number"])
        return f"exec-{len(dialed)}"

    monkeypatch.setattr(bolna_client, "start_call", fake_start_call)
    await client.patch(
        "/api/v1/users/me",
        json={
            "phone_number": "+919800000003",
            "daily_call_enabled": True,
            "daily_call_time": "21:00",
            "timezone": "Asia/Kolkata",
        },
    )

    before = datetime(2026, 10, 20, 15, 0, tzinfo=UTC)  # 20:30 IST
    due = datetime(2026, 10, 20, 15, 45, tzinfo=UTC)  # 21:15 IST
    late = datetime(2026, 10, 20, 18, 0, tzinfo=UTC)  # 23:30 IST, outside window

    async with async_session_factory() as session:
        assert await call_scheduler.run_due_calls(session, now=before) == 0
        assert await call_scheduler.run_due_calls(session, now=due) == 1
        assert await call_scheduler.run_due_calls(session, now=due) == 0
    assert dialed == ["+919800000003"]

    async with async_session_factory() as session:
        user = (
            await session.execute(select(User).where(User.phone_number == "+919800000003"))
        ).scalar_one()
        user.daily_call_time = time(20, 0)
        await session.commit()
        # Same day, already called → still nothing; and 23:30 is past the
        # 2h window for a 20:00 call anyway.
        assert await call_scheduler.run_due_calls(session, now=late) == 0


@pytest.mark.asyncio
async def test_stage_accepts_quote_free_line_items(auth_client) -> None:
    """The format the agent is prompted to send — no quotes, so Bolna's
    string-template substitution can't corrupt the request body."""
    client, user = auth_client
    await _make_account(client)
    call_id = await _new_call(user["id"])
    out = await _tool(
        client,
        "stage_expenses",
        {
            "fivo_call_id": call_id,
            "expenses": (
                "merchant:Auto|amount:240|category:Transport; "
                "merchant:Big Basket|amount:₹1,200|category:Food & Dining|payment:Cash\n"
                "merchant:Salary|amount:Rs 5000|type:Income|day:Yesterday"
            ),
        },
    )
    assert out["ok"] is True, out
    assert [(s["merchant"], s["amount"], s["type"]) for s in out["staged"]] == [
        ("Auto", 240.0, "expense"),
        ("Big Basket", 1200.0, "expense"),
        ("Salary", 5000.0, "income"),
    ]
    assert out["staged"][1]["category"] == "Food & Dining"


# --- call history + provenance ----------------------------------------------


@pytest.mark.asyncio
async def test_confirmed_expenses_link_to_the_call(auth_client) -> None:
    client, user = auth_client
    await _make_account(client)
    call_id = await _new_call(user["id"])
    await _tool(
        client,
        "stage_expenses",
        {
            "fivo_call_id": call_id,
            "expenses": "merchant:Metro|amount:64; merchant:Ice cream|amount:100",
        },
    )
    await _tool(client, "confirm_staged", {"fivo_call_id": call_id})

    # Transactions API carries the provenance so the UI can badge them.
    groups = (await client.get("/api/v1/transactions")).json()["groups"]
    txns = [t for g in groups for t in g["transactions"]]
    assert {t["merchant_name"]: t["voice_call_id"] for t in txns} == {
        "Metro": call_id,
        "Ice cream": call_id,
    }

    calls = (await client.get("/api/v1/voice-agent/calls")).json()
    assert calls[0]["expense_count"] == 2
    assert float(calls[0]["expense_total"]) == 164

    detail = (await client.get(f"/api/v1/voice-agent/calls/{call_id}")).json()
    assert [t["merchant_name"] for t in detail["transactions"]] == ["Metro", "Ice cream"]
    assert detail["transcript"] == []


@pytest.mark.asyncio
async def test_call_detail_backfills_from_bolna(
    auth_client, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Webhook never arrived (e.g. tunnel down) — the detail view pulls the
    execution from Bolna and stores it like a webhook would."""
    client, user = auth_client
    call_id = await _new_call(user["id"])
    async with async_session_factory() as session:
        call = await session.get(VoiceCall, uuid.UUID(call_id))
        assert call is not None
        call.bolna_execution_id = "exec-lost"
        call.status = "dialing"
        await session.commit()

    async def fake_get_execution(execution_id: str) -> dict[str, Any]:
        assert execution_id == "exec-lost"
        return {
            "id": "exec-lost",
            "status": "completed",
            "conversation_duration": 30,
            "transcript": "assistant: What did you spend on today?\nuser: Metro 64",
            "telephony_data": {"recording_url": "https://example.com/r.mp3"},
        }

    monkeypatch.setattr(bolna_client, "get_execution", fake_get_execution)
    detail = (await client.get(f"/api/v1/voice-agent/calls/{call_id}")).json()
    assert detail["status"] == "completed"
    assert detail["recording_url"] == "https://example.com/r.mp3"
    assert detail["transcript"] == [
        {"role": "assistant", "text": "What did you spend on today?"},
        {"role": "user", "text": "Metro 64"},
    ]

    # Final now — no second Bolna round-trip.
    async def boom(execution_id: str) -> dict[str, Any]:
        raise AssertionError("should not refetch a finished call")

    monkeypatch.setattr(bolna_client, "get_execution", boom)
    assert (await client.get(f"/api/v1/voice-agent/calls/{call_id}")).status_code == 200


@pytest.mark.asyncio
async def test_call_detail_is_private(auth_client) -> None:
    client, _user = auth_client
    resp = await client.get(f"/api/v1/voice-agent/calls/{uuid.uuid4()}")
    assert resp.status_code == 404


# --- web calls (Bolna Web Call SDK) -----------------------------------------


@pytest.mark.asyncio
async def test_web_call_mints_session_without_a_phone(
    auth_client, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, _ = auth_client
    minted: list[dict[str, Any]] = []

    async def fake_mint(**kwargs: Any) -> dict[str, Any]:
        minted.append(kwargs)
        return {"run_id": "run-web-1", "sip_username": "u", "expires_in": 120}

    monkeypatch.setattr(bolna_client, "is_configured", lambda: True)
    monkeypatch.setattr(bolna_client, "mint_web_session", fake_mint)
    await client.patch("/api/v1/users/me", json={"call_language": "hi"})

    resp = await client.post("/api/v1/voice-agent/web-call")
    assert resp.status_code == 201, resp.text
    body = resp.json()
    # Session goes back to the browser unchanged.
    assert body["session"] == {"run_id": "run-web-1", "sip_username": "u", "expires_in": 120}
    assert body["call"]["trigger"] == "web"
    assert body["call"]["status"] == "pending"
    assert minted[0]["language"] == "hi"
    assert minted[0]["user_data"]["fivo_call_id"] == body["call"]["id"]

    # run_id is the execution id, so the webhook finds the call.
    hook = await client.post(
        f"/api/v1/voice-agent/webhook?token={TOKEN}",
        json={"id": "run-web-1", "status": "completed", "transcript": "user: chai 20"},
    )
    assert hook.json() == {"matched": True}


@pytest.mark.asyncio
async def test_web_call_mint_failure_is_502_and_recorded(
    auth_client, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, _ = auth_client

    async def failing_mint(**_: Any) -> dict[str, Any]:
        raise bolna_client.BolnaError("Bolna 400: agent has no web calls")

    monkeypatch.setattr(bolna_client, "is_configured", lambda: True)
    monkeypatch.setattr(bolna_client, "mint_web_session", failing_mint)

    resp = await client.post("/api/v1/voice-agent/web-call")
    assert resp.status_code == 502
    calls = (await client.get("/api/v1/voice-agent/calls")).json()
    assert calls[0]["trigger"] == "web"
    assert calls[0]["status"] == "error"


@pytest.mark.asyncio
async def test_abandoned_web_call_is_closed_out(
    auth_client, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Bolna keeps a never-joined web session "in-progress" forever."""
    client, user = auth_client
    async with async_session_factory() as session:
        owner = await session.get(User, uuid.UUID(user["id"]))
        assert owner is not None
        call = await voice_call_service.create_call(session, owner, trigger="web")
        call.bolna_execution_id = "run-abandoned"
        call.created_at = datetime.now(UTC) - voice_call_service.WEB_CALL_STALE_AFTER * 2
        await session.commit()
        call_id = str(call.id)

    async def fake_get_execution(execution_id: str) -> dict[str, Any]:
        return {"id": execution_id, "status": "in-progress", "conversation_duration": 0}

    monkeypatch.setattr(bolna_client, "get_execution", fake_get_execution)
    detail = (await client.get(f"/api/v1/voice-agent/calls/{call_id}")).json()
    assert detail["status"] == "canceled"


@pytest.mark.asyncio
async def test_call_that_never_dialed_is_closed_out(auth_client) -> None:
    """A row committed but never handed to Bolna (crash mid-dial) mustn't
    show "Starting" forever."""
    client, user = auth_client
    async with async_session_factory() as session:
        owner = await session.get(User, uuid.UUID(user["id"]))
        assert owner is not None
        fresh = await voice_call_service.create_call(session, owner, trigger="manual")
        stuck = await voice_call_service.create_call(session, owner, trigger="manual")
        stuck.created_at = datetime.now(UTC) - voice_call_service.WEB_CALL_STALE_AFTER * 2
        await session.commit()
        fresh_id, stuck_id = str(fresh.id), str(stuck.id)

    calls = {c["id"]: c for c in (await client.get("/api/v1/voice-agent/calls")).json()}
    assert calls[stuck_id]["status"] == "error"
    assert calls[stuck_id]["error"] == voice_call_service.CALL_NEVER_STARTED
    assert calls[fresh_id]["status"] == "pending"


@pytest.mark.asyncio
async def test_web_call_cancel_and_never_connected_webhook(
    auth_client, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, user = auth_client

    async def fake_mint(**_: Any) -> dict[str, Any]:
        return {"run_id": f"run-{uuid.uuid4()}"}

    monkeypatch.setattr(bolna_client, "is_configured", lambda: True)
    monkeypatch.setattr(bolna_client, "mint_web_session", fake_mint)

    # Browser hung up before the agent answered.
    first = (await client.post("/api/v1/voice-agent/web-call")).json()["call"]
    resp = await client.post(f"/api/v1/voice-agent/web-call/{first['id']}/cancel")
    assert resp.json()["status"] == "canceled"

    # Bolna's own "failed" for a session nobody joined also reads as cancelled.
    second = (await client.post("/api/v1/voice-agent/web-call")).json()
    await client.post(
        f"/api/v1/voice-agent/webhook?token={TOKEN}",
        json={"id": second["session"]["run_id"], "status": "failed", "conversation_duration": 0},
    )
    detail = (await client.get(f"/api/v1/voice-agent/calls/{second['call']['id']}")).json()
    assert detail["status"] == "canceled"

    # Phone calls can't be cancelled through this route.
    phone_call = await _new_call(user["id"])
    resp = await client.post(f"/api/v1/voice-agent/web-call/{phone_call}/cancel")
    assert resp.status_code == 404
