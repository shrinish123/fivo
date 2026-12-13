"""Date arguments on the agent's tools: the model passes the user's words,
code turns them into dates, and the result says what they meant."""

from __future__ import annotations

import calendar
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest

from app.agent import dates
from app.agent.tools import calls, when


async def _tool(
    user: dict, name: str, args: dict[str, Any], said: list[str] | None = None
) -> dict[str, Any]:
    from app.agent.tool_registry import dispatch
    from app.core.database import async_session_factory
    from app.models.chat import ChatSession

    async with async_session_factory() as db:
        chat = ChatSession(user_id=uuid.UUID(user["id"]))
        db.add(chat)
        await db.flush()
        result = await dispatch(
            name,
            args,
            session=db,
            user_id=uuid.UUID(user["id"]),
            session_id=chat.id,
            said=said,
        )
        await db.commit()
    return result


async def _account(client) -> None:
    resp = await client.post(
        "/api/v1/accounts",
        json={"name": "Main", "account_type": "bank", "currency": "INR", "balance": 0},
    )
    assert resp.status_code in (200, 201), resp.text


def _today() -> date:
    return datetime.now(UTC).date()  # a new test account counts its days in UTC


def _nearest(month: int, to: date) -> date:
    """The first of ``month`` closest to ``to``'s month; a tie goes back."""
    options = [date(to.year + d, month, 1) for d in (-1, 0, 1)]
    return min(options, key=lambda o: (abs((o.year - to.year) * 12 + o.month - to.month), o))


@pytest.mark.asyncio
async def test_a_period_in_the_users_words_is_resolved_and_said_back(auth_client) -> None:
    _, user = auth_client
    today = _today()
    result = await _tool(
        user, "list_transactions", {"period": "yesterday"}, ["what did i spend yesterday"]
    )
    assert result["ok"] is True, result
    yesterday = today - timedelta(days=1)
    # The weekday comes with the date: the model never works one out.
    assert result["dates"] == [{"said": "yesterday", "means": dates.spoken(yesterday)}]
    assert f"{yesterday:%a}" in result["dates"][0]["means"]

    result = await _tool(user, "category_breakdown", {"period": "last month"}, ["last month?"])
    assert result["ok"] is True, result
    last = (today.replace(day=1) - timedelta(days=1)).replace(day=1)
    end = last.replace(day=calendar.monthrange(last.year, last.month)[1])
    assert result["dates"] == [
        {"said": "last month", "means": f"{dates.spoken(last)} to {dates.spoken(end)}"}
    ]


@pytest.mark.asyncio
async def test_a_reworded_phrase_is_pointed_out_in_the_result(auth_client) -> None:
    """ "Two weeks ago" went in as "last two weeks", and the reply was
    about the wrong days. The result now says what the user's own phrase
    means; nothing is refused, since a turn may look up other days on
    purpose."""
    _, user = auth_client
    asked = ["what did i spend two weeks ago"]
    today = _today()
    reworded = await _tool(user, "list_transactions", {"period": "last two weeks"}, asked)
    assert reworded["ok"] is True, reworded
    day = today - timedelta(days=14)
    assert reworded["dates"][0]["but_the_user_said"] == f"'two weeks ago' = {dates.spoken(day)}"

    # The user's phrase, or other words for the same days: nothing to say.
    for words in ("two weeks ago", "2 weeks ago", "14 days ago"):
        same = await _tool(user, "list_transactions", {"period": words}, asked)
        assert "but_the_user_said" not in same["dates"][0], words
    # A phrase from earlier in the conversation is the user's too.
    earlier = await _tool(
        user, "list_transactions", {"period": "last month"}, ["and last month?", *asked]
    )
    assert "but_the_user_said" not in earlier["dates"][0]
    # A piece of the user's longer phrase is another day.
    piece = await _tool(
        user,
        "list_transactions",
        {"period": "yesterday"},
        ["what did i spend day before yesterday"],
    )
    two_ago = today - timedelta(days=2)
    assert piece["dates"][0]["but_the_user_said"] == (
        f"'day before yesterday' = {dates.spoken(two_ago)}"
    )
    # "Compare this month to last month": each is looked up by itself.
    compare = ["compare this month to last month"]
    for words in ("this month", "last month"):
        half = await _tool(user, "category_breakdown", {"period": words}, compare)
        assert "but_the_user_said" not in half["dates"][0], words
    # No date in the message: any period is the model's to choose.
    free = await _tool(user, "category_breakdown", {"period": "this month"}, ["where does it go"])
    assert "but_the_user_said" not in free["dates"][0]


