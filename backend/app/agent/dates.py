"""Dates the way people say them, resolved by code.

The model passes on what the user said ("june", "last friday", "the 5th",
"last month"); it never works out a year, a weekday or a date. This module
turns those words into calendar dates in the user's own timezone, by fixed
rules, so the same words give the same date every time.

Two rules do the work:

* **A year comes from the user or from nowhere.** A date with a year in it
  is taken only when the user said that year in the conversation (or it is
  today or yesterday, which the prompt states). Otherwise the model is told
  to pass the user's words instead.
* **Words with no year are resolved by the field's direction.** Something
  that already happened looks back ("june" is the latest June so far);
  something starting looks forward (the next one); a spread stays near the
  purchase it belongs to.

Everything here is pure: no clock, no database. Callers hand in "now".
"""

from __future__ import annotations

import calendar
import re
from collections.abc import Iterable
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Literal

Direction = Literal["back", "forward"]
# Where a forward-looking field starts looking: today (None); the first of
# this month for a date that names its month ("named"); or for a bare day
# of the month too ("all").
Starts = Literal["named", "all"] | None


class DateError(ValueError):
    """Words that can't be turned into a date. The message is for the model:
    it says what to pass instead."""


class YearNotSaidError(DateError):
    """A date with a year the user didn't say: readable, but not taken."""


@dataclass(frozen=True)
class Said:
    """What the conversation gives the resolver."""

    # The moment the tool runs, in the user's timezone (aware).
    now: datetime
    # Years the user said in this conversation. None: the caller is code we
    # trust (not the model), so any year is taken.
    years: frozenset[int] | None = None
    # Dates and months, as ISO text, that code itself resolved earlier in
    # the conversation (its drafts). Passing one back isn't picking a year.
    known: frozenset[str] = frozenset()

    @property
    def today(self) -> date:
        return self.now.date()


# ---------------------------------------------------------------------------
# Words
# ---------------------------------------------------------------------------

_MONTH_NAMES = [
    "january",
    "february",
    "march",
    "april",
    "may",
    "june",
    "july",
    "august",
    "september",
    "october",
    "november",
    "december",
]
_MONTH = "|".join(
    f"{name[:3]}(?:{name[3:]})?" if len(name) > 3 else name for name in _MONTH_NAMES
).replace("sep(?:tember)?", "sep(?:t(?:ember)?)?")
_WEEKDAY_NAMES = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_WEEKDAY = (
    "mon(?:day)?|tue(?:s(?:day)?)?|wed(?:nesday)?|thu(?:r(?:s(?:day)?)?)?|"
    "fri(?:day)?|sat(?:urday)?|sun(?:day)?"
)
_COUNT_WORDS = {
    "a": 1,
    "an": 1,
    "one": 1,
    "two": 2,
    "couple": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
}
_COUNT = r"\d{1,3}|" + "|".join(_COUNT_WORDS)
_BEFORE = "last|past|previous"
_AFTER = "next|coming"
# Words that carry no meaning here: "on the 5th of june" is "5 june". "In"
# stays only where it counts forward ("in 3 days").
_FILLER = re.compile(rf"\b(?:the|on|of|during|for|in(?! (?:{_COUNT}) (?:day|week|month|year)))\b")


def plain(text: str) -> str:
    """Words as the resolver compares them: lower case, no fillers."""
    return _clean(text)


def _clean(text: str) -> str:
    out = text.strip().lower().replace(",", " ")
    out = re.sub(r"(\d)(?:st|nd|rd|th)\b", r"\1", out)
    out = _FILLER.sub(" ", out)
    return " ".join(out.split())


def _month_number(word: str) -> int:
    return next(i for i, name in enumerate(_MONTH_NAMES, 1) if name.startswith(word[:3]))


def _weekday_number(word: str) -> int:
    return next(i for i, name in enumerate(_WEEKDAY_NAMES) if name.startswith(word[:3]))


def _count(word: str | None) -> int:
    if not word:
        return 1
    return int(word) if word.isdigit() else _COUNT_WORDS[word]


# ---------------------------------------------------------------------------
# Calendar arithmetic
# ---------------------------------------------------------------------------


def _month_start(day: date) -> date:
    return day.replace(day=1)


def _month_end(day: date) -> date:
    return day.replace(day=calendar.monthrange(day.year, day.month)[1])


def _add_months(day: date, months: int) -> date:
    """The same day ``months`` later (earlier when negative); the month's
    last day when it has no such day (31 Jan + 1 month is 28 or 29 Feb)."""
    index = day.year * 12 + (day.month - 1) + months
    year, month = divmod(index, 12)
    last = calendar.monthrange(year, month + 1)[1]
    return date(year, month + 1, min(day.day, last))


def _real(year: int, month: int, day: int, text: str) -> date:
    try:
        return date(year, month, day)
    except ValueError:
        raise DateError(
            f"'{text}' isn't a real date. Ask the user which date they meant."
        ) from None


def _within_reach(found: date, said: Said, text: str) -> date:
    """A counted phrase ("3 weeks ago", "in 2 months") may cross into the
    year before or after. Further than that it is a way of naming a year
    ("999 weeks ago"), and that year must be one the user said."""
    if abs(found.year - said.today.year) > 1:
        _year_said(said, found.year, text)
    return found


def _year_said(said: Said, year: int, text: str) -> None:
    """A year is taken from the user, never from the model."""
    if said.years is None or year in said.years:
        return
    raise YearNotSaidError(
        f"'{text}' has a year the user didn't say. Pass the words they used for it, "
        "unchanged ('last friday', 'day before yesterday', 'june'); the date is worked out "
        "for you. If they do mean that year, ask them to say it ('in 2024')."
    )


# ---------------------------------------------------------------------------
# Years the user said
# ---------------------------------------------------------------------------

_SHORT_YEAR = re.compile(
    rf"\b(\d{{1,2}})[/-](\d{{1,2}})[/-](\d{{2}})\b|\b(?:{_MONTH})\.? '(\d{{2}})\b",
    re.IGNORECASE,
)
# A year further off than this is an amount ("rent in march 2000"), not a
# date anyone is asking a money app about.
_YEARS_IN_REACH = 10


_YEAR_WORD = re.compile(r"\b(last|previous|this|next) year\b", re.IGNORECASE)


