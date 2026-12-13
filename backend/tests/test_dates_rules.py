"""Rules the date resolver keeps for any words, checked over every
combination of a few hundred phrases at awkward moments (after midnight,
month ends, New Year, a leap day). Examples find the cases someone thought
of; these find the ones nobody did.

The rules:

* nothing but a ``DateError`` is ever raised;
* something that happened is never still to come;
* something that starts is never already past;
* a period never ends before it starts, and never starts after today.
"""

from __future__ import annotations

import contextlib
import itertools
import random
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.agent import dates
from app.agent.dates import DateError, Said

INDIA = ZoneInfo("Asia/Kolkata")
NOWS = [
    datetime(2026, 12, 13, 2, 0, tzinfo=INDIA),  # a Sunday, two hours after midnight
    datetime(2026, 12, 13, 15, 0, tzinfo=INDIA),
    datetime(2026, 12, 12, 10, 0, tzinfo=INDIA),  # a Saturday
    datetime(2026, 12, 5, 23, 30, tzinfo=INDIA),
    datetime(2026, 12, 31, 18, 0, tzinfo=INDIA),
    datetime(2027, 1, 1, 0, 30, tzinfo=INDIA),  # New Year, just past midnight
    datetime(2027, 3, 1, 9, 0, tzinfo=INDIA),  # the day after a 28-day February
    datetime(2028, 2, 29, 12, 0, tzinfo=INDIA),  # a leap day
    datetime(2026, 11, 30, 7, 45, tzinfo=INDIA),  # a Monday, the last of a 30-day month
]

# Days that have already come, as people say them.
PAST_DAYS = [
    "",
    "yesterday",
    "day before yesterday",
    "last night",
    "last evening",
    "2 days ago",
    "a week ago",
    "3 weeks ago",
    "a month ago",
    "last friday",
    "last sunday",
    "friday",
    "saturday",
    "sunday",
    "monday",
    "this monday",
    "this sunday",
    "friday last week",
    "the 1st",
    "the 5th",
    "the 13th",
    "the 30th",
    "the 31st",
    "5 dec",
    "13 dec",
    "31 dec",
    "1 jan",
    "29 feb",
    "nov 5",
    "5th of last month",
    "end of last month",
    "kal",
    "parso",
]
# Days to come, or today.
COMING_DAYS = [
    "today",
    "tomorrow",
    "day after tomorrow",
    "in 3 days",
    "in 2 weeks",
    "friday",
    "sunday",
    "next friday",
    "next monday",
    "this monday",
    "this friday",
    "the 1st",
    "the 5th",
    "the 13th",
    "the 31st",
    "5 dec",
    "1 jan",
    "29 feb",
    "next month",
    "december",
    "january",
    "this january",
    "this december",
    "start of next month",
    "end of the month",
    "kal",
    "parso",
    # Words that look back: refused, never a start in the past.
    "last month",
    "last december",
    "yesterday",
    "friday this week",
    "5th of this month",
]


# Today, said outright: a time later today is then taken as said.
TODAY = ["today", "tonight", "this morning", "this afternoon", "this evening"]
TIMES = [
    "",
    "8pm",
    "8 pm",
    "8:30 pm",
    "11:30",
    "23:10",
    "1am",
    "12:30 am",
    "at 1",
    "at 5",
    "at 11",
    "at 12",
    "noon",
    "12 noon",
    "midnight",
    "12 midnight",
    "morning",
    "afternoon",
    "evening",
    "night",
    "8 in the evening",
    "5 in the evening",
    "11 at night",
    "1 at night",
    "12 at night",
    "7 in the morning",
    "late night",
]


def _joined(day: str, clock: str) -> list[str]:
    if not day or not clock:
        return [day or clock] if (day or clock) else []
    return [f"{day} {clock}", f"{clock} {day}", f"{day} at {clock.removeprefix('at ')}"]


@pytest.mark.parametrize("now", NOWS, ids=lambda n: f"{n:%a-%d-%b-%Y-%H%M}")
def test_something_that_happened_is_never_still_to_come(now: datetime) -> None:
    said = Said(now, frozenset())
    ahead = []
    # Days to come are refused, never quietly moved: "tomorrow 8pm" is not
    # an expense, and must not be saved on today.
    days = PAST_DAYS + [d for d in COMING_DAYS if d != "today"]
    for day, clock in itertools.product(days, TIMES):
        for words in _joined(day, clock):
            try:
                found = dates.moment(words, said)
            except DateError:
                continue  # refused: the model is told, and nothing is saved
            assert found.tzinfo is not None, words
            if found > now:
                ahead.append((words, f"{found:%a %d %b %Y %H:%M}"))
            assert found > now - timedelta(days=366 * 9), words
    assert not ahead, f"{len(ahead)} still to come, e.g. {ahead[:8]}"