@pytest.mark.asyncio
async def test_other_words_for_the_users_month_are_not_pointed_out(auth_client) -> None:
    _, user = auth_client
    last = (_today().replace(day=1) - timedelta(days=1)).replace(day=1)
    result = await _tool(
        user, "monthly_summary", {"month": f"{last:%B}".lower()}, ["how did last month go?"]
    )
    assert result["ok"] is True, result
    assert result["dates"] == [{"said": f"{last:%B}".lower(), "means": f"{last:%B %Y}"}]


@pytest.mark.asyncio
async def test_a_lookup_with_only_an_end(auth_client) -> None:
    _, user = auth_client
    result = await _tool(
        user, "list_transactions", {"period": "till yesterday"}, ["everything till yesterday"]
    )
    assert result["ok"] is True, result
    yesterday = _today() - timedelta(days=1)
    assert result["dates"] == [
        {"said": "till yesterday", "means": f"everything up to {dates.spoken(yesterday)}"}
    ]


@pytest.mark.asyncio
async def test_a_date_from_an_earlier_draft_can_be_passed_back(auth_client) -> None:
    """A call's read-back prints a spread as "spread_from: 2027-01". The
    model copies that into the corrected draft; the year is code's own."""
    from app.agent.tool_registry import dispatch
    from app.core.database import async_session_factory
    from app.models.chat import ChatSession

    client, user = auth_client
    await _account(client)
    said = ["tv 60000, spread over 6 months from january"]
    item = {"merchant": "TV", "amount": 60000, "spread_months": 6}
    async with async_session_factory() as db:
        chat = ChatSession(user_id=uuid.UUID(user["id"]))
        db.add(chat)
        await db.flush()

        async def draft(spread_from: str, amount: int = 60000) -> dict[str, Any]:
            return await dispatch(
                "propose_create_transaction",
                {"items": [{**item, "amount": amount, "spread_from": spread_from}]},
                session=db,
                user_id=uuid.UUID(user["id"]),
                session_id=chat.id,
                said=said,
            )

        first = await draft("january")
        assert first["ok"] is True, first
        printed = first["proposals"][0]["payload"]["distribution"]["start_month"][:7]
        again = await draft(printed, amount=65000)
        assert again["ok"] is True, again
        assert again["proposals"][0]["payload"]["distribution"]["start_month"][:7] == printed
        # Only that exact month: another one in the same year is the
        # model's own choice, as is a year from nowhere.
        year, month = int(printed[:4]), int(printed[5:7])
        elsewhere = next(
            m for m in range(1, 13) if m != month and (year, m) != (_today().year, _today().month)
        )
        for worked_out in (f"{year}-{elsewhere:02d}", f"{year}-{elsewhere:02d}-01", "2019-01"):
            other = await draft(worked_out)
            assert other["ok"] is False and "year the user didn't say" in other["error"]
        await db.commit()