# A four-digit number is a year only where a date is being said: beside a
# month, inside a written date, after a word like "in", or as the whole
# message. "Paid 2025 for shoes" and "spent 2000 on groceries" are amounts.
_A_YEAR = r"((?:19|20)\d{2})"
# What follows an amount, not a year.
_NOT_A_YEAR = "on|for|rs|rupees?|inr|bucks|each|per|worth|only|ka|ki|ke|mein|k|/-"
_AFTER_YEAR = rf"(?!\d|[.,/-]\d| ?(?:{_NOT_A_YEAR})\b)"
_YEAR_IN_DATE = re.compile(
    "|".join(
        [
            # "march 2025", "march 5, 2025", "5th of march 2025"
            rf"\b(?:{_MONTH})\b\.?,? (?:\d{{1,2}}(?:st|nd|rd|th)?,? )?(?:of )?"
            rf"{_A_YEAR}(?!\d|[.,/-]\d)",
            # "3/12/2025"
            rf"\b\d{{1,2}}[/-]\d{{1,2}}[/-]{_A_YEAR}(?!\d)",
            # "in 2025", "since 2025", "the year 2025", "show me 2025"
            rf"\b(?:in|during|since|year|show|me) (?:the )?(?:year )?{_A_YEAR}{_AFTER_YEAR}",
            # "2024 to 2025", "2024 vs 2025"
            rf"(?<![\d.,/-]){_A_YEAR} (?:to|vs|versus|and|-) {_A_YEAR}{_AFTER_YEAR}",
            # "2025-03", "2025 march"
            rf"(?<![\d.,/-]){_A_YEAR}(?:-\d{{1,2}}\b|,? (?:{_MONTH})\b)",
            # the whole message
            rf"^\W*{_A_YEAR}\W*$",
        ]
    ),
    re.IGNORECASE,
)
# "Spending for 2025", "what about 2024": a year, unless the line is about
# a purchase or a payment ("bought shoes for 2025", "a bill of 2026"),
# where the same words carry an amount.
_YEAR_AFTER_A_WEAK_WORD = re.compile(
    rf"\b(?:for|of|from|till|until|about|vs|versus) (?:the )?(?:year )?{_A_YEAR}{_AFTER_YEAR}",
    re.IGNORECASE,
)
_PAYING = re.compile(
    r"\b(?:bought|buy|paid|pay|sold|sell|cost|costs|price|priced|bill|fees?|rent|emi|worth|"
    r"charged|got|received|gave|lent|owes?)\b|₹|\brs\b",
    re.IGNORECASE,
)


def years_in(lines: Iterable[str], today: date | None = None) -> frozenset[int]:
    """Every year the user named: "in 2025", "3 march 2025", "3/12/25",
    "dec '25" and, given today, "last year", "this year" and "next year"."""
    found: set[int] = set()
    for line in lines:
        for groups in _YEAR_IN_DATE.findall(line):
            found.update(int(y) for y in groups if y)
        if not _PAYING.search(line):
            found.update(int(y) for y in _YEAR_AFTER_A_WEAK_WORD.findall(line))
        for first, second, short, quoted in _SHORT_YEAR.findall(line):
            # "3/12/25" is a date; "50/30/20" (the budgeting rule) is not.
            if quoted or (
                int(first) <= 31 and int(second) <= 31 and min(int(first), int(second)) <= 12
            ):
                found.add(2000 + int(short or quoted))
        if today is not None:
            found = {y for y in found if abs(y - today.year) <= _YEARS_IN_REACH}
            for word in _YEAR_WORD.findall(line):
                found.add(
                    today.year + {"last": -1, "previous": -1, "this": 0, "next": 1}[word.lower()]
                )
    return frozenset(found)


# ---------------------------------------------------------------------------
# A day
# ---------------------------------------------------------------------------

_ISO_DAY = re.compile(r"(\d{4})-(\d{1,2})-(\d{1,2})")
_AGO = re.compile(rf"({_COUNT}) (day|week|month|year)s? (?:ago|back)")
_AHEAD = re.compile(
    rf"in ({_COUNT}) (day|week|month|year)s?|"
    rf"({_COUNT}) (day|week|month|year)s? (?:from now|from today)"
)
_WEEKDAY_DAY = re.compile(rf"(?:({_BEFORE}|this|{_AFTER}) )?({_WEEKDAY})")
_WEEKDAY_OF_WEEK = re.compile(rf"({_WEEKDAY}) ({_BEFORE}|this|{_AFTER}) week")
_DAY_ONLY = re.compile(r"(\d{1,2})")
_DAY_OF_NAMED_MONTH = re.compile(rf"(\d{{1,2}}) ({_BEFORE}|this|{_AFTER}|current) month")
_DAY_MONTH = re.compile(rf"(\d{{1,2}}) ({_MONTH})(?: (\d{{4}}))?")
_DAY_MONTH_OF_YEAR = re.compile(
    rf"(?:(\d{{1,2}}) ({_MONTH})|({_MONTH}) (\d{{1,2}})) ({_BEFORE}|this|{_AFTER}) year"
)
_MONTH_DAY = re.compile(rf"({_MONTH}) (\d{{1,2}})(?: (\d{{4}}))?")
_MONTH_STARTS = ("start", "beginning", "first day")
_EDGE = re.compile(
    rf"(start|beginning|first day|end|last day)(?: ({_BEFORE}|this|{_AFTER}|current))? month"
)


def _shift(today: date, count: int, unit: str) -> date:
    if unit == "day":
        return today + timedelta(days=count)
    if unit == "week":
        return today + timedelta(weeks=count)
    return _add_months(today, count * (12 if unit == "year" else 1))


def _weekday(today: date, weekday: int, modifier: str | None, direction: Direction) -> date:
    ahead = (weekday - today.weekday()) % 7
    behind = (today.weekday() - weekday) % 7
    if modifier in ("last", "past", "previous"):  # the latest one before today
        return today - timedelta(days=behind or 7)
    if modifier in ("next", "coming"):  # the first one after today
        return today + timedelta(days=ahead or 7)
    if modifier == "this":
        # In this Monday-to-Sunday week, unless that is on the wrong side
        # of today for the field: a payment promised for "this monday" on
        # a Saturday is the coming Monday, not the one gone.
        found = today - timedelta(days=today.weekday()) + timedelta(days=weekday)
        if direction == "forward" and found < today:
            return found + timedelta(days=7)
        if direction == "back" and found > today:
            return found - timedelta(days=7)
        return found
    if direction == "back":  # the latest one, today included
        return today - timedelta(days=behind)
    return today + timedelta(days=ahead)


