"""Tests for the analytics router: summary, categories, trend, budgets."""

from __future__ import annotations

import calendar
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
import pytest_asyncio

from app.core.database import async_session_factory
from app.models.account import Account
from app.models.budget import Budget
from app.models.category import Category
from app.models.transaction import Transaction


def _today_month() -> str:
    t = date.today()
    return f"{t.year:04d}-{t.month:02d}"


def _first_of_month() -> date:
    t = date.today()
    return date(t.year, t.month, 1)


def _last_of_month() -> date:
    t = date.today()
    return date(t.year, t.month, calendar.monthrange(t.year, t.month)[1])


async def _seed_user_data(user_id: uuid.UUID) -> dict:
    """Seed an account, two categories, and a mix of transactions for the
    current month. Returns ids for downstream assertions."""
    async with async_session_factory() as session:
        account = Account(
            user_id=user_id,
            name="Checking",
            account_type="bank",
            currency="USD",
            balance=Decimal("0.00"),
            is_primary=True,
            is_active=True,
        )
        groceries = Category(
            user_id=user_id, name="Groceries", icon="🛒", color="#0f0"
        )
        coffee = Category(
            user_id=user_id, name="Coffee", icon="☕", color="#a52"
        )
        session.add_all([account, groceries, coffee])
        await session.flush()

        # Use UTC midday so the date stays in the current month even with TZ shift
        mid_month = datetime(date.today().year, date.today().month, 15, 12, tzinfo=UTC)

        # 1 income, 4 expenses (2 groceries, 2 coffee), 1 expense w/ no category
        rows = [
            Transaction(
                user_id=user_id,
                account_id=account.id,
                amount=Decimal("3000.00"),
                transaction_type="income",
                merchant_name="Paycheck",
                payment_method="bank_transfer",
                status="completed",
                occurred_at=mid_month,
            ),
            Transaction(
                user_id=user_id,
                account_id=account.id,
                category_id=groceries.id,
                amount=Decimal("100.00"),
                transaction_type="expense",
                merchant_name="Whole Foods",
                payment_method="card",
                status="completed",
                occurred_at=mid_month,
            ),
            Transaction(
                user_id=user_id,
                account_id=account.id,
                category_id=groceries.id,
                amount=Decimal("50.00"),
                transaction_type="expense",
                merchant_name="Trader Joes",
                payment_method="card",
                status="completed",
                occurred_at=mid_month,
            ),
            Transaction(
                user_id=user_id,
                account_id=account.id,
                category_id=coffee.id,
                amount=Decimal("12.00"),
                transaction_type="expense",
                merchant_name="Blue Bottle",
                payment_method="card",
                status="completed",
                occurred_at=mid_month,
            ),
            Transaction(
                user_id=user_id,
                account_id=account.id,
                category_id=coffee.id,
                amount=Decimal("8.00"),
                transaction_type="expense",
                merchant_name="Starbucks",
                payment_method="card",
                status="completed",
                occurred_at=mid_month,
            ),
            Transaction(
                user_id=user_id,
                account_id=account.id,
                category_id=None,
                amount=Decimal("30.00"),
                transaction_type="expense",
                merchant_name="ATM Fee",
                payment_method="card",
                status="completed",
                occurred_at=mid_month,
            ),
            # Pending — must be excluded from analytics
            Transaction(
                user_id=user_id,
                account_id=account.id,
                category_id=coffee.id,
                amount=Decimal("999.00"),
                transaction_type="expense",
                merchant_name="Should not appear",
                payment_method="card",
                status="pending",
                occurred_at=mid_month,
            ),
        ]
        session.add_all(rows)

        # Last month's transactions — must be excluded from current-month summary
        last_month = mid_month.replace(day=15) - timedelta(days=30)
        session.add(
            Transaction(
                user_id=user_id,
                account_id=account.id,
                category_id=groceries.id,
                amount=Decimal("200.00"),
                transaction_type="expense",
                merchant_name="Old groceries",
                payment_method="card",
                status="completed",
                occurred_at=last_month,
            )
        )

        # Budget: $100 monthly for Coffee → actual is $20 → 20% utilization
        budget = Budget(
            user_id=user_id,
            category_id=coffee.id,
            amount=Decimal("100.00"),
            period="monthly",
            start_date=date.today().replace(day=1) - timedelta(days=180),
            is_active=True,
        )
        session.add(budget)

        await session.commit()

        return {
            "account_id": account.id,
            "groceries_id": groceries.id,
            "coffee_id": coffee.id,
            "budget_id": budget.id,
        }


@pytest_asyncio.fixture
async def seeded(auth_client):
    client, user = auth_client
    ids = await _seed_user_data(uuid.UUID(user["id"]))
    return client, user, ids


async def test_summary_requires_auth(client):
    resp = await client.get("/api/v1/analytics/summary")
    assert resp.status_code in (401, 422)


async def test_monthly_summary(seeded):
    client, _, _ = seeded
    resp = await client.get("/api/v1/analytics/summary", params={"month": _today_month()})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["month"] == _today_month()
    assert body["income"] == 3000.0
    assert body["expense"] == pytest.approx(200.0)  # 100+50+12+8+30
    assert body["net"] == pytest.approx(2800.0)
    assert body["transaction_count"] == 6  # excludes pending + last-month


async def test_category_breakdown(seeded):
    client, _, ids = seeded
    resp = await client.get(
        "/api/v1/analytics/categories",
        params={
            "date_from": _first_of_month().isoformat(),
            "date_to": _last_of_month().isoformat(),
            "transaction_type": "expense",
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["total"] == pytest.approx(200.0)
    names = {item["category_name"]: item["amount"] for item in body["items"]}
    assert names["Groceries"] == pytest.approx(150.0)
    assert names["Coffee"] == pytest.approx(20.0)
    assert names["Uncategorized"] == pytest.approx(30.0)
    groceries = next(it for it in body["items"] if it["category_name"] == "Groceries")
    assert groceries["percentage"] == pytest.approx(75.0)


async def test_trend(seeded):
    client, _, _ = seeded
    resp = await client.get("/api/v1/analytics/trend", params={"months": 3})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert len(body["months"]) == 3
    current = body["months"][-1]
    assert current["month"] == _today_month()
    assert current["income"] == 3000.0
    assert current["expense"] == pytest.approx(200.0)
    # Earlier month should have the $200 entry we seeded
    assert any(p["expense"] >= 200.0 for p in body["months"][:-1])


async def test_budget_vs_actual(seeded):
    client, _, ids = seeded
    resp = await client.get(
        "/api/v1/analytics/budgets", params={"month": _today_month()}
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert len(body["items"]) == 1
    item = body["items"][0]
    assert item["category_name"] == "Coffee"
    assert item["budgeted"] == pytest.approx(100.0)
    assert item["actual"] == pytest.approx(20.0)
    assert item["remaining"] == pytest.approx(80.0)
    assert item["utilization_pct"] == pytest.approx(20.0)


async def test_analytics_isolation(seeded, make_user):
    client_a, _, _ = seeded
    token_b, _ = await make_user()
    # User B has no data — every endpoint should return zeros / empty
    headers = {"Authorization": f"Bearer {token_b}"}
    s = await client_a.get(
        "/api/v1/analytics/summary",
        params={"month": _today_month()},
        headers=headers,
    )
    assert s.status_code == 200
    assert s.json()["transaction_count"] == 0
    assert s.json()["expense"] == 0

    b = await client_a.get(
        "/api/v1/analytics/budgets",
        params={"month": _today_month()},
        headers=headers,
    )
    assert b.status_code == 200
    assert b.json()["items"] == []
