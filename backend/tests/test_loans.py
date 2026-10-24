"""Loans, EMIs and credit cards: CRUD, paying installments, calls."""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from typing import Any

import pytest

from app.config import settings
from app.core.database import async_session_factory
from app.models.user import User
from app.services import bolna_client, voice_call_service
from app.services.voice_call_service import local_now

TOKEN = "test-bolna-tool-token"


def _today(user: dict[str, Any]) -> date:
    return local_now(User(timezone=user.get("timezone") or "UTC")).date()


async def _loan(client, **kw: Any) -> dict[str, Any]:
    body = {
        "kind": "loan",
        "name": "Sahyog group loan",
        "lender_name": "Sahyog Microfinance",
        "amount_due": "1200",
        "frequency": "weekly",
        "next_due_date": kw.pop("next_due_date"),
        **kw,
    }
    resp = await client.post("/api/v1/loans", json=body)
    assert resp.status_code == 201, resp.text
    return resp.json()


@pytest.mark.asyncio
async def test_create_list_and_status(auth_client) -> None:
    client, user = auth_client
    today = _today(user)
    await _loan(client, next_due_date=str(today + timedelta(days=1)))
    await _loan(
        client,
        kind="credit_card",
        name="Shakti Platinum card",
        lender_name="Shakti Bank",
        amount_due="8400",
        min_due="420",
        frequency="monthly",
        next_due_date=str(today - timedelta(days=2)),
    )
    loans = (await client.get("/api/v1/loans")).json()
    assert [(x["name"], x["status"], x["days_until_due"]) for x in loans] == [
        ("Shakti Platinum card", "overdue", -2),
        ("Sahyog group loan", "due_soon", 1),
    ]
    # min_due is a card thing.
    resp = await client.post(
        "/api/v1/loans",
        json={"name": "X", "amount_due": "100", "min_due": "10", "next_due_date": str(today)},
    )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_pay_posts_expense_advances_and_closes(auth_client) -> None:
    client, user = auth_client
    today = _today(user)
    loan = await _loan(
        client,
        next_due_date=str(today),
        outstanding="2400",
        installments_left=2,
    )
    resp = await client.post(f"/api/v1/loans/{loan['id']}/pay", json={})
    assert resp.status_code == 200, resp.text
    paid = resp.json()
    assert paid["next_due_date"] == str(today + timedelta(days=7))
    assert paid["outstanding"] == "1200.00"
    assert paid["installments_left"] == 1
    assert paid["last_payment"]["amount"] == "1200.00"
    assert paid["last_payment"]["source"] == "app"

    txns = (await client.get("/api/v1/transactions", params={"search": "Sahyog"})).json()
    flat = [t for g in txns.get("groups", []) for t in g["transactions"]] or txns.get("items", [])
    assert any(
        t["merchant_name"] == "Sahyog group loan EMI"
        and (t.get("category") or {}).get("name") == "Loans & EMIs"
        for t in flat
    ), txns

    last = (await client.post(f"/api/v1/loans/{loan['id']}/pay", json={})).json()
    assert last["is_active"] is False and last["status"] == "closed"
    resp = await client.post(f"/api/v1/loans/{loan['id']}/pay", json={})
    assert resp.status_code == 422  # closed


@pytest.mark.asyncio
async def test_loans_are_private(auth_client, client) -> None:
    owner, user = auth_client
    loan = await _loan(owner, next_due_date=str(_today(user)))
    other = await client.post("/api/v1/auth/demo")
    client.headers["Authorization"] = f"Bearer {other.json()['access_token']}"
    assert (await client.post(f"/api/v1/loans/{loan['id']}/pay", json={})).status_code == 404


@pytest.fixture
def _bolna(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "bolna_tool_token", TOKEN)
    monkeypatch.setattr(bolna_client, "is_configured", lambda: True)


@pytest.mark.asyncio
async def test_call_mentions_dues_and_marks_paid_by_voice(auth_client, client, _bolna) -> None:
    owner, user = auth_client
    today = _today(user)
    await _loan(owner, next_due_date=str(today + timedelta(days=1)))
    await _loan(owner, name="Far loan", next_due_date=str(today + timedelta(days=20)))

    async with async_session_factory() as session:
        row = await session.get(User, uuid.UUID(user["id"]))
        assert row is not None
        call = await voice_call_service.create_call(session, row, trigger="web")
        await session.commit()
        ctx = await voice_call_service.get_today_context(session, call, row)
    assert "Loan and card dues: [1] Sahyog group loan EMI ₹1,200 due tomorrow." in ctx["summary"]
    assert "Far loan" not in ctx["summary"]

    headers = {"Authorization": f"Bearer {TOKEN}"}
    resp = await client.post(
        "/api/v1/voice-agent/tools/mark_due_paid",
        json={"fivo_call_id": str(call.id), "which": "1", "amount": ""},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["ok"] is True
    assert body["summary"].startswith("Marked Sahyog group loan paid: ₹1,200. Next due ")

    again = await client.post(
        "/api/v1/voice-agent/tools/mark_due_paid",
        json={"fivo_call_id": str(call.id), "which": "9"},
        headers=headers,
    )
    assert again.json() == {"ok": False, "error": "There's no due numbered 9"}

    loans = (await owner.get("/api/v1/loans")).json()
    ujjivan = next(x for x in loans if x["name"] == "Sahyog group loan")
    assert ujjivan["last_payment"]["source"] == "call"


@pytest.mark.asyncio
async def test_demo_has_an_emi_and_a_card(client) -> None:
    resp = await client.post("/api/v1/auth/demo")
    client.headers["Authorization"] = f"Bearer {resp.json()['access_token']}"
    loans = (await client.get("/api/v1/loans")).json()
    assert [(x["name"], x["status"]) for x in loans] == [
        ("Sahyog group loan", "due_soon"),
        ("Shakti Platinum card", "upcoming"),
    ]
    assert loans[0]["last_payment"]["source"] == "call"


@pytest.mark.asyncio
async def test_income_question_only_for_borrowers(auth_client) -> None:
    owner, user = auth_client

    async def summary() -> str:
        async with async_session_factory() as session:
            row = await session.get(User, uuid.UUID(user["id"]))
            assert row is not None
            call = await voice_call_service.create_call(session, row, trigger="web")
            ctx = await voice_call_service.get_today_context(session, call, row)
            await session.rollback()
            return str(ctx["summary"])

    assert "Income:" not in await summary()  # no loan, no lender: don't ask
    await _loan(owner, next_due_date=str(_today(user) + timedelta(days=9)))
    assert "Income: nothing logged as coming in today." in await summary()