@pytest.mark.parametrize("now", NOWS, ids=lambda n: f"{n:%a-%d-%b-%Y-%H%M}")
def test_today_said_outright_stays_today(now: datetime) -> None:
    said = Said(now, frozenset())
    for day, clock in itertools.product(TODAY, TIMES):
        for words in _joined(day, clock):
            try:
                found = dates.moment(words, said)
            except DateError:
                continue
            assert found.date() == now.date(), (words, found)


@pytest.mark.parametrize("now", NOWS, ids=lambda n: f"{n:%a-%d-%b-%Y-%H%M}")
def test_a_day_follows_the_way_its_field_looks(now: datetime) -> None:
    said = Said(now, frozenset())
    today, month_start = now.date(), now.date().replace(day=1)
    for words in PAST_DAYS:
        if not words or words in ("last night", "last evening"):
            continue
        try:
            assert dates.day(words, said, "back") <= today, words
        except DateError:
            continue
    for words in COMING_DAYS:
        try:
            assert dates.day(words, said, "forward", month_ok=True) >= today, words
            # A budget or a rule may count this month from its first day.
            for starts in ("named", "all"):
                found = dates.day(words, said, "forward", month_ok=True, starts=starts)  # type: ignore[arg-type]
                assert found >= month_start, (words, starts)
        except DateError:
            continue


WHOLE = [
    "today",
    "yesterday",
    "this week",
    "last week",
    "this weekend",
    "last weekend",
    "this month",
    "last month",
    "this year",
    "last year",
    "last 7 days",
    "last 2 weeks",
    "last 3 months",
    "june",
    "december",
    "january",
    "last december",
    "friday",
    "last friday",
    "the 5th",
    "5 dec",
    "3 nov",
    "2 days ago",
    "a week ago",
    "1 jan",
    "previous day",
]
ENDS = [
    "1",
    "5",
    "15",
    "25",
    "31",
    "the 15th",
    "1 nov",
    "15 nov",
    "20 dec",
    "31 dec",
    "3 jan",
    "29 feb",
    "june",
    "august",
    "november",
    "december",
    "january",
    "last month",
    "this month",
    "last week",
    "last year",
    "yesterday",
    "today",
    "day before yesterday",
    "3 days ago",
    "10 days ago",
    "last friday",
    "monday",
    "kal",
    "parso",
    "tomorrow",
    "a month ago",
    "3 months ago",
    "this week",
    "this year",
    "next month",
]
# Ends fixed on the calendar: a range that starts on one is never long.
NAMED = {"1 nov", "15 nov", "20 dec", "31 dec", "3 jan", "29 feb", "june", "august", "november"}
NAMED |= {"december", "january"}
# A bare day of the month, which as a first end sits in a month near the end.
BARE = {"1", "5", "15", "25", "31", "the 15th"}


@pytest.mark.parametrize("now", NOWS, ids=lambda n: f"{n:%a-%d-%b-%Y-%H%M}")
def test_a_period_runs_forward_and_never_starts_after_today(now: datetime) -> None:
    said = Said(now, frozenset())
    today = now.date()
    phrases = [(words, 366 * 3) for words in WHOLE]
    for head, tail in itertools.product(ENDS, ENDS):
        longest = 366 if head in NAMED | BARE or tail in NAMED else 366 * 3
        for words in (
            f"{head} to {tail}",
            f"between {head} and {tail}",
            f"from {head} till {tail}",
        ):
            phrases.append((words, longest))
    phrases += [(f"since {end}", 366 * 3) for end in ENDS]
    phrases += [(f"{end} till date", 366 * 3) for end in ENDS]
    wrong = []
    for words, longest in phrases:
        try:
            start, end = dates.period(words, said)
        except DateError:
            continue
        if (
            start > end
            or start > today
            or (end - start).days > longest
            or end > today + timedelta(days=60)
            and not any(w in words for w in ("tomorrow", "next"))
        ):
            wrong.append((words, start.isoformat(), end.isoformat()))
    assert not wrong, f"{len(wrong)} wrong, e.g. {wrong[:8]}"
    # Two bare days are within a month of each other.
    for head, tail in itertools.product(sorted(BARE), sorted(BARE)):
        try:
            start, end = dates.period(f"{head} to {tail}", said)
        except DateError:
            continue
        assert (end - start).days <= 31, (head, tail, start, end)
    # A start fixed on the calendar keeps its weekday or its month.
    weekdays = {"monday": 0, "friday": 4, "sunday": 6}
    months = {"june": 6, "november": 11, "december": 12, "january": 1}
    for head, tail in itertools.product([*weekdays, *months], ENDS):
        try:
            start, _ = dates.period(f"{head} to {tail}", said)
        except DateError:
            continue
        if head in weekdays:
            assert start.weekday() == weekdays[head], (head, tail, start)
        else:
            assert (start.month, start.day) == (months[head], 1), (head, tail, start)
    # With only an end, there is still an end.
    for words in (f"{how} {end}" for how in ("till", "until", "before", "up to") for end in ENDS):
        try:
            first, last = dates.open_period(words, said)
        except DateError:
            continue
        assert first is None or first <= last, words


