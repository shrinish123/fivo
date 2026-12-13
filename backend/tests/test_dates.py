"""The date resolver: the user's words in, a calendar date out, by fixed
rules. No model and no database: these are the calendar's edges."""

from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

from app.agent import dates
from app.agent.dates import DateError, Said

INDIA = ZoneInfo("Asia/Kolkata")
# A Saturday, mid-month, the day the "four weekends" answer was given.
NOW = datetime(2026, 12, 12, 10, 0, tzinfo=INDIA)
SAID = Said(NOW, frozenset())  # the user said no year
TRUSTED = Said(NOW)  # code we trust: any year is taken


def on(year: int, month: int, day: int, hour: int = 10) -> Said:
    return Said(datetime(year, month, day, hour, 0, tzinfo=INDIA), frozenset())


D = date


# ---------------------------------------------------------------------------
# Days
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("words", "back", "forward"),
    [
        ("today", D(2026, 12, 12), D(2026, 12, 12)),
        ("Yesterday", D(2026, 12, 11), D(2026, 12, 11)),
        ("tomorrow", D(2026, 12, 13), D(2026, 12, 13)),
        ("day before yesterday", D(2026, 12, 10), D(2026, 12, 10)),
        ("the day after tomorrow", D(2026, 12, 14), D(2026, 12, 14)),
        # Hindi: the same word looks back or forward with the field.
        ("aaj", D(2026, 12, 12), D(2026, 12, 12)),
        ("kal", D(2026, 12, 11), D(2026, 12, 13)),
        ("parso", D(2026, 12, 10), D(2026, 12, 14)),
        ("2 days ago", D(2026, 12, 10), D(2026, 12, 10)),
        ("a week ago", D(2026, 12, 5), D(2026, 12, 5)),
        ("two weeks back", D(2026, 11, 28), D(2026, 11, 28)),
        ("in 3 days", D(2026, 12, 15), D(2026, 12, 15)),
        ("10 days from now", D(2026, 12, 22), D(2026, 12, 22)),
        ("a month ago", D(2026, 11, 12), D(2026, 11, 12)),
        # A weekday alone: the latest one looking back, the next looking
        # forward, today included either way.
        ("saturday", D(2026, 12, 12), D(2026, 12, 12)),
        ("friday", D(2026, 12, 11), D(2026, 12, 18)),
        ("on Monday", D(2026, 12, 7), D(2026, 12, 14)),
        # "Last" and "next" never mean today.
        ("last saturday", D(2026, 12, 5), D(2026, 12, 5)),
        ("last friday", D(2026, 12, 11), D(2026, 12, 11)),
        ("next saturday", D(2026, 12, 19), D(2026, 12, 19)),
        ("next fri", D(2026, 12, 18), D(2026, 12, 18)),
        ("coming sunday", D(2026, 12, 13), D(2026, 12, 13)),
        # "This" is the Monday-to-Sunday week we're in.
        # ...unless that falls on the wrong side of today for the field.
        ("this saturday", D(2026, 12, 12), D(2026, 12, 12)),
        ("this monday", D(2026, 12, 7), D(2026, 12, 14)),
        ("this sunday", D(2026, 12, 6), D(2026, 12, 13)),
        ("friday last week", D(2026, 12, 4), D(2026, 12, 4)),
        ("tuesday next week", D(2026, 12, 15), D(2026, 12, 15)),
        # A day of the month alone.
        ("the 5th", D(2026, 12, 5), D(2027, 1, 5)),
        ("12", D(2026, 12, 12), D(2026, 12, 12)),
        ("on the 28th", D(2026, 11, 28), D(2026, 12, 28)),
        ("5th of last month", D(2026, 11, 5), D(2026, 11, 5)),
        ("1st of next month", D(2027, 1, 1), D(2027, 1, 1)),
        # A day and a month, no year.
        # A date just gone is not taken as next year's start: refused.
        ("3 nov", D(2026, 11, 3), None),
        ("November 3rd", D(2026, 11, 3), None),
        ("12 december", D(2026, 12, 12), D(2026, 12, 12)),
        ("20 dec", D(2025, 12, 20), D(2026, 12, 20)),
        ("1 jan", D(2026, 1, 1), D(2027, 1, 1)),
        # Edges of a month.
        ("start of this month", D(2026, 12, 1), D(2026, 12, 1)),
        ("end of the month", D(2026, 12, 31), D(2026, 12, 31)),
        ("month end", D(2026, 12, 31), D(2026, 12, 31)),
        ("end of last month", D(2026, 11, 30), D(2026, 11, 30)),
        ("beginning of next month", D(2027, 1, 1), D(2027, 1, 1)),
    ],
)
def test_a_day_from_the_users_words(words: str, back: date, forward: date | None) -> None:
    assert dates.day(words, SAID, "back") == back
    if forward is None:
        with pytest.raises(DateError, match="just gone"):
            dates.day(words, SAID, "forward")
    elif forward < NOW.date():
        # Words for a day already gone are refused where a day to come is
        # wanted (a promise to pay "yesterday").
        with pytest.raises(DateError, match="already gone"):
            dates.day(words, SAID, "forward")
    else:
        assert dates.day(words, SAID, "forward") == forward


def test_a_year_is_taken_only_from_the_user() -> None:
    """The model resolving "from june" wrote 2027 one time in 17. A year the
    user didn't say is refused, whichever year it is."""
    for worked_out in ("2026-06-01", "2027-06-01", "3 nov 2026", "june 3 2025"):
        with pytest.raises(DateError, match="year the user didn't say"):
            dates.day(worked_out, SAID, "back")
    said_2025 = Said(NOW, frozenset({2025}))
    assert dates.day("3 nov 2025", said_2025, "back") == D(2025, 11, 3)
    assert dates.day("2025-11-03", said_2025, "back") == D(2025, 11, 3)
    with pytest.raises(DateError):
        dates.day("3 nov 2024", said_2025, "back")
    # Today and yesterday are stated in the prompt: copying them is fine.
    assert dates.day("2026-12-12", SAID, "back") == D(2026, 12, 12)
    assert dates.day("2026-12-11", SAID, "back") == D(2026, 12, 11)
    # Code we trust (not the model) may pass any date.
    assert dates.day("2019-03-04", TRUSTED, "back") == D(2019, 3, 4)