@pytest.mark.asyncio
async def test_the_model_cannot_pick_a_year(auth_client) -> None:
    """The production failure: "over 6 months from june" came back as
    June 2027 one time in 17, because the model wrote the full date."""
    client, user = auth_client
    await _account(client)
    asked = "i also serviced my bike for 2138, add this as a expense over 6 months from june"
    item = {"merchant": "Bike service", "amount": 2138, "spread_months": 6}

    for worked_out in ("2027-06-01", "2026-06-01", "june 2027"):
        refused = await _tool(
            user,
            "propose_create_transaction",
            {"items": [{**item, "spread_from": worked_out}]},
            [asked],
        )
        assert refused["ok"] is False, refused
        assert "year the user didn't say" in refused["error"]
        assert "items.0" in refused["error"]

    # A year in words is the same thing, and so is flagged or refused.
    refused = await _tool(
        user,
        "propose_create_transaction",
        {"items": [{**item, "spread_from": "june next year"}]},
        [asked],
    )
    assert refused["ok"] is False and "year the user didn't say" in refused["error"]
    reworded = await _tool(
        user,
        "propose_create_transaction",
        {"items": [{**item, "spread_from": "next june"}]},
        [asked],
    )
    assert "'from june' = " in reworded["dates"][0]["but_the_user_said"]

    # The user's own word: the June nearest the purchase, the same every time.
    drafted = await _tool(
        user, "propose_create_transaction", {"items": [{**item, "spread_from": "june"}]}, [asked]
    )
    assert drafted["ok"] is True, drafted
    start = drafted["proposals"][0]["payload"]["distribution"]["start_month"]
    assert start == _nearest(6, _today()).isoformat()
    assert drafted["dates"] == [{"said": "june", "means": f"{_nearest(6, _today()):%B %Y}"}]

    # A year the user did say is theirs to pick.
    drafted = await _tool(
        user,
        "propose_create_transaction",
        {"items": [{**item, "spread_from": "june 2027"}]},
        [asked + " 2027"],
    )
    assert drafted["proposals"][0]["payload"]["distribution"]["start_month"] == "2027-06-01"


@pytest.mark.asyncio
async def test_a_spread_starts_near_the_purchase_not_near_today(auth_client) -> None:
    client, user = auth_client
    await _account(client)
    said = ["i bought it on 5 march 2025", "spread it over 3 months from april"]
    drafted = await _tool(
        user,
        "propose_create_transaction",
        {
            "items": [
                {
                    "merchant": "Sofa",
                    "amount": 30000,
                    "occurred_at": "5 march 2025",
                    "spread_months": 3,
                    "spread_from": "april",
                }
            ]
        },
        said,
    )
    assert drafted["ok"] is True, drafted
    payload = drafted["proposals"][0]["payload"]
    assert payload["occurred_at"].startswith("2025-03-05T12:00")
    assert payload["distribution"]["start_month"] == "2025-04-01"

    # The same for a transaction already saved.
    accounts = (await client.get("/api/v1/accounts")).json()
    saved = await client.post(
        "/api/v1/transactions",
        json={
            "account_id": accounts[0]["id"],
            "amount": "12000.00",
            "transaction_type": "expense",
            "merchant_name": "Insurance",
            "occurred_at": "2025-03-05T10:00:00+00:00",
        },
    )
    assert saved.status_code == 201, saved.text
    drafted = await _tool(
        user,
        "propose_distribute_transaction",
        {"transaction_id": saved.json()["id"], "months": 3, "start_month": "april"},
        ["spread the insurance over 3 months from april"],
    )
    assert drafted["ok"] is True, drafted
    assert drafted["payload"]["start_month"] == "2025-04-01"
    refused = await _tool(
        user,
        "propose_distribute_transaction",
        {"transaction_id": saved.json()["id"], "months": 3, "start_month": "2025-04-01"},
        ["spread the insurance over 3 months from april"],
    )
    assert refused["ok"] is False
    assert "year the user didn't say" in refused["error"]


