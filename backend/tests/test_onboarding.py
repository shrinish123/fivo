"""Onboarding flow tests: currency change, opening balance, overall budget."""

from __future__ import annotations

import uuid


async def test_signup_user_starts_with_null_onboarded_at(auth_client):
    """A brand-new user has onboarded_at=null so the frontend knows to show
    the onboarding modal on first dashboard visit."""
    client, _ = auth_client
    me = (await client.get("/api/v1/users/me")).json()
    assert me["onboarded_at"] is None


async def test_signup_defaults_to_inr_now(client):
    """Default currency flipped from USD to INR. Existing users keep their
    old value (migration doesn't backfill); only new signups get INR by
    default if not explicitly overridden."""
    email = f"inr-{uuid.uuid4().hex[:8]}@example.com"
    resp = await client.post(
        "/api/v1/auth/signup",
        json={
            "email": email,
            "password": "Sup3rSecret!",
            "first_name": "I",
            "last_name": "T",
            # No preferred_currency — should default to INR
        },
    )
    assert resp.status_code == 201
    assert resp.json()["user"]["preferred_currency"] == "INR"

    # Auto-created account also follows
    token = resp.json()["access_token"]
    summary = await client.get(
        "/api/v1/accounts/summary",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert summary.json()["currency"] == "INR"


async def test_complete_onboarding_sets_currency_balance_and_budget(auth_client):
    """The exact onboarding modal submission: currency override + opening
    balance + monthly budget all applied in one call."""
    client, _ = auth_client

    resp = await client.post(
        "/api/v1/onboarding/complete",
        json={
            "preferred_currency": "USD",
            "opening_balance": "15000.00",
            "monthly_budget_amount": "5000.00",
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["preferred_currency"] == "USD"
    assert body["onboarded_at"] is not None

    # Account currency + balance updated
    summary = (await client.get("/api/v1/accounts/summary")).json()
    assert summary["currency"] == "USD"
    primary = next(a for a in summary["accounts"] if a["is_primary"])
    assert float(primary["balance"]) == 15000.00

    # Overall budget is queryable
    prog = (await client.get("/api/v1/budgets/overall-progress")).json()
    assert prog["has_budget"] is True
    assert prog["amount"] == 5000.0
    assert prog["currency"] == "USD"


async def test_onboarding_succeeds_when_currency_unchanged_even_with_txns(
    auth_client,
):
    """Bug: the modal always submits `preferred_currency` even when the
    user didn't actually change it. The endpoint must treat 'same currency'
    as a no-op — otherwise users with existing txns (the common case for
    anyone who used the app pre-onboarding) can never complete onboarding."""
    from datetime import UTC, datetime
    from decimal import Decimal

    from sqlalchemy import select

    from app.core.database import async_session_factory
    from app.models.account import Account
    from app.models.transaction import Transaction

    client, user = auth_client
    user_id = uuid.UUID(user["id"])

    # Seed a txn the user might already have from previous usage
    async with async_session_factory() as session:
        acc = (
            await session.execute(select(Account).where(Account.user_id == user_id).limit(1))
        ).scalar_one()
        session.add(
            Transaction(
                user_id=user_id,
                account_id=acc.id,
                amount=Decimal("10.00"),
                transaction_type="expense",
                merchant_name="Coffee",
                payment_method="card",
                status="completed",
                occurred_at=datetime.now(UTC),
            )
        )
        await session.commit()

    # Submit the SAME currency they already have — must succeed
    me = (await client.get("/api/v1/users/me")).json()
    resp = await client.post(
        "/api/v1/onboarding/complete",
        json={
            "preferred_currency": me["preferred_currency"],
            "monthly_budget_amount": "8000",
        },
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["onboarded_at"] is not None


async def test_currency_change_rejected_after_a_transaction(auth_client):
    """Once the user has any transaction, currency is locked even via the
    onboarding endpoint. Prevents the silent-mismatch class of bug."""
    from datetime import UTC, datetime
    from decimal import Decimal

    from sqlalchemy import select

    from app.core.database import async_session_factory
    from app.models.account import Account
    from app.models.transaction import Transaction

    client, user = auth_client
    user_id = uuid.UUID(user["id"])

    async with async_session_factory() as session:
        acc = (
            await session.execute(select(Account).where(Account.user_id == user_id).limit(1))
        ).scalar_one()
        session.add(
            Transaction(
                user_id=user_id,
                account_id=acc.id,
                amount=Decimal("10.00"),
                transaction_type="expense",
                merchant_name="Coffee",
                payment_method="card",
                status="completed",
                occurred_at=datetime.now(UTC),
            )
        )
        await session.commit()

    resp = await client.post(
        "/api/v1/onboarding/complete",
        json={"preferred_currency": "USD"},
    )
    assert resp.status_code == 422
    assert "currency" in resp.json()["detail"]["message"].lower()


async def test_overall_progress_with_no_budget_returns_has_budget_false(
    auth_client,
):
    """Dashboard widget must handle the 'no budget set yet' case cleanly."""
    client, _ = auth_client
    resp = await client.get("/api/v1/budgets/overall-progress")
    assert resp.status_code == 200
    body = resp.json()
    assert body["has_budget"] is False
    assert body["spent"] == 0
    assert body["currency"]  # should be set even when no budget


async def test_overall_progress_reflects_current_month_expenses(auth_client):
    """After setting a budget and recording an expense, the progress widget
    must show the correct utilization."""
    client, _ = auth_client

    await client.post(
        "/api/v1/onboarding/complete",
        json={"opening_balance": "0", "monthly_budget_amount": "10000"},
    )

    accounts = (await client.get("/api/v1/accounts/summary")).json()["accounts"]
    acc_id = accounts[0]["id"]
    await client.post(
        "/api/v1/transactions",
        json={
            "account_id": acc_id,
            "merchant_name": "Dominos",
            "amount": "432.00",
            "transaction_type": "expense",
        },
    )

    prog = (await client.get("/api/v1/budgets/overall-progress")).json()
    assert prog["has_budget"] is True
    assert prog["amount"] == 10000.0
    assert prog["spent"] == 432.0
    assert prog["remaining"] == 9568.0
    assert abs(prog["utilization_pct"] - 4.32) < 0.01


async def test_resubmit_onboarding_updates_budget_to_new_amount(auth_client):
    """Re-running onboarding (or letting the user edit later) deactivates the
    old overall budget and creates a fresh one. No duplicate active budgets."""
    from sqlalchemy import select

    from app.core.database import async_session_factory
    from app.models.budget import Budget

    client, user = auth_client
    await client.post(
        "/api/v1/onboarding/complete",
        json={"monthly_budget_amount": "5000"},
    )
    await client.post(
        "/api/v1/onboarding/complete",
        json={"monthly_budget_amount": "7500"},
    )

    async with async_session_factory() as session:
        rows = (
            (
                await session.execute(
                    select(Budget).where(
                        Budget.user_id == uuid.UUID(user["id"]),
                        Budget.category_id.is_(None),
                        Budget.period == "monthly",
                    )
                )
            )
            .scalars()
            .all()
        )
    active = [b for b in rows if b.is_active]
    assert len(active) == 1
    assert float(active[0].amount) == 7500.0
    # The previous one is preserved as inactive (history)
    assert len(rows) == 2


async def test_onboarding_endpoint_requires_auth(client):
    resp = await client.post("/api/v1/onboarding/complete", json={})
    assert resp.status_code in (401, 422)


async def test_budget_overview_survives_the_overall_budget(auth_client):
    """Regression: onboarding creates a category_id=NULL "overall" budget,
    and /budgets/overview loaded every active budget through a builder that
    did CategoryResponse.model_validate(budget.category) unconditionally —
    so the endpoint 500'd for every onboarded user. The agent's list_budgets
    tool calls the same service directly, so it failed too.
    """
    client, _ = auth_client
    acct = (
        await client.post(
            "/api/v1/accounts",
            json={"name": "Main", "account_type": "bank", "balance": 1000.0},
        )
    ).json()["id"]
    resp = await client.post(
        "/api/v1/onboarding/complete",
        json={"monthly_budget_amount": 5000, "preferred_currency": "USD"},
    )
    assert resp.status_code == 200, resp.text

    categories = (await client.get("/api/v1/categories")).json()
    resp = await client.post(
        "/api/v1/transactions",
        json={
            "account_id": acct,
            "category_id": categories[0]["id"],
            "merchant_name": "Cafe",
            "amount": 250,
            "transaction_type": "expense",
            "payment_method": "card",
        },
    )
    assert resp.status_code == 201, resp.text

    resp = await client.get("/api/v1/budgets/overview")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    overall = [b for b in body["budgets"] if b["category"] is None]
    assert len(overall) == 1, body
    # The overall budget spans every category, so a categorised expense
    # must count toward it — filtering on a NULL category_id would have
    # matched only uncategorized rows and reported 0.
    assert float(overall[0]["actual"]) == 250.0


async def test_agent_list_budgets_tool_handles_overall_budget(auth_client):
    """The agent reads budgets through budget_service directly, bypassing
    the router — so it needs its own guard against the same crash."""
    import uuid as _uuid

    from app.agent.tool_registry import dispatch
    from app.core.database import async_session_factory

    client, user = auth_client
    resp = await client.post(
        "/api/v1/onboarding/complete",
        json={"monthly_budget_amount": 5000, "preferred_currency": "USD"},
    )
    assert resp.status_code == 200, resp.text

    async with async_session_factory() as db:
        result = await dispatch("list_budgets", {}, session=db, user_id=_uuid.UUID(user["id"]))
    assert result["ok"] is True, result
    assert any(item["category"] is None for item in result["items"]), result