DAYS_WITH_A_TIME = [
    "yesterday",
    "last friday",
    "5 dec",
    "3 nov",
    "the 5th",
    "the 12th",
    "the 13th",
]
CLOCKS = ["8pm", "at noon", "at midnight", "7:30 am", "at 8 in the evening", "12 noon", "11pm"]


@pytest.mark.parametrize("now", NOWS, ids=lambda n: f"{n:%a-%d-%b-%Y-%H%M}")
def test_a_day_said_with_a_time_lands_on_that_day(now: datetime) -> None:
    """ "The 12th at noon" was saved on today: the 12 went to the clock."""
    said = Said(now, frozenset())
    before = Said(now - timedelta(days=1), frozenset())
    for words, clock in itertools.product(DAYS_WITH_A_TIME, CLOCKS):
        try:
            found = dates.moment(f"{words} {clock}", said)
        except DateError:
            continue
        # The day the words name, or the one before when that is today
        # and the time is still to come.
        allowed = {dates.day(words, said, "back"), dates.day(words, before, "back")}
        assert found.date() in allowed, (f"{words} {clock}", found)


@pytest.mark.parametrize("now", NOWS, ids=lambda n: f"{n:%a-%d-%b-%Y-%H%M}")
def test_two_ways_of_saying_a_range_agree(now: datetime) -> None:
    said = Said(now, frozenset({2025}))
    # A year said once, at the end, is the year of both ends.
    heads = ["june", "1 nov", "15 nov", "3 jan", "january", "1 march"]
    tails = ["august", "15 nov", "20 dec", "november", "31 dec", "5 march"]
    for head, tail in itertools.product(heads, tails):
        try:
            once = dates.period(f"{head} to {tail} 2025", said)
            twice = dates.period(f"{head} 2025 to {tail} 2025", said)
        except DateError:
            continue  # "june to 5 march 2025" starts the June before: not the same words
        assert once == twice, (head, tail)
    # A qualifier said once, at the end, is said for both ends.
    for first, last in itertools.product(("monday", "tuesday", "friday"), ("wednesday", "friday")):
        for which in ("last week", "this week"):
            try:
                once = dates.period(f"{first} to {last} {which}", said)
                twice = dates.period(f"{first} {which} to {last} {which}", said)
            except DateError:
                continue
            assert once == twice, (first, last, which)
    # A bare end is in the start's month, or refused where it has no such day.
    for month, last in itertools.product(("nov", "june", "feb", "dec"), (15, 28, 30, 31)):
        try:
            written = dates.period(f"1 {month} to {last} {month}", said)
        except DateError:
            with pytest.raises(DateError):
                dates.period(f"1 {month} to {last}", said)
            continue
        assert dates.period(f"1 {month} to {last}", said) == written, (month, last)
    # "Till X" ends where "since X" starts.
    for counted in ("a month ago", "3 months ago", "2 weeks ago", "10 days ago", "a year ago"):
        since = dates.period(f"since {counted}", said)
        assert dates.open_period(f"till {counted}", said) == (None, since[0]), counted


@pytest.mark.parametrize("now", NOWS, ids=lambda n: f"{n:%a-%d-%b-%Y-%H%M}")
def test_a_promise_that_names_a_day_lands_on_that_day(now: datetime) -> None:
    """ "Tomorrow by 5" lost its day; "by 5" alone became the 5th."""
    from app.agent.tools import calls, when

    days = {"today": now.date(), "tomorrow": now.date() + timedelta(days=1)}
    for (words, day), hour in itertools.product(
        days.items(), ("", " at 5", " by 5", " by 5pm", " at 10:30", " evening", " by noon")
    ):
        for phrase in (f"{words}{hour}", f"by {words}{hour}"):
            args = calls.RecordPromiseArgs.model_validate(
                {"which": 1, "intent": "will_pay", "pay_by": phrase},
                context=when.context(now, []),
            )
            assert args.pay_by == day.isoformat(), phrase


COUNTS = [1, 2, 3, 10, 18, 36, 100, 400, 999]


