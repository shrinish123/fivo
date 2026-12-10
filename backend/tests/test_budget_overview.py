"""/budgets/overview: every budget's spending in its own window and
category, worked out in one query however many budgets there are."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import event

from app.core.database import engine


async def _expense(client, account_id, category_id, amount, occurred_at=None) -> None:
    body = {
        "account_id": account_id,
        "merchant_name": "Shop",
        "amount": amount,
        "transaction_type": "expense",
        "payment_method": "card",
    }
    if category_id:
        body["category_id"] = category_id
    if occurred_at:
        body["occurred_at"] = occurred_at.isoformat()
    resp = await client.post("/api/v1/transactions", json=body)
    assert resp.status_code == 201, resp.text


async def _setup(client) -> dict[str, str]:
    """Categories A, B and C; budgets on each and an overall one."""
    acct = (
        await client.post(
            "/api/v1/accounts",
            json={"name": "Main", "account_type": "bank", "balance": 10000.0},
        )
    ).json()["id"]
    resp = await client.post(
        "/api/v1/onboarding/complete",
        json={"monthly_budget_amount": 5000, "preferred_currency": "INR"},
    )
    assert resp.status_code == 200, resp.text
    cats = {}
    for name in ("Audit A", "Audit B", "Audit C"):
        cats[name] = (await client.post("/api/v1/categories", json={"name": name})).json()["id"]
    first_of_month = datetime.now(UTC).date().replace(day=1).isoformat()
    for name, amount in (("Audit A", 1000), ("Audit B", 2000), ("Audit C", 3000)):
        resp = await client.post(
            "/api/v1/budgets",
            json={"category_id": cats[name], "amount": amount, "start_date": first_of_month},
        )
        assert resp.status_code == 201, resp.text
    return {"account": acct, **cats}


async def test_each_budget_counts_its_own_category_and_window(auth_client):
    client, _ = auth_client
    ids = await _setup(client)
    acct = ids["account"]
    await _expense(client, acct, ids["Audit A"], 100)
    await _expense(client, acct, ids["Audit A"], 40)
    await _expense(client, acct, ids["Audit B"], 30)
    await _expense(client, acct, None, 20)
    # Before this month's window: counts for none of the monthly budgets.
    await _expense(client, acct, ids["Audit A"], 500, datetime.now(UTC) - timedelta(days=40))

    body = (await client.get("/api/v1/budgets/overview")).json()
    by_name = {
        (b["category"] or {}).get("name", "Overall"): float(b["actual"]) for b in body["budgets"]
    }
    assert by_name == {"Overall": 190.0, "Audit A": 140.0, "Audit B": 30.0, "Audit C": 0.0}, body
    assert float(body["total_spent"]) == 360.0

    # The single-budget endpoint agrees with the overview.
    for b in body["budgets"]:
        one = (await client.get(f"/api/v1/budgets/{b['id']}")).json()
        assert float(one["actual"]) == float(b["actual"]), (b, one)


async def test_overview_query_count_does_not_grow_with_budgets(auth_client):
    client, _ = auth_client
    ids = await _setup(client)
    await _expense(client, ids["account"], ids["Audit A"], 100)

    statements: list[str] = []

    def count(conn, cursor, statement, params, context, executemany):  # noqa: ANN001
        statements.append(statement)

    event.listen(engine.sync_engine, "before_cursor_execute", count)
    try:
        await client.get("/api/v1/budgets/overview")
        with_four = len(statements)
        for i in range(6):
            cat = (await client.post("/api/v1/categories", json={"name": f"More {i}"})).json()[
                "id"
            ]
            await client.post(
                "/api/v1/budgets",
                json={"category_id": cat, "amount": 100, "start_date": "2026-01-01"},
            )
        statements.clear()
        resp = await client.get("/api/v1/budgets/overview")
        with_ten = len(statements)
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", count)
    assert len(resp.json()["budgets"]) == 10
    assert with_ten == with_four, (with_four, with_ten)
