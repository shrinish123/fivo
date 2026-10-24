"""Opt-in call preferences: daily-call days, goal and budget mentions."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, time
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import update

from app.core.database import async_session_factory
from app.models.user import User
from app.services import call_scheduler, voice_call_service

MONDAY = 1 << 0
SUNDAY = 1 << 6
WEEKDAYS = 0b0011111


async def _demo(client) -> dict[str, Any]:
    resp = await client.post("/api/v1/auth/demo")
    assert resp.status_code == 201, resp.text
    body = resp.json()
    client.headers["Authorization"] = f"Bearer {body['access_token']}"
    return body["user"]


async def _context(user_id: str) -> str:
    async with async_session_factory() as session:
        user = await session.get(User, uuid.UUID(user_id))
        assert user is not None
        call = await voice_call_service.create_call(session, user, trigger="web")
        ctx = await voice_call_service.get_today_context(session, call, user)
        await session.rollback()
        return ctx["summary"]


@pytest.mark.asyncio
async def test_preferences_default_and_save(client) -> None:
    user = await _demo(client)
    assert user["daily_call_days"] == 127
    assert user["call_goal_updates"] is True
    assert user["call_budget_alerts"] is True
    assert user["weekly_review_enabled"] is False

    resp = await client.patch(
        "/api/v1/users/me",
        json={
            "daily_call_days": WEEKDAYS,
            "call_goal_updates": False,
            "call_budget_alerts": False,
            "weekly_review_day": 5,
            "weekly_review_time": "18:30",
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["daily_call_days"] == WEEKDAYS
    assert body["weekly_review_day"] == 5
    assert body["weekly_review_time"] == "18:30:00"

    for bad in (0, 128):
        resp = await client.patch("/api/v1/users/me", json={"daily_call_days": bad})
        assert resp.status_code == 422


@pytest.mark.asyncio
async def test_calls_mention_goal_and_budget_only_when_on(client) -> None:
    user = await _demo(client)  # seeded: running food goal, budgets near the limit
    on = await _context(user["id"])
    assert "Weekly goal:" in on
    assert "Budgets near/over limit" in on

    await client.patch(
        "/api/v1/users/me", json={"call_goal_updates": False, "call_budget_alerts": False}
    )
    off = await _context(user["id"])
    assert "Weekly goal:" not in off
    assert "Budgets near/over limit" not in off


@pytest.mark.asyncio
async def test_daily_call_only_on_chosen_days(auth_client) -> None:
    _, user = auth_client
    tz = ZoneInfo("Asia/Kolkata")
    sunday = datetime(2026, 10, 25, 21, 5, tzinfo=tz).astimezone(UTC)
    monday = datetime(2026, 10, 26, 21, 5, tzinfo=tz).astimezone(UTC)
    async with async_session_factory() as session:
        await session.execute(
            update(User)
            .where(User.id == uuid.UUID(user["id"]))
            .values(timezone="Asia/Kolkata", daily_call_time=time(21, 0), daily_call_days=WEEKDAYS)
        )
        await session.commit()
        row = await session.get(User, uuid.UUID(user["id"]))
        assert row is not None
        assert call_scheduler.is_due(row, monday)
        assert not call_scheduler.is_due(row, sunday)

        row.daily_call_days = SUNDAY
        assert call_scheduler.is_due(row, sunday)
        assert not call_scheduler.is_due(row, monday)
