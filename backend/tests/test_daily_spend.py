"""/analytics/daily: a month's spending day by day beside the month
before, logged days and the overall budget, on the user's own calendar."""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")


async def _account(client) -> str:
    await client.patch("/api/v1/users/me", json={"timezone": "Asia/Kolkata"})
    resp = await client.post(
        "/api/v1/accounts", json={"name": "Main", "account_type": "bank", "balance": 50000.0}
    )
    return resp.json()["id"]


async def _txn(client, account, amount, when, kind="expense", status=None) -> None:
    body = {
        "account_id": account,
        "merchant_name": "Shop",
        "amount": amount,
        "transaction_type": kind,
        "payment_method": "upi",
        "occurred_at": when.isoformat(),
    }
    resp = await client.post("/api/v1/transactions", json=body)
    assert resp.status_code == 201, resp.text
    if status:
        tid = resp.json()["id"]
        resp = await client.patch(f"/api/v1/transactions/{tid}", json={"status": status})
        assert resp.status_code == 200, resp.text


async def test_days_of_this_month_and_last(auth_client):
    client, _ = auth_client
    acct = await _account(client)
    now = datetime.now(IST)
    first = now.replace(day=1, hour=10, minute=0, second=0, microsecond=0)
    prev = (first - timedelta(days=1)).replace(day=5)
    # 23:30 in India on the 1st is the 1st there, though the 1st 18:00 UTC.
    await _txn(client, acct, 100, first.replace(hour=23, minute=30))
    await _txn(client, acct, 40, first.replace(hour=9))
    await _txn(client, acct, 999, first.replace(hour=11), kind="income")
    await _txn(client, acct, 555, first.replace(hour=12), status="pending")
    await _txn(client, acct, 70, prev)

    body = (await client.get("/api/v1/analytics/daily")).json()
    assert body["month"] == now.strftime("%Y-%m")
    assert body["today"] == now.date().isoformat()
    assert len(body["spend"]) == len(body["logged"]) >= 28
    assert body["spend"][0] == 140.0
    assert sum(body["spend"]) == 140.0
    assert body["previous_spend"][4] == 70.0 and sum(body["previous_spend"]) == 70.0
    assert body["logged"][0] is True
    assert body["budget"] is None
    assert body["budget_starts_on"] is None
    assert body["currency"] == "INR"


async def test_overall_budget_and_a_past_month(auth_client):
    client, _ = auth_client
    await _account(client)
    resp = await client.post(
        "/api/v1/onboarding/complete",
        json={"monthly_budget_amount": 25000, "preferred_currency": "INR"},
    )
    assert resp.status_code == 200, resp.text
    body = (await client.get("/api/v1/analytics/daily")).json()
    assert body["budget"] == 25000.0

    past = (await client.get("/api/v1/analytics/daily", params={"month": "2026-02"})).json()
    assert past["today"] is None
    assert len(past["spend"]) == 28 and len(past["previous_spend"]) == 31
    assert past["previous_month"] == "2026-01"


async def test_a_budget_that_starts_next_month(auth_client):
    client, _ = auth_client
    await _account(client)
    now = datetime.now(IST).date()
    next_first = (now.replace(day=28) + timedelta(days=4)).replace(day=1)
    resp = await client.post(
        "/api/v1/onboarding/complete",
        json={
            "monthly_budget_amount": 20000,
            "monthly_budget_start_date": next_first.isoformat(),
            "preferred_currency": "INR",
        },
    )
    assert resp.status_code == 200, resp.text
    body = (await client.get("/api/v1/analytics/daily")).json()
    assert body["budget"] is None
    assert body["budget_starts_on"] == next_first.isoformat()


async def test_rejects_a_month_that_does_not_exist(auth_client):
    client, _ = auth_client
    for month in ("2026-13", "0001-01"):
        resp = await client.get("/api/v1/analytics/daily", params={"month": month})
        assert resp.status_code == 422, (month, resp.status_code)