def test_years_the_user_said() -> None:
    said = ["in 2025 i paid 1999", "on 3/12/24", "dec '23", "5th of march 2022", "2021-03 was bad"]
    assert dates.years_in(said) == {2025, 2024, 2023, 2022, 2021}
    assert dates.years_in(["on 3 march 2025, spread it", "(2024)", "2023."]) == {2025, 2024, 2023}
    assert dates.years_in(["show 2019 please", "since 2018", "the year 2017"]) == {
        2019,
        2018,
        2017,
    }
    # An amount is not a year, even when it looks exactly like one: the
    # model could then pass any date in that year.
    for amount in (
        "paid 2025 for shoes yesterday",
        "spent 2000 on groceries",
        "spent about 2025 on shoes",
        "bought shoes for 2025",
        "sold my old phone for 2030",
        "electricity bill of 2026",
        "paid 1500 and 2025",
        "the 50/30/20 rule",
        "a bill of 2024 rupees",
        "paid '25 only",
        "paid 20,250 and 2138 and 20260 and 2026.50",
    ):
        assert dates.years_in([amount], NOW.date()) == frozenset(), amount
    # Nor is a year nobody asks a money app about.
    assert dates.years_in(["rent in march 2000", "in 1999"], NOW.date()) == frozenset()
    assert dates.years_in(["in 2019, and dec '23"], NOW.date()) == {2019, 2023}
    assert dates.years_in([]) == frozenset()


@pytest.mark.parametrize(
    "words", ["31 feb", "30 february", "31 nov", "2026-13-01", "32", "0", "0 december", "dec 0"]
)
def test_a_date_that_does_not_exist_is_refused(words: str) -> None:
    with pytest.raises(DateError):
        dates.day(words, TRUSTED, "back")


@pytest.mark.parametrize("words", ["", "soon", "the other day", "5 bananas", "june-ish"])
def test_words_that_are_not_a_day_are_refused(words: str) -> None:
    with pytest.raises(DateError, match="Can't read"):
        dates.day(words, SAID, "back")


def test_a_month_where_a_day_is_needed() -> None:
    with pytest.raises(DateError, match="is a month"):
        dates.day("june", SAID, "back")
    # A rule that starts "from june" starts on the 1st of the next June.
    assert dates.day("june", SAID, "forward", month_ok=True) == D(2027, 6, 1)
    assert dates.day("next month", SAID, "forward", month_ok=True) == D(2027, 1, 1)


def test_days_at_the_edges_of_the_calendar() -> None:
    new_year = on(2027, 1, 1)
    assert dates.day("yesterday", new_year, "back") == D(2026, 12, 31)
    assert dates.day("31 dec", new_year, "back") == D(2026, 12, 31)
    assert dates.day("last month", new_year, "back", month_ok=True) == D(2026, 12, 1)
    leap = on(2028, 2, 29)
    assert dates.day("a year ago", leap, "back") == D(2027, 2, 28)
    assert dates.day("29 feb", leap, "back") == D(2028, 2, 29)
    assert dates.day("a month ago", on(2026, 3, 31), "back") == D(2026, 2, 28)
    assert dates.day("in 1 month", on(2026, 1, 31), "forward") == D(2026, 2, 28)
    # A day the month beside this one doesn't have is refused, not looked
    # for further off: "the 31st" on 1 March would be February's.
    with pytest.raises(DateError, match="has no day 31"):
        dates.day("31", on(2026, 3, 1), "back")
    with pytest.raises(DateError, match="has no day 31"):
        dates.day("the 31st", SAID, "back")  # 12 Dec: November has 30
    assert dates.day("the 31st", SAID, "forward") == D(2026, 12, 31)
    assert dates.day("the 30th", SAID, "back") == D(2026, 11, 30)
    # 29 Feb only where a leap year is this year's or the one beside it.
    for way in ("back", "forward"):
        with pytest.raises(DateError, match="near this one"):
            dates.day("29 feb", SAID, way)  # type: ignore[arg-type]
    assert dates.day("29 feb", on(2028, 3, 5), "back") == D(2028, 2, 29)
    assert dates.day("29 feb", on(2027, 3, 5), "forward") == D(2028, 2, 29)


# ---------------------------------------------------------------------------
# Months
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("words", "back", "forward"),
    [
        ("this month", D(2026, 12, 1), D(2026, 12, 1)),
        ("last month", D(2026, 11, 1), D(2026, 11, 1)),
        ("next month", D(2027, 1, 1), D(2027, 1, 1)),
        ("2 months ago", D(2026, 10, 1), D(2026, 10, 1)),
        ("in 3 months", D(2027, 3, 1), D(2027, 3, 1)),
        ("june", D(2026, 6, 1), D(2027, 6, 1)),
        ("in June", D(2026, 6, 1), D(2027, 6, 1)),
        ("december", D(2026, 12, 1), D(2026, 12, 1)),
        ("jan", D(2026, 1, 1), D(2027, 1, 1)),
        ("sept", D(2026, 9, 1), D(2027, 9, 1)),
        ("last june", D(2026, 6, 1), D(2026, 6, 1)),
        ("last december", D(2025, 12, 1), D(2025, 12, 1)),
        ("next december", D(2027, 12, 1), D(2027, 12, 1)),
        ("next january", D(2027, 1, 1), D(2027, 1, 1)),
        # "This june" is this year's, unless that is on the wrong side of
        # now for the field.
        ("this june", D(2026, 6, 1), D(2027, 6, 1)),
        ("this december", D(2026, 12, 1), D(2026, 12, 1)),
        ("2026-12", D(2026, 12, 1), D(2026, 12, 1)),  # the month the prompt states
        ("15 june", D(2026, 6, 1), D(2027, 6, 1)),  # a day stands for its month
    ],
)
def test_a_month_from_the_users_words(words: str, back: date, forward: date) -> None:
    assert dates.month(words, SAID, "back") == back
    assert dates.month(words, SAID, "forward") == forward


def test_a_month_with_a_year_needs_the_user_to_have_said_it() -> None:
    for worked_out in ("june 2027", "2026-06", "2027-06-01"):
        with pytest.raises(DateError, match="year the user didn't say"):
            dates.month(worked_out, SAID)
    assert dates.month("june 2027", Said(NOW, frozenset({2027}))) == D(2027, 6, 1)
    with pytest.raises(DateError, match="Can't read"):
        dates.month("sometime", SAID)


@pytest.mark.parametrize(
    ("bought", "words", "starts"),
    [
        # The production case: "over 6 months from june", bought in December.
        # June 2026 and June 2027 are both six months away: it goes back.
        (D(2026, 12, 12), "june", D(2026, 6, 1)),
        (D(2026, 12, 12), "january", D(2027, 1, 1)),
        (D(2026, 12, 12), "august", D(2026, 8, 1)),
        (D(2026, 12, 12), "december", D(2026, 12, 1)),
        (D(2026, 1, 20), "december", D(2025, 12, 1)),
        (D(2026, 1, 20), "march", D(2026, 3, 1)),
        # A purchase from last year stays with its own year.
        (D(2025, 3, 5), "april", D(2025, 4, 1)),
    ],
)
def test_a_spread_starts_in_the_month_nearest_its_purchase(
    bought: date, words: str, starts: date
) -> None:
    assert dates.month(words, SAID, near=bought) == starts


