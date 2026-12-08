"""Answers the agent got wrong, each pinned by the facts it is given."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, time
from decimal import Decimal

import pytest

from app.core.database import async_session_factory
from app.models.account import Account
from app.models.category import Category
from app.models.transaction import Transaction


async def _spend(user_id: uuid.UUID, rows: list[tuple[str, str, date]]) -> None:
    """Expenses as (category name, amount, day), at midday UTC. Categories
    are created as the user's own."""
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
        session.add(account)
        categories: dict[str, Category] = {}
        for name in dict.fromkeys(name for name, _, _ in rows):
            categories[name] = Category(user_id=user_id, name=name, icon="x", color="#000")
            session.add(categories[name])
        await session.flush()
        for name, amount, day in rows:
            session.add(
                Transaction(
                    user_id=user_id,
                    account_id=account.id,
                    category_id=categories[name].id,
                    amount=Decimal(amount),
                    transaction_type="expense",
                    merchant_name=f"{name} shop",
                    payment_method="upi",
                    status="completed",
                    occurred_at=datetime.combine(day, time(12), tzinfo=UTC),
                )
            )
        await session.commit()


async def _ask(user_id: uuid.UUID, name: str, args: dict) -> dict:
    from app.agent.tool_registry import dispatch

    async with async_session_factory() as db:
        return await dispatch(name, args, session=db, user_id=user_id)


# ---------------------------------------------------------------------------
# B13: "Housing 15,000, Food 3,241, Other 4,037": the sum of the small
# categories was listed as the third biggest category.
# ---------------------------------------------------------------------------

DAY = date(2026, 11, 10)
FIVE_CATEGORIES = [
    ("Housing", "15000", DAY),
    ("Food", "3241", DAY),
    ("Transport", "2100", DAY),
    ("Health", "1900", DAY),
    ("Gifts", "37", DAY),
]


@pytest.mark.asyncio
async def test_the_breakdown_tool_keeps_the_small_categories_out_of_the_ranking(
    auth_client,
) -> None:
    _client, user = auth_client
    user_id = uuid.UUID(user["id"])
    await _spend(user_id, FIVE_CATEGORIES)

    result = await _ask(
        user_id,
        "category_breakdown",
        {"start_date": "2026-11-01", "end_date": "2026-11-30", "limit": 2},
    )

    assert [(i["category"], i["amount"]) for i in result["items"]] == [
        ("Housing", 15000),
        ("Food", 3241),
    ]
    assert (result["rest"]["categories"], result["rest"]["amount"]) == (3, 4037)
    assert result["total"] == 22278
    assert "across 5 categories" in result["summary"]


@pytest.mark.asyncio
async def test_a_breakdown_that_fits_has_no_rest(auth_client) -> None:
    _client, user = auth_client
    user_id = uuid.UUID(user["id"])
    await _spend(user_id, FIVE_CATEGORIES)

    result = await _ask(
        user_id, "category_breakdown", {"start_date": "2026-11-01", "end_date": "2026-11-30"}
    )

    assert [i["category"] for i in result["items"]] == [
        "Housing",
        "Food",
        "Transport",
        "Health",
        "Gifts",
    ]
    assert result["rest"] is None


@pytest.mark.asyncio
async def test_the_month_snapshot_ranks_categories_and_sets_the_rest_apart(auth_client) -> None:
    from app.agent.surfaces import _month_snapshot

    _client, user = auth_client
    user_id = uuid.UUID(user["id"])
    await _spend(user_id, FIVE_CATEGORIES)

    async with async_session_factory() as db:
        snapshot = await _month_snapshot(db, user_id, date(2026, 11, 30))

    assert (
        "Biggest spending categories, in order: 1. Housing 15000, 2. Food 3241, "
        "3. Transport 2100 (the other 2 categories together: 1937)" in snapshot
    )