def _day_of_month(today: date, day: int, direction: Direction, text: str) -> date:
    """The nearest such day of a month, today included, in the direction:
    this month's or the one beside it. "The 31st", said in early December
    of something that happened, would be November's, which has none: it is
    refused, not taken from October."""
    if not 1 <= day <= 31:
        raise DateError(f"'{text}' isn't a day of the month.")
    month = _month_start(today)
    if day <= calendar.monthrange(month.year, month.month)[1]:
        found = month.replace(day=day)
        if (found <= today) if direction == "back" else (found >= today):
            return found
    elif direction == "forward":
        # "By the 31st", said in November: not December's.
        raise DateError(
            f"'{text}': {month:%B} has no day {day}. Ask the user which date they meant."
        )
    month = _add_months(month, -1 if direction == "back" else 1)
    if day <= calendar.monthrange(month.year, month.month)[1]:
        return month.replace(day=day)
    raise DateError(f"'{text}': {month:%B} has no day {day}. Ask the user which date they meant.")


def _day_and_month(today: date, day: int, month: int, direction: Direction, text: str) -> date:
    """The nearest such date, today included, in the direction: this
    year's or the one beside it. "29 feb" with no leap year that near is
    refused, not taken from years away."""
    if not 1 <= day <= calendar.monthrange(2000, month)[1]:  # 2000 is a leap year
        raise DateError(f"'{text}' isn't a real date. Ask the user which date they meant.")
    step = -1 if direction == "back" else 1
    for offset in range(2):
        year = today.year + step * offset
        if day <= calendar.monthrange(year, month)[1]:
            found = date(year, month, day)
            if (found <= today) if direction == "back" else (found >= today):
                return found
    raise DateError(
        f"'{text}' isn't a date in a year near this one. Ask the user which year they meant."
    )


def _named_month_start(today: date, modifier: str | None) -> date:
    this = _month_start(today)
    if modifier in ("last", "past", "previous"):
        return _add_months(this, -1)
    if modifier in ("next", "coming"):
        return _add_months(this, 1)
    return this


def _try_day(text: str, said: Said, direction: Direction, starts: Starts = None) -> date | None:
    """The day the words name, or None when they aren't a day."""
    today = said.today
    # Looking forward, "1 dec" on the 12th is next year's; a budget or a
    # rule "from 1 december" means this one. ``starts`` moves where
    # looking forward begins to the first of this month.
    named_from = _month_start(today) if starts else today
    bare_from = _month_start(today) if starts == "all" else today
    if m := _ISO_DAY.fullmatch(text):
        year, month, day = (int(g) for g in m.groups())
        found = _real(year, month, day, text)
        if found not in (today, today - timedelta(days=1)) and text not in said.known:
            _year_said(said, year, text)
        return found
    if text in ("today", "now", "just now"):
        return today
    if text == "yesterday":
        return today - timedelta(days=1)
    if text == "tomorrow":
        return today + timedelta(days=1)
    if text == "day before yesterday":
        return today - timedelta(days=2)
    if text == "day after tomorrow":
        return today + timedelta(days=2)
    # Hindi, as typed in English letters. "Kal" and "parso" are a day and
    # two days away, in whichever direction the field looks.
    if text in ("aaj", "aj"):
        return today
    if text in ("kal", "parso", "parson"):
        away = timedelta(days=1 if text == "kal" else 2)
        return today - away if direction == "back" else today + away
    if m := _AGO.fullmatch(text):
        return _within_reach(_shift(today, -_count(m[1]), m[2]), said, text)
    if m := _AHEAD.fullmatch(text):
        return _within_reach(_shift(today, _count(m[1] or m[3]), m[2] or m[4]), said, text)
    if m := _WEEKDAY_OF_WEEK.fullmatch(text):
        monday = today - timedelta(days=today.weekday())
        weeks = -1 if m[2] in ("last", "past", "previous") else 0 if m[2] == "this" else 1
        return monday + timedelta(weeks=weeks, days=_weekday_number(m[1]))
    if m := _WEEKDAY_DAY.fullmatch(text):
        return _weekday(today, _weekday_number(m[2]), m[1], direction)
    if m := _DAY_ONLY.fullmatch(text):
        return _day_of_month(bare_from, int(m[1]), direction, text)
    if m := _DAY_OF_NAMED_MONTH.fullmatch(text):
        start = _named_month_start(today, m[2])
        return _real(start.year, start.month, int(m[1]), text)
    if m := _EDGE.fullmatch(text):
        start = _named_month_start(today, m[2])
        return start if m[1] in ("start", "beginning", "first day") else _month_end(start)
    if text == "month end":
        return _month_end(today)
    if m := _DAY_MONTH_OF_YEAR.fullmatch(text):
        offset = -1 if m[5] in ("last", "past", "previous") else 0 if m[5] == "this" else 1
        _year_said(said, today.year + offset, text)
        return _real(today.year + offset, _month_number(m[2] or m[3]), int(m[1] or m[4]), text)
    match = _DAY_MONTH.fullmatch(text)
    swapped = _MONTH_DAY.fullmatch(text)
    if match or swapped:
        if match:
            number, named, its_year = int(match[1]), _month_number(match[2]), match[3]
        else:
            assert swapped is not None
            number, named, its_year = int(swapped[2]), _month_number(swapped[1]), swapped[3]
        if its_year:
            _year_said(said, int(its_year), text)
            return _real(int(its_year), named, number, text)
        return _day_and_month(named_from, number, named, direction, text)
    return None


_DAY_FORMS = "'today', 'yesterday', 'last friday', 'the 5th', '3 nov', '2 days ago'"


def _not_just_gone(cleaned: str, found: date, said: Said, starts: Starts, text: str) -> None:
    """ "Gym every month since november", said in December, was drafted to
    start next November. A date or month with no year that is more than
    half a year ahead, when the same words were true within the last half
    year, is the one just gone: refused, so the user is asked."""
    if (found - said.today).days <= 183:
        return
    try:
        behind = _try_day(cleaned, said, "back", starts) or _try_month(cleaned, said, "back", None)
    except DateError:
        return
    if behind is not None and 0 < (said.today - behind).days <= 183:
        raise DateError(
            f"'{text}' has just gone ({behind:%-d %b %Y}); the next one is {found:%-d %b %Y}. "
            "Ask the user which they mean."
        )