# ---------------------------------------------------------------------------
# Periods
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("words", "start", "end"),
    [
        ("today", D(2026, 12, 12), D(2026, 12, 12)),
        ("yesterday", D(2026, 12, 11), D(2026, 12, 11)),
        ("this week", D(2026, 12, 7), D(2026, 12, 12)),
        ("last week", D(2026, 11, 30), D(2026, 12, 6)),
        ("this weekend", D(2026, 12, 12), D(2026, 12, 13)),
        ("last weekend", D(2026, 12, 5), D(2026, 12, 6)),
        ("this month", D(2026, 12, 1), D(2026, 12, 12)),
        ("this month so far", D(2026, 12, 1), D(2026, 12, 12)),
        ("last month", D(2026, 11, 1), D(2026, 11, 30)),
        ("this year", D(2026, 1, 1), D(2026, 12, 12)),
        ("last year", D(2025, 1, 1), D(2025, 12, 31)),
        ("last 7 days", D(2026, 12, 6), D(2026, 12, 12)),
        ("in the past 30 days", D(2026, 11, 13), D(2026, 12, 12)),
        ("last 2 weeks", D(2026, 11, 29), D(2026, 12, 12)),
        ("last 3 months", D(2026, 9, 13), D(2026, 12, 12)),
        ("june", D(2026, 6, 1), D(2026, 6, 30)),
        ("december", D(2026, 12, 1), D(2026, 12, 12)),
        ("february", D(2026, 2, 1), D(2026, 2, 28)),
        ("last december", D(2025, 12, 1), D(2025, 12, 31)),
        ("2026", D(2026, 1, 1), D(2026, 12, 12)),
        ("2026-12", D(2026, 12, 1), D(2026, 12, 12)),
        ("last friday", D(2026, 12, 11), D(2026, 12, 11)),
        ("3 nov", D(2026, 11, 3), D(2026, 11, 3)),
        ("1 nov to 15 nov", D(2026, 11, 1), D(2026, 11, 15)),
        ("from 1 to 15 november", D(2026, 11, 1), D(2026, 11, 15)),
        ("between 3 nov and 5 dec", D(2026, 11, 3), D(2026, 12, 5)),
        ("june to august", D(2026, 6, 1), D(2026, 8, 31)),
        ("november to january", D(2026, 11, 1), D(2027, 1, 31)),
        # A range runs forward from its start, so one that ends after
        # today is this year's, not last year's.
        ("1 dec to 31 dec", D(2026, 12, 1), D(2026, 12, 31)),
        ("10 dec to 20 dec", D(2026, 12, 10), D(2026, 12, 20)),
        ("1 to 20 december", D(2026, 12, 1), D(2026, 12, 20)),
        ("between 5 and 10", D(2026, 12, 5), D(2026, 12, 10)),
        ("15 to 5 november", D(2026, 10, 15), D(2026, 11, 5)),
        # A bare first day is the latest such day before the end.
        ("25th to today", D(2026, 11, 25), D(2026, 12, 12)),
        ("from the 25th till date", D(2026, 11, 25), D(2026, 12, 12)),
        ("20th to yesterday", D(2026, 11, 20), D(2026, 12, 11)),
        ("28 to 3 jan", D(2025, 12, 28), D(2026, 1, 3)),
        # Words measured from today keep meaning that inside a range.
        ("day before yesterday to yesterday", D(2026, 12, 10), D(2026, 12, 11)),
        ("3 days ago to yesterday", D(2026, 12, 9), D(2026, 12, 11)),
        ("today to yesterday", D(2026, 12, 11), D(2026, 12, 12)),
        ("between last month and this month", D(2026, 11, 1), D(2026, 12, 12)),
        ("last month to the 15th", D(2026, 11, 1), D(2026, 12, 15)),
        # "Till date" ends a range today.
        ("1 nov till date", D(2026, 11, 1), D(2026, 12, 12)),
        ("monday till now", D(2026, 12, 7), D(2026, 12, 12)),
        ("april till date", D(2026, 4, 1), D(2026, 12, 12)),
        ("year to date", D(2026, 1, 1), D(2026, 12, 12)),
        # A bare first day with an end measured from today.
        ("1st till date", D(2026, 12, 1), D(2026, 12, 12)),
        ("5 to yesterday", D(2026, 12, 5), D(2026, 12, 11)),
        ("the 1st to last friday", D(2026, 12, 1), D(2026, 12, 11)),
        # Two bare days across a month end run forward.
        ("25th to the 5th", D(2026, 11, 25), D(2026, 12, 5)),
        ("1st nov to 15th", D(2026, 11, 1), D(2026, 11, 15)),
        ("previous day", D(2026, 12, 11), D(2026, 12, 11)),
        ("month to date", D(2026, 12, 1), D(2026, 12, 12)),
        ("last month to today", D(2026, 11, 1), D(2026, 12, 12)),
        ("since 3 nov", D(2026, 11, 3), D(2026, 12, 12)),
        ("since last month", D(2026, 11, 1), D(2026, 12, 12)),
        ("since monday", D(2026, 12, 7), D(2026, 12, 12)),
    ],
)
def test_a_period_from_the_users_words(words: str, start: date, end: date) -> None:
    assert dates.period(words, SAID) == (start, end)


def test_periods_the_resolver_refuses() -> None:
    with pytest.raises(DateError, match="year the user didn't say"):
        dates.period("2025", SAID)
    with pytest.raises(DateError, match="year the user didn't say"):
        dates.period("2026-11-01 to 2026-11-30", SAID)
    # A full date is a day, never the month it is in: the model's own
    # "last friday" (a Saturday, in fact) once came back as all of December.
    with pytest.raises(DateError, match="year the user didn't say"):
        dates.period("2026-12-05", SAID)
    assert dates.period("2026-12-05", TRUSTED) == (D(2026, 12, 5), D(2026, 12, 5))
    assert dates.month("2026-12-05", TRUSTED) == D(2026, 12, 1)
    with pytest.raises(DateError, match="Can't read"):
        dates.period("recently", SAID)
    said_2025 = Said(NOW, frozenset({2025}))
    assert dates.period("2025", said_2025) == (D(2025, 1, 1), D(2025, 12, 31))
    assert dates.period("2025-11-01 to 2025-11-30", said_2025) == (D(2025, 11, 1), D(2025, 11, 30))


