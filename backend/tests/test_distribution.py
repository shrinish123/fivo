"""Distribution: spread one txn's budget impact across months."""

from __future__ import annotations

from datetime import datetime

import pytest


async def _make_account(client) -> str:
    resp = await client.post(
        "/api/v1/accounts",
        json={"name": "Main", "account_type": "bank", "balance": 100_000.0},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


async def _make_txn(
    client, account_id: str, amount: float, occurred_at: str | None = None
) -> dict:
    payload: dict = {
        "account_id": account_id,
        "merchant_name": "Vacation",
        "amount": amount,
        "transaction_type": "expense",
    }
    if occurred_at:
        payload["occurred_at"] = occurred_at
    resp = await client.post("/api/v1/transactions", json=payload)
    assert resp.status_code == 201, resp.text
    return resp.json()


@pytest.mark.asyncio
async def test_set_distribution_even_split(auth_client):
    """Distributing 3000 across 3 months yields exactly 3 allocations of 1000."""
    client, _ = auth_client
    acct = await _make_account(client)
    txn = await _make_txn(client, acct, 3000.0)

    resp = await client.put(
        f"/api/v1/transactions/{txn['id']}/distribution",
        json={"start_month": "2026-05-01", "months": 3},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["distribution"] is not None
    dist = body["distribution"]
    assert dist["months"] == 3
    assert dist["start_month"] == "2026-05-01"
    assert dist["end_month"] == "2026-07-01"
    amounts = [float(a["amount"]) for a in dist["allocations"]]
    assert amounts == [1000.0, 1000.0, 1000.0]
    starts = [a["period_start"] for a in dist["allocations"]]
    assert starts == ["2026-05-01", "2026-06-01", "2026-07-01"]


@pytest.mark.asyncio
async def test_set_distribution_handles_rounding(auth_client):
    """100 / 3 = 33.33 + 33.33 + 33.34. Rounding remainder lands in last bucket."""
    client, _ = auth_client
    acct = await _make_account(client)
    txn = await _make_txn(client, acct, 100.0)

    resp = await client.put(
        f"/api/v1/transactions/{txn['id']}/distribution",
        json={"start_month": "2026-05-01", "months": 3},
    )
    assert resp.status_code == 200, resp.text
    amounts = [float(a["amount"]) for a in resp.json()["distribution"]["allocations"]]
    # Sum to exactly the source amount (no fractional cents lost)
    assert sum(amounts) == pytest.approx(100.0, abs=1e-9)
    # Last bucket absorbs the rounding
    assert amounts[-1] == pytest.approx(33.34, abs=1e-9)
    assert amounts[0] == amounts[1] == pytest.approx(33.33, abs=1e-9)


@pytest.mark.asyncio
async def test_set_distribution_replaces_existing(auth_client):
    """Calling PUT again replaces the old allocations atomically."""
    client, _ = auth_client
    acct = await _make_account(client)
    txn = await _make_txn(client, acct, 3000.0)

    # First: 3-month spread
    await client.put(
        f"/api/v1/transactions/{txn['id']}/distribution",
        json={"start_month": "2026-05-01", "months": 3},
    )
    # Second: 6-month spread (replaces)
    resp = await client.put(
        f"/api/v1/transactions/{txn['id']}/distribution",
        json={"start_month": "2026-06-01", "months": 6},
    )
    assert resp.status_code == 200
    dist = resp.json()["distribution"]
    assert dist["months"] == 6
    assert len(dist["allocations"]) == 6
    assert sum(float(a["amount"]) for a in dist["allocations"]) == pytest.approx(3000.0, abs=1e-9)


@pytest.mark.asyncio
async def test_clear_distribution(auth_client):
    client, _ = auth_client
    acct = await _make_account(client)
    txn = await _make_txn(client, acct, 3000.0)
    await client.put(
        f"/api/v1/transactions/{txn['id']}/distribution",
        json={"start_month": "2026-05-01", "months": 3},
    )

    resp = await client.delete(f"/api/v1/transactions/{txn['id']}/distribution")
    assert resp.status_code == 200
    assert resp.json()["distribution"] is None

    # Subsequent fetch confirms it's gone.
    fetched = await client.get("/api/v1/transactions?per_page=10")
    rows = [t for g in fetched.json()["groups"] for t in g["transactions"]]
    target = next(t for t in rows if t["id"] == txn["id"])
    assert target["distribution"] is None


@pytest.mark.asyncio
async def test_distribution_disallowed_on_recurring(auth_client):
    """Recurring-derived txns shouldn't be re-distributable."""
    client, _ = auth_client
    await _make_account(client)  # the recurring rule needs an active account
    # Create a recurring rule with start_date=today so the first
    # occurrence is inline-materialized as part of the same request.
    today_iso = datetime.utcnow().date().isoformat()
    resp = await client.post(
        "/api/v1/recurring",
        json={
            "merchant_name": "Netflix",
            "amount": 200,
            "frequency": "monthly",
            "start_date": today_iso,
        },
    )
    assert resp.status_code == 201
    # Find the recurring-linked transaction
    list_resp = await client.get("/api/v1/transactions")
    rows = [t for g in list_resp.json()["groups"] for t in g["transactions"]]
    netflix = next(t for t in rows if t["merchant_name"] == "Netflix")
    assert netflix["recurring_transaction_id"] is not None

    # Try to distribute it — must be rejected.
    bad = await client.put(
        f"/api/v1/transactions/{netflix['id']}/distribution",
        json={"start_month": "2026-05-01", "months": 3},
    )
    assert bad.status_code == 422
    assert "recurring" in bad.text.lower()


@pytest.mark.asyncio
async def test_is_projected_flag(auth_client):
    """Allocations whose period_start is strictly after today should be
    marked is_projected=True."""
    client, _ = auth_client
    acct = await _make_account(client)
    txn = await _make_txn(client, acct, 3000.0)

    # Start 100 years in the future to guarantee `is_projected` for all
    # allocations regardless of when this test runs.
    future = "2126-01-01"
    resp = await client.put(
        f"/api/v1/transactions/{txn['id']}/distribution",
        json={"start_month": future, "months": 3},
    )
    items = resp.json()["distribution"]["allocations"]
    assert all(a["is_projected"] for a in items)


@pytest.mark.asyncio
async def test_analytics_uses_allocations(auth_client):
    """A distributed expense shows in each of its allocation months, NOT
    in the source occurred_at month, when computing monthly_summary."""
    client, _ = auth_client
    acct = await _make_account(client)
    # Source txn dated May 10 for 3000
    txn = await _make_txn(client, acct, 3000.0, occurred_at="2026-05-10T00:00:00Z")
    # Distribute across May, June, July
    await client.put(
        f"/api/v1/transactions/{txn['id']}/distribution",
        json={"start_month": "2026-05-01", "months": 3},
    )

    for month in ("2026-05", "2026-06", "2026-07"):
        resp = await client.get(f"/api/v1/analytics/summary?month={month}")
        assert resp.status_code == 200
        body = resp.json()
        # 1000 expense should show in each of the three months
        assert body["expense"] == pytest.approx(1000.0, abs=1e-9)

    # August (just outside the spread) should be zero
    resp = await client.get("/api/v1/analytics/summary?month=2026-08")
    assert resp.json()["expense"] == pytest.approx(0.0, abs=1e-9)


@pytest.mark.asyncio
async def test_delete_txn_cascades_allocations(auth_client):
    """Deleting the source txn must remove its allocations (FK CASCADE)."""
    client, _ = auth_client
    acct = await _make_account(client)
    txn = await _make_txn(client, acct, 3000.0)
    await client.put(
        f"/api/v1/transactions/{txn['id']}/distribution",
        json={"start_month": "2026-05-01", "months": 3},
    )

    deleted = await client.delete(f"/api/v1/transactions/{txn['id']}")
    assert deleted.status_code == 200

    # Analytics no longer counts the May allocation
    resp = await client.get("/api/v1/analytics/summary?month=2026-05")
    assert resp.json()["expense"] == pytest.approx(0.0, abs=1e-9)