@pytest.mark.asyncio
async def test_when_something_happened_in_the_users_words(auth_client) -> None:
    client, user = auth_client
    await _account(client)
    drafted = await _tool(
        user,
        "propose_create_transaction",
        {"items": [{"merchant": "Tea", "amount": 120, "occurred_at": "yesterday 8:30 pm"}]},
        ["add 120 for tea yesterday at 8:30 pm"],
    )
    assert drafted["ok"] is True, drafted
    yesterday = _today() - timedelta(days=1)
    assert drafted["proposals"][0]["payload"]["occurred_at"].startswith(f"{yesterday}T20:30")
    assert drafted["dates"] == [
        {"said": "yesterday 8:30 pm", "means": f"{dates.spoken(yesterday)}, 20:30"}
    ]
    # No date: now, with nothing to say back.
    drafted = await _tool(
        user,
        "propose_create_transaction",
        {"items": [{"merchant": "Tea", "amount": 120}]},
        ["tea"],
    )
    assert drafted["ok"] is True and "dates" not in drafted


@pytest.mark.asyncio
async def test_a_model_sending_the_two_ends_itself_gets_the_same_rules(auth_client) -> None:
    _, user = auth_client
    ends = {"start_date": "2019-01-01", "end_date": "2019-12-31"}
    refused = await _tool(user, "list_transactions", ends, ["show 2018 please"])
    assert refused["ok"] is False
    assert "year the user didn't say" in refused["error"]
    assert (await _tool(user, "list_transactions", ends, ["show 2019 please"]))["ok"] is True
    # Code that builds the arguments itself may pass any date.
    assert (await _tool(user, "list_transactions", ends))["ok"] is True


@pytest.mark.asyncio
async def test_a_month_in_the_users_words(auth_client) -> None:
    _, user = auth_client
    today = _today()
    result = await _tool(user, "monthly_summary", {"month": "last month"}, ["and last month?"])
    assert result["ok"] is True, result
    last = (today.replace(day=1) - timedelta(days=1)).replace(day=1)
    assert result["dates"] == [{"said": "last month", "means": f"{last:%B %Y}"}]

    for words, why in (("sometime", "Can't read"), ("June 2019", "year the user didn't say")):
        refused = await _tool(user, "monthly_summary", {"month": words}, ["how was june"])
        assert refused["ok"] is False
        assert "validation" in refused["error"] and why in refused["error"]


@pytest.mark.asyncio
async def test_a_breakdown_needs_a_period(auth_client) -> None:
    _, user = auth_client
    refused = await _tool(user, "category_breakdown", {}, ["where did my money go"])
    assert refused == {"ok": False, "error": "Pass a period, like 'this month' or 'last 7 days'."}
    open_ended = await _tool(
        user, "category_breakdown", {"period": "till yesterday"}, ["breakdown till yesterday"]
    )
    assert open_ended["ok"] is False and "needs a period with a start" in open_ended["error"]


@pytest.mark.asyncio
async def test_the_core_hands_the_users_lines_to_the_tools(auth_client) -> None:
    """A year counts as said when it is anywhere in the user's side of the
    conversation, this message or an earlier one."""
    from app.agent import core, surfaces
    from app.core.database import async_session_factory
    from app.models.chat import ChatSession
    from app.models.user import User

    _, user = auth_client
    args = {"period": "2019-03-01 to 2019-03-31"}

    async def run(history: list[dict[str, str]], text: str) -> dict[str, Any]:
        async with async_session_factory() as db:
            row = await db.get(User, uuid.UUID(user["id"]))
            chat = ChatSession(user_id=row.id)
            db.add(chat)
            await db.flush()
            turn = core.Turn(user=row, text=text, history=history, session_id=chat.id)
            return await core._run_tool(
                "list_transactions", args, ["list_transactions"], db, turn, surfaces.CHAT
            )

    assert (await run([], "show march"))["ok"] is False
    assert (await run([], "show march 2019"))["ok"] is True
    earlier = [
        {"role": "user", "content": "let's look at the year 2019"},
        {"role": "assistant", "content": "Sure. Which month of 2019?"},
    ]
    assert (await run(earlier, "march"))["ok"] is True
    # The assistant saying a year doesn't make it the user's.
    assert (await run(earlier[1:], "march"))["ok"] is False