def day(
    text: str,
    said: Said,
    direction: Direction,
    *,
    month_ok: bool = False,
    starts: Starts = None,
) -> date:
    """The day the user's words name.

    ``direction`` settles words with no year: "back" for something that
    happened (the latest such day, today included), "forward" for
    something that starts (the next one, today included). With
    ``month_ok``, a month alone means its first day.
    """
    cleaned = _clean(text)
    found = _try_day(cleaned, said, direction, starts)
    if found is not None:
        # "Friday this week" on a Sunday, "yesterday": gone. A start may
        # still fall earlier in this month where ``starts`` allows it, and
        # a date written out with its year is taken as written.
        floor = _month_start(said.today) if starts else said.today
        with_year = re.search(r"\b(?:19|20)\d{2}\b", cleaned) is not None
        if direction == "forward" and found < floor and not with_year:
            raise DateError(f"'{text}' has already gone. Ask the user which day they mean.")
        if direction == "forward" and not with_year:
            _not_just_gone(cleaned, found, said, starts, text)
        return found
    if month_ok:
        first = _try_month(cleaned, said, direction, None)
        if first is not None:
            if direction == "forward":
                _not_just_gone(cleaned, first, said, starts, text)
            this_month = _month_start(said.today)
            if direction == "forward" and first < this_month:
                # "Last month", "last december": gone, as "2 months ago" is.
                raise DateError(f"'{text}' has already gone. Ask the user which day they mean.")
            if direction == "forward" and starts is None and first < said.today:
                return said.today  # the month has begun: it can only start now
            return first
    elif _try_month(cleaned, said, direction, None) is not None:
        raise DateError(
            f"'{text}' is a month, and this needs a day. Ask the user which day, "
            "or pass one ('15 june')."
        )
    raise DateError(f"Can't read '{text}' as a day. Pass the user's words, like {_DAY_FORMS}.")


# ---------------------------------------------------------------------------
# A month
# ---------------------------------------------------------------------------

_ISO_MONTH = re.compile(r"(\d{4})-(\d{1,2})")
_MONTHS_AGO = re.compile(rf"({_COUNT}) months? (?:ago|back)")
_MONTHS_AHEAD = re.compile(rf"in ({_COUNT}) months?|({_COUNT}) months? from now")
_NAMED_MONTH = re.compile(rf"(?:({_BEFORE}|this|{_AFTER}) )?({_MONTH})(?: (\d{{4}}))?")
_MONTH_OF_YEAR = re.compile(rf"({_MONTH}) ({_BEFORE}|this|{_AFTER}) year")


def _try_month(
    text: str, said: Said, direction: Direction | None, anchor: date | None
) -> date | None:
    """The first day of the month the words name, or None when they aren't
    a month."""
    this = _month_start(said.today)
    if m := _ISO_MONTH.fullmatch(text):
        year, month = int(m[1]), int(m[2])
        found = _real(year, month, 1, text)
        if found != this and text not in said.known:
            _year_said(said, year, text)
        return found
    if text in ("this month", "current month", "month"):
        return this
    if text in ("last month", "previous month", "past month"):
        return _add_months(this, -1)
    if text in ("next month", "coming month"):
        return _add_months(this, 1)
    if m := _MONTHS_AGO.fullmatch(text):
        return _within_reach(_add_months(this, -_count(m[1])), said, text)
    if m := _MONTHS_AHEAD.fullmatch(text):
        return _within_reach(_add_months(this, _count(m[1] or m[2])), said, text)
    if m := _MONTH_OF_YEAR.fullmatch(text):
        offset = -1 if m[2] in ("last", "past", "previous") else 0 if m[2] == "this" else 1
        _year_said(said, this.year + offset, text)
        return date(this.year + offset, _month_number(m[1]), 1)
    if m := _NAMED_MONTH.fullmatch(text):
        modifier, named, its_year = m[1], _month_number(m[2]), m[3]
        if its_year:
            _year_said(said, int(its_year), text)
            return date(int(its_year), named, 1)
        same_year = date(this.year, named, 1)
        if modifier in ("last", "past", "previous"):  # the latest one before this month
            return same_year if same_year < this else date(this.year - 1, named, 1)
        if modifier in ("next", "coming"):  # the first one after this month
            return same_year if same_year > this else date(this.year + 1, named, 1)
        if modifier == "this" and anchor is None:
            # This calendar year's, unless that is on the wrong side of now
            # for the field: a rule "from this january", set up in December,
            # starts next month, not eleven months ago.
            if direction == "forward" and same_year < this:
                return date(this.year + 1, named, 1)
            if direction != "forward" and same_year > this:
                return date(this.year - 1, named, 1)
            return same_year
        if anchor is not None:  # nearest to the anchor's month; a tie goes back
            around = _month_start(anchor)
            options = [date(around.year + d, named, 1) for d in (-1, 0, 1)]
            return min(
                options,
                key=lambda o: (abs((o.year - around.year) * 12 + o.month - around.month), o),
            )
        if direction == "forward":
            return same_year if same_year >= this else date(this.year + 1, named, 1)
        return same_year if same_year <= this else date(this.year - 1, named, 1)
    return None


_MONTH_FORMS = "'june', 'last month', 'this month', 'june 2025' (a year only if they said one)"


def month(
    text: str,
    said: Said,
    direction: Direction = "back",
    *,
    near: date | None = None,
) -> date:
    """The first day of the month the user's words name.

    A month with no year is the latest one so far ("back"), the next one
    ("forward"), or, with ``near``, the one closest to that date (a tie
    goes to the earlier one): a spread starts near its purchase.
    """
    cleaned = _clean(text)
    found = _try_month(cleaned, said, direction, near)
    if found is None:
        if near is not None and (_names_its_month(cleaned) or _DAY_ONLY.fullmatch(cleaned)):
            # "From 1 jan" on a December purchase: the January after it,
            # not the one eleven months before. (Words measured from
            # today, like "tomorrow", stay measured from today.)
            around = Said(_at(said, near), said.years)
            either = [_try_day(cleaned, around, way) for way in ("back", "forward")]
            days = [d for d in either if d is not None]
            if days:
                return _month_start(
                    min(
                        days,
                        key=lambda d: (abs((d.year - near.year) * 12 + d.month - near.month), d),
                    )
                )
        if near is None and _DAY_ONLY.fullmatch(cleaned):
            raise DateError(
                f"'{text}' is a number, not a month. Pass the month's name ('november')."
            )
        a_day = _try_day(cleaned, said, direction)
        if a_day is not None:
            return _month_start(a_day)
        raise DateError(
            f"Can't read '{text}' as a month. Pass the user's words, like {_MONTH_FORMS}."
        )
    return found


# ---------------------------------------------------------------------------
# A period (for looking things up: always looks back)
# ---------------------------------------------------------------------------

