"""Days and months are the user's own, not UTC's.

An expense at 00:30 on the 1st in India is stored on the last day of the
month before in UTC; one at 8 pm on the last day in Los Angeles is stored
on the 1st in UTC. Every total, filter and list must file each on the day
its owner lived it.
"""

from __future__ import annotations

import csv
import io
import uuid
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from app.core.database import async_session_factory
from app.models.account import Account
from app.models.budget import Budget
from app.models.category import Category
from app.models.transaction import Transaction

INDIA = "Asia/Kolkata"
LOS_ANGELES = "America/Los_Angeles"


def _month(day: date) -> str:
    return f"{day.year:04d}-{day.month:02d}"


async def _seed(client, user: dict, zone: str, early_at: time, late_at: time) -> dict:
    """A user in ``zone`` with two expenses either side of their own month
    boundary: "Early" (100) on the 1st of this month at ``early_at`` and
    "Late" (40) on the last day of the month before at ``late_at``, both
    local times. A Food budget starts on the 1st."""
    assert (await client.patch("/api/v1/users/me", json={"timezone": zone})).status_code == 200
    tz = ZoneInfo(zone)
    first = datetime.now(UTC).astimezone(tz).date().replace(day=1)
    last_of_previous = first - timedelta(days=1)
    user_id = uuid.UUID(user["id"])
    async with async_session_factory() as session:
        account = Account(
            user_id=user_id,
            name="Main",
            account_type="bank",
            currency="INR",
            balance=Decimal("0.00"),
            is_primary=True,
            is_active=True,
        )
        food = Category(user_id=user_id, name="Meals", icon="🍛", color="#0f0")
        session.add_all([account, food])
        await session.flush()
        for name, amount, day, at in (
            ("Early", "100.00", first, early_at),
            ("Late", "40.00", last_of_previous, late_at),
        ):
            session.add(
                Transaction(
                    user_id=user_id,
                    account_id=account.id,
                    category_id=food.id,
                    amount=Decimal(amount),
                    transaction_type="expense",
                    merchant_name=name,
                    payment_method="upi",
                    status="completed",
                    occurred_at=datetime.combine(day, at, tzinfo=tz).astimezone(UTC),
                )
            )
        session.add(
            Budget(
                user_id=user_id,
                category_id=food.id,
                amount=Decimal("1000.00"),
                period="monthly",
                start_date=first,
                is_active=True,
            )
        )
        await session.commit()
        return {"first": first, "previous": last_of_previous, "food": food.id, "user_id": user_id}


# India: 00:30 on the 1st is 19:00 UTC the day before.
INDIA_TIMES = (time(0, 30), time(23, 30))
# Los Angeles: 8 pm on the last day is 04:00 UTC on the 1st.
LA_TIMES = (time(9, 0), time(20, 0))

ZONES = pytest.mark.parametrize(
    ("zone", "times"), [(INDIA, INDIA_TIMES), (LOS_ANGELES, LA_TIMES)], ids=["india", "la"]
)


@ZONES
@pytest.mark.asyncio
async def test_month_totals_use_the_users_month(auth_client, zone, times) -> None:
    client, user = auth_client
    seeded = await _seed(client, user, zone, *times)

    this_month = await client.get(
        "/api/v1/analytics/summary", params={"month": _month(seeded["first"])}
    )
    previous = await client.get(
        "/api/v1/analytics/summary", params={"month": _month(seeded["previous"])}
    )

    assert this_month.json()["expense"] == 100
    assert previous.json()["expense"] == 40


@ZONES
@pytest.mark.asyncio
async def test_the_default_month_is_the_users_current_month(auth_client, zone, times) -> None:
    client, user = auth_client
    seeded = await _seed(client, user, zone, *times)

    summary = (await client.get("/api/v1/analytics/summary")).json()

    assert summary["month"] == _month(seeded["first"])
    assert summary["expense"] == 100