@pytest.mark.asyncio
async def test_a_year_said_long_ago_in_the_chat_still_counts(auth_client, monkeypatch) -> None:
    """The model is shown the last 12 messages; the year may be older."""
    from app.core.database import async_session_factory
    from app.models.chat import ChatMessage, ChatSession
    from app.services import agent_service

    _, user = auth_client
    async with async_session_factory() as db:
        chat = ChatSession(user_id=uuid.UUID(user["id"]))
        db.add(chat)
        await db.flush()
        long_ago = datetime.now(UTC) - timedelta(days=2)
        db.add(
            ChatMessage(
                session_id=chat.id,
                role="user",
                content="how did March 2019 go?",
                created_at=long_ago,
            )
        )
        for n in range(20):
            db.add(ChatMessage(session_id=chat.id, role="assistant", content=f"reply {n}"))
        await db.commit()
        shown = await agent_service._load_history(db, chat.id)
        assert not any("2019" in m["content"] for m in shown)
        assert dates.years_in(await agent_service._user_lines(db, chat.id)) == {2019}


def test_a_promise_to_pay_names_its_day_in_words() -> None:
    now = datetime(2026, 12, 12, 10, 0, tzinfo=UTC)  # a Saturday
    ctx = when.context(now, ["i'll pay by friday"])
    args = calls.RecordPromiseArgs.model_validate(
        {"which": 1, "intent": "will_pay", "pay_by": "friday"}, context=ctx
    )
    assert args.pay_by == "2026-12-18"
    assert when.resolved(ctx) == [{"said": "friday", "means": "Fri 18 Dec 2026"}]
    for words, day in (
        ("today", "2026-12-12"),
        ("tomorrow", "2026-12-13"),
        ("the 5th", "2027-01-05"),
    ):
        parsed = calls.RecordPromiseArgs.model_validate(
            {"which": 1, "intent": "will_pay", "pay_by": words}, context=when.context(now, [])
        )
        assert parsed.pay_by == day
    blank = calls.RecordPromiseArgs.model_validate({"which": 1, "intent": "cannot", "pay_by": " "})
    assert blank.pay_by is None
    # A word around the day doesn't lose it.
    for words, day in (
        ("by friday", "2026-12-18"),
        ("tomorrow morning", "2026-12-13"),
        ("before the 20th", "2026-12-20"),
        ("within 3 days", "2026-12-15"),
        ("Friday evening", "2026-12-18"),
    ):
        kept = calls.RecordPromiseArgs.model_validate(
            {"which": 1, "intent": "will_pay", "pay_by": words}, context=when.context(now, [])
        )
        assert kept.pay_by == day, words
    # A time of day is dropped; a part of the day alone is today.
    for words, day in (
        ("tonight", "2026-12-12"),
        ("this evening", "2026-12-12"),
        ("by evening", "2026-12-12"),
        ("friday 5pm", "2026-12-18"),
        ("tomorrow by 5pm", "2026-12-13"),
        ("the 20th at 10:30", "2026-12-20"),
    ):
        kept = calls.RecordPromiseArgs.model_validate(
            {"which": 1, "intent": "will_pay", "pay_by": words}, context=when.context(now, [])
        )
        assert kept.pay_by == day, words
    # A bare number beside a part of the day is an hour, so the day is today.
    for words in ("by 5 in the evening", "5 evening", "at 5", "by 8 at night"):
        hour = calls.RecordPromiseArgs.model_validate(
            {"which": 1, "intent": "will_pay", "pay_by": words}, context=when.context(now, [])
        )
        assert hour.pay_by == "2026-12-12", words
    # On an evening call, "by morning" is tomorrow's morning.
    evening = datetime(2026, 12, 14, 20, 0, tzinfo=UTC)
    for words, day in (
        ("by morning", "2026-12-15"),
        ("by 10 in the morning", "2026-12-15"),
        ("at 10", "2026-12-14"),  # ten tonight is still to come
        ("at 7", "2026-12-15"),
        ("tonight", "2026-12-14"),
        ("by evening", "2026-12-15"),
    ):
        later = calls.RecordPromiseArgs.model_validate(
            {"which": 1, "intent": "will_pay", "pay_by": words}, context=when.context(evening, [])
        )
        assert later.pay_by == day, words
    # An hour said with the day doesn't lose the day.
    for words, day in (
        ("tomorrow at 5", "2026-12-13"),
        ("today at 5", "2026-12-12"),
        ("friday at 5", "2026-12-18"),
        ("at 5 tomorrow", "2026-12-13"),
        ("by 5pm", "2026-12-12"),
        ("by 12 noon", "2026-12-12"),
        ("by 20 evening", "2026-12-20"),
        ("at 20", "2026-12-20"),
    ):
        kept = calls.RecordPromiseArgs.model_validate(
            {"which": 1, "intent": "will_pay", "pay_by": words}, context=when.context(now, [])
        )
        assert kept.pay_by == day, words
    # "By 5" with a day is an hour; alone it could be the 5th, so no day.
    for words, day in (
        ("today by 5", "2026-12-12"),
        ("tomorrow by 5", "2026-12-13"),
        ("friday by 5", "2026-12-18"),
        ("by 9 tonight", "2026-12-12"),
        ("by 5 this evening", "2026-12-12"),
        ("by 5", None),
        ("by the 5th", "2027-01-05"),
    ):
        kept = calls.RecordPromiseArgs.model_validate(
            {"which": 1, "intent": "will_pay", "pay_by": words}, context=when.context(now, [])
        )
        assert kept.pay_by == day, words
    # A clock time with no am or pm is tried both ways, to the minute.
    afternoon = datetime(2026, 12, 13, 15, 0, tzinfo=UTC)
    for words, day in (
        ("by 5:30", "2026-12-13"),
        ("by 2:30", "2026-12-14"),
        ("before 5", None),
        ("tomorrow before 10", "2026-12-14"),
        ("before 5 today", "2026-12-13"),
    ):
        timed = calls.RecordPromiseArgs.model_validate(
            {"which": 1, "intent": "will_pay", "pay_by": words},
            context=when.context(afternoon, []),
        )
        assert timed.pay_by == day, words
    # Not a single day: the promise is still recorded, without one.
    for words in ("next week", "after salary", "soon"):
        loose = calls.RecordPromiseArgs.model_validate(
            {"which": 1, "intent": "will_pay", "pay_by": words}, context=when.context(now, [])
        )
        assert loose.pay_by is None
    # "This monday", promised on a Saturday, is the Monday to come.
    coming = calls.RecordPromiseArgs.model_validate(
        {"which": 1, "intent": "will_pay", "pay_by": "this monday"}, context=when.context(now, [])
    )
    assert coming.pay_by == "2026-12-14"