_ROLLING = re.compile(rf"(?:{_BEFORE}) ({_COUNT})? ?(day|week|month|year)s?")
_YEAR_ONLY = re.compile(r"(\d{4})")
_RANGE = re.compile(r"between (.+?) and (.+)|(?:from )?(.+?) (?:to|till|until|through|-) (.+)")
_SINCE = re.compile(r"(?:since|from) (.+)")
_SO_FAR = re.compile(r"\bso far\b")
_UP_TO_NOW = re.compile(r" (?:to|till|until|up to) (?:date|now)\b")


def _whole(text: str, said: Said, direction: Direction = "back") -> tuple[date, date] | None:
    """One stretch named in one go, or None."""
    today = said.today
    monday = today - timedelta(days=today.weekday())
    if text in ("this week", "week"):
        return monday, today
    if text in ("past week", "past month", "past year"):  # up to today
        return _shift(today, -1, text.split()[1]) + timedelta(days=1), today
    if text in ("last week", "previous week"):
        return monday - timedelta(days=7), monday - timedelta(days=1)
    # A weekend is the Saturday and Sunday of a Monday-to-Sunday week.
    # "This weekend", asked before Saturday, is the one just gone: a
    # lookup has nothing to find in the one to come.
    saturday = monday + timedelta(days=5)
    if text in ("this weekend", "weekend"):
        if saturday > today:
            saturday -= timedelta(days=7)
        return saturday, saturday + timedelta(days=1)
    if text in ("last weekend", "previous weekend", "past weekend"):
        return monday - timedelta(days=2), monday - timedelta(days=1)
    if text in ("this year", "year"):
        return date(today.year, 1, 1), today
    if text in ("last year", "previous year"):
        return date(today.year - 1, 1, 1), date(today.year - 1, 12, 31)
    # "Last month" alone is the calendar month, further down; with a count
    # ("last 3 months") it is that long up to today.
    if (m := _ROLLING.fullmatch(text)) and not (m[1] is None and m[2] == "month"):
        if m[1] is None and m[2] == "day":  # "previous day"
            return today - timedelta(days=1), today - timedelta(days=1)
        since = _within_reach(_shift(today, -_count(m[1]), m[2]), said, text)
        return since + timedelta(days=1), today
    if m := _YEAR_ONLY.fullmatch(text):
        year = int(m[1])
        if year != today.year:
            _year_said(said, year, text)
        return date(year, 1, 1), today if year == today.year else date(year, 12, 31)
    first = _try_month(text, said, direction, None)
    if first is not None:
        end = _month_end(first)
        # The month in progress stops at today.
        return first, today if first <= today <= end else end
    a_day = _try_day(text, said, direction)
    if a_day is not None:
        return a_day, a_day
    return None


_PERIOD_FORMS = (
    "'this month', 'last month', 'last 7 days', 'this week', 'june', "
    "'yesterday', '1 nov to 15 nov', 'since 3 nov'"
)


def _names_its_month(text: str) -> bool:
    """A date fixed on the calendar ("15 nov", "november"), as against one
    measured from today ("yesterday", "last friday")."""
    return bool(
        _DAY_MONTH.fullmatch(text) or _MONTH_DAY.fullmatch(text) or _NAMED_MONTH.fullmatch(text)
    )


