"""Weekly review call: recap, per-kind brief, goals, scheduling."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import delete, select, update

from app.config import settings
from app.core.database import async_session_factory
from app.models.user import User
from app.models.voice_call import VoiceCall
from app.models.weekly_goal import WeeklyGoal
from app.services import bolna_client, call_scheduler, review_service, voice_call_service

TOKEN = "test-bolna-token"
TOOLS = "/api/v1/voice-agent/tools"


@pytest.fixture(autouse=True)
def _bolna(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """Bolna configured, minting recorded instead of sent."""
    minted: list[dict[str, Any]] = []

    async def fake_mint(**kwargs: Any) -> dict[str, Any]:
        minted.append(kwargs["user_data"])
        return {"run_id": f"run-{uuid.uuid4()}"}

    monkeypatch.setattr(settings, "bolna_tool_token", TOKEN)
    monkeypatch.setattr(bolna_client, "is_configured", lambda: True)
    monkeypatch.setattr(bolna_client, "mint_web_session", fake_mint)
    return minted


async def _demo(client) -> dict[str, Any]:
    """A seeded user: a week of spends in Asia/Kolkata."""
    resp = await client.post("/api/v1/auth/demo")
    assert resp.status_code == 201, resp.text
    body = resp.json()
    client.headers["Authorization"] = f"Bearer {body['access_token']}"
    # The demo seeds a goal; these tests set their own.
    async with async_session_factory() as session:
        await session.execute(
            delete(WeeklyGoal).where(WeeklyGoal.user_id == uuid.UUID(body["user"]["id"]))
        )
        await session.commit()
    return body["user"]


async def _tool(client, name: str, body: dict[str, Any]) -> dict[str, Any]:
    resp = await client.post(
        f"{TOOLS}/{name}", json=body, headers={"Authorization": f"Bearer {TOKEN}"}
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


async def _review_call(user_id: str) -> str:
    async with async_session_factory() as session:
        user = await session.get(User, uuid.UUID(user_id))
        assert user is not None
        call = await voice_call_service.create_call(session, user, trigger="web", kind="review")
        await session.commit()
        return str(call.id)


async def _start_goal_today(user_id: str) -> None:
    """Goals start tomorrow; pull the latest back so it's active now."""
    async with async_session_factory() as session:
        goal = (
            await session.execute(
                select(WeeklyGoal).where(WeeklyGoal.user_id == uuid.UUID(user_id))
            )
        ).scalar_one()
        goal.start_date -= timedelta(days=1)
        goal.end_date -= timedelta(days=1)
        await session.commit()


@pytest.mark.asyncio
async def test_review_call_gets_recap_and_review_brief(client, _bolna) -> None:
    await _demo(client)
    resp = await client.post("/api/v1/voice-agent/web-call?kind=review")
    assert resp.status_code == 201, resp.text
    assert resp.json()["call"]["kind"] == "review"

    data = _bolna[-1]
    assert "weekly review call" in data["call_brief"]
    assert "set_weekly_goal" in data["call_brief"]
    assert data["opener"].startswith("Your week in one line:")
    assert "Last 7 days the user spent" in data["today_context"]
    assert "A fair goal to suggest" in data["today_context"]

    calls = (await client.get("/api/v1/voice-agent/calls")).json()
    assert calls[0]["kind"] == "review"


@pytest.mark.asyncio
async def test_daily_call_keeps_daily_brief_and_speaks_the_goal(client, _bolna) -> None:
    user = await _demo(client)
    call_id = await _review_call(user["id"])
    await _tool(
        client, "set_weekly_goal", {"fivo_call_id": call_id, "category": "food", "amount": "2000"}
    )
    await _start_goal_today(user["id"])

    resp = await client.post("/api/v1/voice-agent/web-call")
    assert resp.status_code == 201, resp.text
    data = _bolna[-1]
    assert data["call_brief"].startswith("## Goal\nGet every expense from today")
    assert "Weekly goal: Food & Dining under 2000" in data["today_context"]


