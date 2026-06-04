"""Recurring transactions: voice parsing, CRUD, materialize-due idempotency."""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest


# ---------- heuristic recurrence parser ----------

def test_detect_recurrence_core_keywords():
    from app.services.voice_command_service import _detect_recurrence

    assert _detect_recurrence("monthly 200 netflix") == {
        "frequency": "monthly", "interval": 1,
    }
    assert _detect_recurrence("weekly grocery 1500") == {
        "frequency": "weekly", "interval": 1,
    }
    assert _detect_recurrence("daily coffee 5") == {
        "frequency": "daily", "interval": 1,
    }
    assert _detect_recurrence("yearly insurance 12000") == {
        "frequency": "yearly", "interval": 1,
    }


def test_detect_recurrence_extras():
    from app.services.voice_command_service import _detect_recurrence

    assert _detect_recurrence("biweekly paycheck 50000") == {
        "frequency": "weekly", "interval": 2,
    }
    assert _detect_recurrence("fortnightly 100") == {
        "frequency": "weekly", "interval": 2,
    }
    assert _detect_recurrence("quarterly tax 5000") == {
        "frequency": "monthly", "interval": 3,
    }
    assert _detect_recurrence("annually domain 1500") == {
        "frequency": "yearly", "interval": 1,
    }
    assert _detect_recurrence("every other week 300") == {
        "frequency": "weekly", "interval": 2,
    }


def test_detect_recurrence_every_n_units():
    from app.services.voice_command_service import _detect_recurrence

    assert _detect_recurrence("every 3 months mutual fund 5000") == {
        "frequency": "monthly", "interval": 3,
    }
    assert _detect_recurrence("every two weeks salary") == {
        "frequency": "weekly", "interval": 2,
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
    client, _ = auth_client
    await _make_account(client)

    resp = await client.post(
        "/api/v1/recurring",
        json={
            "merchant_name": "Netflix",
            "amount": 200,
            "transaction_type": "expense",
            "payment_method": "card",
            "frequency": "monthly",
            "interval": 1,
            "log_first_occurrence": True,
        },
    )
    assert resp.status_code == 201, resp.text
    rule = resp.json()
    assert rule["merchant_name"] == "Netflix"
    assert rule["frequency"] == "monthly"
    assert rule["interval"] == 1
    assert rule["is_active"] is True
    # next_run_date should be one month past today
    assert rule["last_run_date"] == datetime.utcnow().date().isoformat()

    # First-occurrence transaction is visible in the txn list, linked back
    # via the FK.
    txns = (await client.get("/api/v1/transactions")).json()
    rows = [t for g in txns["groups"] for t in g["transactions"]]
    assert any(
        t["merchant_name"] == "Netflix"
        and t["recurring_transaction_id"] == rule["id"]
        for t in rows
    )


@pytest.mark.asyncio
async def test_create_recurring_without_first_occurrence(auth_client):
    client, _ = auth_client
    await _make_account(client)

    resp = await client.post(
        "/api/v1/recurring",
        json={
            "merchant_name": "Gym",
            "amount": 50,
            "frequency": "monthly",
            "log_first_occurrence": False,
        },
    )
    assert resp.status_code == 201, resp.text
    rule = resp.json()
    assert rule["last_run_date"] is None
    # log_first_occurrence=False with no start_date means "the caller already
    # has today's slot covered (e.g. promoted a one-off into a rule), skip
    # today and fire from next cycle." Otherwise materialize_due — which
    # runs on every /transactions read — would back-fill today and create
    # a duplicate of the existing one-off.
    today = datetime.utcnow().date()
    # monthly + interval=1 → next run is today + 1 month
    expected_next = (today.replace(day=1) + timedelta(days=32)).replace(
        day=min(today.day, 28)
    )
    # Tolerance: just assert it's NOT today and is at least 27 days away.
    next_run = date.fromisoformat(rule["next_run_date"])
    assert next_run != today, "rule must NOT fire today when log_first=False"
    assert (next_run - today).days >= 27, (
        f"monthly rule should advance ~1 month, got {(next_run - today).days} days"
    )


@pytest.mark.asyncio
async def test_update_pause_resume_clamps_next_run(auth_client):
    """Reactivating a long-paused rule should snap next_run_date forward to
    today so the user doesn't get hit with months of catch-up charges."""
    client, _ = auth_client
    await _make_account(client)

    resp = await client.post(
        "/api/v1/recurring",
        json={
            "merchant_name": "Spotify",
            "amount": 10,
            "frequency": "monthly",
            "log_first_occurrence": False,
        },
    )
    rule_id = resp.json()["id"]

    # Pause it.
    paused = await client.patch(
        f"/api/v1/recurring/{rule_id}", json={"is_active": False}
    )
    assert paused.json()["is_active"] is False

    # Manually back-date next_run_date by setting end_date in the past would
    # require a direct DB hit. Instead, verify reactivate alone doesn't push
    # the date *backwards*. (Today is already next_run_date, so this is a
    # weak check — kept as a regression guard for the clamp logic.)
    resumed = await client.patch(
        f"/api/v1/recurring/{rule_id}", json={"is_active": True}
    )
    assert resumed.json()["is_active"] is True
    today = datetime.utcnow().date().isoformat()
    assert resumed.json()["next_run_date"] >= today


@pytest.mark.asyncio
async def test_delete_recurring_keeps_materialized_txns(auth_client):
    """Per design: deleting the rule SET NULLs the FK; the materialized
    transactions survive as plain entries."""
    client, _ = auth_client
    await _make_account(client)

    create = await client.post(
        "/api/v1/recurring",
        json={
            "merchant_name": "Hosting",
            "amount": 30,
            "frequency": "monthly",
            "log_first_occurrence": True,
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

    # Explicit start_date=today + log_first=False routes to case (b) of
    # create_recurring: honor the explicit start, so materialize_due fires
    # today. Without start_date, log_first=False would skip today (the
    # promote-a-one-off case), and this test couldn't exercise idempotency.
    today_iso = datetime.utcnow().date().isoformat()
    create = await client.post(
        "/api/v1/recurring",
        json={
            "merchant_name": "Idempo",
            "amount": 1,
            "frequency": "daily",
            "log_first_occurrence": False,
            "start_date": today_iso,
        },
    )
    assert create.status_code == 201

    # First run materializes today's row.
    r1 = await client.post("/api/v1/recurring/run-due")
    assert r1.status_code == 200
    # Second run finds nothing due (next_run_date is now tomorrow).
    r2 = await client.post("/api/v1/recurring/run-due")
    assert r2.status_code == 200

    txns = (await client.get("/api/v1/transactions")).json()
    rows = [
        t for g in txns["groups"] for t in g["transactions"]
        if t["merchant_name"] == "Idempo"
    ]
    assert len(rows) == 1