def test_periods_at_the_edges_of_the_calendar() -> None:
    # Monday the 1st: the week and the month have just begun.
    first = on(2027, 2, 1)
    assert dates.period("this week", first) == (D(2027, 2, 1), D(2027, 2, 1))
    assert dates.period("last week", first) == (D(2027, 1, 25), D(2027, 1, 31))
    assert dates.period("this month", first) == (D(2027, 2, 1), D(2027, 2, 1))
    assert dates.period("last month", first) == (D(2027, 1, 1), D(2027, 1, 31))
    assert dates.period("last weekend", first) == (D(2027, 1, 30), D(2027, 1, 31))
    # Asked before Saturday, "this weekend" is the one just gone: a lookup
    # has nothing to find in the one to come.
    assert dates.period("this weekend", first) == (D(2027, 1, 30), D(2027, 1, 31))
    assert dates.period("between 5 and 10", on(2026, 12, 3)) == (D(2026, 11, 5), D(2026, 11, 10))
    assert dates.period("last month to yesterday", on(2026, 12, 1)) == (
        D(2026, 11, 1),
        D(2026, 11, 30),
    )
    # New Year's Day: last month and last year are in the year before.
    new_year = on(2027, 1, 1)
    assert dates.period("last month", new_year) == (D(2026, 12, 1), D(2026, 12, 31))
    assert dates.period("last year", new_year) == (D(2026, 1, 1), D(2026, 12, 31))
    assert dates.period("december", new_year) == (D(2026, 12, 1), D(2026, 12, 31))
    # A leap February, whole and in progress.
    assert dates.period("february", on(2028, 3, 5)) == (D(2028, 2, 1), D(2028, 2, 29))
    assert dates.period("last 1 month", on(2028, 3, 31)) == (D(2028, 3, 1), D(2028, 3, 31))


def test_the_same_words_at_midnight_in_two_timezones() -> None:
    """00:30 on the 1st in India is still the 31st in UTC. "This month" is
    the user's month."""
    instant = datetime(2027, 1, 1, 0, 30, tzinfo=INDIA)
    in_india = Said(instant, frozenset())
    in_utc = Said(instant.astimezone(ZoneInfo("UTC")), frozenset())
    assert dates.period("this month", in_india) == (D(2027, 1, 1), D(2027, 1, 1))
    assert dates.period("this month", in_utc) == (D(2026, 12, 1), D(2026, 12, 31))
    assert dates.day("yesterday", in_india, "back") == D(2026, 12, 31)
    assert dates.day("yesterday", in_utc, "back") == D(2026, 12, 30)


# ---------------------------------------------------------------------------
# Moments
# ---------------------------------------------------------------------------


def at(year: int, month: int, day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=INDIA)


@pytest.mark.parametrize(
    ("words", "when"),
    [
        ("today", NOW),
        ("now", NOW),
        ("yesterday", at(2026, 12, 11, 12)),  # no time: midday on that day
        ("last friday", at(2026, 12, 11, 12)),
        ("3 nov", at(2026, 11, 3, 12)),
        ("yesterday at 8:30 pm", at(2026, 12, 11, 20, 30)),
        ("8pm yesterday", at(2026, 12, 11, 20)),
        ("last friday 14:15", at(2026, 12, 11, 14, 15)),
        ("7:45 am", at(2026, 12, 12, 7, 45)),
        # A time alone that hasn't come yet today was yesterday's.
        ("at noon", at(2026, 12, 11, 12)),
        ("11pm", at(2026, 12, 11, 23)),
        # A part of the day still to come, with no hour, is now.
        ("evening", NOW),
        ("tonight", NOW),
        # Two time words: the part of the day only settles am or pm.
        ("last night 11pm", at(2026, 12, 11, 23)),
        ("8am this morning", at(2026, 12, 12, 8)),
        ("yesterday evening 7pm", at(2026, 12, 11, 19)),
        ("yesterday evening 7:30", at(2026, 12, 11, 19, 30)),
        # A day, a bare hour and a part of the day, in any order.
        ("yesterday at 8 in the evening", at(2026, 12, 11, 20)),
        ("last night at 11", at(2026, 12, 11, 23)),
        ("yesterday 10 in the morning", at(2026, 12, 11, 10)),
        ("last friday evening 7", at(2026, 12, 11, 19)),
        ("last evening", at(2026, 12, 11, 19)),
        ("yesterday late night", at(2026, 12, 11, 21)),
        ("the 5th of this month at 8pm", at(2026, 12, 5, 20)),
        ("today 11pm", at(2026, 12, 12, 23)),
        # An hour with a part of the day is an hour, not a day of the month.
        ("7 this morning", at(2026, 12, 12, 7)),
        ("8 in the evening", at(2026, 12, 11, 20)),
        ("11 at night", at(2026, 12, 11, 23)),
        ("12 at night", at(2026, 12, 12, 0)),
        ("8.30pm yesterday", at(2026, 12, 11, 20, 30)),
        ("this morning", at(2026, 12, 12, 9)),
        ("yesterday evening", at(2026, 12, 11, 19)),
        ("last night", at(2026, 12, 11, 21)),
        ("2 hours ago", at(2026, 12, 12, 8)),
        ("an hour ago", at(2026, 12, 12, 9)),
        ("30 minutes ago", at(2026, 12, 12, 9, 30)),
        ("the 5th", at(2026, 12, 5, 12)),
        ("2026-12-11T20:30:00", at(2026, 12, 11, 20, 30)),
    ],
)
def test_a_moment_from_the_users_words(words: str, when: datetime) -> None:
    assert dates.moment(words, SAID) == when


def test_a_moment_with_an_offset_keeps_its_instant() -> None:
    """Code that already knows the instant (a receipt, a call) passes it
    whole; it isn't re-read as the user's clock."""
    assert dates.moment("2026-12-11T15:00:00+00:00", TRUSTED) == at(2026, 12, 11, 20, 30)
    assert dates.moment("2026-12-11T15:00:00Z", TRUSTED) == at(2026, 12, 11, 20, 30)
    with pytest.raises(DateError, match="year the user didn't say"):
        dates.moment("2026-06-11T15:00:00+00:00", SAID)
    with pytest.raises(DateError):
        dates.moment("2026-06-11T25:00:00", TRUSTED)
    with pytest.raises(DateError, match="is a month"):
        dates.moment("in june", SAID)