@pytest.mark.asyncio
async def test_the_chart_row_for_small_categories_is_not_named_like_a_category(
    auth_client,
) -> None:
    """ "Other" is a real default category; the roll-up must not share its name."""
    client, user = auth_client
    await _spend(uuid.UUID(user["id"]), [*FIVE_CATEGORIES, ("Other", "50", DAY)])

    body = (
        await client.get(
            "/api/v1/analytics/categories",
            params={"date_from": "2026-11-01", "date_to": "2026-11-30", "limit": 4},
        )
    ).json()

    names = [i["category_name"] for i in body["items"]]
    assert names == ["Housing", "Food", "Transport", "Health", "Everything else"]
    assert [i["is_rest"] for i in body["items"]] == [False, False, False, False, True]
    assert body["items"][-1]["amount"] == 87
    assert body["items"][-1]["categories"] == 2


# ---------------------------------------------------------------------------
# B20: "compare with last month", asked early in December, compared 1-7 Dec
# with 24-30 Nov and found nothing.
# ---------------------------------------------------------------------------


def _today_is(monkeypatch, day: date) -> None:
    from app.core import local_time

    monkeypatch.setattr(local_time, "today_in", lambda tz: day)


@pytest.mark.asyncio
async def test_a_month_so_far_compares_with_the_same_days_of_last_month(
    auth_client, monkeypatch
) -> None:
    _client, user = auth_client
    user_id = uuid.UUID(user["id"])
    _today_is(monkeypatch, date(2026, 12, 8))
    await _spend(
        user_id,
        [
            ("Food", "300", date(2026, 11, 3)),  # the same days of last month
            ("Food", "900", date(2026, 11, 25)),  # later last month
            ("Food", "120", date(2026, 12, 2)),  # this month so far
        ],
    )

    result = await _ask(
        user_id,
        "category_breakdown",
        {"start_date": "2026-12-01", "end_date": "2026-12-08", "compare_to_previous": True},
    )

    assert result["total"] == 120
    assert (result["previous_start_date"], result["previous_end_date"]) == (
        "2026-11-01",
        "2026-11-08",
    )
    assert result["previous_total"] == 300
    assert result["total_delta"] == -180
    # ...and the whole of last month, the other thing "last month" means.
    assert (result["previous_month"], result["previous_month_total"]) == ("2026-11", 1200)
    assert "all of November: 1200.00" in result["summary"]

    # Asked for as the whole month, it is still eight days against eight.
    whole = await _ask(
        user_id,
        "category_breakdown",
        {"start_date": "2026-12-01", "end_date": "2026-12-31", "compare_to_previous": True},
    )
    assert (whole["previous_start_date"], whole["previous_end_date"]) == (
        "2026-11-01",
        "2026-11-08",
    )
    assert (whole["previous_total"], whole["previous_month_total"]) == (300, 1200)


@pytest.mark.asyncio
async def test_a_finished_week_that_began_on_the_1st_is_compared_as_a_week(
    auth_client, monkeypatch
) -> None:
    """On the 20th, 1-7 Dec is "that week", not "this month so far"."""
    _client, user = auth_client
    user_id = uuid.UUID(user["id"])
    _today_is(monkeypatch, date(2026, 12, 20))
    await _spend(
        user_id, [("Food", "900", date(2026, 11, 25)), ("Food", "120", date(2026, 12, 2))]
    )

    result = await _ask(
        user_id,
        "category_breakdown",
        {"start_date": "2026-12-01", "end_date": "2026-12-07", "compare_to_previous": True},
    )

    assert (result["previous_start_date"], result["previous_end_date"]) == (
        "2026-11-24",
        "2026-11-30",
    )
    assert result["previous_total"] == 900
    assert "previous_month_total" not in result


