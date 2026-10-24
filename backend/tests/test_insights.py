"""Tests for the insights router: generate, list, update status, isolation."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest_asyncio

from app.core.database import async_session_factory
from app.models.account import Account
from app.models.category import Category
from app.models.transaction import Transaction


async def _seed_minimal(user_id: uuid.UUID) -> None:
    """Enough data so insights have something to talk about."""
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
        groceries = Category(user_id=user_id, name="Groceries", icon="🛒", color="#0f0")
        session.add_all([account, groceries])
        await session.flush()

        mid = datetime(date.today().year, date.today().month, 15, 12, tzinfo=UTC)
        session.add_all(
            [
                Transaction(
                    user_id=user_id,
                    account_id=account.id,
                    category_id=groceries.id,
                    amount=Decimal("300.00"),
                    transaction_type="expense",
                    merchant_name="Whole Foods",
                    payment_method="card",
                    status="completed",
                    occurred_at=mid,
                ),
                Transaction(
                    user_id=user_id,
                    account_id=account.id,
                    amount=Decimal("100.00"),
                    transaction_type="income",
                    merchant_name="Refund",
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
    await _seed_minimal(uuid.UUID(user["id"]))
    return client, user


async def test_list_requires_auth(client):
    resp = await client.get("/api/v1/insights")
    assert resp.status_code in (401, 422)


async def test_generate_uses_stub_when_no_key(seeded):
    """With GROQ_API_KEY unset (test default), generation falls back to the
    deterministic stub, which produces a 'Top spend' + 'Spending exceeds income'
    insight given our seeded data (income 100, expense 300 -> negative net)."""
    client, _ = seeded
    resp = await client.post("/api/v1/insights/generate", json={})
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["generated"] >= 1
    titles = {i["title"] for i in body["items"]}
    assert any("Top spend" in t for t in titles)
    assert any("Spending exceeds income" in t for t in titles)


async def test_list_after_generate_returns_active_items(seeded):
    client, _ = seeded
    await client.post("/api/v1/insights/generate", json={})
    listing = await client.get("/api/v1/insights", params={"status": "active"})
    assert listing.status_code == 200
    items = listing.json()["items"]
    assert len(items) >= 1
    assert all(i["status"] == "active" for i in items)


async def test_regenerate_dismisses_prior_active(seeded):
    """Generating twice should leave only the most-recent batch as active;
    prior batches transition to 'dismissed'."""
    client, _ = seeded
    first = await client.post("/api/v1/insights/generate", json={})
    second = await client.post("/api/v1/insights/generate", json={})
    assert first.status_code == second.status_code == 201

    actives = (await client.get("/api/v1/insights", params={"status": "active"})).json()["items"]
    dismissed = (await client.get("/api/v1/insights", params={"status": "dismissed"})).json()[
        "items"
    ]
    assert len(actives) == second.json()["generated"]
    assert len(dismissed) == first.json()["generated"]


async def test_update_status(seeded):
    client, _ = seeded
    gen = await client.post("/api/v1/insights/generate", json={})
    insight_id = gen.json()["items"][0]["id"]

    patched = await client.patch(f"/api/v1/insights/{insight_id}", json={"status": "executed"})
    assert patched.status_code == 200
    assert patched.json()["status"] == "executed"

    listing = (await client.get("/api/v1/insights", params={"status": "executed"})).json()["items"]
    assert any(i["id"] == insight_id for i in listing)


async def test_cross_user_isolation(seeded, make_user):
    client_a, _ = seeded
    await client_a.post("/api/v1/insights/generate", json={})

    token_b, _ = await make_user()
    listed_for_b = await client_a.get(
        "/api/v1/insights",
        headers={"Authorization": f"Bearer {token_b}"},
    )
    assert listed_for_b.status_code == 200
    assert listed_for_b.json()["items"] == []


async def test_stub_insights_use_account_currency_not_dollar(auth_client):
    """Regression: descriptions used to include hardcoded '$' even for INR
    users. The stub now uses the account currency code; the LLM prompt
    explicitly forbids '$'."""
    from sqlalchemy import update

    from app.core.database import async_session_factory
    from app.models.account import Account

    client, user = auth_client
    user_id = uuid.UUID(user["id"])
    # Force the user's account to INR so stub picks INR as the currency
    async with async_session_factory() as session:
        await session.execute(
            update(Account).where(Account.user_id == user_id).values(currency="INR")
        )
        await session.commit()

    # Seed some expense + negative net so both stub branches fire
    await _seed_minimal(user_id)

    resp = await client.post("/api/v1/insights/generate", json={})
    assert resp.status_code == 201
    body = resp.json()
    assert body["items"], "expected at least one stub insight"
    for ins in body["items"]:
        assert "$" not in ins["description"], (
            f"description must not contain '$' for INR user: {ins['description']!r}"
        )
        assert "$" not in ins["title"]


async def test_patch_unknown_insight_404(auth_client):
    client, _ = auth_client
    missing = uuid.uuid4()
    resp = await client.patch(f"/api/v1/insights/{missing}", json={"status": "dismissed"})
    assert resp.status_code == 404


async def test_feed_rebuilds_after_transactions_change(seeded):
    """Insights written before a transaction change can be wrong; the feed
    rebuilds them (but not when nothing changed)."""
    from datetime import timedelta

    from sqlalchemy import update

    from app.models.insight import Insight

    client, user = seeded
    user_id = uuid.UUID(user["id"])
    first = (await client.get("/api/v1/insights/feed")).json()["items"]
    assert first

    # Age the batch past the rebuild debounce, and the seed data further.
    async with async_session_factory() as session:
        await session.execute(
            update(Insight)
            .where(Insight.user_id == user_id)
            .values(created_at=datetime.now(UTC) - timedelta(minutes=5))
        )
        await session.execute(
            update(Transaction)
            .where(Transaction.user_id == user_id)
            .values(updated_at=datetime.now(UTC) - timedelta(minutes=10))
        )
        await session.commit()

    unchanged = (await client.get("/api/v1/insights/feed")).json()["items"]
    assert [i["id"] for i in unchanged] == [i["id"] for i in first]

    async with async_session_factory() as session:
        await session.execute(
            update(Transaction)
            .where(Transaction.user_id == user_id, Transaction.merchant_name == "Whole Foods")
            .values(amount=Decimal("350.00"), updated_at=datetime.now(UTC))
        )
        await session.commit()

    rebuilt = (await client.get("/api/v1/insights/feed")).json()
    assert rebuilt["age_seconds"] == 0
    assert {i["id"] for i in rebuilt["items"]}.isdisjoint({i["id"] for i in first})