@ZONES
@pytest.mark.asyncio
async def test_a_day_range_uses_the_users_days(auth_client, zone, times) -> None:
    client, user = auth_client
    seeded = await _seed(client, user, zone, *times)
    first, previous = seeded["first"].isoformat(), seeded["previous"].isoformat()

    on_the_first = await client.get(
        "/api/v1/analytics/categories", params={"date_from": first, "date_to": first}
    )
    day_before = await client.get(
        "/api/v1/analytics/categories", params={"date_from": previous, "date_to": previous}
    )

    assert on_the_first.json()["total"] == 100
    assert day_before.json()["total"] == 40


@ZONES
@pytest.mark.asyncio
async def test_the_trend_puts_each_expense_in_its_own_month(auth_client, zone, times) -> None:
    client, user = auth_client
    seeded = await _seed(client, user, zone, *times)

    points = (await client.get("/api/v1/analytics/trend", params={"months": 2})).json()["months"]

    assert [(p["month"], p["expense"]) for p in points] == [
        (_month(seeded["previous"]), 40),
        (_month(seeded["first"]), 100),
    ]


@ZONES
@pytest.mark.asyncio
async def test_a_budget_counts_the_users_month(auth_client, zone, times) -> None:
    client, user = auth_client
    seeded = await _seed(client, user, zone, *times)
    month = _month(seeded["first"])

    bars = (await client.get("/api/v1/analytics/budgets", params={"month": month})).json()
    behind = (
        await client.get(
            "/api/v1/analytics/budgets/contributions",
            params={"month": month, "category_id": str(seeded["food"])},
        )
    ).json()
    overview = (await client.get("/api/v1/budgets/overview")).json()

    assert [b["actual"] for b in bars["items"]] == [100]
    assert [i["merchant_name"] for i in behind["items"]] == ["Early"]
    assert [float(b["actual"]) for b in overview["budgets"]] == [100]


@ZONES
@pytest.mark.asyncio
async def test_the_transaction_list_filters_and_groups_by_the_users_day(
    auth_client, zone, times
) -> None:
    client, user = auth_client
    seeded = await _seed(client, user, zone, *times)
    first, previous = seeded["first"].isoformat(), seeded["previous"].isoformat()

    by_date = {"group_by": "date"}
    since = (
        await client.get("/api/v1/transactions", params={"date_from": first, **by_date})
    ).json()
    until = (
        await client.get("/api/v1/transactions", params={"date_to": previous, **by_date})
    ).json()

    def by_day(listing: dict) -> list[tuple[str, list[str]]]:
        return [
            (g["date"], [t["merchant_name"] for t in g["transactions"]]) for g in listing["groups"]
        ]

    assert by_day(since) == [(first, ["Early"])]
    assert by_day(until) == [(previous, ["Late"])]


@ZONES
@pytest.mark.asyncio
async def test_the_csv_export_filters_by_the_users_day(auth_client, zone, times) -> None:
    client, user = auth_client
    seeded = await _seed(client, user, zone, *times)
    first, previous = seeded["first"].isoformat(), seeded["previous"].isoformat()

    since = await client.get("/api/v1/exports/transactions.csv", params={"date_from": first})
    until = await client.get("/api/v1/exports/transactions.csv", params={"date_to": previous})

    def merchants(body: str) -> list[str]:
        return [row["merchant"] for row in csv.DictReader(io.StringIO(body))]

    assert merchants(since.text) == ["Early"]
    assert merchants(until.text) == ["Late"]


