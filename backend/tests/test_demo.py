"""'Try Fivo' demo accounts: seeded, no phone calls, capped, expiring."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select, update

from app.config import settings
from app.core.database import async_session_factory
from app.models.user import User
from app.services import bolna_client, demo_service


async def _demo(client) -> dict[str, Any]:
    resp = await client.post("/api/v1/auth/demo")
    assert resp.status_code == 201, resp.text
    body = resp.json()
    client.headers["Authorization"] = f"Bearer {body['access_token']}"
    return body


@pytest.mark.asyncio
async def test_demo_account_is_seeded(client) -> None:
    body = await _demo(client)
    assert body["user"]["is_demo"] is True
    assert body["user"]["onboarded_at"] is not None

    txns = (await client.get("/api/v1/transactions?per_page=100")).json()
    names = {t["merchant_name"] for g in txns["groups"] for t in g["transactions"]}
    assert {"Swiggy", "Metro", "Rent", "Salary"} <= names

    calls = (await client.get("/api/v1/voice-agent/calls")).json()
    assert len(calls) == 6  # 3 check-ins, a missed one, last Sunday's review, an EMI reminder
    assert sorted(c["kind"] for c in calls) == ["daily"] * 4 + ["reminder", "review"]
    assert sum(c["status"] == "no-answer" for c in calls) == 1
    assert sum(c["status"] == "completed" for c in calls) == 5
    assert sum(c["expense_count"] for c in calls) == 9

    detail = (await client.get(f"/api/v1/voice-agent/calls/{calls[0]['id']}")).json()
    assert detail["transcript"][0]["role"] == "assistant"
    assert "Fivo here" in detail["transcript"][0]["text"]

    goal = (await client.get("/api/v1/voice-agent/goal")).json()
    assert goal["label"] == "Food & Dining under 3500"
    assert goal["days_left"] == 1

    me = (await client.get("/api/v1/users/me")).json()
    assert me["is_demo"] is True


@pytest.mark.asyncio
async def test_demo_cannot_use_phone(client) -> None:
    await _demo(client)
    resp = await client.patch("/api/v1/users/me", json={"phone_number": "+919800000099"})
    assert resp.status_code == 403
    resp = await client.patch("/api/v1/users/me", json={"daily_call_enabled": True})
    assert resp.status_code == 403
    # Everything else is still editable.
    renamed = await client.patch("/api/v1/users/me", json={"first_name": "Judge"})
    assert renamed.status_code == 200

    resp = await client.post("/api/v1/voice-agent/calls")
    assert resp.status_code == 403
    assert "Talk to Fivo" in resp.json()["detail"]


@pytest.mark.asyncio
async def test_demo_web_calls_are_capped(client, monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_mint(**_: Any) -> dict[str, Any]:
        return {"run_id": f"run-{uuid.uuid4()}"}

    monkeypatch.setattr(bolna_client, "is_configured", lambda: True)
    monkeypatch.setattr(bolna_client, "mint_web_session", fake_mint)
    monkeypatch.setattr(settings, "demo_web_calls_per_account", 2)
    await _demo(client)

    for _ in range(2):
        assert (await client.post("/api/v1/voice-agent/web-call")).status_code == 201
    resp = await client.post("/api/v1/voice-agent/web-call")
    assert resp.status_code == 429
    assert resp.json()["detail"]["code"] == "DEMO_CALLS_USED"


@pytest.mark.asyncio
async def test_expired_demo_accounts_are_deleted(client) -> None:
    body = await _demo(client)
    user_id = uuid.UUID(body["user"]["id"])
    async with async_session_factory() as session:
        await session.execute(
            update(User)
            .where(User.id == user_id)
            .values(created_at=datetime.now(UTC) - timedelta(hours=settings.demo_ttl_hours + 1))
        )
        await session.commit()

    await _demo(client)  # making a new one sweeps the expired ones
    async with async_session_factory() as session:
        assert await session.get(User, user_id) is None


@pytest.mark.asyncio
async def test_demo_hourly_cap(client, monkeypatch: pytest.MonkeyPatch) -> None:
    async with async_session_factory() as session:
        recent = await session.scalar(select(User.id).where(User.is_demo.is_(True)).limit(1))
    monkeypatch.setattr(settings, "demo_accounts_per_hour", 0 if recent is None else 1)
    if recent is None:
        resp = await client.post("/api/v1/auth/demo")
    else:
        monkeypatch.setattr(settings, "demo_accounts_per_hour", 0)
        resp = await client.post("/api/v1/auth/demo")
    assert resp.status_code == 429
    assert resp.json()["detail"]["code"] == "DEMO_BUSY"


@pytest.mark.asyncio
async def test_demo_can_be_switched_off(client, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "demo_enabled", False)
    assert (await client.post("/api/v1/auth/demo")).status_code == 404


def test_seed_spends_point_at_real_calls() -> None:
    calls = {s.call for s in demo_service._SPENDS if s.call is not None}  # noqa: SLF001
    assert calls == set(range(len(demo_service._CALLS)))  # noqa: SLF001
