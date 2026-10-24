"""EMI reminder calls and promises to pay."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select, update

from app.config import settings
from app.core.database import async_session_factory
from app.models.loan import Loan
from app.models.user import User
from app.models.voice_call import VoiceCall
from app.services import bolna_client, call_scheduler, voice_call_service

TOKEN = "test-bolna-tool-token"
TZ = ZoneInfo("Asia/Kolkata")
HEADERS = {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture
def _bolna(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "bolna_tool_token", TOKEN)
    monkeypatch.setattr(bolna_client, "is_configured", lambda: True)


async def _setup(user: dict[str, Any], *, due_in: int, now: datetime, **user_values: Any) -> None:
    uid = uuid.UUID(user["id"])
    local_today = now.astimezone(TZ).date()
    async with async_session_factory() as session:
        await session.execute(
            update(User)
            .where(User.id == uid)
            .values(timezone="Asia/Kolkata", phone_number="+919800000901", **user_values)
        )
        session.add(
            Loan(
                user_id=uid,
                kind="loan",
                name="Ujjivan group loan",
                amount_due=1200,
                frequency="weekly",
                next_due_date=local_today + timedelta(days=due_in),
                remind=True,
            )
        )
        await session.commit()


async def _call(user: dict[str, Any], kind: str = "reminder") -> VoiceCall:
    async with async_session_factory() as session:
        row = await session.get(User, uuid.UUID(user["id"]))
        assert row is not None
        call = await voice_call_service.create_call(session, row, trigger="web", kind=kind)  # type: ignore[arg-type]
        await session.commit()
        return call


@pytest.mark.asyncio
async def test_reminder_rings_the_day_before_unless_a_daily_call_covers_it(
    auth_client, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, user = auth_client
    dialed: list[str] = []

    async def fake_dial(session, call, _user):
        dialed.append(call.kind)
        return call

    monkeypatch.setattr(voice_call_service, "dial", fake_dial)
    now = datetime(2026, 10, 26, 19, 5, tzinfo=TZ).astimezone(UTC)  # Monday 7:05 pm
    await _setup(user, due_in=1, now=now)

    async with async_session_factory() as session:
        assert await call_scheduler.run_due_reminders(session, now) == 1
        assert await call_scheduler.run_due_reminders(session, now) == 0  # once a day
        # Too early in the day.
        assert await call_scheduler.run_due_reminders(session, now - timedelta(hours=3)) == 0
    assert dialed == ["reminder"]

    # With a daily check-in that day, the daily call brings it up instead.
    async with async_session_factory() as session:
        await session.execute(
            update(User)
            .where(User.id == uuid.UUID(user["id"]))
            .values(daily_call_enabled=True, daily_call_time=time(21, 0))
        )
        await session.commit()
        row = await session.get(User, uuid.UUID(user["id"]))
        loan = (await session.execute(select(Loan))).scalars().first()
        assert row is not None and loan is not None
        assert not call_scheduler.is_reminder_due(row, loan, now)


@pytest.mark.asyncio
async def test_reminder_call_opens_on_the_due(auth_client, _bolna) -> None:
    _, user = auth_client
    await _setup(user, due_in=1, now=datetime.now(UTC))
    call = await _call(user)
    async with async_session_factory() as session:
        row = await session.get(User, uuid.UUID(user["id"]))
        assert row is not None
        data = await voice_call_service._call_user_data(session, call, row)  # noqa: SLF001
    assert data["opener"].startswith("Quick reminder — your Ujjivan group loan EMI of ₹1,200")
    assert "Loan and card dues: [1]" in data["today_context"]
    assert "never a collector" in data["call_brief"]


@pytest.mark.asyncio
async def test_promises_by_voice_show_on_the_loan(auth_client, client, _bolna) -> None:
    owner, user = auth_client
    await _setup(user, due_in=1, now=datetime.now(UTC))
    call = await _call(user)

    async def tool(**body: Any) -> dict[str, Any]:
        resp = await client.post(
            "/api/v1/voice-agent/tools/record_promise",
            json={"fivo_call_id": str(call.id), "which": "1", **body},
            headers=HEADERS,
        )
        assert resp.status_code == 200, resp.text
        return dict(resp.json())

    assert (await tool(intent="partial", amount=""))["ok"] is False  # needs an amount
    said = await tool(intent="will_pay", pay_by="tomorrow")
    assert said["ok"] is True and said["summary"].startswith("Noted: you'll pay the Ujjivan")
    said = await tool(intent="cannot", reason="shop closed for Diwali", amount="")
    assert said["summary"] == "Noted that the Ujjivan group loan EMI will be hard this time."

    loan = (await owner.get("/api/v1/loans")).json()[0]
    assert loan["promise"]["intent"] == "cannot"  # the latest one
    assert loan["promise"]["reason"] == "shop closed for Diwali"

    # Paying moves to the next installment: no promise about that one yet.
    await owner.post(f"/api/v1/loans/{loan['id']}/pay", json={})
    assert (await owner.get("/api/v1/loans")).json()[0]["promise"] is None


@pytest.mark.asyncio
async def test_browser_reminder_call_allowed(client) -> None:
    resp = await client.post("/api/v1/auth/demo")
    client.headers["Authorization"] = f"Bearer {resp.json()['access_token']}"
    resp = await client.post("/api/v1/voice-agent/web-call", params={"kind": "nope"})
    assert resp.status_code == 422