def test_a_part_of_the_day_is_never_put_on_yesterday() -> None:
    """ "Coffee this morning", said at 8:30, was dated the day before."""
    early = Said(datetime(2026, 12, 12, 8, 30, tzinfo=INDIA), frozenset())
    assert dates.moment("this morning", early) == early.now
    six = Said(datetime(2026, 12, 12, 18, 0, tzinfo=INDIA), frozenset())
    assert dates.moment("this afternoon", six) == at(2026, 12, 12, 15)
    assert dates.moment("this evening", six) == six.now
    assert dates.moment("tonight", six) == six.now


def test_a_bare_day_that_is_today_with_a_time_still_to_come_is_the_one_before() -> None:
    """ "Dinner 800, sunday 8pm", said on Sunday afternoon, was last Sunday."""
    sunday = Said(datetime(2026, 12, 13, 15, 0, tzinfo=INDIA), frozenset())
    assert dates.moment("sunday 8pm", sunday) == at(2026, 12, 6, 20)
    assert dates.moment("the 13th 8pm", sunday) == at(2026, 11, 13, 20)
    assert dates.moment("sunday 2pm", sunday) == at(2026, 12, 13, 14)
    assert dates.moment("today 8pm", sunday) == at(2026, 12, 13, 20)


def test_only_the_exact_dates_code_resolved_before_are_taken_back() -> None:
    """A draft's own date may be passed back; its year alone opens nothing."""
    drafted = Said(NOW, frozenset(), frozenset({"2027-01-01", "2027-01"}))
    assert dates.month("2027-01", drafted) == D(2027, 1, 1)
    assert dates.day("2027-01-01", drafted, "forward") == D(2027, 1, 1)
    for other in ("2027-02", "2027-01-02", "january 2027"):
        with pytest.raises(dates.YearNotSaidError):
            dates.month(other, drafted)


@pytest.mark.parametrize(
    "words",
    [
        # Two days joined by "and" are two days, not the stretch between.
        "monday and thursday",
        "today and last friday",
        "this month and last month",
        # The 5 is a count, not the 5th.
        "5 to 10 days ago",
        "between 5 and 10 days ago",
        "2 to 3 weeks ago",
        # A count is said, never assumed.
        "days ago",
        "week back",
    ],
)
def test_periods_that_are_refused_rather_than_guessed(words: str) -> None:
    with pytest.raises(DateError):
        dates.period(words, SAID)


def test_the_past_week_runs_up_to_today() -> None:
    """ "In the past week" is the last seven days, not last calendar week."""
    assert dates.period("in the past week", SAID) == (D(2026, 12, 6), D(2026, 12, 12))
    assert dates.period("past week", SAID) == dates.period("past 1 week", SAID)
    assert dates.period("past month", SAID) == (D(2026, 11, 13), D(2026, 12, 12))
    assert dates.period("past year", SAID) == (D(2025, 12, 13), D(2026, 12, 12))
    assert dates.period("last week", SAID) == (D(2026, 11, 30), D(2026, 12, 6))


@pytest.mark.parametrize(
    "words", ["tomorrow", "tomorrow morning", "tomorrow 8pm", "in 3 days 8pm", "next friday"]
)
def test_what_has_not_happened_yet_is_refused_not_moved(words: str) -> None:
    """ "Tomorrow 8pm" was saved on today."""
    with pytest.raises(DateError, match="hasn't happened yet"):
        dates.moment(words, SAID)


def test_counting_cannot_name_a_far_year() -> None:
    for words in ("999 weeks ago", "5 years ago", "36 months ago"):
        with pytest.raises(dates.YearNotSaidError):
            dates.day(words, SAID, "back")
    assert dates.day("400 days ago", SAID, "back") == D(2025, 11, 7)  # the year before: in reach
    assert dates.day("5 years ago", Said(NOW, frozenset({2021})), "back") == D(2021, 12, 12)


def test_today_said_with_a_part_of_the_day_stays_today() -> None:
    """ "This evening 8pm", said in the afternoon, was saved on yesterday."""
    then = Said(datetime(2026, 12, 13, 15, 0, tzinfo=INDIA), frozenset())
    for words, when in (
        ("this evening 8pm", at(2026, 12, 13, 20)),
        ("8 this evening", at(2026, 12, 13, 20)),
        ("this afternoon at 5", at(2026, 12, 13, 17)),
        ("aj 8pm", at(2026, 12, 13, 20)),
        ("tonight 8pm", at(2026, 12, 13, 20)),
        ("7 this morning", at(2026, 12, 13, 7)),
    ):
        assert dates.moment(words, then) == when, words


def test_range_ends_keep_their_own_meaning() -> None:
    for words, start, end in (
        # Inside a stretch still running; after one that is over.
        ("this month till the 10th", D(2026, 12, 1), D(2026, 12, 10)),
        ("december to the 10th", D(2026, 12, 1), D(2026, 12, 10)),
        ("this week to the 10th", D(2026, 12, 7), D(2026, 12, 10)),
        ("last month to the 15th", D(2026, 11, 1), D(2026, 12, 15)),
        # A count of months is the exact day, like weeks and years.
        ("since a month ago", D(2026, 11, 12), D(2026, 12, 12)),
        ("from 3 months ago to today", D(2026, 9, 12), D(2026, 12, 12)),
        ("since 3 weeks ago", D(2026, 11, 21), D(2026, 12, 12)),
        # Words measured from today are swapped, not moved.
        ("kal to parso", D(2026, 12, 10), D(2026, 12, 11)),
        ("tomorrow to today", D(2026, 12, 12), D(2026, 12, 13)),
    ):
        assert dates.period(words, SAID) == (start, end), words
    # Standing alone, "2 months ago" is still that month.
    assert dates.period("2 months ago", SAID) == (D(2026, 10, 1), D(2026, 10, 31))
    with pytest.raises(DateError):
        dates.period("20 dec to next month", SAID)


def test_a_year_said_once_at_the_end_of_a_range_is_both_ends_year() -> None:
    """ "June to august 2025" came back as August 2025 to June 2026."""
    said = Said(NOW, frozenset({2025}))
    assert dates.period("june to august 2025", said) == (D(2025, 6, 1), D(2025, 8, 31))
    assert dates.period("1 nov to 15 nov 2025", said) == (D(2025, 11, 1), D(2025, 11, 15))
    assert dates.period("between 1 nov and 15 nov 2025", said) == (D(2025, 11, 1), D(2025, 11, 15))
    assert dates.period("1 to 15 nov 2025", said) == (D(2025, 11, 1), D(2025, 11, 15))
    later = Said(datetime(2027, 1, 20, 10, 0, tzinfo=INDIA), frozenset({2026}))
    assert dates.period("1 jan to 31 jan 2026", later) == (D(2026, 1, 1), D(2026, 1, 31))
    # Two dates fixed on the calendar are never swapped into a long range.
    with pytest.raises(DateError):
        dates.period("august 2025 to june 2025", said)


