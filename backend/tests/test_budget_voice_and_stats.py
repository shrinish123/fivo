"""Two opt-ins: set_budget on a call (call_budget_edits), and call stats."""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from sqlalchemy import select, update

from app.config import settings
from app.core.database import async_session_factory
from app.models.budget import Budget
from app.models.user import User
from app.services import voice_call_service

TOKEN = "test-bolna-token"
TOOLS = "/api/v1/voice-agent/tools"


@pytest.fixture(autouse=True)
def _token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "bolna_tool_token", TOKEN)


async def _call(user_id: str) -> str:
    async with async_session_factory() as session:
        user = await session.get(User, uuid.UUID(user_id))
        assert user is not None
        call = await voice_call_service.create_call(session, user, trigger="web")
        await session.commit()
        return str(call.id)


async def _tool(client, name: str, body: dict[str, Any]) -> dict[str, Any]:
    resp = await client.post(
        f"{TOOLS}/{name}", json=body, headers={"Authorization": f"Bearer {TOKEN}"}
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


async def _budgets(user_id: str) -> list[Budget]:
    async with async_session_factory() as session:
        rows = await session.execute(
            select(Budget).where(Budget.user_id == uuid.UUID(user_id), Budget.is_active.is_(True))
        )
        return list(rows.scalars())


@pytest.mark.asyncio
async def test_budget_edits_are_off_until_turned_on(auth_client) -> None:
    client, user = auth_client
    assert user["call_budget_edits"] is False and user["call_stats_enabled"] is False
    call_id = await _call(user["id"])

    off = await _tool(
        client, "set_budget", {"fivo_call_id": call_id, "category": "food", "amount": "3000"}
    )
    assert off["ok"] is False and "Settings" in off["error"]
    assert await _budgets(user["id"]) == []
    async with async_session_factory() as session:
        row = await session.get(User, uuid.UUID(user["id"]))
        assert row is not None
        call = await session.get(voice_call_service.VoiceCall, uuid.UUID(call_id))
        assert call is not None
        ctx = await voice_call_service.get_today_context(session, call, row)
    assert "set_budget" not in ctx["summary"]


@pytest.mark.asyncio
async def test_set_budget_creates_then_changes(auth_client) -> None:
    client, user = auth_client
    resp = await client.patch("/api/v1/users/me", json={"call_budget_edits": True})
    assert resp.status_code == 200 and resp.json()["call_budget_edits"] is True
    call_id = await _call(user["id"])

    async with async_session_factory() as session:
        row = await session.get(User, uuid.UUID(user["id"]))
        call = await session.get(voice_call_service.VoiceCall, uuid.UUID(call_id))
        assert row is not None and call is not None
        ctx = await voice_call_service.get_today_context(session, call, row)
    assert "set_budget" in ctx["summary"]

    made = await _tool(
        client, "set_budget", {"fivo_call_id": call_id, "category": "food", "amount": "3000"}
    )
    assert made["ok"] is True, made
    assert made["summary"] == "Food & Dining budget set to 3000 a month."
    changed = await _tool(
        client,
        "set_budget",
        {"fivo_call_id": call_id, "category": "Food & Dining", "amount": 2500},
    )
    assert "changed from 3000 to 2500" in changed["summary"]
    overall = await _tool(
        client, "set_budget", {"fivo_call_id": call_id, "category": "all", "amount": 20000}
    )
    assert overall["budget"] == "Overall budget"

    budgets = await _budgets(user["id"])
    assert sorted(float(b.amount) for b in budgets) == [2500.0, 20000.0]
    # The overall one (no category) lists fine.
    listed = await client.get("/api/v1/budgets")
    assert listed.status_code == 200, listed.text
    assert sorted(b["category"] is None for b in listed.json()) == [False, True]
    assert all(b.period == "monthly" for b in budgets)

    # A budget deleted in the app comes back instead of tripping the unique key.
    async with async_session_factory() as session:
        await session.execute(
            update(Budget)
            .where(Budget.user_id == uuid.UUID(user["id"]), Budget.category_id.is_not(None))
            .values(is_active=False)
        )
        await session.commit()
    back = await _tool(
        client, "set_budget", {"fivo_call_id": call_id, "category": "food", "amount": 4000}
    )
    assert back["summary"] == "Food & Dining budget set to 4000 a month."

    bad = await _tool(
        client, "set_budget", {"fivo_call_id": call_id, "category": "crypto", "amount": 10}
    )
    assert bad["ok"] is False and bad["error"].startswith("No category matches 'crypto'")
    zero = await _tool(
        client, "set_budget", {"fivo_call_id": call_id, "category": "food", "amount": "0"}
    )
    assert zero == {"ok": False, "error": "The budget needs an amount above zero"}


@pytest.mark.asyncio
async def test_call_stats(client) -> None:
    resp = await client.post("/api/v1/auth/demo")
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["user"]["call_stats_enabled"] is True
    client.headers["Authorization"] = f"Bearer {body['access_token']}"

    stats = (await client.get("/api/v1/voice-agent/stats")).json()
    # Demo: 3 daily calls and a review answered; one evening missed. The
    # bike-loan reminder was a month ago, just outside the window.
    assert stats["days"] == 30
    assert stats["calls"] == 5
    assert stats["answered"] == 4
    assert stats["answer_rate"] == 0.8
    assert stats["by_kind"] == {"daily": 3, "review": 1, "reminder": 0}
    assert stats["avg_seconds"] > 0
    assert stats["items_logged"] > 0
    assert stats["items_per_call"] == round(stats["items_logged"] / 4, 1)
    assert 1 <= stats["days_logged"] <= 30


@pytest.mark.asyncio
async def test_call_stats_with_no_calls(auth_client) -> None:
    client, _ = auth_client
    stats = (await client.get("/api/v1/voice-agent/stats")).json()
    assert stats["calls"] == 0
    assert stats["answer_rate"] is None and stats["items_per_call"] is None
