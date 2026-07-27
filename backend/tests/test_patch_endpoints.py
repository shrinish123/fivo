"""Coverage for every PATCH endpoint.

This file exists because PATCH /users/me 500ed in production-like usage and
had ZERO test coverage. The fix in commit X was one line, but the gap was
4 untested mutating endpoints. The rule going forward: every PATCH endpoint
must have at least one test that successfully mutates and reads back the
result.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest_asyncio

from app.core.database import async_session_factory
from app.models.account import Account
from app.models.budget import Budget
from app.models.category import Category
from app.models.transaction import Transaction


@pytest_asyncio.fixture
async def user_with_seed_data(auth_client):
    """Provides a user with one account + category + transaction + budget,
    ready for any PATCH endpoint test."""
    client, user = auth_client
    user_id = uuid.UUID(user["id"])

    async with async_session_factory() as session:
        account = Account(
            user_id=user_id,
            name="Checking",
            account_type="bank",
            currency="USD",
            balance=Decimal("0"),
            is_primary=True,
            is_active=True,
        )
        category = Category(
            user_id=user_id,
            name="Lunch",
            icon="restaurant",
            color="#fa0",
            is_default=False,
        )
        session.add_all([account, category])
        await session.flush()

        txn = Transaction(
            user_id=user_id,
            account_id=account.id,
            category_id=category.id,
            amount=Decimal("10"),
            transaction_type="expense",
            merchant_name="Cafe",
            payment_method="card",
            status="completed",
            occurred_at=datetime.now(UTC),
        )
        budget = Budget(
            user_id=user_id,
            category_id=category.id,
            amount=Decimal("200"),
            period="monthly",
            start_date=date.today(),
            is_active=True,
        )
        session.add_all([txn, budget])
        await session.commit()

        return {
            "client": client,
            "user": user,
            "account_id": str(account.id),
            "category_id": str(category.id),
            "transaction_id": str(txn.id),
            "budget_id": str(budget.id),
        }


# ----- PATCH /users/me (the original failing endpoint) -----


async def test_patch_users_me_updates_timezone_and_returns_user(auth_client):
    """The PATCH /users/me request that used to 500. Currency is locked while
    multi-currency support is still pending; timezone is updatable."""
    client, _ = auth_client
    resp = await client.patch(
        "/api/v1/users/me",
        json={"timezone": "Asia/Kolkata"},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["timezone"] == "Asia/Kolkata"

    me = (await client.get("/api/v1/users/me")).json()
    assert me["timezone"] == "Asia/Kolkata"


async def test_patch_users_me_ignores_preferred_currency_changes(auth_client):
    """preferred_currency is locked until multi-currency ships. Sending it in
    the body must be silently dropped — Pydantic's `extra='ignore'` (default)
    handles this since the field isn't in `UserUpdate`."""
    client, _ = auth_client
    me_before = (await client.get("/api/v1/users/me")).json()
    starting_currency = me_before["preferred_currency"]

    # Try to slip a currency change through alongside a legit field
    resp = await client.patch(
        "/api/v1/users/me",
        json={"timezone": "UTC", "preferred_currency": "INR"},
    )
    assert resp.status_code == 200
    assert resp.json()["preferred_currency"] == starting_currency
    assert resp.json()["timezone"] == "UTC"

    me_after = (await client.get("/api/v1/users/me")).json()
    assert me_after["preferred_currency"] == starting_currency


async def test_patch_users_me_updates_name(auth_client):
    client, _ = auth_client
    resp = await client.patch(
        "/api/v1/users/me",
        json={"first_name": "Shrini", "last_name": "Iyer"},
    )
    assert resp.status_code == 200
    assert resp.json()["full_name"] == "Shrini Iyer"


async def test_patch_users_me_requires_auth(client):
    resp = await client.patch("/api/v1/users/me", json={"preferred_currency": "INR"})
    assert resp.status_code in (401, 422)


async def test_patch_users_me_rejects_oversize_field(auth_client):
    client, _ = auth_client
    resp = await client.patch(
        "/api/v1/users/me",
        json={"first_name": "x" * 200},  # max_length=100
    )
    assert resp.status_code == 422


# ----- PATCH /accounts/{id} -----