@pytest.mark.asyncio
async def test_set_weekly_goal_tool(client) -> None:
    user = await _demo(client)
    call_id = await _review_call(user["id"])

    done = await _tool(
        client, "set_weekly_goal", {"fivo_call_id": call_id, "category": "food", "amount": "2000"}
    )
    assert done["ok"] is True
    assert done["goal"] == "Food & Dining under 2000"
    assert "from tomorrow" in done["summary"]

    # Same review, changed mind: still one goal for that week.
    again = await _tool(
        client, "set_weekly_goal", {"fivo_call_id": call_id, "category": "all", "amount": 9000}
    )
    assert again["goal"] == "total spending under 9000"
    async with async_session_factory() as session:
        goals = (
            (
                await session.execute(
                    select(WeeklyGoal).where(WeeklyGoal.user_id == uuid.UUID(user["id"]))
                )
            )
            .scalars()
            .all()
        )
    assert len(goals) == 1
    assert goals[0].category_id is None

    bad = await _tool(
        client, "set_weekly_goal", {"fivo_call_id": call_id, "category": "crypto", "amount": 10}
    )
    assert bad["ok"] is False


@pytest.mark.asyncio
async def test_goal_endpoint(client) -> None:
    user = await _demo(client)
    assert (await client.get("/api/v1/voice-agent/goal")).json() is None

    call_id = await _review_call(user["id"])
    await _tool(
        client, "set_weekly_goal", {"fivo_call_id": call_id, "category": "food", "amount": "2000"}
    )
    upcoming = (await client.get("/api/v1/voice-agent/goal")).json()
    assert upcoming["is_upcoming"] is True
    assert upcoming["spent"] == 0

    await _start_goal_today(user["id"])
    goal = (await client.get("/api/v1/voice-agent/goal")).json()
    assert goal["label"] == "Food & Dining under 2000"
    assert goal["amount"] == 2000
    assert goal["left"] == goal["amount"] - goal["spent"]
    assert goal["days_left"] == 6  # today plus six more days


@pytest.mark.asyncio
async def test_recap_shape(client) -> None:
    user = await _demo(client)
    async with async_session_factory() as session:
        row = await session.get(User, uuid.UUID(user["id"]))
        assert row is not None
        data = await review_service.recap(session, row)
    # top lists at most three categories, so it can't add up to more than the total.
    assert sum(t["amount"] for t in data["top"]) <= data["total"] + 0.01
    assert data["top"][0]["amount"] >= data["top"][-1]["amount"]
    assert data["biggest"] is not None
    assert 1 <= data["days_logged"] <= 7
    assert data["suggestion"]["category"] == data["top"][0]["category"]
    assert data["suggestion"]["amount"] < data["top"][0]["amount"]
    assert data["last_goal"] is None


@pytest.mark.asyncio
async def test_scheduler_places_one_review_beside_the_daily(
    auth_client, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, user = auth_client
    dialed: list[str] = []

    async def fake_dial(session, call, _user):
        dialed.append(call.kind)
        return call

    monkeypatch.setattr(voice_call_service, "dial", fake_dial)
    tz = ZoneInfo("Asia/Kolkata")
    # A Sunday, 19:30 local.
    now = datetime(2026, 10, 25, 19, 30, tzinfo=tz).astimezone(UTC)
    async with async_session_factory() as session:
        await session.execute(
            update(User)
            .where(User.id == uuid.UUID(user["id"]))
            .values(
                timezone="Asia/Kolkata",
                phone_number="+919800000555",
                weekly_review_enabled=True,
                weekly_review_day=6,
                weekly_review_time=time(19, 0),
            )
        )
        await session.commit()
        row = await session.get(User, uuid.UUID(user["id"]))
        assert row is not None
        # The day's daily check-in already happened.
        await voice_call_service.create_call(session, row, trigger="scheduled", now=now)
        await session.commit()

        assert call_scheduler.is_review_due(row, now)
        assert not call_scheduler.is_review_due(row, now - timedelta(days=1))
        assert await call_scheduler.run_due_reviews(session, now) == 1
        assert await call_scheduler.run_due_reviews(session, now) == 0

        kinds = (
            await session.execute(
                select(VoiceCall.kind).where(VoiceCall.user_id == uuid.UUID(user["id"]))
            )
        ).scalars()
        assert sorted(kinds) == ["daily", "review"]
    assert dialed == ["review"]


@pytest.mark.asyncio
async def test_demo_cannot_turn_on_phone_review(client) -> None:
    await _demo(client)
    resp = await client.patch("/api/v1/users/me", json={"weekly_review_enabled": True})
    assert resp.status_code == 403
