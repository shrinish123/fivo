"""Tests that pin the account-balance invariant.

The contract these tests enforce:

    For every transaction write (create / update / delete), the
    `account.balance` column must always equal the user's running ledger.

This file is intentionally narrow — it does NOT test routing, auth, JSON
serialization, or downstream surfaces. It tests one thing: balance math
under every write path. Because we deleted the `balance_after` column,
`account.balance` is the single source of truth and any drift is a bug.

If a future change to `transaction_service.update_transaction` (or any
sibling) breaks one of these, the user will see a wrong wallet balance
within 50ms of saving an edit. That's the highest-trust thing a finance
app ships, so it's the highest-coverage thing this suite tracks.
"""

from __future__ import annotations

from decimal import Decimal

import pytest


# ----- helpers -------------------------------------------------------------


async def _create_account(client, *, name: str, balance: str) -> dict:
    resp = await client.post(
        "/api/v1/accounts",
        json={
            "name": name,
            "account_type": "bank",
            "currency": "INR",
            "balance": balance,
            "is_primary": False,
        },
    )
    assert resp.status_code in (200, 201), resp.text
    return resp.json()


async def _create_txn(
    client,
    *,
    account_id: str,
    amount: str,
    transaction_type: str = "expense",
    merchant: str = "Test",
) -> dict:
    resp = await client.post(
        "/api/v1/transactions",
        json={
            "account_id": account_id,
            "merchant_name": merchant,
            "amount": amount,
            "transaction_type": transaction_type,
            "payment_method": "card",
        },
    )
    assert resp.status_code in (200, 201), resp.text
    return resp.json()


async def _balance(client, account_id: str) -> Decimal:
    resp = await client.get(f"/api/v1/accounts/{account_id}")
    assert resp.status_code == 200, resp.text
    return Decimal(str(resp.json()["balance"]))


# ----- the invariants ------------------------------------------------------


@pytest.mark.asyncio
async def test_create_expense_decreases_balance(auth_client):
    client, _ = auth_client
    acct = await _create_account(client, name="Primary", balance="1000")

    await _create_txn(client, account_id=acct["id"], amount="200")

    assert await _balance(client, acct["id"]) == Decimal("800.00")


@pytest.mark.asyncio
async def test_create_income_increases_balance(auth_client):
    client, _ = auth_client
    acct = await _create_account(client, name="Primary", balance="1000")

    await _create_txn(
        client, account_id=acct["id"], amount="500", transaction_type="income"
    )

    assert await _balance(client, acct["id"]) == Decimal("1500.00")


@pytest.mark.asyncio
async def test_update_amount_reconciles_balance(auth_client):
    """The headline bug: editing the amount after voice-logging it must
    leave the account balance consistent with the new value, not the old."""
    client, _ = auth_client
    acct = await _create_account(client, name="Primary", balance="1000")
    txn = await _create_txn(client, account_id=acct["id"], amount="200")
    # balance is 800 here

    resp = await client.patch(
        f"/api/v1/transactions/{txn['id']}", json={"amount": "100"}
    )
    assert resp.status_code == 200, resp.text

    # 1000 - 100 (the corrected amount), NOT 800 - 100 = 700
    assert await _balance(client, acct["id"]) == Decimal("900.00")


@pytest.mark.asyncio
async def test_update_type_flips_balance_correctly(auth_client):
    """Expense → income should reverse the old debit AND apply a credit."""
    client, _ = auth_client
    acct = await _create_account(client, name="Primary", balance="1000")
    txn = await _create_txn(client, account_id=acct["id"], amount="200")
    # balance: 800

    resp = await client.patch(
        f"/api/v1/transactions/{txn['id']}",
        json={"transaction_type": "income"},
    )
    assert resp.status_code == 200, resp.text

    # 800 (current) + 200 (reverse the expense) + 200 (apply as income) = 1200
    assert await _balance(client, acct["id"]) == Decimal("1200.00")


@pytest.mark.asyncio
async def test_update_amount_and_type_together(auth_client):
    """Both impact fields changing in a single PATCH must compose correctly:
    reverse the old (200 expense), apply the new (50 income)."""
    client, _ = auth_client
    acct = await _create_account(client, name="Primary", balance="1000")
    txn = await _create_txn(client, account_id=acct["id"], amount="200")
    # balance: 800

    resp = await client.patch(
        f"/api/v1/transactions/{txn['id']}",
        json={"amount": "50", "transaction_type": "income"},
    )
    assert resp.status_code == 200, resp.text

    # 800 + 200 (reverse old expense) + 50 (apply income) = 1050
    assert await _balance(client, acct["id"]) == Decimal("1050.00")


@pytest.mark.asyncio
async def test_update_non_balance_field_leaves_balance_untouched(auth_client):
    """A pure metadata edit (description / merchant / category) must NOT
    trigger reverse-and-reapply. This keeps the helper from doing pointless
    write work and confirms our impact-field gating."""
    client, _ = auth_client
    acct = await _create_account(client, name="Primary", balance="1000")
    txn = await _create_txn(client, account_id=acct["id"], amount="200")

    resp = await client.patch(
        f"/api/v1/transactions/{txn['id']}",
        json={"description": "rephrased"},
    )
    assert resp.status_code == 200, resp.text

    assert await _balance(client, acct["id"]) == Decimal("800.00")


@pytest.mark.asyncio
async def test_delete_reverses_balance(auth_client):
    client, _ = auth_client
    acct = await _create_account(client, name="Primary", balance="1000")
    txn = await _create_txn(client, account_id=acct["id"], amount="200")
    # balance: 800

    resp = await client.delete(f"/api/v1/transactions/{txn['id']}")
    assert resp.status_code in (200, 204), resp.text

    assert await _balance(client, acct["id"]) == Decimal("1000.00")


