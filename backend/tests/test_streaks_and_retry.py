"""Opt-in streaks and the missed-call retry."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select, update

from app.core.database import async_session_factory
from app.models.user import User
from app.models.voice_call import VoiceCall
from app.services import call_scheduler, streak_service, voice_call_service

TZ = ZoneInfo("Asia/Kolkata")
WEEKDAYS = 0b0011111


def _user(**kw: Any) -> User:
    return User(daily_call_enabled=kw.get("daily", False), daily_call_days=kw.get("days", 127))


def test_streak_counts_back_from_yesterday_until_today_is_logged() -> None:
    today = date(2026, 10, 28)  # Wednesday
    logged = {today - timedelta(days=i) for i in (1, 2, 3, 5, 6)}
    s = streak_service.summarize(_user(), logged, today)
    assert s["current"] == 3  # Tue, Mon, Sun; Sat missed
    assert s["best"] == 3
    assert not s["today_done"]
    assert s["days"][-1] == {"date": today, "status": "today"}
    assert s["days"][-5]["status"] == "missed"
    assert len(s["days"]) == streak_service.RECENT_DAYS

    s = streak_service.summarize(_user(), logged | {today}, today)
    assert s["current"] == 4 and s["today_done"]


def test_days_off_the_call_schedule_skip_instead_of_breaking() -> None:
    today = date(2026, 10, 27)  # Tuesday
    # Logged Fri, Mon; weekend untouched.
    logged = {date(2026, 10, 23), date(2026, 10, 26)}
    weekdays_only = _user(daily=True, days=WEEKDAYS)
    s = streak_service.summarize(weekdays_only, logged, today)
    assert s["current"] == 2
    assert [d["status"] for d in s["days"][-5:]] == ["done", "off", "off", "done", "today"]
    # Without a weekday schedule the empty weekend breaks it.
    assert streak_service.summarize(_user(), logged, today)["current"] == 1


async def _demo(client) -> dict[str, Any]:
    resp = await client.post("/api/v1/auth/demo")
    assert resp.status_code == 201, resp.text
    body = resp.json()
    client.headers["Authorization"] = f"Bearer {body['access_token']}"
    return body["user"]


@pytest.mark.asyncio
async def test_settings_defaults_and_validate(auth_client) -> None:
    client, user = auth_client
    assert user["streaks_enabled"] is True  # on by default; retry is opt-in
    assert user["call_retry_enabled"] is False
    assert user["call_retry_minutes"] == 30
    resp = await client.patch(
        "/api/v1/users/me",
        json={"streaks_enabled": False, "call_retry_enabled": True, "call_retry_minutes": 15},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["call_retry_minutes"] == 15
    resp = await client.patch("/api/v1/users/me", json={"call_retry_minutes": 45})
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_demo_streak_endpoint_and_call_mention(client) -> None:
    user = await _demo(client)
    assert user["streaks_enabled"] is True
    resp = await client.get("/api/v1/voice-agent/streak")
    assert resp.status_code == 200, resp.text
    streak = resp.json()
    assert streak["current"] >= 2  # the seeded week
    assert len(streak["days"]) == 14

    async def summary() -> str:
        async with async_session_factory() as session:
            row = await session.get(User, uuid.UUID(user["id"]))
            assert row is not None
            call = await voice_call_service.create_call(session, row, trigger="web")
            ctx = await voice_call_service.get_today_context(session, call, row)
            await session.rollback()
            return str(ctx["summary"])

    assert "Logging streak:" in await summary()
    await client.patch("/api/v1/users/me", json={"streaks_enabled": False})
    assert "Logging streak:" not in await summary()

    # Retrying needs a phone; the demo has none.
    resp = await client.patch("/api/v1/users/me", json={"call_retry_enabled": True})
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_retry_rings_once_after_a_missed_call(
    auth_client, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, user = auth_client
    dialed: list[str] = []

    async def fake_dial(session, call, _user):
        dialed.append(call.trigger)
        return call

    monkeypatch.setattr(voice_call_service, "dial", fake_dial)
    uid = uuid.UUID(user["id"])
    placed_at = datetime(2026, 10, 26, 21, 0, tzinfo=TZ).astimezone(UTC)

    async with async_session_factory() as session:
        await session.execute(
            update(User)
            .where(User.id == uid)
            .values(
                timezone="Asia/Kolkata",
                phone_number="+919800000777",
                daily_call_enabled=True,
                daily_call_time=time(21, 0),
                call_retry_enabled=True,
                call_retry_minutes=30,
            )
        )
        row = await session.get(User, uid)
        assert row is not None
        call = await voice_call_service.create_call(
            session, row, trigger="scheduled", now=placed_at
        )
        call.status = "no-answer"
        call.created_at = placed_at
        call.updated_at = placed_at + timedelta(minutes=1)
        await session.commit()

        early = placed_at + timedelta(minutes=20)
        assert await call_scheduler.run_due_retries(session, early) == 0
        due = placed_at + timedelta(minutes=32)
        assert await call_scheduler.run_due_retries(session, due) == 1
        assert await call_scheduler.run_due_retries(session, due) == 0  # once a day

        triggers = (
            await session.execute(select(VoiceCall.trigger).where(VoiceCall.user_id == uid))
        ).scalars()
        assert sorted(triggers) == ["retry", "scheduled"]
    assert dialed == ["retry"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status", "retry_on", "local_hour"),
    [
        ("canceled", True, 21),  # they hung up: don't chase them
        ("no-answer", False, 21),  # retry not opted in
        ("no-answer", True, 23),  # too late in the evening
    ],
)
async def test_no_retry_when_it_should_not(
    auth_client, monkeypatch: pytest.MonkeyPatch, status: str, retry_on: bool, local_hour: int
) -> None:
    _, user = auth_client

    async def fake_dial(session, call, _user):
        raise AssertionError("should not dial")

    monkeypatch.setattr(voice_call_service, "dial", fake_dial)
    uid = uuid.UUID(user["id"])
    placed_at = datetime(2026, 10, 26, local_hour, 0, tzinfo=TZ).astimezone(UTC)
    async with async_session_factory() as session:
        await session.execute(
            update(User)
            .where(User.id == uid)
            .values(
                timezone="Asia/Kolkata",
                phone_number="+919800000778",
                daily_call_enabled=True,
                call_retry_enabled=retry_on,
                call_retry_minutes=15,
            )
        )
        row = await session.get(User, uid)
        assert row is not None
        call = await voice_call_service.create_call(
            session, row, trigger="scheduled", now=placed_at
        )
        call.status = status
        call.created_at = placed_at
        call.updated_at = placed_at
        await session.commit()
        later = placed_at + timedelta(minutes=20)
        assert await call_scheduler.run_due_retries(session, later) == 0


def test_days_before_signup_are_not_missed() -> None:
    from datetime import datetime as dt

    today = date(2026, 10, 28)
    user = _user()
    user.timezone = "Asia/Kolkata"
    user.created_at = dt(2026, 10, 26, 9, 0, tzinfo=TZ)
    s = streak_service.summarize(user, {date(2026, 10, 27)}, today)
    statuses = [d["status"] for d in s["days"]]
    assert statuses[-4:] == ["before", "missed", "done", "today"]
    assert "missed" not in statuses[:-3]


@pytest.mark.asyncio
async def test_next_call_offers_to_catch_up_a_missed_day(auth_client) -> None:
    client, user = auth_client
    uid = uuid.UUID(user["id"])
    async with async_session_factory() as session:
        # Signed up three days ago; nothing logged since.
        await session.execute(
            update(User)
            .where(User.id == uid)
            .values(created_at=datetime.now(UTC) - timedelta(days=3))
        )
        await session.commit()

    async def summary() -> str:
        async with async_session_factory() as session:
            row = await session.get(User, uid)
            assert row is not None
            call = await voice_call_service.create_call(session, row, trigger="web")
            ctx = await voice_call_service.get_today_context(session, call, row)
            await session.rollback()
            return str(ctx["summary"])

    assert "Yesterday has nothing logged" not in await summary()  # not opted in
    await client.patch("/api/v1/users/me", json={"call_retry_enabled": True})
    assert "Yesterday has nothing logged" in await summary()
