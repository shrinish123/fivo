"""Tests for the exports router: CSV transactions + PDF monthly summary."""

from __future__ import annotations

import csv
import io
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
import pytest_asyncio

from app.core.database import async_session_factory
from app.models.account import Account
from app.models.category import Category
from app.models.transaction import Transaction


async def _seed(user_id: uuid.UUID) -> None:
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
        cat = Category(user_id=user_id, name="Groceries", icon="🛒", color="#0f0")
        session.add_all([account, cat])
        await session.flush()

        mid = datetime(date.today().year, date.today().month, 15, 12, tzinfo=UTC)
        session.add_all(
            [
                Transaction(
                    user_id=user_id,
                    account_id=account.id,
                    category_id=cat.id,
                    amount=Decimal("123.45"),
                    transaction_type="expense",
                    merchant_name="Whole Foods",
                    payment_method="card",
                    status="completed",
                    occurred_at=mid,
                ),
                Transaction(
                    user_id=user_id,
                    account_id=account.id,
                    amount=Decimal("2500.00"),
                    transaction_type="income",
                    merchant_name="Paycheck",
                    payment_method="bank_transfer",
                    status="completed",
                    occurred_at=mid,
                ),
            ]
        )
        await session.commit()


@pytest_asyncio.fixture
async def seeded(auth_client):
    client, user = auth_client
    await _seed(uuid.UUID(user["id"]))
    return client, user


async def test_csv_requires_auth(client):
    resp = await client.get("/api/v1/exports/transactions.csv")
    assert resp.status_code in (401, 422)


async def test_transactions_csv(seeded):
    client, _ = seeded
    resp = await client.get("/api/v1/exports/transactions.csv")
    assert resp.status_code == 200, resp.text
    assert resp.headers["content-type"].startswith("text/csv")
    assert "attachment" in resp.headers["content-disposition"]
    assert resp.headers["content-disposition"].endswith('.csv"')

    rows = list(csv.reader(io.StringIO(resp.text)))
    assert rows[0] == [
        "occurred_at",
        "merchant",
        "amount",
        "type",
        "category",
        "payment_method",
        "status",
        "description",
    ]
    body_rows = rows[1:]
    assert len(body_rows) == 2
    merchants = {r[1] for r in body_rows}
    assert {"Whole Foods", "Paycheck"} <= merchants
    wf = next(r for r in body_rows if r[1] == "Whole Foods")
    assert wf[2] == "123.45"
    assert wf[3] == "expense"
    assert wf[4] == "Groceries"


async def test_csv_rejects_inverted_range(seeded):
    client, _ = seeded
    resp = await client.get(
        "/api/v1/exports/transactions.csv",
        params={"date_from": "2026-12-31", "date_to": "2026-01-01"},
    )
    assert resp.status_code == 422


async def test_csv_isolated_per_user(seeded, make_user):
    client_a, _ = seeded
    token_b, _ = await make_user()
    resp = await client_a.get(
        "/api/v1/exports/transactions.csv",
        headers={"Authorization": f"Bearer {token_b}"},
    )
    assert resp.status_code == 200
    rows = list(csv.reader(io.StringIO(resp.text)))
    assert rows[0]  # header
    assert rows[1:] == []  # no transactions for user B


async def test_summary_pdf(seeded):
    pytest.importorskip("weasyprint")
    client, _ = seeded
    today = date.today()
    month = f"{today.year:04d}-{today.month:02d}"
    try:
        resp = await client.get("/api/v1/exports/summary.pdf", params={"month": month})
    except OSError:
        pytest.skip("WeasyPrint native libs not available locally")
    if resp.status_code == 503:
        pytest.skip("WeasyPrint native libs missing in this environment")

    assert resp.status_code == 200, resp.text
    assert resp.headers["content-type"] == "application/pdf"
    assert resp.headers["content-disposition"].endswith(f'"fivo-summary-{month}.pdf"')
    assert resp.content[:4] == b"%PDF"
    assert len(resp.content) > 500


def test_money_in_the_users_currency() -> None:
    from app.services.export_service import _fmt

    assert _fmt(1240, "INR") == "₹1,240.00"
    assert _fmt(-50.5, "USD") == "-$50.50"
    assert _fmt(10, "AED") == "AED 10.00"