def _range(head: str, tail: str, said: Said, text: str) -> tuple[date, date] | None:
    """Two ends named separately ("1 nov to 15 nov"), or None. A range
    runs forward from its start."""
    today = said.today
    if _DAY_ONLY.fullmatch(head) and (_AGO.fullmatch(tail) or _AHEAD.fullmatch(tail)):
        return None  # "5 to 10 days ago": the 5 is a count, not the 5th
    if _DAY_ONLY.fullmatch(head) and _names_its_month(tail):
        # "25 to 2 jan", asked on 30 Dec: the 25th just gone, to the 2 Jan
        # after it. Only when the end's month is the next one along.
        try:
            latest = _day_of_month(today, int(head), "back", text)
        except DateError:
            latest = None
        if latest is not None:
            beyond = _whole(tail, Said(_at(said, latest), said.years, said.known), "forward")
            if beyond is not None and beyond[0] > today and 0 < (beyond[1] - latest).days <= 31:
                return latest, beyond[1]
    if _DAY_ONLY.fullmatch(head):
        if _DAY_ONLY.fullmatch(tail):
            # "Between 5 and 10": the latest month in which the 5th has
            # come. "25th to the 5th" ends in the month after.
            first = _day_of_month(today, int(head), "back", text)
            last = _day_of_month(first, int(tail), "forward", text)
            return (first, last) if (last - first).days <= 31 else None
        # "1 to 15 nov": the first day borrows the second's month. A month
        # that has begun is this year's, even for a day still to come
        # ("1 to 20 dec", asked on the 12th), as long as the range has
        # started ("15 to 20 dec", asked on the 12th, is last year's).
        # "The 1st to yesterday" is measured from today, as always.
        as_of = [said]
        if _names_its_month(tail):
            as_of.insert(0, Said(_at(said, _month_end(today)), said.years, said.known))
        for reading in as_of:
            end = _whole(tail, reading)
            if end is None:
                return None
            # In the end's month when that comes before the end ("1 to
            # 15 nov"); otherwise the latest such day before it ("25th
            # to today").
            # The whole of a named month counts: "1 to november".
            upto = _month_end(end[0]) if end[0] == end[1] or end[1] == today else end[1]
            first = _day_of_month(max(upto, end[1]), int(head), "back", text)
            if first > end[1]:
                first = _day_of_month(end[1], int(head), "back", text)
            if first <= today:
                return first, end[1]
        return None
    # "Monday to friday last week", "june to august last year": a
    # qualifier said once, at the end, belongs to both ends.
    shared = re.fullmatch(rf"(.+) ((?:{_BEFORE}|this|{_AFTER}) (?:week|year))", tail)
    if shared and (
        (shared[2].endswith("week") and _WEEKDAY_DAY.fullmatch(head))
        or (shared[2].endswith("year") and _names_its_month(head))
    ):
        both = _end_point(f"{head} {shared[2]}", said), _end_point(tail, said)
        if both[0] is None or both[1] is None or both[0][0] > both[1][1]:
            return None
        return both[0][0], both[1][1]
    # "15 nov to end of month": the end of the month just named.
    edge = _EDGE.fullmatch("end month" if tail == "month end" else tail)
    if edge and edge[2] is None and _names_its_month(head):
        named = _end_point(head, said)
        if named is None:
            return None
        return named[0], named[0] if edge[1] in _MONTH_STARTS else _month_end(named[0])
    has_year = re.compile(r"\b(?:19|20)\d{2}\b")
    if has_year.search(tail) and _names_its_month(head) and not has_year.search(head):
        # "June to august 2025", "1 nov to 15 nov 2025": the year is said
        # once, at the end, and the start is the one just before it.
        end = _end_point(tail, said)
        if end is None:
            return None
        start = _end_point(head, Said(_at(said, end[1]), said.years, said.known))
        return (start[0], end[1]) if start is not None else None
    start = _end_point(head, said)
    if start is None:
        return None
    if _DAY_ONLY.fullmatch(tail):
        # "1 nov to 15th": the first 15th from the start. After the end of
        # a stretch that is over ("last month to the 15th"); inside one
        # still running ("this month till the 10th").
        after = start[0] if start[1] >= today else start[1]
        if start[0] == start[1] and int(tail) >= start[0].day:
            # "Nov 1 to 31": in the start's own month, which has no 31st.
            return start[0], _real(start[0].year, start[0].month, int(tail), text)
        return start[0], _day_of_month(after, int(tail), "forward", text)
    end = _end_point(tail, said)
    if end is None:
        return None
    bare_weekdays = [_WEEKDAY_DAY.fullmatch(w) for w in (head, tail)]
    if (
        all(m is not None and m[1] is None for m in bare_weekdays)
        and start[0] == today
        and head != tail
    ):
        # "Monday to friday", asked on a Monday: last week's, as "this
        # weekend" asked before Saturday is the one gone. A lookup has
        # nothing to find in the days to come.
        start = (start[0] - timedelta(days=7), start[1] - timedelta(days=7))
    # A tail fixed on the calendar ("20 dec", "friday") can be read again
    # as the first one after the start. Words measured from today
    # ("yesterday", "kal", "3 days ago") mean what they mean.
    fixed_tail = _names_its_month(tail) or (
        (m := _WEEKDAY_DAY.fullmatch(tail)) is not None and m[1] is None
    )
    fixed_head = (
        _names_its_month(head)
        or _WEEKDAY_DAY.fullmatch(head) is not None
        or _EDGE.fullmatch(head) is not None
    )
    from_start = Said(_at(said, start[0]), said.years, said.known)
    if end[1] < start[0]:
        # "10 dec to 20 dec" on the 12th: the end is the first 20 Dec
        # after the start, not last year's. "Today to yesterday" is just
        # the two swapped.
        later = _end_point(tail, from_start, "forward") if fixed_tail else None
        if later is not None and later[1] >= start[0]:
            if later[1] > today + timedelta(days=366):
                return None  # "last year to 29 feb": no reading within reach
            end = later
        elif fixed_head:
            # "Monday to yesterday", asked on a Monday: the Monday before,
            # the same words read as of yesterday. Never a swap.
            earlier = _end_point(head, Said(said.now - timedelta(days=1), said.years, said.known))
            if earlier is None or earlier[0] > end[1]:
                return None
            start = earlier
        else:
            start, end = end, start  # "today to yesterday"
    elif _names_its_month(head) and (end[1] - start[0]).days > 366:
        # "29 feb to 5 march": the start is the latest 29 Feb, two years
        # back, and the end must follow it, not today.
        later = _end_point(tail, from_start, "forward") if fixed_tail else None
        if later is None or (later[1] - start[0]).days > 366 or later[0] <= start[1]:
            return None  # "last december to december": more than a year
        end = later
    # With an end fixed on the calendar, no sensible range runs past a
    # year ("1 nov to last year", "1 nov to 29 feb"): refused, not guessed.
    if (_names_its_month(head) or _names_its_month(tail)) and (end[1] - start[0]).days > 366:
        return None
    return start[0], end[1]


def _end_point(text: str, said: Said, direction: Direction = "back") -> tuple[date, date] | None:
    """One end of a range. As :func:`_whole`, except that a count of
    months is the exact day ("since a month ago" starts a month ago, not
    on the 1st), as a count of weeks or years already is."""
    if _AGO.fullmatch(text) or _AHEAD.fullmatch(text):
        exact = _try_day(text, said, direction)
        if exact is not None:
            return exact, exact
    return _whole(text, said, direction)


# How far past today a range may end before it is asked about.
_FAR_AHEAD = 60
_COUNT_PATTERN = rf"(?:{_COUNT}) (?:day|week|month|year)s?"


def _begun(found: tuple[date, date], said: Said, text: str) -> tuple[date, date]:
    """A period is something to look up, so it has started."""
    if found[0] > said.today and not _ANY_DAY.get():
        raise DateError(f"'{text}' starts after today: there is nothing to look up yet.")
    return found


def period(text: str, said: Said) -> tuple[date, date]:
    """The first and last day of the stretch the user's words name.

    A stretch still in progress ("this month", "this year") ends today.
    "Last 7 days" is today and the six days before it. Each end of a
    range looks back, except that the range runs forward from its start.
    """
    cleaned = _clean(text)
    # "1 nov till date" is a range that ends today; "this month so far"
    # is just this month.
    cleaned = _UP_TO_NOW.sub(" to today", cleaned)
    cleaned = " ".join(_SO_FAR.sub(" ", cleaned).split())
    found = _whole(cleaned, said)
    if found is not None:
        return _begun(found, said, text)
    if (m := _SINCE.fullmatch(cleaned)) and (since := _end_point(m[1], said)) is not None:
        if since[0] > said.today:
            raise DateError(f"'{text}' starts after today.")
        return since[0], said.today
    if (m := _RANGE.fullmatch(cleaned)) and (
        ends := _range(m[1] or m[3], m[2] or m[4], said, text)
    ) is not None:
        if ends[0] > ends[1]:
            raise DateError(f"'{text}' ends before it starts. Ask the user which days they mean.")
        tail = m[2] or m[4]
        looks_ahead = re.search(rf"\b(?:{_AFTER}|tomorrow|in {_COUNT_PATTERN})\b", tail)
        if ends[1] > said.today + timedelta(days=_FAR_AHEAD) and not looks_ahead:
            # "January to december", asked on 3 January: this year's has
            # three days in it. Last year's is as likely meant.
            raise DateError(
                f"'{text}' would run to {ends[1]:%-d %b %Y}, mostly still to come. "
                "Ask the user which year they mean."
            )
        return _begun(ends, said, text)
    raise DateError(
        f"Can't read '{text}' as a period. Pass the user's words, like {_PERIOD_FORMS}."
    )


_UP_TO = re.compile(r"(till|until|up to|upto|before) (.+)")


# Set while the user's own message is being read: their words may name
# days to come ("what will I owe in 3 days"), which a lookup may not.
_ANY_DAY: ContextVar[bool] = ContextVar("_ANY_DAY", default=False)