@pytest.mark.asyncio
async def test_a_whole_month_or_a_week_adds_no_month_total(auth_client, monkeypatch) -> None:
    _client, user = auth_client
    user_id = uuid.UUID(user["id"])
    _today_is(monkeypatch, date(2026, 12, 8))
    await _spend(user_id, [("Food", "300", date(2026, 11, 3))])

    month = await _ask(
        user_id,
        "category_breakdown",
        {"start_date": "2026-11-01", "end_date": "2026-11-30", "compare_to_previous": True},
    )
    week = await _ask(
        user_id,
        "category_breakdown",
        {"start_date": "2026-11-24", "end_date": "2026-11-30", "compare_to_previous": True},
    )

    assert "previous_month_total" not in month
    assert "previous_month_total" not in week
    assert (week["previous_start_date"], week["previous_end_date"]) == (
        "2026-11-17",
        "2026-11-23",
    )


# ---------------------------------------------------------------------------
# B16 and B21: drafts came with no category, and "from now on put Swiggy
# under Food" had no tool.
# ---------------------------------------------------------------------------


async def _session_for(user_id: uuid.UUID) -> uuid.UUID:
    from app.models.chat import ChatSession

    async with async_session_factory() as db:
        chat = ChatSession(user_id=user_id)
        db.add(chat)
        await db.flush()
        chat_id = chat.id
        await db.commit()
    return chat_id


async def _do(user_id: uuid.UUID, name: str, args: dict, session_id: uuid.UUID | None = None):
    """Run a tool and keep what it saved, as a chat turn does."""
    from app.agent.tool_registry import dispatch

    async with async_session_factory() as db:
        result = await dispatch(name, args, session=db, user_id=user_id, session_id=session_id)
        await db.commit()
    return result


async def _drafted_category(user_id: uuid.UUID, session_id: uuid.UUID, item: dict) -> str | None:
    result = await _do(user_id, "propose_create_transaction", {"items": [item]}, session_id)
    assert result["ok"] is True, result
    return result["proposals"][0]["payload"]["category_name"]


@pytest.mark.asyncio
async def test_a_merchant_rule_files_later_drafts(auth_client) -> None:
    _client, user = auth_client
    user_id = uuid.UUID(user["id"])
    session_id = await _session_for(user_id)
    await _spend(user_id, [("Food", "200", DAY), ("Gifts", "50", DAY)])

    said = await _do(user_id, "set_merchant_category", {"merchant": "Swiggy", "category": "food"})

    assert said["ok"] is True, said
    assert said["summary"] == "Swiggy goes under Food from now on"
    assert said["saved"] == [{"merchant": "Swiggy", "category": "Food"}]
    # Case and spacing in the name don't matter.
    drafted = await _drafted_category(user_id, session_id, {"merchant": " swiggy ", "amount": 310})
    assert drafted == "Food"


@pytest.mark.asyncio
async def test_a_category_named_for_one_expense_beats_the_rule(auth_client) -> None:
    _client, user = auth_client
    user_id = uuid.UUID(user["id"])
    session_id = await _session_for(user_id)
    await _spend(user_id, [("Food", "200", DAY), ("Gifts", "50", DAY)])
    await _do(user_id, "set_merchant_category", {"merchant": "Swiggy", "category": "Food"})

    drafted = await _drafted_category(
        user_id, session_id, {"merchant": "Swiggy", "amount": 900, "category": "Gifts"}
    )

    assert drafted == "Gifts"


@pytest.mark.asyncio
async def test_a_rule_can_be_changed_and_dropped(auth_client) -> None:
    _client, user = auth_client
    user_id = uuid.UUID(user["id"])
    session_id = await _session_for(user_id)
    await _spend(user_id, [("Food", "200", DAY), ("Gifts", "50", DAY)])
    await _do(user_id, "set_merchant_category", {"merchant": "Swiggy", "category": "Food"})

    await _do(user_id, "set_merchant_category", {"merchant": "SWIGGY", "category": "Gifts"})
    after_change = await _drafted_category(
        user_id, session_id, {"merchant": "Swiggy", "amount": 1}
    )
    dropped = await _do(user_id, "set_merchant_category", {"merchant": "Swiggy"})
    after_drop = await _drafted_category(user_id, session_id, {"merchant": "Swiggy", "amount": 1})
    again = await _do(user_id, "set_merchant_category", {"merchant": "Swiggy"})

    assert after_change == "Gifts"
    assert dropped["summary"] == "Swiggy is no longer filed under a fixed category"
    assert after_drop is None
    assert (again["ok"], again["error"]) == (False, "There is no rule for Swiggy to drop.")