def test_a_pay_by_date_the_model_worked_out_is_sent_back_not_dropped() -> None:
    """A promise must not be saved without the day the caller named."""
    from pydantic import ValidationError

    now = datetime(2026, 12, 12, 10, 0, tzinfo=UTC)
    with pytest.raises(ValidationError, match="year the user didn't say"):
        calls.RecordPromiseArgs.model_validate(
            {"which": 1, "intent": "will_pay", "pay_by": "2026-12-20"},
            context=when.context(now, ["i'll pay on the 20th"]),
        )
    # A field that looks forward isn't compared with the user's phrase:
    # their "kal" is tomorrow here, and only read as yesterday.
    ctx = when.context(now, ["kal de dunga"])
    calls.RecordPromiseArgs.model_validate(
        {"which": 1, "intent": "will_pay", "pay_by": "tomorrow"}, context=ctx
    )
    assert when.resolved(ctx) == [{"said": "tomorrow", "means": "Sun 13 Dec 2026"}]


def test_a_date_argument_from_the_model_is_text() -> None:
    """A number would skip the resolver and be read as a Unix timestamp."""
    from pydantic import ValidationError

    from app.agent.tools import reads, writes

    now = datetime(2026, 12, 12, 10, 0, tzinfo=UTC)
    model = when.context(now, ["add tea 20"])
    item = {"merchant": "Tea", "amount": 20}
    for args_model, args in (
        (writes.TransactionItem, {**item, "occurred_at": 1735689600}),
        (writes.TransactionItem, {**item, "spread_months": 3, "spread_from": 5}),
        (reads.ListTransactionsArgs, {"start_date": 1704067200}),
        (reads.ListTransactionsArgs, {"period": 2025}),
        (reads.MonthlySummaryArgs, {"month": 11}),
        (calls.RecordPromiseArgs, {"which": 1, "intent": "will_pay", "pay_by": 20261220}),
    ):
        with pytest.raises(ValidationError, match="as text"):
            args_model.model_validate(args, context=model)
    # Code we trust still passes real dates.
    trusted = reads.ListTransactionsArgs.model_validate(
        {"start_date": date(2019, 1, 1)}, context=when.context(now, None)
    )
    assert trusted.start_date == date(2019, 1, 1)


