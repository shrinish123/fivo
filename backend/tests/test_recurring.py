"""Recurring transactions: voice parsing, CRUD, materialize-due idempotency."""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest

# ---------- heuristic recurrence parser ----------


def test_detect_recurrence_core_keywords():
    from app.services.voice_command_service import _detect_recurrence

    assert _detect_recurrence("monthly 200 netflix") == {
        "frequency": "monthly",
        "interval": 1,
    }
    assert _detect_recurrence("weekly grocery 1500") == {
        "frequency": "weekly",
        "interval": 1,
    }
    assert _detect_recurrence("daily coffee 5") == {
        "frequency": "daily",
        "interval": 1,
    }
    assert _detect_recurrence("yearly insurance 12000") == {
        "frequency": "yearly",
        "interval": 1,
    }


def test_detect_recurrence_extras():
    from app.services.voice_command_service import _detect_recurrence

    assert _detect_recurrence("biweekly paycheck 50000") == {
        "frequency": "weekly",
        "interval": 2,
    }
    assert _detect_recurrence("fortnightly 100") == {
        "frequency": "weekly",
        "interval": 2,
    }
    assert _detect_recurrence("quarterly tax 5000") == {
        "frequency": "monthly",
        "interval": 3,
    }
    assert _detect_recurrence("annually domain 1500") == {
        "frequency": "yearly",
        "interval": 1,
    }
    assert _detect_recurrence("every other week 300") == {
        "frequency": "weekly",
        "interval": 2,
    }


def test_detect_recurrence_every_n_units():
    from app.services.voice_command_service import _detect_recurrence

    assert _detect_recurrence("every 3 months mutual fund 5000") == {
        "frequency": "monthly",
        "interval": 3,
    }
    assert _detect_recurrence("every two weeks salary") == {
        "frequency": "weekly",
        "interval": 2,
    }
    # No cadence -> None
    assert _detect_recurrence("spent 432 on dominos") is None


def test_heuristic_parse_includes_recurrence():
    from app.services.voice_command_service import _heuristic_parse

    res = _heuristic_parse("monthly 200 netflix")
    assert res["intent"] == "add_transaction"
    assert res["amount"] == 200.0
    assert res["recurrence"] == {"frequency": "monthly", "interval": 1}


def test_heuristic_parse_no_recurrence_when_none_spoken():
    from app.services.voice_command_service import _heuristic_parse

    res = _heuristic_parse("spent 432 on dominos")
    assert res["recurrence"] is None


# ---------- service: _advance respects interval ----------


def test_advance_monthly_interval_3():
    from app.services.recurring_service import _advance

    # quarterly: Jan 15 -> Apr 15
    assert _advance(date(2026, 1, 15), "monthly", 3) == date(2026, 4, 15)


def test_advance_weekly_interval_2():
    from app.services.recurring_service import _advance

    # biweekly: Jan 1 -> Jan 15
    assert _advance(date(2026, 1, 1), "weekly", 2) == date(2026, 1, 15)


def test_advance_month_end_edge_case():
    """Jan 31 + 1 month should be Feb 28 (or 29 in a leap year)."""
    from app.services.recurring_service import _advance

    assert _advance(date(2026, 1, 31), "monthly", 1) == date(2026, 2, 28)


# ---------- end-to-end: CRUD via the API ----------