def test_more_ends_that_keep_their_meaning() -> None:
    # A bare first day is the latest one before the end of the stretch.
    assert dates.period("1 to last week", SAID) == (D(2026, 12, 1), D(2026, 12, 6))
    assert dates.period("1 to november", SAID) == (D(2026, 11, 1), D(2026, 11, 30))
    # "Till a month ago" ends where "since a month ago" starts.
    assert dates.open_period("till a month ago", SAID) == (None, D(2026, 11, 12))
    assert dates.open_period("before 2 months ago", SAID) == (None, D(2026, 10, 11))
    # A month that looks back is not a start to come.
    for gone in ("last month", "last december", "last june"):
        for starts in (None, "named", "all"):
            with pytest.raises(DateError, match="already gone"):
                dates.day(gone, SAID, "forward", month_ok=True, starts=starts)  # type: ignore[arg-type]


def test_the_twelfth_at_noon_is_the_twelfth() -> None:
    then = Said(datetime(2026, 12, 13, 15, 0, tzinfo=INDIA), frozenset())
    for words in ("the 12th at noon", "12th noon", "on the 12th, noon", "noon on the 12th"):
        assert dates.moment(words, then) == at(2026, 12, 12, 12), words
    assert dates.moment("on the 12th at midnight", then) == at(2026, 12, 12, 0)
    assert dates.moment("12 noon", then) == at(2026, 12, 13, 12)
    assert dates.moment("yesterday 12 noon", then) == at(2026, 12, 12, 12)


def test_a_qualifier_said_once_at_the_end_of_a_range_is_both_ends() -> None:
    """ "Monday to friday last week" came back as last Friday to this Monday."""
    wednesday = on(2026, 12, 9)
    assert dates.period("monday to friday last week", wednesday) == (
        D(2026, 11, 30),
        D(2026, 12, 4),
    )
    assert dates.period("monday to friday last week", on(2026, 12, 14)) == (
        D(2026, 12, 7),
        D(2026, 12, 11),
    )
    said = Said(NOW, dates.years_in(["how was last year"], NOW.date()))
    assert dates.period("june to august last year", said) == (D(2025, 6, 1), D(2025, 8, 31))
    assert dates.period("1 nov to 15 nov last year", said) == (D(2025, 11, 1), D(2025, 11, 15))
    # Two weekdays out of order are refused, not swapped.
    with pytest.raises(DateError):
        dates.period("last monday to last friday", wednesday)
    # A weekday range asked on its first day is last week's.
    assert dates.period("monday to friday", on(2026, 12, 14)) == (D(2026, 12, 7), D(2026, 12, 11))
    assert dates.period("monday to friday", SAID) == (D(2026, 12, 7), D(2026, 12, 11))


def test_ranges_that_stay_in_the_month_they_name() -> None:
    # November has no 31st: refused, not run on into December.
    for words in ("nov 1 to 31", "1 nov to 31st", "between nov 1 and 31", "feb 1 to 29"):
        with pytest.raises(DateError):
            dates.period(words, SAID)
    assert dates.period("nov 1 to 30", SAID) == (D(2026, 11, 1), D(2026, 11, 30))
    assert dates.period("15 nov to end of month", SAID) == (D(2026, 11, 15), D(2026, 11, 30))
    assert dates.period("15 nov to month end", SAID) == (D(2026, 11, 15), D(2026, 11, 30))
    # More than a year, from a month to the same month: refused.
    for words in ("last december to december", "last december to this december"):
        with pytest.raises(DateError):
            dates.period(words, SAID)
    # Across a month end with a bare first day: the one just gone.
    assert dates.period("25 to 2 jan", on(2026, 12, 30)) == (D(2026, 12, 25), D(2027, 1, 2))
    assert dates.period("25 to 2 jan", SAID) == (D(2025, 12, 25), D(2026, 1, 2))


def test_a_month_just_gone_is_not_next_years_start() -> None:
    """ "Gym every month since november", said in December, was drafted to
    start in November of next year."""
    for words in ("november", "28 nov", "october"):
        with pytest.raises(DateError, match="just gone"):
            dates.day(words, SAID, "forward", month_ok=True, starts="named")
    assert dates.day("january", SAID, "forward", month_ok=True, starts="named") == D(2027, 1, 1)
    assert dates.day("june", SAID, "forward", month_ok=True, starts="named") == D(2027, 6, 1)
    assert dates.day("28 nov 2027", Said(NOW, frozenset({2027})), "forward") == D(2027, 11, 28)


def test_a_year_the_user_typed_is_theirs() -> None:
    """ "What about 2024?" was refused on every retry."""
    for line, year in (
        ("spending for 2025", 2025),
        ("what about 2024?", 2024),
        ("show me 2025", 2025),
        ("compare 2024 vs 2025", 2025),
    ):
        assert year in dates.years_in([line], NOW.date()), line
    assert dates.years_in(["from 2024 to 2025"], NOW.date()) == {2024, 2025}
    with pytest.raises(dates.YearNotSaidError, match="ask them to say it"):
        dates.period("2024", SAID)


def test_a_range_mostly_still_to_come_is_asked_about() -> None:
    """ "January to december", asked on 3 January, came back as this year's,
    with three days in it."""
    for now, words in (
        (on(2027, 1, 3), "january to december"),
        (on(2027, 4, 5), "april to march"),
        (on(2027, 2, 10), "jan to june"),
    ):
        with pytest.raises(DateError, match="mostly still to come"):
            dates.period(words, now)
    # Close to today, a range in progress is this one.
    assert dates.period("november to january", SAID) == (D(2026, 11, 1), D(2027, 1, 31))
    assert dates.period("1 dec to 31 dec", SAID) == (D(2026, 12, 1), D(2026, 12, 31))


def test_only_ends_measured_from_today_are_swapped() -> None:
    monday = on(2026, 12, 14)
    assert dates.period("monday to yesterday", monday) == (D(2026, 12, 7), D(2026, 12, 13))
    assert dates.period("friday to yesterday", on(2026, 12, 18)) == (
        D(2026, 12, 11),
        D(2026, 12, 17),
    )
    assert dates.period("today to yesterday", monday) == (D(2026, 12, 13), D(2026, 12, 14))
    # Two bare days are within a month of each other, or refused.
    for now, words in ((on(2026, 12, 5), "16 to 31"), (on(2027, 5, 3), "15 to 31")):
        with pytest.raises(DateError):
            dates.period(words, now)
    with pytest.raises(DateError, match="has no day 31"):
        dates.period("this month till the 31st", on(2026, 11, 12))
    with pytest.raises(DateError, match="has no day 31"):
        dates.day("the 31st", on(2026, 11, 13), "forward")
    assert dates.day("the 31st", on(2026, 11, 5), "back") == D(2026, 10, 31)