def test_two_ends_sent_separately_run_forward_like_a_period() -> None:
    from app.agent.tools import reads

    now = datetime(2026, 12, 13, 10, 0, tzinfo=UTC)
    args = reads.ListTransactionsArgs.model_validate(
        {"start_date": "10 dec", "end_date": "20 dec"}, context=when.context(now, ["10 to 20 dec"])
    )
    assert (args.start_date, args.end_date) == (date(2026, 12, 10), date(2026, 12, 20))


def test_a_drafts_day_is_the_users_own_day() -> None:
    """A draft stored at 19:30 UTC is the next day in India; that is the
    day its card shows and the one that may be passed back."""
    from zoneinfo import ZoneInfo

    from app.agent.tool_registry import _draft_dates

    found: set[str] = set()
    payload = {
        "occurred_at": "2026-11-03T19:30:00+00:00",
        "distribution": {
            "start_month": "2027-01-01",
            "schedule": [{"period_start": "2027-02-01"}, {"period_start": "2027-03-01"}],
        },
    }
    _draft_dates(payload, ZoneInfo("Asia/Kolkata"), found)
    # The purchase's exact day, and the start as the day and as the month
    # the read-back prints. Not the purchase's whole month: that would let
    # the model look up, or start something in, any month a draft touched.
    assert found == {"2026-11-04", "2027-01-01", "2027-01"}


@pytest.mark.asyncio
async def test_an_export_given_the_wrong_kind_of_date_says_so(auth_client) -> None:
    """Passing a period for a pdf used to be ignored, while the result
    still said what the period meant."""
    _, user = auth_client
    pdf = await _tool(user, "prepare_export", {"format": "pdf", "period": "last month"}, ["pdf"])
    assert pdf["ok"] is False and "Pass month" in pdf["error"]
    csv = await _tool(user, "prepare_export", {"format": "csv", "month": "last month"}, ["csv"])
    assert csv["ok"] is False and "Pass period" in csv["error"]
    assert (await _tool(user, "prepare_export", {"format": "pdf", "month": "last month"}))["ok"]
    assert (await _tool(user, "prepare_export", {"format": "csv", "period": "last month"}))["ok"]


def test_a_budget_or_rule_from_a_day_this_month_starts_this_month() -> None:
    from app.agent.tools import writes

    now = datetime(2026, 12, 12, 10, 0, tzinfo=UTC)
    budget = writes.ProposeSetBudgetArgs.model_validate(
        {"category": "Food", "amount": 5000, "start_date": "the 1st"},
        context=when.context(now, ["set a food budget of 5000 from the 1st"]),
    )
    assert budget.start_date == date(2026, 12, 1)
    rule = {"merchant": "Rent", "amount": 15000, "frequency": "monthly"}
    for words, starts in (("1 december", date(2026, 12, 1)), ("the 5th", date(2027, 1, 5))):
        parsed = writes.ProposeCreateRecurringArgs.model_validate(
            {**rule, "start_date": words}, context=when.context(now, ["rent from " + words])
        )
        assert parsed.start_date == starts