def open_period(text: str, said: Said) -> tuple[date | None, date]:
    """A period that may have no start: "till 5 nov" and "before
    november" are everything up to then. Otherwise as :func:`period`."""
    cleaned = _clean(text)
    if m := _UP_TO.fullmatch(cleaned):
        # A date fixed on the calendar in a month that has begun is this
        # year's, even when the day is still to come ("till 31 dec").
        fixed = _names_its_month(m[2]) or _DAY_ONLY.fullmatch(m[2])
        as_of = Said(_at(said, _month_end(said.today)), said.years, said.known) if fixed else said
        upto = _end_point(m[2], as_of)
        if upto is not None:
            return None, upto[0] - timedelta(days=1) if m[1] == "before" else upto[1]
    return period(text, said)


def _at(said: Said, day_: date) -> datetime:
    """``said.now`` moved to another day: the first half of a range is
    read as of its second half."""
    return datetime.combine(day_, said.now.timetz())


# ---------------------------------------------------------------------------
# The date phrases in what the user wrote
# ---------------------------------------------------------------------------

# One word that is a date by itself. Short forms ("sat", "may", "march",
# "mon") are ordinary words too often to count alone.
_ALONE = frozenset(
    ["today", "yesterday", "tomorrow", "aaj", "kal", "parso", *_WEEKDAY_NAMES]
    + [name for name in _MONTH_NAMES if name not in ("may", "march")]
)


_BREAK = "\u2016"  # a word no phrase contains
_JOINING = frozenset(["to", "till", "until", "through", "and", "-", "from", "since", "between"])


def phrases_in(line: str, said: Said) -> list[tuple[str, tuple[date | None, date]]]:
    """The date phrases in one line the user wrote, each with the stretch
    it names. The longest reading wins: "day before yesterday" is one
    phrase, not "yesterday"."""
    # Punctuation ends a phrase ("...the day before yesterday?"), except
    # inside a time or a date ("8:30", "3/12/25").
    plain = re.sub(r"[?!;()\"“”]|[.:](?=\s|$)", " ", line.lower())
    # "Paid 15 in october": the 15 is an amount. "In" and "for" end a
    # phrase here (except "in 3 days"), where elsewhere they are dropped.
    plain = re.sub(
        rf"\b(?:for|in(?! (?:{_COUNT}) (?:day|week|month|year)))\b", f" {_BREAK} ", plain
    )
    words = _clean(_UP_TO_NOW.sub(" to today", plain)).split()
    mine = Said(said.now, years_in([line], said.today))

    def longest(start: int) -> tuple[int, tuple[date | None, date]] | None:
        for size in range(min(6, len(words) - start), 0, -1):
            piece = words[start : start + size]
            if size == 1 and piece[0] not in _ALONE:
                continue
            # "20 and 15 ki chai", "500 from 5 friends": numbers joined by
            # a range word are amounts unless a date word is with them.
            if all(w.isdigit() or w in _JOINING for w in piece):
                continue
            # "This month and last month" is two periods, not a range
            # from one to the other; "between 1 and 15 nov" is a range.
            if "and" in piece and piece[0] != "between":
                continue
            try:
                return size, open_period(" ".join(piece), mine)
            except ValueError:  # DateError, or a number no calendar has
                continue
        return None

    found: list[tuple[str, tuple[date | None, date]]] = []
    at = 0
    reading = _ANY_DAY.set(True)
    try:
        while at < len(words):
            here = longest(at)
            if here is not None and words[at].isdigit():
                # "chai 20 day before yesterday": the 20 is the price. A phrase
                # from the next word that reaches further is the date.
                after = longest(at + 1)
                if after is not None and at + 1 + after[0] > at + here[0]:
                    here = None
            if here is None:
                at += 1
                continue
            found.append((" ".join(words[at : at + here[0]]), here[1]))
            at += here[0]
    finally:
        _ANY_DAY.reset(reading)
    return found


# ---------------------------------------------------------------------------
# A moment (when a transaction happened)
# ---------------------------------------------------------------------------

_CLOCK = re.compile(r"(\d{1,2})(?:([:.])(\d{2}))? ?(am|pm|a\.m\.|p\.m\.)?")
_TIME_AGO = re.compile(rf"({_COUNT})? ?(hour|hr|minute|min)s? (?:ago|back)")
_MIDDAY = time(12)
# Nobody says the minute something happened "this morning"; these keep it
# on the right day and in the right order.
_PART_OF_DAY = {"morning": time(9), "afternoon": time(15), "evening": time(19), "night": time(21)}


def _clock(text: str) -> time | None:
    if text in ("noon", "midday", "12 noon"):
        return time(12)
    if text in ("midnight", "12 midnight"):
        return time(0)
    if text in _PART_OF_DAY:
        return _PART_OF_DAY[text]
    m = _CLOCK.fullmatch(text)
    if not m or (m[3] is None and m[4] is None):
        return None  # a bare number is a day of the month, not an hour
    if m[2] == "." and m[4] is None:
        return None  # "3.11" is as likely 3 November as eleven past three
    hour, minute, half = int(m[1]), int(m[3] or 0), (m[4] or "").replace(".", "")
    if half:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if half == "pm" else 0)
    if hour > 23 or minute > 59:
        return None
    return time(hour, minute)


def _iso_moment(raw: str, said: Said) -> datetime | None:
    """A full ISO date and time, or None. One with an offset keeps its
    instant; one without is the user's own clock."""
    if not re.match(r"\d{4}-\d{1,2}-\d{1,2}[t ]\d", raw):
        return None
    try:
        parsed = datetime.fromisoformat(raw.upper().replace("Z", "+00:00"))
    except ValueError:
        raise DateError(f"'{raw}' isn't a real date and time.") from None
    zone = said.now.tzinfo
    local = parsed.astimezone(zone) if parsed.tzinfo else parsed.replace(tzinfo=zone)
    # The year must be the user's, for the day as written and for the day
    # it is in their timezone (an offset can move it onto another day).
    _try_day(parsed.date().isoformat(), said, "back")
    _try_day(local.date().isoformat(), said, "back")
    if said.years is not None and local > said.now:
        raise DateError(_NOT_YET.format(raw))
    return local


_PARTS = "|".join(_PART_OF_DAY)