@pytest.mark.asyncio
async def test_a_rule_needs_a_real_category(auth_client) -> None:
    _client, user = auth_client
    user_id = uuid.UUID(user["id"])
    await _spend(user_id, [("Food", "200", DAY)])

    result = await _do(
        user_id, "set_merchant_category", {"merchant": "Swiggy", "category": "Spaceships"}
    )

    assert result["ok"] is False
    assert "No category matches 'Spaceships'" in result["error"]
    assert "Food" in result["error"]


@pytest.mark.asyncio
async def test_a_rule_says_how_many_earlier_ones_stay_where_they_are(auth_client) -> None:
    _client, user = auth_client
    user_id = uuid.UUID(user["id"])
    await _spend(user_id, [("Food", "200", DAY), ("Gifts", "50", DAY), ("Gifts", "70", DAY)])

    # _spend names its merchants "<category> shop".
    result = await _do(
        user_id, "set_merchant_category", {"merchant": "gifts shop", "category": "Food"}
    )

    assert result["earlier_transactions_in_other_categories"] == 2
    assert "The 2 earlier gifts shop transactions filed elsewhere are unchanged" in result["note"]


@pytest.mark.asyncio
async def test_a_draft_with_no_category_is_filed_like_the_merchants_last_one(auth_client) -> None:
    """Chaayos, Social and Subway all came out Uncategorized: with nothing
    from the model, a merchant seen before goes where it went last time."""
    _client, user = auth_client
    user_id = uuid.UUID(user["id"])
    session_id = await _session_for(user_id)
    await _spend(
        user_id,
        [("Gifts", "50", date(2026, 11, 1)), ("Food", "200", date(2026, 11, 9))],
    )
    async with async_session_factory() as db:
        from sqlalchemy import update

        await db.execute(
            update(Transaction)
            .where(Transaction.user_id == user_id)
            .values(merchant_name="Chaayos")
        )
        await db.commit()

    seen_before = await _drafted_category(
        user_id, session_id, {"merchant": "chaayos", "amount": 180}
    )
    never_seen = await _drafted_category(user_id, session_id, {"merchant": "Zudio", "amount": 999})

    assert seen_before == "Food"  # the later of the two
    assert never_seen is None


@pytest.mark.asyncio
async def test_the_chat_prompt_lists_categories_and_rules(auth_client) -> None:
    from app.agent.surfaces import _filing

    _client, user = auth_client
    user_id = uuid.UUID(user["id"])
    await _spend(user_id, [("Zebra food", "200", DAY)])
    await _do(user_id, "set_merchant_category", {"merchant": "Swiggy", "category": "Zebra food"})

    async with async_session_factory() as db:
        block = await _filing(db, user_id)

    lines = block.splitlines()
    assert lines[0] == "FILING"
    assert lines[1].startswith("- Categories: ") and "Zebra food" in lines[1]
    assert lines[2] == "- Always filed one way: Swiggy under Zebra food"


def test_a_standing_rule_request_is_offered_its_tool() -> None:
    from app.agent.tool_routing import select_tools

    for said in (
        "From now on put Swiggy under Food",
        "Uber should always be Transport",
        "treat Zepto as groceries",
    ):
        assert "set_merchant_category" in select_tools(said), said