@ZONES
@pytest.mark.asyncio
async def test_the_agents_tools_use_the_users_days(auth_client, zone, times) -> None:
    from app.agent.tool_registry import dispatch

    client, user = auth_client
    seeded = await _seed(client, user, zone, *times)
    first, previous = seeded["first"].isoformat(), seeded["previous"].isoformat()

    async with async_session_factory() as db:
        ask = lambda name, args: dispatch(name, args, session=db, user_id=seeded["user_id"])  # noqa: E731
        breakdown = await ask("category_breakdown", {"start_date": first, "end_date": first})
        month = await ask("monthly_summary", {"month": _month(seeded["first"])})
        listed = await ask("list_transactions", {"start_date": first, "end_date": first})
        earlier = await ask("list_transactions", {"start_date": previous, "end_date": previous})

    assert breakdown["total"] == 100
    assert month["expense"] == 100
    assert [i["merchant"] for i in listed["items"]] == ["Early"]
    assert [i["merchant"] for i in earlier["items"]] == ["Late"]


async def _spend(user_id: uuid.UUID, tz: ZoneInfo, rows: list[tuple[str, date]]) -> None:
    """Add expenses in the seeded Meals category at midday on the given days."""
    from sqlalchemy import select

    async with async_session_factory() as session:
        account = (
            await session.execute(
                select(Account).where(Account.user_id == user_id, Account.name == "Main")
            )
        ).scalar_one()
        food = (
            await session.execute(select(Category).where(Category.user_id == user_id))
        ).scalar_one()
        for amount, day in rows:
            session.add(
                Transaction(
                    user_id=user_id,
                    account_id=account.id,
                    category_id=food.id,
                    amount=Decimal(amount),
                    transaction_type="expense",
                    merchant_name="Lunch",
                    payment_method="upi",
                    status="completed",
                    occurred_at=datetime.combine(day, time(12), tzinfo=tz).astimezone(UTC),
                )
            )
        await session.commit()


@pytest.mark.asyncio
async def test_a_monthly_budget_starts_from_zero_each_month(auth_client) -> None:
    """A monthly budget set up two months ago counts this month's spending
    only: last month's ₹900 of a ₹1,000 budget is not carried into this one."""
    from sqlalchemy import update

    from app.agent.tool_registry import dispatch

    client, user = auth_client
    seeded = await _seed(client, user, INDIA, *INDIA_TIMES)
    tz = ZoneInfo(INDIA)
    two_months_back = (seeded["previous"].replace(day=1) - timedelta(days=1)).replace(day=1)
    async with async_session_factory() as session:
        await session.execute(
            update(Budget)
            .where(Budget.user_id == seeded["user_id"])
            .values(start_date=two_months_back)
        )
        await session.commit()
    await _spend(seeded["user_id"], tz, [("860.00", seeded["previous"].replace(day=2))])

    overview = (await client.get("/api/v1/budgets/overview")).json()
    one = (await client.get(f"/api/v1/budgets/{overview['budgets'][0]['id']}")).json()
    async with async_session_factory() as db:
        told = await dispatch("list_budgets", {}, session=db, user_id=seeded["user_id"])

    # This month so far: only "Early" (100). Last month held 40 + 860.
    assert float(overview["budgets"][0]["actual"]) == 100
    assert float(overview["total_spent"]) == 100
    assert float(one["actual"]) == 100
    assert told["items"][0]["actual"] == 100
    assert told["items"][0]["status"] == "on_track"


@pytest.mark.asyncio
async def test_a_yearly_budget_counts_the_whole_year(auth_client) -> None:
    from sqlalchemy import update

    client, user = auth_client
    seeded = await _seed(client, user, INDIA, *INDIA_TIMES)
    tz = ZoneInfo(INDIA)
    first = seeded["first"]
    async with async_session_factory() as session:
        await session.execute(
            update(Budget)
            .where(Budget.user_id == seeded["user_id"])
            .values(period="yearly", start_date=date(first.year - 1, 1, 1))
        )
        await session.commit()
    await _spend(seeded["user_id"], tz, [("500.00", date(first.year - 1, 12, 20))])

    overview = (await client.get("/api/v1/budgets/overview")).json()

    # Everything this calendar year, nothing from last year. "Late" is in
    # this year unless this month is January.
    this_year = 100 + (40 if seeded["previous"].year == first.year else 0)
    assert float(overview["budgets"][0]["actual"]) == this_year