def _not_ahead(found: datetime, rest: str, hourless: bool, said: Said) -> datetime:
    """Something that happened can't be still to come.

    - "This evening", said at six, is now.
    - A clock time with no day ("the cab was at 11pm", said in the
      morning) was yesterday's.
    - A day that turns out to be today ("sunday 8pm" said on Sunday
      afternoon, "31 dec 8pm" on the 31st) was the one before: the same
      words, read as of yesterday.
    - Only "today" said outright is taken as said ("today 11pm").
    """
    if found <= said.now:
        return found
    if hourless and found.date() == said.today and rest in ("", "today", "aaj", "aj"):
        return said.now
    if not rest:
        return found - timedelta(days=1)
    if rest in ("today", "aaj", "aj"):
        return found
    if found.date() != said.today:
        raise DateError(_NOT_YET.format(rest))  # "tomorrow 8pm": a day still to come
    yesterday = Said(said.now - timedelta(days=1), said.years, said.known)
    before = day(rest, yesterday, "back")
    if before < found.date():
        return datetime.combine(before, found.timetz())
    # No earlier day by these words ("end of the month 8pm", on its last
    # day): it is still to come.
    raise DateError(_NOT_YET.format(rest))


_NOT_YET = "'{}' hasn't happened yet. Pass the user's words for when it happened."


def hour_in(hour: int, part: str) -> int:
    """A bare hour on the 24-hour clock, by the part of the day said with it."""
    return _hour_in(hour, part)


def nominal_hour(part: str) -> int:
    """The hour a part of the day stands for when none is said."""
    return _PART_OF_DAY[part].hour


def _hour_in(hour: int, part: str) -> int:
    """A bare hour on the 24-hour clock, by the part of the day said with
    it. At night, 12 and 1 to 5 are after midnight; 6 to 11 are pm."""
    if part == "morning":
        return hour % 12
    if part == "night":
        return hour % 12 if hour == 12 or hour < 6 else hour % 12 + 12
    return hour % 12 + 12


def _on_its_day(rest: str, at: time, part: str | None, hourless: bool, said: Said) -> datetime:
    """The time ``at`` on the day ``rest`` names (today when it names none)."""
    on = day(rest, said, "back") if rest else said.today
    zone = said.now.tzinfo
    if part == "night" and not hourless and at.hour < 6 and rest:
        # "Last night at 1" is one in the morning after that evening,
        # unless that hasn't come yet ("tonight at 1", said at two).
        after = datetime.combine(on + timedelta(days=1), at, tzinfo=zone)
        if after <= said.now:
            return after
    return _not_ahead(datetime.combine(on, at, tzinfo=zone), rest, hourless, said)


def moment(text: str, said: Said) -> datetime:
    """When something happened, from the user's words, in their timezone.

    Looks back. Today with no time is now; an earlier day with no time is
    midday, so no timezone can move it to another day.
    """
    raw = text.strip().lower()
    if (exact := _iso_moment(raw, said)) is not None:
        return exact
    ordinals = set(re.findall(r"\b(\d{1,2})(?:st|nd|rd|th)\b", raw))
    twelfth = "12" in ordinals or re.search(r"\b12,? at (?:noon|midnight)\b", raw) is not None
    # "Tonight" and "this evening" are today's; "last evening" yesterday's.
    raw = re.sub(
        rf"\blast (?=(?:{_PARTS})\b)", "yesterday ", raw.replace("tonight", "today night")
    )
    raw = re.sub(rf"\bthis (?=(?:{_PARTS})\b)", "today ", raw)
    raw = re.sub(r"\b(?:at|late|early)\b", " ", raw)
    cleaned = _clean(raw)
    if cleaned in ("now", "just now", "today"):
        return said.now
    if m := _TIME_AGO.fullmatch(cleaned):
        count = _count(m[1])
        return said.now - (
            timedelta(hours=count) if m[2] in ("hour", "hr") else timedelta(minutes=count)
        )
    words = cleaned.split()
    zone = said.now.tzinfo
    # A clock time, at either end: "yesterday 8:30 pm", "8pm last friday".
    # A part of the day beside it only settles which half of the clock a
    # bare hour is in ("last night 11:30").
    for size in (2, 1):
        for at_end in (True, False):
            if len(words) < size:
                continue
            piece = " ".join(words[-size:] if at_end else words[:size])
            at = _clock(piece)
            if at is None or piece in _PART_OF_DAY:
                continue
            if twelfth and piece in ("12 noon", "12 midnight"):
                continue  # "the 12th at noon": the 12 is the day
            left = words[:-size] if at_end else words[size:]
            part = next((w for w in left if w in _PART_OF_DAY), None)
            if part and at.hour <= 12 and not re.search(r"[ap]\.?m|noon|midday", piece):
                at = at.replace(hour=_hour_in(at.hour, part))
            rest = " ".join(w for w in left if w not in _PART_OF_DAY)
            return _on_its_day(rest, at, part, False, said)
    # A part of the day, anywhere, with or without a bare hour beside it:
    # "yesterday evening", "8 in the evening", "last friday evening 7".
    where = next((i for i, w in enumerate(words) if w in _PART_OF_DAY), None)
    if where is not None:
        part, left = words[where], words[:where] + words[where + 1 :]
        at, hourless = _PART_OF_DAY[part], True
        # The nearest bare number is the hour: "8 in the evening", "last
        # friday evening 7", "7 today morning".
        for beside in sorted(range(len(left)), key=lambda i: abs(i - (where - 0.5))):
            if not re.fullmatch(r"\d{1,2}", left[beside]):
                continue
            # "The 5th evening" and "nov 5 evening" are the 5th: a number
            # said as "5th", or next to a month, is a day, not an hour.
            around = left[max(beside - 1, 0) : beside] + left[beside + 1 : beside + 2]
            if left[beside] in ordinals or any(re.fullmatch(_MONTH, w) for w in around):
                continue
            # "Evening 2 days ago": the 2 counts days.
            if re.fullmatch(r"(?:day|week|month|year)s?", " ".join(left[beside + 1 : beside + 2])):
                continue
            if 1 <= int(left[beside]) <= 12:
                at, hourless = time(_hour_in(int(left[beside]), part)), False
                left = left[:beside] + left[beside + 1 :]
                break
        return _on_its_day(" ".join(left), at, part, hourless, said)
    on = day(text, said, "back")
    if on == said.today:
        return said.now
    if on > said.today:
        raise DateError(_NOT_YET.format(text))
    return datetime.combine(on, _MIDDAY, tzinfo=zone)


# ---------------------------------------------------------------------------
# Saying a date back
# ---------------------------------------------------------------------------


def spoken(day_: date) -> str:
    """A date with its weekday, so nobody has to work the weekday out."""
    return f"{day_:%a} {day_.day} {day_:%b %Y}"