@pytest.mark.asyncio
async def test_saving_a_rule_in_chat_may_be_reported_as_done(auth_client, monkeypatch) -> None:
    """The rule saves at once, so "done" is true and must reach the user
    (a draft tool's "done" would be replaced by the safe reply)."""
    import json

    from app import gateway
    from app.agent import core, surfaces
    from app.models.user import User

    _client, user = auth_client
    user_id = uuid.UUID(user["id"])
    await _spend(user_id, [("Food", "200", DAY)])
    session_id = await _session_for(user_id)
    call = {
        "id": "c1",
        "name": "set_merchant_category",
        "arguments": json.dumps({"merchant": "Swiggy", "category": "Food"}),
    }
    rounds = iter(
        [[("tool_calls", [call])], [("text", "Done. Swiggy goes under Food from now on.")]]
    )

    async def scripted(req, *, stub_text=None):
        for event in next(rounds):
            yield event
        yield ("done", gateway.Result(target="scripted"))

    monkeypatch.setattr(gateway, "stream", scripted)
    text = "From now on put Swiggy under Food"
    async with async_session_factory() as db:
        turn = core.Turn(
            user=await db.get(User, user_id),
            text=text,
            history=[{"role": "user", "content": text}],
            session_id=session_id,
        )
        events = [e async for e in core.run_turn(db, surfaces.CHAT, turn)]

    reply = "".join(e.delta for e in events if isinstance(e, core.TextDelta))
    assert reply == "Done. Swiggy goes under Food from now on."
    assert not [e for e in events if isinstance(e, core.ProposalMade)]
    async with async_session_factory() as db:
        from app.services import merchant_category_service

        assert await merchant_category_service.rules(db, user_id) == [("Swiggy", "Food")]


# ---------------------------------------------------------------------------
# Found in review of the fixes above.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_a_category_that_matches_nothing_stays_as_typed(auth_client) -> None:
    """ "Add Uber 900 under Parcels" with no Parcels category: the card
    shows what was typed, not the merchant's rule."""
    _client, user = auth_client
    user_id = uuid.UUID(user["id"])
    session_id = await _session_for(user_id)
    await _spend(user_id, [("Food", "200", DAY)])
    await _do(user_id, "set_merchant_category", {"merchant": "Uber", "category": "Food"})

    result = await _do(
        user_id,
        "propose_create_transaction",
        {"items": [{"merchant": "Uber", "amount": 900, "category": "Parcels"}]},
        session_id,
    )

    payload = result["proposals"][0]["payload"]
    assert (payload["category_id"], payload["category_name"]) == (None, "Parcels")


@pytest.mark.asyncio
async def test_an_expense_is_not_filed_like_the_merchants_refund(auth_client) -> None:
    """The latest Amazon entry is a refund filed as income. An expense
    there goes where the last Amazon expense went."""
    from sqlalchemy import select, update

    _client, user = auth_client
    user_id = uuid.UUID(user["id"])
    session_id = await _session_for(user_id)
    await _spend(
        user_id,
        [("Shopping", "1500", date(2026, 11, 1)), ("Refunds", "300", date(2026, 11, 20))],
    )
    async with async_session_factory() as db:
        refunds = (
            await db.execute(
                select(Category.id).where(Category.user_id == user_id, Category.name == "Refunds")
            )
        ).scalar_one()
        # Stored with stray spacing and capitals, as typed.
        await db.execute(
            update(Transaction)
            .where(Transaction.user_id == user_id)
            .values(merchant_name="  AMAZON   India ")
        )
        await db.execute(
            update(Transaction)
            .where(Transaction.category_id == refunds)
            .values(transaction_type="income")
        )
        await db.commit()

    expense = await _drafted_category(
        user_id, session_id, {"merchant": "amazon india", "amount": 1200}
    )
    income = await _drafted_category(
        user_id,
        session_id,
        {"merchant": "Amazon India", "amount": 250, "transaction_type": "income"},
    )

    assert expense == "Shopping"
    assert income == "Refunds"


def _scripted(monkeypatch, rounds: list) -> None:
    from app import gateway

    steps = iter(rounds)

    async def stream(req, *, stub_text=None):
        step = next(steps)
        if isinstance(step, Exception):
            raise step
        for event in step:
            yield event
        yield ("done", gateway.Result(target="scripted"))

    monkeypatch.setattr(gateway, "stream", stream)