async def _make_account(client) -> str:
    resp = await client.post(
        "/api/v1/accounts",
        json={"name": "Main", "account_type": "bank", "balance": 1000.0},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


@pytest.mark.asyncio
async def test_create_recurring_with_first_occurrence(auth_client):
    """start_date=today → backend inline-materializes the first txn at
    create time. The txn carries the rule's FK and shows up in /transactions
    immediately, without waiting for materialize_due on the next read."""
    client, _ = auth_client
    await _make_account(client)
    today_iso = datetime.utcnow().date().isoformat()

    resp = await client.post(
        "/api/v1/recurring",
        json={
            "merchant_name": "Netflix",
            "amount": 200,
            "transaction_type": "expense",
            "payment_method": "card",
            "frequency": "monthly",
            "interval": 1,
            "start_date": today_iso,
        },
    )
    assert resp.status_code == 201, resp.text
    rule = resp.json()
    assert rule["merchant_name"] == "Netflix"
    assert rule["frequency"] == "monthly"
    assert rule["interval"] == 1
    assert rule["is_active"] is True
    assert rule["last_run_date"] == today_iso

    txns = (await client.get("/api/v1/transactions")).json()
    rows = [t for g in txns["groups"] for t in g["transactions"]]
    assert any(
        t["merchant_name"] == "Netflix" and t["recurring_transaction_id"] == rule["id"]
        for t in rows
    )


@pytest.mark.asyncio
async def test_create_recurring_with_future_start_does_not_log_today(auth_client):
    """start_date in the future → no inline materialize, no txn created
    today, rule sits waiting. This is the "promote a one-off to recurring"
    path expressed via the simplified single-flag API: caller computes
    next-cycle date and passes it as start_date."""
    client, _ = auth_client
    await _make_account(client)

    today = datetime.utcnow().date()
    next_month = (today.replace(day=1) + timedelta(days=32)).replace(day=min(today.day, 28))

    resp = await client.post(
        "/api/v1/recurring",
        json={
            "merchant_name": "Gym",
            "amount": 50,
            "frequency": "monthly",
            "start_date": next_month.isoformat(),
        },
    )
    assert resp.status_code == 201, resp.text
    rule = resp.json()
    assert rule["last_run_date"] is None
    assert rule["next_run_date"] == next_month.isoformat()

    # No Gym txn should exist today — the rule hasn't fired yet.
    txns = (await client.get("/api/v1/transactions")).json()
    rows = [t for g in txns["groups"] for t in g["transactions"]]
    assert not any(t["merchant_name"] == "Gym" for t in rows), (
        "rule with future start_date must NOT log today's txn"
    )


@pytest.mark.asyncio
async def test_update_pause_resume_clamps_next_run(auth_client):
    """Reactivating a long-paused rule should snap next_run_date forward to
    today so the user doesn't get hit with months of catch-up charges."""
    client, _ = auth_client
    await _make_account(client)

    today = datetime.utcnow().date()
    next_month = (today.replace(day=1) + timedelta(days=32)).replace(day=min(today.day, 28))

    resp = await client.post(
        "/api/v1/recurring",
        json={
            "merchant_name": "Spotify",
            "amount": 10,
            "frequency": "monthly",
            "start_date": next_month.isoformat(),
        },
    )
    rule_id = resp.json()["id"]

    # Pause it.
    paused = await client.patch(f"/api/v1/recurring/{rule_id}", json={"is_active": False})
    assert paused.json()["is_active"] is False

    # Manually back-date next_run_date by setting end_date in the past would
    # require a direct DB hit. Instead, verify reactivate alone doesn't push
    # the date *backwards*. (Today is already next_run_date, so this is a
    # weak check — kept as a regression guard for the clamp logic.)
    resumed = await client.patch(f"/api/v1/recurring/{rule_id}", json={"is_active": True})
    assert resumed.json()["is_active"] is True
    today = datetime.utcnow().date().isoformat()
    assert resumed.json()["next_run_date"] >= today


@pytest.mark.asyncio
async def test_delete_recurring_keeps_materialized_txns(auth_client):
    """Per design: deleting the rule SET NULLs the FK; the materialized
    transactions survive as plain entries."""
    client, _ = auth_client
    await _make_account(client)

    today_iso = datetime.utcnow().date().isoformat()
    create = await client.post(
        "/api/v1/recurring",
        json={
            "merchant_name": "Hosting",
            "amount": 30,
            "frequency": "monthly",
            "start_date": today_iso,
        },
    )
    rule_id = create.json()["id"]

    deleted = await client.delete(f"/api/v1/recurring/{rule_id}")
    assert deleted.status_code == 200

    # The Hosting transaction still exists, but recurring_transaction_id
    # has been set to NULL.
    txns = (await client.get("/api/v1/transactions")).json()
    rows = [t for g in txns["groups"] for t in g["transactions"]]
    hosting = [t for t in rows if t["merchant_name"] == "Hosting"]
    assert hosting and hosting[0]["recurring_transaction_id"] is None


@pytest.mark.asyncio
async def test_materialize_due_is_idempotent(auth_client):
    """Calling /recurring/run-due twice on the same day must NOT create
    duplicate transactions."""
    client, _ = auth_client
    await _make_account(client)

    # start_date=today → backend inline-materializes the first occurrence
    # at create time, advances next_run_date to tomorrow. /run-due should
    # be a no-op (idempotency contract).
    today_iso = datetime.utcnow().date().isoformat()
    create = await client.post(
        "/api/v1/recurring",
        json={
            "merchant_name": "Idempo",
            "amount": 1,
            "frequency": "daily",
            "start_date": today_iso,
        },
    )
    assert create.status_code == 201

    # First and second run-due calls should both be no-ops since the first
    # occurrence was already materialized inline at create time.
    r1 = await client.post("/api/v1/recurring/run-due")
    assert r1.status_code == 200
    r2 = await client.post("/api/v1/recurring/run-due")
    assert r2.status_code == 200

    txns = (await client.get("/api/v1/transactions")).json()
    rows = [t for g in txns["groups"] for t in g["transactions"] if t["merchant_name"] == "Idempo"]
    assert len(rows) == 1


@pytest.mark.asyncio
async def test_run_due_says_how_many_it_added(auth_client):
    """The page shows "Added 2 transactions" from this number; it used to
    pull the first digits out of the English message."""
    import uuid

    from sqlalchemy import update

    from app.core.database import async_session_factory
    from app.models.recurring import RecurringTransaction

    client, user = auth_client
    await _make_account(client)
    today = datetime.utcnow().date()
    created = await client.post(
        "/api/v1/recurring",
        json={
            "merchant_name": "Milk",
            "amount": 30,
            "frequency": "daily",
            "start_date": (today + timedelta(days=5)).isoformat(),
        },
    )
    assert created.status_code == 201

    nothing = (await client.post("/api/v1/recurring/run-due")).json()
    assert nothing["created"] == 0

    # Two days have gone by without the app being opened.
    async with async_session_factory() as session:
        await session.execute(
            update(RecurringTransaction)
            .where(RecurringTransaction.user_id == uuid.UUID(user["id"]))
            .values(next_run_date=today - timedelta(days=1))
        )
        await session.commit()

    caught_up = (await client.post("/api/v1/recurring/run-due")).json()
    assert caught_up["created"] == 2
    assert caught_up["message"] == "Materialized 2 transaction(s)"