async def test_patch_account_updates_and_returns_account(user_with_seed_data):
    s = user_with_seed_data
    resp = await s["client"].patch(
        f"/api/v1/accounts/{s['account_id']}",
        json={"name": "Renamed Checking", "balance": "150.25"},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["name"] == "Renamed Checking"
    assert float(body["balance"]) == 150.25

    listed = (await s["client"].get("/api/v1/accounts")).json()
    target = next(a for a in listed if a["id"] == s["account_id"])
    assert target["name"] == "Renamed Checking"


async def test_patch_account_404_for_other_users_account(user_with_seed_data, make_user):
    s = user_with_seed_data
    token_b, _ = await make_user()
    resp = await s["client"].patch(
        f"/api/v1/accounts/{s['account_id']}",
        json={"name": "stealing your account"},
        headers={"Authorization": f"Bearer {token_b}"},
    )
    assert resp.status_code == 404


# ----- PATCH /categories/{id} -----


async def test_patch_category_updates_and_returns_category(user_with_seed_data):
    s = user_with_seed_data
    resp = await s["client"].patch(
        f"/api/v1/categories/{s['category_id']}",
        json={"name": "Brunch", "icon": "egg_alt"},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["name"] == "Brunch"
    assert resp.json()["icon"] == "egg_alt"


async def test_patch_default_category_is_rejected(auth_client):
    """Default (seeded) categories belong to no user and are immutable."""
    from sqlalchemy import select

    from app.models.category import Category

    client, _ = auth_client
    async with async_session_factory() as session:
        default_cat = (
            await session.execute(select(Category).where(Category.is_default.is_(True)).limit(1))
        ).scalar_one()
        default_id = default_cat.id

    resp = await client.patch(f"/api/v1/categories/{default_id}", json={"name": "hijack"})
    # Default categories have user_id=NULL, so a user request can't even find
    # one belonging to them — _get_category_or_404 returns 404 first.
    assert resp.status_code in (403, 404)


# ----- PATCH /budgets/{id} -----


async def test_patch_budget_updates_and_returns_budget(user_with_seed_data):
    s = user_with_seed_data
    resp = await s["client"].patch(
        f"/api/v1/budgets/{s['budget_id']}",
        json={"amount": "350.00"},
    )
    assert resp.status_code == 200, resp.text
    assert float(resp.json()["amount"]) == 350.00


# ----- PATCH /transactions/{id} -----


async def test_patch_transaction_updates_merchant_and_amount(user_with_seed_data):
    s = user_with_seed_data
    resp = await s["client"].patch(
        f"/api/v1/transactions/{s['transaction_id']}",
        json={"merchant_name": "New Cafe", "amount": "22.50"},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["merchant_name"] == "New Cafe"
    assert float(body["amount"]) == 22.50


async def test_patch_transaction_refreshes_embedding_when_merchant_changes(
    user_with_seed_data,
):
    """Renaming a merchant should refresh the RAG-search text. This used to
    rely on Celery dispatch; it now runs inline in the service."""
    from sqlalchemy import select

    from app.models.embedding import TransactionEmbedding

    s = user_with_seed_data
    await s["client"].patch(
        f"/api/v1/transactions/{s['transaction_id']}",
        json={"merchant_name": "Renamed Spot"},
    )
    async with async_session_factory() as session:
        emb = (
            await session.execute(
                select(TransactionEmbedding).where(
                    TransactionEmbedding.transaction_id == uuid.UUID(s["transaction_id"])
                )
            )
        ).scalar_one_or_none()
    assert emb is not None
    assert "Renamed Spot" in emb.text


async def test_patch_endpoints_all_require_auth(user_with_seed_data):
    """A sweep across every mutating endpoint to verify auth is enforced."""
    from httpx import ASGITransport, AsyncClient

    from app.main import app

    s = user_with_seed_data
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as anon:
        for path, body in [
            (f"/api/v1/accounts/{s['account_id']}", {"name": "x"}),
            (f"/api/v1/categories/{s['category_id']}", {"name": "x"}),
            (f"/api/v1/budgets/{s['budget_id']}", {"amount": "10"}),
            (f"/api/v1/transactions/{s['transaction_id']}", {"merchant_name": "x"}),
        ]:
            resp = await anon.patch(path, json=body)
            assert resp.status_code in (401, 422), f"{path} should require auth"