async def _chat(user_id: uuid.UUID, text: str) -> tuple[str, list]:
    from app.agent import core, surfaces
    from app.models.user import User

    session_id = await _session_for(user_id)
    async with async_session_factory() as db:
        turn = core.Turn(
            user=await db.get(User, user_id),
            text=text,
            history=[{"role": "user", "content": text}],
            session_id=session_id,
        )
        events = [e async for e in core.run_turn(db, surfaces.CHAT, turn)]
    return "".join(e.delta for e in events if isinstance(e, core.TextDelta)), events


def _rule_call() -> tuple[str, list]:
    import json

    args = json.dumps({"merchant": "Swiggy", "category": "Food"})
    return ("tool_calls", [{"id": "c1", "name": "set_merchant_category", "arguments": args}])


@pytest.mark.asyncio
async def test_saying_a_rule_is_saved_without_saving_it_is_caught(
    auth_client, monkeypatch
) -> None:
    """There is no card for a rule, so a "Done" with no tool behind it
    would be believed. It is sent back to the model, which then saves."""
    from app.services import merchant_category_service

    _client, user = auth_client
    user_id = uuid.UUID(user["id"])
    await _spend(user_id, [("Food", "200", DAY)])
    _scripted(
        monkeypatch,
        [
            [("text", "Done. Swiggy goes under Food from now on.")],  # nothing ran
            [_rule_call()],
            [("text", "Done. Swiggy goes under Food from now on.")],
        ],
    )

    reply, _events = await _chat(user_id, "From now on put Swiggy under Food")

    assert reply == "Done. Swiggy goes under Food from now on."
    async with async_session_factory() as db:
        assert await merchant_category_service.rules(db, user_id) == [("Swiggy", "Food")]


@pytest.mark.asyncio
async def test_a_rule_never_saved_is_never_reported_as_saved(auth_client, monkeypatch) -> None:
    from app.guardrails import write_safety
    from app.services import merchant_category_service

    _client, user = auth_client
    user_id = uuid.UUID(user["id"])
    _scripted(
        monkeypatch,
        [
            [("text", "Done. Swiggy goes under Food from now on.")],
            [("text", "Swiggy will now go under Food.")],  # again, still no tool
        ],
    )

    reply, _events = await _chat(user_id, "From now on put Swiggy under Food")

    assert reply == write_safety.SAFE_REPLY
    async with async_session_factory() as db:
        assert await merchant_category_service.rules(db, user_id) == []


@pytest.mark.asyncio
async def test_a_reply_that_fails_after_a_rule_is_saved_still_says_so(
    auth_client, monkeypatch
) -> None:
    from app import gateway
    from app.agent import core
    from app.services import merchant_category_service

    _client, user = auth_client
    user_id = uuid.UUID(user["id"])
    await _spend(user_id, [("Food", "200", DAY)])
    _scripted(monkeypatch, [[_rule_call()], gateway.Unavailable("dropped")])

    reply, events = await _chat(user_id, "From now on put Swiggy under Food")

    assert reply == "That's saved."
    assert not [e for e in events if isinstance(e, core.TurnError)]
    async with async_session_factory() as db:
        assert await merchant_category_service.rules(db, user_id) == [("Swiggy", "Food")]


@pytest.mark.asyncio
async def test_the_last_round_keeps_its_answer_when_it_also_calls_a_tool(
    auth_client, monkeypatch
) -> None:
    """Out of rounds, the model is asked to answer and may still call a
    tool. That tool never runs, so what it wrote is the answer."""
    from app.agent import core, surfaces

    _client, user = auth_client
    user_id = uuid.UUID(user["id"])
    looking = ("tool_calls", [{"id": "", "name": "list_categories", "arguments": "{}"}])
    rounds = [[looking] for _ in range(surfaces.CHAT.max_rounds)]
    rounds.append([("text", "You have sixteen categories."), looking])
    _scripted(monkeypatch, rounds)

    reply, _events = await _chat(user_id, "which categories do I have?")

    assert reply == f"You have sixteen categories. {core.ROUNDS_EXHAUSTED_REPLY}"