def test_a_part_of_the_day_on_a_named_day_that_is_today() -> None:
    """ "Sunday night", said on Sunday afternoon, is last Sunday's, as
    "sunday 8pm" is."""
    sunday = Said(datetime(2026, 12, 13, 15, 0, tzinfo=INDIA), frozenset())
    assert dates.moment("sunday night", sunday) == at(2026, 12, 6, 21)
    assert dates.moment("sunday 8pm", sunday) == at(2026, 12, 6, 20)
    assert dates.moment("sunday morning", sunday) == at(2026, 12, 13, 9)  # already begun
    assert dates.moment("tonight", sunday) == sunday.now  # today, said outright


def test_a_month_is_a_name_not_a_number() -> None:
    for words in ("11", "6", "06", "1"):
        with pytest.raises(DateError, match="not a month"):
            dates.month(words, SAID)


def test_a_date_and_time_from_the_model_is_checked_as_written() -> None:
    """An offset must not move a refused date onto an allowed one, and
    what happened can't be still to come."""
    now = Said(datetime(2026, 12, 13, 15, 0, tzinfo=INDIA), frozenset())
    with pytest.raises(dates.YearNotSaidError):
        dates.moment("2026-12-11T20:00:00Z", now)  # 12 Dec 01:30 in India
    with pytest.raises(DateError, match="hasn't happened yet"):
        dates.moment("2026-12-13T23:59:00", now)
    assert dates.moment("2026-12-13T09:00:00", now) == at(2026, 12, 13, 9)
    # Code we trust may pass any moment.
    assert dates.moment("2026-12-13T23:59:00", Said(now.now)) == at(2026, 12, 13, 23, 59)


def test_tonight_after_midnight_is_this_morning() -> None:
    late = Said(datetime(2026, 12, 13, 2, 0, tzinfo=INDIA), frozenset())
    for words in ("tonight at 1", "1 am tonight", "tonight 12:30"):
        assert dates.moment(words, late) <= late.now, words
    assert dates.moment("tonight at 1", late) == at(2026, 12, 13, 1)
    assert dates.moment("last night at 1", late) == at(2026, 12, 13, 1)


def test_the_count_of_days_ago_is_not_an_hour() -> None:
    then = Said(datetime(2026, 12, 13, 15, 0, tzinfo=INDIA), frozenset())
    assert dates.moment("evening 2 days ago", then) == at(2026, 12, 11, 19)
    assert dates.moment("in the evening 2 days ago", then) == at(2026, 12, 11, 19)
    assert dates.moment("morning 3 days ago", then) == at(2026, 12, 10, 9)


def test_a_range_does_not_depend_on_the_day_it_is_asked() -> None:
    for asked_on in (on(2026, 12, 12), on(2026, 12, 20)):
        assert dates.period("1st nov to 15th", asked_on) == (D(2026, 11, 1), D(2026, 11, 15))


def test_a_period_with_only_an_end() -> None:
    assert dates.open_period("till 5 nov", SAID) == (None, D(2026, 11, 5))
    assert dates.open_period("before november", SAID) == (None, D(2026, 10, 31))
    assert dates.open_period("until last month", SAID) == (None, D(2026, 11, 30))
    assert dates.open_period("up to yesterday", SAID) == (None, D(2026, 12, 11))
    assert dates.open_period("this month", SAID) == (D(2026, 12, 1), D(2026, 12, 12))
    # A date later this month or year is this year's, not last year's.
    assert dates.open_period("till 31 dec", SAID) == (None, D(2026, 12, 31))
    assert dates.open_period("until 20 dec", SAID) == (None, D(2026, 12, 20))
    assert dates.open_period("till the 20th", SAID) == (None, D(2026, 12, 20))
    with pytest.raises(DateError):
        dates.open_period("till whenever", SAID)


def test_a_day_standing_for_a_spreads_month_stays_near_the_purchase() -> None:
    """ "Spread over 6 months from 1 jan", bought in December: the January
    after it, as "from january" gives."""
    assert dates.month("1 jan", SAID, near=D(2026, 12, 11)) == D(2027, 1, 1)
    assert dates.month("jan 1", SAID, near=D(2026, 2, 10)) == D(2026, 1, 1)
    assert dates.month("15 june", SAID, near=D(2026, 12, 11)) == D(2026, 6, 1)
    # Words measured from today stay measured from today.
    assert dates.month("today", SAID, near=D(2026, 11, 5)) == D(2026, 12, 1)
    assert dates.month("next month", SAID, near=D(2026, 11, 5)) == D(2027, 1, 1)


def test_a_year_that_was_not_said_is_its_own_error() -> None:
    with pytest.raises(dates.YearNotSaidError):
        dates.day("2026-12-20", SAID, "forward")
    assert issubclass(dates.YearNotSaidError, DateError)


def test_a_day_and_month_typed_with_a_dot_is_not_a_time() -> None:
    """ "3.11" is as likely 3 November as eleven past three: it is refused,
    not saved as a time today."""
    with pytest.raises(DateError, match="Can't read"):
        dates.moment("3.11", SAID)
    with pytest.raises(DateError, match="Can't read"):
        dates.moment("20.12", SAID)


def test_something_that_starts_may_count_this_month_from_its_first_day() -> None:
    """Set up on the 12th, "a budget from 1 december" is this December's,
    not next year's."""
    with pytest.raises(DateError, match="just gone"):
        dates.day("1 dec", SAID, "forward")
    assert dates.day("1 dec", SAID, "forward", starts="named") == D(2026, 12, 1)
    assert dates.day("december", SAID, "forward", month_ok=True, starts="named") == D(2026, 12, 1)
    assert dates.day("january", SAID, "forward", month_ok=True, starts="named") == D(2027, 1, 1)
    # A bare day stays the next one for a rule, and is this month's for a budget.
    assert dates.day("the 5th", SAID, "forward", starts="named") == D(2027, 1, 5)
    assert dates.day("the 5th", SAID, "forward", starts="all") == D(2026, 12, 5)
    assert dates.day("the 1st", SAID, "forward", starts="all") == D(2026, 12, 1)
    assert dates.day("the 20th", SAID, "forward", starts="all") == D(2026, 12, 20)