def _zone_on_another_date() -> tuple[str, date, date]:
    """A timezone whose calendar date differs from UTC's right now, with
    its local today and UTC's today."""
    now = datetime.now(UTC)
    zone = "Etc/GMT+12" if now.hour < 12 else "Pacific/Kiritimati"
    return zone, now.astimezone(ZoneInfo(zone)).date(), now.date()


async def _rule(client, start: date) -> dict:
    resp = await client.post(
        "/api/v1/recurring",
        json={
            "merchant_name": "Rent",
            "amount": 1000,
            "frequency": "monthly",
            "start_date": start.isoformat(),
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


@pytest.mark.asyncio
async def test_a_recurring_rule_fires_on_the_users_own_day(auth_client) -> None:
    """A rule starting on the user's today logs its first payment at once;
    one starting on their tomorrow waits, whatever date it is in UTC."""
    client, _user = auth_client
    zone, local_today, _utc_today = _zone_on_another_date()
    assert (await client.patch("/api/v1/users/me", json={"timezone": zone})).status_code == 200

    today_rule = await _rule(client, local_today)
    tomorrow_rule = await _rule(client, local_today + timedelta(days=1))

    assert today_rule["last_run_date"] == local_today.isoformat()
    assert tomorrow_rule["last_run_date"] is None
    assert (
        (await client.post("/api/v1/recurring/run-due"))
        .json()["message"]
        .startswith("Materialized 0")
    )


def test_a_caught_up_payment_lands_on_its_own_day_for_the_user() -> None:
    from app.services.recurring_service import _occurred_at_for

    for zone in ("Asia/Kolkata", "America/Los_Angeles", "Pacific/Kiritimati", "Etc/GMT+12"):
        tz = ZoneInfo(zone)
        missed = date(2026, 3, 5)
        assert _occurred_at_for(missed, tz).astimezone(tz).date() == missed
        today = datetime.now(UTC).astimezone(tz).date()
        assert abs(_occurred_at_for(today, tz) - datetime.now(UTC)) < timedelta(seconds=5)


@pytest.mark.asyncio
async def test_sign_up_keeps_the_devices_timezone(client) -> None:
    async def sign_up(zone: str | None) -> dict:
        body = {
            "email": f"tz-{uuid.uuid4().hex[:10]}@example.com",
            "password": "Sup3rSecret!",
            "first_name": "Tee",
            "last_name": "Zed",
        }
        if zone is not None:
            body["timezone"] = zone
        resp = await client.post("/api/v1/auth/signup", json=body)
        assert resp.status_code == 201, resp.text
        return resp.json()["user"]

    assert (await sign_up("Asia/Kolkata"))["timezone"] == "Asia/Kolkata"
    # A name this server doesn't know must not block sign-up.
    assert (await sign_up("Mars/Olympus_Mons"))["timezone"] == "UTC"
    assert (await sign_up(None))["timezone"] == "UTC"


@pytest.mark.asyncio
async def test_settings_refuse_an_unknown_timezone(auth_client) -> None:
    client, _user = auth_client

    bad = await client.patch("/api/v1/users/me", json={"timezone": "Mars/Olympus_Mons"})
    good = await client.patch("/api/v1/users/me", json={"timezone": "Europe/Berlin"})

    assert bad.status_code == 422
    assert good.json()["timezone"] == "Europe/Berlin"


# ---------------------------------------------------------------------------
# Found in review.
# ---------------------------------------------------------------------------


async def _sign_up(client, zone: str | None = None) -> dict:
    body = {
        "email": f"tz-{uuid.uuid4().hex[:10]}@example.com",
        "password": "Sup3rSecret!",
        "first_name": "Tee",
        "last_name": "Zed",
    }
    if zone is not None:
        body["timezone"] = zone
    resp = await client.post("/api/v1/auth/signup", json=body)
    assert resp.status_code == 201, resp.text
    return body


async def _signed_in(client, zone: str | None = None) -> tuple[dict, dict]:
    """A new account: its auth header and its user."""
    body = {
        "email": f"tz-{uuid.uuid4().hex[:10]}@example.com",
        "password": "Sup3rSecret!",
        "first_name": "Tee",
        "last_name": "Zed",
    }
    if zone is not None:
        body["timezone"] = zone
    resp = await client.post("/api/v1/auth/signup", json=body)
    assert resp.status_code == 201, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}, resp.json()["user"]


@pytest.mark.asyncio
async def test_signing_in_gives_an_account_on_the_default_its_timezone(client) -> None:
    """Accounts made before sign-up recorded a timezone are all on UTC.
    The first sign-in that says where the device is settles it; a
    timezone the user already has is left alone."""
    account = await _sign_up(client)  # no timezone: UTC

    async def sign_in(zone: str | None) -> str:
        body = {"email": account["email"], "password": account["password"]}
        if zone is not None:
            body["timezone"] = zone
        resp = await client.post("/api/v1/auth/login", json=body)
        assert resp.status_code == 200, resp.text
        return resp.json()["user"]["timezone"]

    assert await sign_in(None) == "UTC"
    assert await sign_in("Mars/Olympus_Mons") == "UTC"
    assert await sign_in("Asia/Kolkata") == "Asia/Kolkata"
    assert await sign_in("America/Los_Angeles") == "Asia/Kolkata"


@pytest.mark.asyncio
async def test_any_signed_in_request_settles_a_default_timezone(auth_client) -> None:
    """Someone who stays signed in never signs in again, so the app names
    the device's timezone on every request and the first one settles it."""
    client, user = auth_client
    assert user["timezone"] == "UTC"

    async def me(zone: str | None) -> str:
        headers = {"X-Timezone": zone} if zone is not None else {}
        resp = await client.get("/api/v1/users/me", headers=headers)
        assert resp.status_code == 200, resp.text
        return resp.json()["timezone"]

    assert await me(None) == "UTC"
    # Never a reason to refuse the request, and never taken.
    for nowhere in ("Mars/Olympus_Mons", "Asia", "../../etc/passwd", "x" * 300, "UTC", "Etc/UTC"):
        assert await me(nowhere) == "UTC"
    # The request that names it already counts its days in it.
    assert await me("Asia/Kolkata") == "Asia/Kolkata"
    # Settled: a laptop taken abroad doesn't move the account's days.
    assert await me("America/Los_Angeles") == "Asia/Kolkata"


@pytest.mark.asyncio
async def test_a_renamed_timezone_is_stored_under_its_current_name(client) -> None:
    """Chrome reports India as Asia/Calcutta; Settings lists Asia/Kolkata."""
    headers, user = await _signed_in(client, "Asia/Calcutta")
    assert user["timezone"] == "Asia/Kolkata"
    headers, user = await _signed_in(client)
    resp = await client.get("/api/v1/users/me", headers={**headers, "X-Timezone": "Asia/Calcutta"})
    assert resp.json()["timezone"] == "Asia/Kolkata"


@pytest.mark.asyncio
async def test_saved_call_times_keep_their_clock_time_after_settling(auth_client) -> None:
    """9 pm stays 9 pm, read in the user's own timezone from then on, the
    same as when a timezone is picked in Settings. Nothing about the
    call schedule is rewritten."""
    from sqlalchemy import update

    from app.models.user import User

    client, user = auth_client
    async with async_session_factory() as session:
        await session.execute(
            update(User)
            .where(User.id == uuid.UUID(user["id"]))
            .values(
                daily_call_time=time(21, 0), weekly_review_day=6, weekly_review_time=time(19, 0)
            )
        )
        await session.commit()
    resp = await client.get("/api/v1/users/me", headers={"X-Timezone": "Asia/Kolkata"})
    body = resp.json()
    assert body["timezone"] == "Asia/Kolkata"
    assert body["daily_call_time"] == "21:00:00"
    assert (body["weekly_review_day"], body["weekly_review_time"]) == (6, "19:00:00")


@pytest.mark.asyncio
async def test_the_timezone_stays_settled_when_the_request_is_refused(auth_client) -> None:
    """Where the device is doesn't depend on what the request asked for."""
    client, _ = auth_client
    refused = await client.patch(
        "/api/v1/users/me",
        json={"timezone": "Mars/Olympus_Mons"},
        headers={"X-Timezone": "Asia/Kolkata"},
    )
    assert refused.status_code == 422
    assert (await client.get("/api/v1/users/me")).json()["timezone"] == "Asia/Kolkata"


@pytest.mark.asyncio
async def test_a_page_load_settles_the_timezone_once(auth_client) -> None:
    """A page fires its requests together; they all name the timezone.
    None waits for another to finish, and the result is one settled row."""
    import asyncio

    client, _ = auth_client
    replies = await asyncio.gather(
        *(client.get("/api/v1/users/me", headers={"X-Timezone": "Asia/Kolkata"}) for _ in range(8))
    )
    assert {r.status_code for r in replies} == {200}
    assert (await client.get("/api/v1/users/me")).json()["timezone"] == "Asia/Kolkata"


@pytest.mark.asyncio
async def test_a_real_timezone_is_never_replaced_even_if_not_marked_settled(auth_client) -> None:
    """While this ships, the previous version is still serving and saves
    a timezone from Settings without marking it settled."""
    from sqlalchemy import update

    from app.models.user import User

    client, user = auth_client
    async with async_session_factory() as session:
        await session.execute(
            update(User)
            .where(User.id == uuid.UUID(user["id"]))
            .values(timezone="Europe/Berlin", timezone_set=False)
        )
        await session.commit()
    resp = await client.get("/api/v1/users/me", headers={"X-Timezone": "Asia/Kolkata"})
    assert resp.json()["timezone"] == "Europe/Berlin"


def test_renamed_timezones_are_the_same_place() -> None:
    """Every old name maps to a zone with the same clock, where this
    machine knows both."""
    from app.core import local_time

    checked = 0
    for old, new in local_time._RENAMED.items():
        if not (local_time.is_known(old) and local_time.is_known(new)):
            continue
        checked += 1
        for moment in (
            datetime(2026, 1, 15, 12, tzinfo=UTC),
            datetime(2026, 7, 15, 12, tzinfo=UTC),
        ):
            assert (
                moment.astimezone(ZoneInfo(old)).utcoffset()
                == moment.astimezone(ZoneInfo(new)).utcoffset()
            ), (old, new)
    assert checked >= 10


@pytest.mark.asyncio
async def test_a_renamed_timezone_is_taken_where_the_server_lacks_the_old_name(
    client, monkeypatch
) -> None:
    """Newer systems ship the old names in a separate package. Chrome
    still sends them."""
    from app.core import local_time

    real = local_time.is_known
    monkeypatch.setattr(
        local_time, "is_known", lambda name: name != "Asia/Calcutta" and real(name)
    )
    _headers, user = await _signed_in(client, "Asia/Calcutta")
    assert user["timezone"] == "Asia/Kolkata"
    headers, _ = await _signed_in(client)
    resp = await client.get("/api/v1/users/me", headers={**headers, "X-Timezone": "Asia/Calcutta"})
    assert resp.json()["timezone"] == "Asia/Kolkata"
    # A name the server knows under neither spelling is no timezone at all.
    assert local_time.device_zone("Mars/Olympus_Mons") is None


@pytest.mark.asyncio
async def test_a_timezone_chosen_in_settings_is_never_replaced(auth_client) -> None:
    """UTC picked by hand looks like the default, but it is a choice."""
    client, _ = auth_client
    chosen = await client.patch("/api/v1/users/me", json={"timezone": "UTC"})
    assert chosen.status_code == 200, chosen.text
    resp = await client.get("/api/v1/users/me", headers={"X-Timezone": "Asia/Kolkata"})
    assert resp.json()["timezone"] == "UTC"

    # Saving another setting doesn't settle a timezone nobody chose.
    other, _user = await _signed_in(client)
    saved = await client.patch("/api/v1/users/me", json={"first_name": "Tee"}, headers=other)
    assert saved.status_code == 200, saved.text
    resp = await client.get("/api/v1/users/me", headers={**other, "X-Timezone": "Asia/Kolkata"})
    assert resp.json()["timezone"] == "Asia/Kolkata"


@pytest.mark.asyncio
async def test_a_timezone_from_sign_up_is_settled(client) -> None:
    for zone, later, expected in (
        ("Europe/Berlin", "Asia/Kolkata", "Europe/Berlin"),
        (None, "Asia/Kolkata", "Asia/Kolkata"),
        ("UTC", "Asia/Kolkata", "Asia/Kolkata"),
    ):
        headers, user = await _signed_in(client, zone)
        assert user["timezone"] == (zone or "UTC")
        resp = await client.get("/api/v1/users/me", headers={**headers, "X-Timezone": later})
        assert resp.json()["timezone"] == expected


@pytest.mark.asyncio
async def test_the_agent_sees_today_in_the_settled_timezone(auth_client) -> None:
    """The turn that first names the timezone already has the right date."""
    from app.agent import surfaces
    from app.agent.core import Turn
    from app.core.database import async_session_factory
    from app.models.user import User

    client, user = auth_client
    zone, local_day, utc_day = _zone_on_another_date()
    resp = await client.get("/api/v1/users/me", headers={"X-Timezone": zone})
    assert resp.json()["timezone"] == zone
    async with async_session_factory() as session:
        row = await session.get(User, uuid.UUID(user["id"]))
        prompt = await surfaces.CHAT.prompt(
            session, Turn(user=row, session_id=uuid.uuid4(), text="hi", history=[])
        )
    assert f"Today: {local_day.isoformat()}" in prompt
    assert f"Today: {utc_day.isoformat()}" not in prompt


@pytest.mark.asyncio
async def test_spreading_a_purchase_starts_in_its_own_local_month(auth_client) -> None:
    """Bought at 00:30 on the 1st in India (the day before in UTC), it
    counts in this month, so spreading it starts this month too."""
    from sqlalchemy import select

    from app.agent.tool_registry import dispatch
    from app.models.chat import ChatSession

    client, user = auth_client
    seeded = await _seed(client, user, INDIA, *INDIA_TIMES)
    first = seeded["first"]
    async with async_session_factory() as db:
        early = (
            await db.execute(
                select(Transaction.id).where(
                    Transaction.user_id == seeded["user_id"], Transaction.merchant_name == "Early"
                )
            )
        ).scalar_one()
        chat = ChatSession(user_id=seeded["user_id"])
        db.add(chat)
        await db.flush()
        spread = await dispatch(
            "propose_distribute_transaction",
            {"transaction_id": str(early), "months": 2},
            session=db,
            user_id=seeded["user_id"],
            session_id=chat.id,
        )
        await db.commit()

    assert spread["ok"] is True, spread
    assert spread["payload"]["start_month"] == first.isoformat()


def test_a_months_slice_is_projected_until_that_month_starts_for_the_user() -> None:
    from app.models.transaction_allocation import TransactionAllocation
    from app.services.distribution_service import build_distribution_summary

    slices = [
        TransactionAllocation(
            id=uuid.uuid4(),
            period_start=date(2026, month, 1),
            period_end=date(2026, month, 28),
            amount=Decimal("100.00"),
        )
        for month in (11, 12)
    ]

    last_day_of_november = build_distribution_summary(slices, date(2026, 11, 30))
    first_of_december = build_distribution_summary(slices, date(2026, 12, 1))

    assert [a.is_projected for a in last_day_of_november.allocations] == [False, True]
    assert [a.is_projected for a in first_of_december.allocations] == [False, False]
