"""Tool arguments that are dates.

The model fills these with the user's words ("last friday", "june", "this
month"); :mod:`app.agent.dates` turns them into dates while the arguments
are validated, so a handler only ever sees a real ``date``. Words that
can't be resolved come back to the model as the tool's error, which says
what to pass instead.

Validation needs to know "now" for the user and which years they said:
:func:`context` builds that, and ``dispatch`` hands it to pydantic. With no
context (a test, or code building arguments itself) any date is taken.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from datetime import UTC, date, datetime
from typing import Annotated, Any
from zoneinfo import ZoneInfo

from pydantic import BaseModel, BeforeValidator, Field, ValidationInfo, model_validator
from pydantic.json_schema import SkipJsonSchema, WithJsonSchema

from app.agent import dates
from app.agent.dates import Direction, Said

# What the model is told, once per field. Tool definitions are re-sent on
# every model call, so these stay as short as they can. The wording was
# measured on the real model (118 turns a version):
#
# - told only "the user's words" with a few forms, it worked out a date
#   for any kind of phrase not shown ("3 days ago" went in as an ISO date);
# - told "word for word" with fewer examples, it did that more, not less;
# - shown an example close to the user's phrase but not the same, it
#   passed the example ("day before yesterday" went in as "3 days ago").
#
# So each kind of phrase people use gets an example of its own.
_COPIED = "It is resolved for you: never work out a date, and add a year only if they said one."
PAST_DAY = (
    "The user's own phrase for the day, copied as said: 'yesterday', 'day before "
    f"yesterday', '3 days ago', 'a week ago', 'last friday', 'the 5th', '3 nov'. {_COPIED}"
)
COMING_DAY = (
    "The user's own phrase for the day, copied as said: 'today', 'tomorrow', 'friday', "
    f"'the 5th', 'in 3 days', 'next month'. {_COPIED}"
)
MONTH = (
    "The user's own phrase for the month, copied as said: 'this month', 'last month', "
    f"'june'. {_COPIED}"
)
PERIOD = (
    "The user's own phrase for the period, copied as said: 'this month', 'last weekend', "
    "'last two weeks', 'since monday', 'thursday', 'last friday', 'day before yesterday', "
    f"'3 days ago', 'a week ago', 'june', '1 nov to 15 nov'. {_COPIED}"
)
MOMENT = (
    "When it happened, in the user's own phrase, copied as said: 'yesterday', 'day "
    "before yesterday', 'two days ago', 'last friday 8pm', 'the 5th'. Leave out for now. "
    f"{_COPIED}"
)

_WORDS = WithJsonSchema({"type": "string"})
_WORDS_OR_NOTHING = WithJsonSchema({"type": ["string", "null"]})


# ---------------------------------------------------------------------------
# What validation is told
# ---------------------------------------------------------------------------


def context(
    now: datetime, said: Iterable[str] | None, known: Iterable[str] = ()
) -> dict[str, Any]:
    """The pydantic context for one tool call. ``said`` is every line the
    user wrote in the conversation; None when the caller is code we trust,
    not the model."""
    lines = None if said is None else list(said)
    years = None if lines is None else dates.years_in(lines, now.date())
    # ``known``: dates code resolved earlier in the conversation (see dispatch).
    return {"said": Said(now, years, frozenset(known)), "resolved": [], "lines": lines}


def resolved(ctx: dict[str, Any]) -> list[dict[str, str]]:
    """What each date argument turned out to mean, for the tool's result:
    the model reads the date and its weekday here, and never works one out."""
    return list(ctx["resolved"])


def _said(info: ValidationInfo) -> Said:
    found = (info.context or {}).get("said")
    return found if isinstance(found, Said) else Said(datetime.now(UTC))


# How many of the user's last lines are searched for the phrase the model used.
_RECENT_LINES = 12
# How a resolved date is compared with the phrase in the user's message.
_WHOLE, _FIRST_DAY = "whole", "first day"


def _note(
    info: ValidationInfo,
    words: str,
    means: str,
    span: tuple[date | None, date],
    compare: str | None = _WHOLE,
) -> None:
    if info.context is None or "resolved" not in info.context:
        return
    entry = {"said": words, "means": means}
    if compare is not None:
        entry.update(_what_the_user_said(info.context, words, span, compare))
    info.context["resolved"].append(entry)


def _what_the_user_said(
    ctx: dict[str, Any], words: str, span: tuple[date | None, date], compare: str
) -> dict[str, str]:
    """When the model's phrase isn't the user's and means other days than
    the phrase in their message, say so in the result: "two weeks ago"
    went in as "last two weeks", and the reply was about the wrong days.
    Nothing is refused: a turn can look up other days on purpose.

    Only for fields that look back, as the user's phrases are read here;
    a month field matches on the month's first day, since a month in
    progress ends today in one reading and at its end in the other."""
    lines: list[str] | None = ctx.get("lines")
    if not lines:
        return {}
    said: Said = ctx["said"]
    theirs = _with_halves(dates.phrases_in(lines[-1], said), said)
    if not theirs:
        return {}
    # The user's own phrase, from this message or a recent one, is theirs
    # to use. A piece of a longer phrase isn't: "yesterday" out of "day
    # before yesterday" is another day.
    recent = {
        p
        for line in lines[-_RECENT_LINES:]
        for p, _ in _with_halves(dates.phrases_in(line, said), said)
    }
    # "June" out of "from june" is the same word, used for a start.
    recent |= {re.sub(r"^(?:from|since) ", "", p) for p in recent}
    # Two of their phrases joined ("yesterday and today") are theirs too.
    if all(piece.strip() in recent for piece in dates.plain(words).split(" and ")):
        return {}
    if compare == _FIRST_DAY:
        matched = any(named[0] == span[0] for _, named in theirs)
    else:
        matched = any(named == span for _, named in theirs)
    if matched:
        return {}
    return {
        "but_the_user_said": "; ".join(f"'{phrase}' = {_span(*named)}" for phrase, named in theirs)
    }


def _only_words(value: Any, info: ValidationInfo) -> None:
    """From the model, a date argument is words or nothing. A number would
    skip the resolver and be read as a Unix timestamp."""
    lines = (info.context or {}).get("lines")
    if lines is not None and value is not None and not isinstance(value, str):
        raise ValueError(
            "Pass the date in the user's words, as text ('yesterday', 'june'), not as a number."
        )


def _with_halves(
    phrases: list[tuple[str, tuple[date | None, date]]], said: Said
) -> list[tuple[str, tuple[date | None, date]]]:
    """The user's phrases, and each half of one that joins two ("compare
    this month to last month", "change it from friday to saturday"): the
    two are looked up or used one at a time."""
    out = list(phrases)
    for phrase, _ in phrases:
        halves = re.split(
            r" (?:to|till|until|through|-|and) ", re.sub(r"^(?:from|between) ", "", phrase)
        )
        if len(halves) != 2:
            continue
        for half in halves:
            try:
                out.append((half, dates.period(half, said)))
            except dates.DateError:
                continue
    return out


def _words(value: Any) -> str | None:
    """The model's words, or None when there is nothing to resolve: no
    value, a blank, or a date that code already made."""
    if isinstance(value, str) and value.strip():
        return value
    return None


def _blank(value: Any) -> bool:
    return isinstance(value, str) and not value.strip()


# ---------------------------------------------------------------------------
# One field
# ---------------------------------------------------------------------------


def _day(
    direction: Direction, month_ok: bool, starts: dates.Starts = None
) -> Callable[[Any, ValidationInfo], Any]:
    def validate(value: Any, info: ValidationInfo) -> Any:
        _only_words(value, info)
        words = _words(value)
        if words is None:
            return None if _blank(value) else value
        found = dates.day(words, _said(info), direction, month_ok=month_ok, starts=starts)
        # Looking forward, the user's "kal" is tomorrow; their phrases are
        # only read looking back, so nothing is compared.
        _note(
            info,
            words,
            dates.spoken(found),
            (found, found),
            _WHOLE if direction == "back" else None,
        )
        return found

    return validate


def _month(direction: Direction) -> Callable[[Any, ValidationInfo], Any]:
    def validate(value: Any, info: ValidationInfo) -> Any:
        _only_words(value, info)
        words = _words(value)
        if words is None:
            return None if _blank(value) else value
        found = dates.month(words, _said(info), direction)
        _note(info, words, f"{found:%B %Y}", (found, found), _FIRST_DAY)
        return f"{found:%Y-%m}"

    return validate


def _pay_by(value: Any, info: ValidationInfo) -> Any:
    _only_words(value, info)
    words = _words(value)
    if words is None:
        return None if _blank(value) else value
    day = _promised_day(words.lower(), _said(info).now)
    if day is None:
        return None
    try:
        found = dates.day(day, _said(info), "forward")
    except dates.YearNotSaidError:
        raise  # a date the model worked out: it must pass the caller's words
    except dates.DateError:
        # "Next week", "after salary": the promise is still worth keeping,
        # without a day. A call has no rounds to spare for a retry.
        return None
    _note(info, words, dates.spoken(found), (found, found), None)
    return found.isoformat()


_PART = r"(?:morning|afternoon|evening|night)"
_MONTH_WORD = re.compile(r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*")


def _promised_day(text: str, now: datetime) -> str | None:
    """The day in a pay-by phrase, as words for the resolver. A time said
    with it is dropped ("friday at 5", "tomorrow by 5pm"); a time with no
    day is today, or tomorrow once that time has gone ("by morning", said
    in the evening). None when there is no day or time in it at all."""
    outright = re.search(rf"\btonight\b|\bthis {_PART}\b", text) is not None
    text = re.sub(rf"\btonight\b|\bthis {_PART}\b", "today", text)
    text = re.sub(r"^\s*within\s+", "in ", text)
    hours: list[tuple[int, int]] = []  # hour and minute, on the 24-hour clock

    def clock(match: re.Match[str]) -> str:
        hour, minute = int(match[1]), int(match[2] or 0)
        if match[3]:
            hours.append((hour % 12 + (12 if match[3].lower() == "p" else 0), minute))
        elif hour <= 12:
            # "By 5:30": morning or evening, as a bare "at 5" is.
            hours.extend([(hour % 12, minute), (hour % 12 + 12, minute)])
        else:
            hours.append((hour % 24, minute))
        return " "

    text = re.sub(r"\b(\d{1,2})(?::(\d{2}))?\s*([ap])\.?m\.?(?=\s|$)", clock, text)
    text = re.sub(r"\b(\d{1,2}):(\d{2})\b()", clock, text)
    for word, hour in (("noon", 12), ("midday", 12), ("midnight", 23)):
        if re.search(rf"\b(?:12 )?{word}\b", text):
            hours.append((hour, 59 if word == "midnight" else 0))
            text = re.sub(rf"\b(?:12 )?{word}\b", " ", text)
    part = re.search(rf"\b({_PART})\b", text)
    said_a_time = part is not None or re.search(r"\bat\b", text) is not None
    said_by = re.search(r"\b(?:by|before)\b", text) is not None
    text = re.sub(rf"\b(?:on or before|by|before|at|early|late|the|{_PART})\b", " ", text)
    words = re.sub(r"\bin\s*$|\bin (?=\s|$)", " ", text).split()  # "5 in the [evening]"
    numbers = [w for w in words if w.isdigit()]
    others = [w for w in words if not w.isdigit()]
    # A bare number from 1 to 12 beside a time word is an hour, as for a
    # moment ("by 5 in the evening", "friday at 5"), unless it sits with a
    # month ("5 dec"). "By 20 evening" is the 20th.
    if said_by and not said_a_time and len(numbers) == 1 and 1 <= int(numbers[0]) <= 12:
        # "Today by 5", "by 9 tonight": an hour. "By 5" alone could be the
        # hour or the 5th: no day is kept, not a guess three weeks out.
        if not others:
            return None
        if not any(_MONTH_WORD.fullmatch(w) for w in others):
            words = others
    elif (
        said_a_time
        and len(numbers) == 1
        and 1 <= int(numbers[0]) <= 12
        and not any(_MONTH_WORD.fullmatch(w) for w in others)
    ):
        hour = int(numbers[0])
        hours += (
            [(dates.hour_in(hour, part[1]), 0)] if part else [(hour % 12, 0), (hour % 12 + 12, 0)]
        )
        words = others
    elif part and not words:
        hours.append((dates.nominal_hour(part[1]), 0))
    if words:
        return " ".join(words)
    if not hours:
        return None
    ahead = any(at > (now.hour, now.minute) for at in hours)
    return "today" if outright or ahead else "tomorrow"


def _a_month_to_resolve_later(value: Any, info: ValidationInfo) -> Any:
    """Checked now (a year the user didn't say is refused), resolved by the
    handler: which year a bare month means depends on the transaction."""
    _only_words(value, info)
    words = _words(value)
    if words is None:
        return None if _blank(value) else value
    dates.month(words, _said(info), near=_said(info).today)
    return words


# Something that happened: the latest such day so far.
PastDay = Annotated[date | None, BeforeValidator(_day("back", False)), _WORDS_OR_NOTHING]
# Something that starts: the next such day. A month alone is its 1st, and
# a date that names its month is this month's even when it has passed
# ("a rule from 1 december", set up on the 12th).
ComingDay = Annotated[
    date | None, BeforeValidator(_day("forward", True, "named")), _WORDS_OR_NOTHING
]
# The same for something that covers whole months, like a budget: "from
# the 1st" is this month's 1st.
MonthStartDay = Annotated[
    date | None, BeforeValidator(_day("forward", True, "all")), _WORDS_OR_NOTHING
]
# A month to look up, as "YYYY-MM".
PastMonth = Annotated[str, BeforeValidator(_month("back")), _WORDS]
PastMonthOrNone = Annotated[str | None, BeforeValidator(_month("back")), _WORDS_OR_NOTHING]
# The day a payment is promised by, as an ISO date.
PayBy = Annotated[str | None, BeforeValidator(_pay_by), _WORDS_OR_NOTHING]
# The first month of a spread, for the handler to place near the purchase.
SpreadMonth = Annotated[
    str | date | None, BeforeValidator(_a_month_to_resolve_later), _WORDS_OR_NOTHING
]
# Filled by a model's own validator (see ``moment_in`` and ``month_in``).
Moment = Annotated[datetime | None, _WORDS_OR_NOTHING]
NearMonth = Annotated[date | None, _WORDS_OR_NOTHING]


def month_near(value: str | date, near: date, zone: ZoneInfo) -> date:
    """A :data:`SpreadMonth` resolved: the first day of the month closest
    to ``near``."""
    if isinstance(value, date):
        return value.replace(day=1)
    return dates.month(value, Said(datetime.now(zone)), near=near)


# ---------------------------------------------------------------------------
# Fields that depend on each other (a model's "before" validator calls these)
# ---------------------------------------------------------------------------


def moment_in(data: dict[str, Any], key: str, info: ValidationInfo) -> date:
    """Resolve ``data[key]`` to the moment it names, in place. Returns the
    user's own date of that moment (today when there is none)."""
    said = _said(info)
    _only_words(data.get(key), info)
    words = _words(data.get(key))
    if words is None:
        if _blank(data.get(key)):
            data[key] = None
        value = data.get(key)
        if isinstance(value, datetime) and value.tzinfo is not None:
            return value.astimezone(said.now.tzinfo).date()
        return value.date() if isinstance(value, datetime) else said.today
    found = dates.moment(words, said)
    if found != said.now:
        _note(info, words, f"{dates.spoken(found.date())}, {found:%H:%M}", (found.date(),) * 2)
    data[key] = found.astimezone(UTC)
    return found.date()


def month_in(data: dict[str, Any], key: str, info: ValidationInfo, *, near: date) -> None:
    """Resolve ``data[key]`` to the first day of the month closest to
    ``near``, in place."""
    _only_words(data.get(key), info)
    words = _words(data.get(key))
    if words is None:
        if _blank(data.get(key)):
            data[key] = None
        return
    found = dates.month(words, _said(info), near=near)
    # "June next year" for the user's "june" is another June: compared on
    # the month's first day, like a month that is looked up.
    _note(info, words, f"{found:%B %Y}", (found, found), _FIRST_DAY)
    data[key] = found


# ---------------------------------------------------------------------------
# A period to look up
# ---------------------------------------------------------------------------


class InPeriod(BaseModel):
    """Arguments with a ``period``: the model passes the words, the
    handler reads ``start_date`` and ``end_date``."""

    period: str | None = Field(default=None, description=PERIOD)
    start_date: SkipJsonSchema[date | None] = None
    end_date: SkipJsonSchema[date | None] = None

    @model_validator(mode="before")
    @classmethod
    def _resolve_period(cls, data: Any, info: ValidationInfo) -> Any:
        if not isinstance(data, dict):
            return data
        data = dict(data)
        said = _said(info)
        words = _words(data.get("period"))
        if words is not None:
            start, end = dates.open_period(words, said)
            _note(info, words, _span(start, end), (start, end))
            data["start_date"], data["end_date"] = start, end
            return data
        # A model that sends the two ends itself gets the same rules,
        # and a range that runs forward from its start.
        for key in ("period", "start_date", "end_date"):
            _only_words(data.get(key), info)
        first, last = _words(data.get("start_date")), _words(data.get("end_date"))
        if first is not None and last is not None:
            start, end = dates.period(f"{first} to {last}", said)
            _note(info, f"{first} to {last}", _span(start, end), (start, end))
            data["start_date"], data["end_date"] = start, end
            return data
        for key in ("start_date", "end_date"):
            ends = _words(data.get(key))
            if ends is not None:
                data[key] = dates.day(ends, said, "back")
                _note(info, ends, dates.spoken(data[key]), (data[key], data[key]))
            elif _blank(data.get(key)):
                data[key] = None
        return data


def _span(start: date | None, end: date) -> str:
    if start is None:
        return f"everything up to {dates.spoken(end)}"
    if start == end:
        return dates.spoken(start)
    return f"{dates.spoken(start)} to {dates.spoken(end)}"