def test_a_year_named_in_words_is_still_the_users_to_name() -> None:
    """ "June next year" for the user's "june" is the model picking a year,
    just as "2027-06" is."""
    for worked_out in (
        "june next year",
        "june last year",
        "1 june next year",
        "march 5 last year",
    ):
        with pytest.raises(dates.YearNotSaidError):
            dates.month(worked_out, SAID)
    theirs = Said(NOW, dates.years_in(["it was last year, and again next year"], NOW.date()))
    assert dates.month("june last year", theirs) == D(2025, 6, 1)
    assert dates.month("march next year", theirs) == D(2027, 3, 1)
    assert dates.day("5 march last year", theirs, "back") == D(2025, 3, 5)
    assert dates.day("march 5 next year", theirs, "forward") == D(2027, 3, 5)


@pytest.mark.parametrize("words", ["the day before", "a day earlier", "two days later"])
def test_words_measured_from_another_date_are_refused(words: str) -> None:
    """ "Rent on the 5th and electricity the day before": not yesterday."""
    with pytest.raises(DateError, match="Can't read"):
        dates.day(words, SAID, "back")
    with pytest.raises(DateError, match="Can't read"):
        dates.period("the week before", SAID)


def test_hours_of_the_night() -> None:
    """At night, 12 and 1 to 5 are after midnight, on the morning after
    the evening that "last night" names."""
    then = Said(datetime(2026, 12, 5, 15, 0, tzinfo=INDIA), frozenset())
    for words, when in (
        ("last night at 1", at(2026, 12, 5, 1)),
        ("1 at night", at(2026, 12, 5, 1)),
        ("last night 12:30", at(2026, 12, 5, 0, 30)),
        ("last night at midnight", at(2026, 12, 5, 0)),
        ("last night 1am", at(2026, 12, 5, 1)),
        ("last night at 11", at(2026, 12, 4, 23)),
        ("last night 9:15", at(2026, 12, 4, 21, 15)),
        ("12 noon", at(2026, 12, 5, 12)),
        ("12 midnight", at(2026, 12, 5, 0)),
        ("yesterday 12 noon", at(2026, 12, 4, 12)),
    ):
        assert dates.moment(words, then) == when, words


def test_a_number_said_as_a_day_is_not_an_hour() -> None:
    for words, when in (
        ("the 5th evening", at(2026, 12, 5, 19)),
        ("evening of the 5th", at(2026, 12, 5, 19)),
        ("on the 2nd in the morning", at(2026, 12, 2, 9)),
        ("nov 5 evening", at(2026, 11, 5, 19)),
        ("december 2nd night", at(2026, 12, 2, 21)),
        ("5 in the evening", at(2026, 12, 11, 17)),  # no "th", no month: an hour
    ):
        assert dates.moment(words, SAID) == when, words


def test_last_year_is_a_year_the_user_named() -> None:
    assert dates.years_in(["i bought it on 5 March LAST year"], D(2026, 12, 12)) == {2025}
    assert dates.years_in(["this year and next year"], D(2026, 12, 12)) == {2026, 2027}
    assert dates.years_in(["last year"]) == frozenset()
    said = Said(NOW, dates.years_in(["on 5 march last year"], NOW.date()))
    assert dates.day("5 march 2025", said, "back") == D(2025, 3, 5)
    assert dates.moment("2025-03-05", said) == at(2025, 3, 5, 12)


@pytest.mark.parametrize(
    ("line", "phrases"),
    [
        ("what did i spend two weeks ago", {"two weeks ago": (D(2026, 11, 28), D(2026, 11, 28))}),
        (
            "What did I spend the day before yesterday?",
            {"day before yesterday": (D(2026, 12, 10), D(2026, 12, 10))},
        ),
        (
            "compare this month with last month",
            {
                "this month": (D(2026, 12, 1), D(2026, 12, 12)),
                "last month": (D(2026, 11, 1), D(2026, 11, 30)),
            },
        ),
        (
            "show my spending from 1 to 15 november",
            {"from 1 to 15 november": (D(2026, 11, 1), D(2026, 11, 15))},
        ),
        ("kal 200 ka petrol dala", {"kal": (D(2026, 12, 11), D(2026, 12, 11))}),
        (
            "i bought a laptop for 60000 on 3 march 2025",
            {"3 march 2025": (D(2025, 3, 3), D(2025, 3, 3))},
        ),
        ("from 5 nov i was away", {"from 5 nov": (D(2026, 11, 5), D(2026, 12, 12))}),
        ("everything till yesterday", {"till yesterday": (None, D(2026, 12, 11))}),
        # "In" and "for" end a phrase: the number before them is an amount.
        ("did i pay 15 in october for spotify", {"october": (D(2026, 10, 1), D(2026, 10, 31))}),
        ("what will i owe in 3 days", {"in 3 days": (D(2026, 12, 15), D(2026, 12, 15))}),
        # Two periods joined by "and" are two periods.
        (
            "compare this month and last month",
            {
                "this month": (D(2026, 12, 1), D(2026, 12, 12)),
                "last month": (D(2026, 11, 1), D(2026, 11, 30)),
            },
        ),
        (
            "between 1 and 15 november",
            {"between 1 and 15 november": (D(2026, 11, 1), D(2026, 11, 15))},
        ),
        # An amount just before the phrase is not part of it; a count is.
        (
            "add chai 20 day before yesterday",
            {"day before yesterday": (D(2026, 12, 10), D(2026, 12, 10))},
        ),
        (
            "lunch 200 day before yesterday",
            {"day before yesterday": (D(2026, 12, 10), D(2026, 12, 10))},
        ),
        ("paid 300 for it 3 days ago", {"3 days ago": (D(2026, 12, 9), D(2026, 12, 9))}),
        # A number no calendar has is skipped, never an error.
        ("why does food show 0 in december?", {"december": (D(2026, 12, 1), D(2026, 12, 12))}),
        # Numbers joined by a range word are amounts, not days.
        ("haan, 20 and 15 ki do chai", {}),
        ("yes, got 500 from 5 friends", {}),
        # Ordinary words and amounts are not dates.
        ("may i know what i sat on, and add 2 coffees for 300", {}),
        ("paid 2138 for the bike and 12 for tea", {}),
        ("", {}),
    ],
)
def test_the_date_phrases_in_what_the_user_wrote(line: str, phrases: dict) -> None:
    assert dict(dates.phrases_in(line, SAID)) == phrases


def test_a_date_is_said_back_with_its_weekday() -> None:
    assert dates.spoken(D(2026, 12, 12)) == "Sat 12 Dec 2026"
    assert dates.spoken(D(2027, 1, 5)) == "Tue 5 Jan 2027"