@pytest.mark.parametrize("now", NOWS, ids=lambda n: f"{n:%a-%d-%b-%Y-%H%M}")
def test_counting_cannot_reach_a_year_the_user_did_not_say(now: datetime) -> None:
    """ "999 weeks ago" names a year as surely as "2007" does. A count may
    cross into the year before or after, no further."""
    said = Said(now, frozenset())
    year = now.year
    for count, unit in itertools.product(COUNTS, ("day", "week", "month", "year")):
        for words, read in (
            (f"{count} {unit}s ago", lambda w: [dates.day(w, said, "back")]),
            (f"in {count} {unit}s", lambda w: [dates.day(w, said, "forward")]),
            (f"last {count} {unit}s", lambda w: list(dates.period(w, said))),
            (f"{count} {unit}s ago 8pm", lambda w: [dates.moment(w, said).date()]),
            (f"{count} months ago", lambda w: [dates.month(w, said)]),
            (f"in {count} months", lambda w: [dates.month(w, said, "forward")]),
        ):
            try:
                found = read(words)
            except DateError:
                continue
            assert all(abs(d.year - year) <= 1 for d in found), (words, found)


PROMISES = [
    "today",
    "tonight",
    "this evening",
    "tomorrow",
    "tomorrow morning",
    "by morning",
    "in the morning",
    "by evening",
    "by 10 in the morning",
    "by 5 in the evening",
    "at 10",
    "at 5",
    "by friday",
    "friday 5pm",
    "before the 20th",
    "the 1st",
    "within 3 days",
    "this monday",
    "next week",
    "after salary",
    "by 8 at night",
    # A number above 12 is a day of the month, whatever is beside it.
    "by 20 evening",
    "at 20",
    "by 25 night",
    "at 45",
    # Words for a day that may already be gone.
    "by friday this week",
    "5th of this month",
    "start of this month",
    "yesterday",
    "2 days ago",
    "last month",
    # An hour said with the day.
    "tomorrow at 5",
    "today at 5",
    "friday at 5",
    "at 5 tomorrow",
    "by 5pm",
    "by 12 noon",
    "by 5",
    "today by 5",
    "by 9 tonight",
    "by the 31st",
    "by 5:30",
    "before 5",
    "tomorrow before 10",
]


@pytest.mark.parametrize("now", NOWS, ids=lambda n: f"{n:%a-%d-%b-%Y-%H%M}")
def test_a_promise_is_never_for_a_day_already_gone(now: datetime) -> None:
    from app.agent.tools import calls, when

    for words in PROMISES:
        args = calls.RecordPromiseArgs.model_validate(
            {"which": 1, "intent": "will_pay", "pay_by": words}, context=when.context(now, [])
        )
        if args.pay_by is not None:
            assert date.fromisoformat(args.pay_by) >= now.date(), (words, args.pay_by)


WORDS = [
    "today",
    "yesterday",
    "tomorrow",
    "tonight",
    "last",
    "this",
    "next",
    "past",
    "previous",
    "coming",
    "the",
    "of",
    "on",
    "in",
    "at",
    "by",
    "to",
    "till",
    "until",
    "from",
    "since",
    "between",
    "and",
    "before",
    "after",
    "ago",
    "back",
    "later",
    "day",
    "days",
    "week",
    "weeks",
    "month",
    "months",
    "year",
    "years",
    "weekend",
    "monday",
    "friday",
    "sunday",
    "sat",
    "mon",
    "june",
    "dec",
    "december",
    "may",
    "march",
    "nov",
    "1",
    "2",
    "5",
    "12",
    "13",
    "20",
    "29",
    "30",
    "31",
    "0",
    "00",
    "2025",
    "2026",
    "2027",
    "99",
    "8pm",
    "8:30",
    "12:30",
    "am",
    "pm",
    "noon",
    "midnight",
    "morning",
    "evening",
    "night",
    "late",
    "early",
    "start",
    "end",
    "first",
    "so",
    "far",
    "date",
    "now",
    "a",
    "an",
    "two",
    "three",
    "kal",
    "parso",
    "aaj",
    "1st",
    "2nd",
    "5th",
    "31st",
    "2026-12-05",
    "2026-12",
    "2026-13-40",
    "3/12/25",
    "-",
    ",",
    ".",
    "?",
    "5.30",
    "12.99",
    "q3",
]  # noqa: SIM905


def test_nothing_but_a_refusal_is_ever_raised() -> None:
    """Any words at all: a date, or a DateError with a message for the model."""
    pick = random.Random(20261213)
    said = Said(NOWS[1], frozenset({2025}))
    readers = [
        lambda w: dates.day(w, said, "back"),
        lambda w: dates.day(w, said, "forward", month_ok=True, starts="all"),
        lambda w: dates.month(w, said),
        lambda w: dates.month(w, said, near=date(2026, 2, 3)),
        lambda w: dates.period(w, said),
        lambda w: dates.open_period(w, said),
        lambda w: dates.moment(w, said),
    ]
    for _ in range(4000):
        words = " ".join(pick.choice(WORDS) for _ in range(pick.randint(1, 6)))
        for read in readers:
            with contextlib.suppress(DateError):
                read(words)
        assert isinstance(dates.phrases_in(words, said), list), words
        assert isinstance(dates.years_in([words], said.today), frozenset), words
