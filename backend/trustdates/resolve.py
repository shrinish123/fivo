"""A checked structure to calendar dates.

The structure says what was said; the policy says what the field is for:

- ``LOOKUP``: a stretch of the past to look up. Ends with "this" stop at today.
- ``PAST``: the day something happened. Never after today.
- ``COMING``: the day something starts. Never before today.
- ``SPREAD``: the first month of a spread, nearest the purchase.

Where the words leave a choice ("friday", "the 5th", "june"), each policy
has one rule. Where no rule settles it, or the answer breaks the policy, the
result is ``Ask`` with a reason: the model asks the user, it does not guess.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass, replace
from datetime import date, timedelta
from typing import Any, Literal, cast

from trustdates import ir

Policy = Literal["lookup", "past", "coming", "period", "due", "spread"]
LOOKUP: Policy = "lookup"
PAST: Policy = "past"
COMING: Policy = "coming"
# Where a stretch starts (a budget): "from this month" is its first day.
PERIOD: Policy = "period"
# A deadline ("pay by"): a stretch means its last day, "this month" the 31st.
DUE: Policy = "due"
SPREAD: Policy = "spread"

# A lookup may not run this far past today: "january to december", asked on
# 3 January, would be mostly days still to come.
FAR_AHEAD = timedelta(days=60)


@dataclass(frozen=True)
class Day:
    day: date


@dataclass(frozen=True)
class Span:
    start: date | None  # None: from the beginning ("till 5 nov")
    end: date


@dataclass(frozen=True)
class MonthOf:
    first: date


@dataclass(frozen=True)
class Ask:
    reason: str


Result = Day | Span | MonthOf | Ask


# Why a past-only field refuses a day still to come.
NOT_YET = "that hasn't happened yet."


class _UnclearError(Exception):
    pass


# ---------------------------------------------------------------------------
# Calendar arithmetic
# ---------------------------------------------------------------------------


def _month_start(d: date) -> date:
    return d.replace(day=1)


def _month_end(d: date) -> date:
    return d.replace(day=calendar.monthrange(d.year, d.month)[1])


def _add_months(d: date, n: int) -> date:
    index = d.year * 12 + d.month - 1 + n
    y, m = divmod(index, 12)
    return date(y, m + 1, min(d.day, calendar.monthrange(y, m + 1)[1]))


def _real(y: int, m: int, d: int) -> date:
    try:
        return date(y, m, d)
    except ValueError:
        raise _UnclearError(f"{calendar.month_name[m]} {y} has no day {d}.") from None


def _shift(today: date, rel: ir.Rel | None, back: int = 1) -> int:
    return {"last": -back, "this": 0, "next": back, None: 0}[rel]


def _calendar(
    today: date, unit: str, rel: ir.Rel | None, back: int = 1, *, lookback: bool = True
) -> tuple[date, date]:
    k = _shift(today, rel, back)
    if unit in ("week", "weekend"):
        monday = today - timedelta(days=today.weekday()) + timedelta(weeks=k)
        if unit == "week":
            return monday, monday + timedelta(days=6)
        saturday = monday + timedelta(days=5)
        if rel == "this" and saturday > today and lookback:
            # Asked before Saturday, "this weekend" is the one just gone:
            # a lookup has nothing to find in the one to come. Something
            # that starts "this weekend" starts on the one to come.
            saturday -= timedelta(days=7)
        return saturday, saturday + timedelta(days=1)
    if unit == "month":
        first = _add_months(_month_start(today), k)
        return first, _month_end(first)
    if unit == "quarter":
        q_first = date(today.year, 3 * ((today.month - 1) // 3) + 1, 1)
        first = _add_months(q_first, 3 * k)
        return first, _month_end(_add_months(first, 2))
    if unit == "fy":  # the Indian financial year, April to March
        first_year = (today.year if today.month >= 4 else today.year - 1) + k
        return date(first_year, 4, 1), date(first_year + 1, 3, 31)
    year = today.year + k
    return date(year, 1, 1), date(year, 12, 31)


# ---------------------------------------------------------------------------
# One point
# ---------------------------------------------------------------------------

Way = Literal["back", "forward", "near"]


def _pick(candidates: list[date], today: date, way: Way, anchor: date) -> date:
    """The candidate a policy wants: the latest on or before today, the
    earliest on or after today, or the nearest to the anchor (a tie goes
    back)."""
    if way == "back":
        past = [c for c in candidates if c <= today]
        if not past:
            raise _UnclearError(NOT_YET)
        return max(past)
    if way == "forward":
        ahead = [c for c in candidates if c >= today]
        if not ahead:
            raise _UnclearError("that has already gone.")
        return min(ahead)
    return min(candidates, key=lambda c: (abs((c - anchor).days), c))


def _point(p: ir.Point, today: date, way: Way, anchor: date) -> tuple[date, date]:
    """The days a point covers."""
    if isinstance(p, ir.Offset):
        if p.unit == "day":
            d = today + timedelta(days=p.count if p.dir == "future" else -p.count)
        elif p.unit == "week":
            d = today + timedelta(weeks=p.count if p.dir == "future" else -p.count)
        else:
            months = p.count * (12 if p.unit == "year" else 1)
            d = _add_months(today, months if p.dir == "future" else -months)
        return d, d
    if isinstance(p, ir.Weekday):
        monday = today - timedelta(days=today.weekday())
        if p.week is not None:
            d = monday + timedelta(weeks=_shift(today, p.week), days=p.day)
        elif p.rel == "this" and way == "forward":
            # Something that starts or falls due "this friday": the one to
            # come, even said on a Sunday, when this week's has gone.
            d = today + timedelta(days=(p.day - today.weekday()) % 7)
        elif p.rel == "this":
            d = monday + timedelta(days=p.day)
        elif p.rel == "last":
            d = today - timedelta(days=(today.weekday() - p.day) % 7 or 7)
        elif p.rel == "next":
            d = today + timedelta(days=(p.day - today.weekday()) % 7 or 7)
        else:
            near = [monday + timedelta(weeks=w, days=p.day) for w in (-1, 0, 1)]
            d = _pick(near, today, "back" if way == "near" else way, anchor)
        return d, d
    if isinstance(p, ir.Date):
        return (d := _date(p, today, way, anchor)), d
    if isinstance(p, ir.Edge) and p.month is not None:
        first = _month(ir.Month(p.month), today, way, anchor)  # "end of november"
        d = (first if p.edge == "start" else _month_end(first)) + timedelta(days=p.shift)
        return d, d
    if isinstance(p, ir.Edge):
        start, end = _calendar(today, p.unit, p.rel, lookback=way != "forward")
        d = (start if p.edge == "start" else end) + timedelta(days=p.shift)
        return d, d
    if isinstance(p, ir.Calendar):
        return _calendar(today, p.unit, p.rel, p.back, lookback=way != "forward")
    if isinstance(p, ir.Month):
        first = _month(p, today, way, anchor)
        return first, _month_end(first)
    if isinstance(p, ir.Quarter):
        return _quarter(p, today, way)
    if p.fy:
        return date(p.year, 4, 1), date(p.year + 1, 3, 31)
    return date(p.year, 1, 1), date(p.year, 12, 31)


def _quarter(p: ir.Quarter, today: date, way: Way) -> tuple[date, date]:
    """Quarter n of a financial year (from April) or a calendar year. With
    no "this" or "last", the latest one that has started, for a lookup."""
    if p.fy is None:
        raise _UnclearError("a financial-year or a calendar-year quarter? Ask which.")
    first_month = 4 if p.fy else 1
    this_year = (
        (today.year if today.month >= first_month else today.year - 1) if p.fy else today.year
    )

    def span(year: int) -> tuple[date, date]:
        start = _add_months(date(year, first_month, 1), 3 * (p.n - 1))
        return start, _month_end(_add_months(start, 2))

    if p.rel is not None:
        return span(this_year + _shift(today, p.rel))
    start, end = span(this_year)
    if way == "back" and start > today:
        start, end = span(this_year - 1)
    return start, end


def _year_of(rel: ir.Rel | None, year: int | None, today: date) -> int | None:
    if year is not None:
        return year
    return today.year + _shift(today, rel) if rel else None


def _date(p: ir.Date, today: date, way: Way, anchor: date) -> date:
    year = _year_of(p.year_rel, p.year, today)
    if p.month is None and p.month_rel is None:
        # A bare day of the month: this month or the one beside it. The
        # month is picked first, then the day must exist in it.
        months = [_add_months(_month_start(today), k) for k in (-1, 0, 1)]
        nominal = [
            m.replace(day=min(p.day, calendar.monthrange(m.year, m.month)[1])) for m in months
        ]
        chosen = _pick(nominal, today, "back" if way == "near" else way, anchor)
        return _real(chosen.year, chosen.month, p.day)
    if p.month_rel is not None:
        first = _add_months(_month_start(today), _shift(today, p.month_rel))
        return _real(first.year, first.month, p.day)
    assert p.month is not None
    if year is not None:
        return _real(year, p.month, p.day)
    candidates = []
    for y in (today.year - 1, today.year, today.year + 1):
        if p.day <= calendar.monthrange(y, p.month)[1]:
            candidates.append(date(y, p.month, p.day))
    if not candidates:  # 29 Feb with no leap year near
        raise _UnclearError(f"no {p.day} {calendar.month_abbr[p.month]} in a year near this one.")
    chosen = _pick(candidates, today, way, anchor)
    if abs(chosen.year - today.year) > 1:
        raise _UnclearError(f"no {p.day} {calendar.month_abbr[p.month]} in a year near this one.")
    return chosen


def _month(p: ir.Month, today: date, way: Way, anchor: date) -> date:
    year = _year_of(p.year_rel, p.year, today)
    if year is not None:
        return date(year, p.month, 1)
    this = _month_start(today)
    candidates = [date(today.year + k, p.month, 1) for k in (-1, 0, 1)]
    if p.rel == "last":
        return max(c for c in candidates if c < this)
    if p.rel == "next":
        return min(c for c in candidates if c > this)
    if p.rel == "this":
        return date(today.year, p.month, 1)
    if way == "back":
        return max(c for c in candidates if c <= this)
    if way == "forward":
        return min(c for c in candidates if c >= this)
    return min(
        candidates, key=lambda c: (abs((c.year - anchor.year) * 12 + c.month - anchor.month), c)
    )


# ---------------------------------------------------------------------------
# A whole structure, by policy
# ---------------------------------------------------------------------------


def _lend(a: ir.Point, b: ir.Point, names: tuple[str, ...]) -> ir.Point:
    """``a`` with the values of ``names`` taken from ``b``, when ``a`` has
    none of them and can hold them."""
    if not all(hasattr(a, n) and hasattr(b, n) for n in names):
        return a
    if all(getattr(a, n) is None for n in names) and any(getattr(b, n) is not None for n in names):
        return cast(ir.Point, replace(cast(Any, a), **{n: getattr(b, n) for n in names}))
    return a


def _share(start: ir.Point, end: ir.Point) -> tuple[ir.Point, ir.Point]:
    """What one end of a range lends the other: a month or year said once
    ("1 to 15 nov", "june to august 2025"), a week said once ("monday to
    friday last week"). Either end may carry it; the meaning is the same."""
    if isinstance(start, ir.Date) and isinstance(end, ir.Date):
        start, end = (
            _lend(start, end, ("month", "month_rel")),
            _lend(end, start, ("month", "month_rel")),
        )
    start, end = _lend(start, end, ("year", "year_rel")), _lend(end, start, ("year", "year_rel"))
    if (
        isinstance(start, ir.Weekday)
        and isinstance(end, ir.Weekday)
        and start.rel is None
        and end.rel is None
    ):
        start, end = _lend(start, end, ("week",)), _lend(end, start, ("week",))
    return start, end


def _fixed(p: ir.Point) -> bool:
    """A point fixed on the calendar rather than counted from today."""
    if isinstance(p, ir.Date):
        return p.year is None and p.year_rel is None and p.month_rel is None
    if isinstance(p, ir.Month):
        return p.year is None and p.year_rel is None and p.rel is None
    if isinstance(p, ir.Weekday):
        return p.rel is None and p.week is None
    return False


def _range(node: ir.Range, today: date) -> tuple[date, date]:
    start_p, end_p = _share(node.start, node.end)
    s, e = node.start, node.end
    if (
        isinstance(s, ir.Date)
        and s.month is None
        and s.month_rel is None
        and isinstance(e, ir.Date)
        and s.day > e.day
    ):
        # "28 to 3 nov": the 28th borrowed November, but runs from October's.
        end = _point(end_p, today, "back", today)[1]
        before = _add_months(_month_start(end), -1)
        start = _real(before.year, before.month, s.day)
    else:
        start = _point(start_p, today, "back", today)[0]
        end_span = _point(end_p, today, "back", today)
        if _fixed(end_p) and end_span[1] < start:
            # A range runs forward from its start: "25 dec to 2 jan".
            end_span = _point(end_p, start, "forward", start)
        end = end_span[1]
    if start > end:
        raise _UnclearError("it ends before it starts.")
    if end - start > timedelta(days=366):
        raise _UnclearError("it runs for more than a year.")
    return start, end


def resolve(node: ir.Node, today: date, policy: Policy, anchor: date | None = None) -> Result:
    try:
        return _resolve(node, today, policy, anchor or today)
    except _UnclearError as exc:
        return Ask(str(exc))


def _resolve(node: ir.Node, today: date, policy: Policy, anchor: date) -> Result:
    if policy == LOOKUP:
        if isinstance(node, ir.Rolling):
            if node.unit == "day":
                start = today - timedelta(days=node.count - 1)
            elif node.unit == "week":
                start = today - timedelta(weeks=node.count) + timedelta(days=1)
            else:
                months = node.count * (12 if node.unit == "year" else 1)
                start = _add_months(today, -months) + timedelta(days=1)
            return Span(start, today)
        if isinstance(node, ir.Range):
            start, end = _range(node, today)
            end = min(end, today) if start <= today else end  # "last month to this month"
        elif isinstance(node, ir.Since):
            first, last = _point(node.start, today, "back", today)
            start, end = (last + timedelta(days=1) if node.after else first), today
        elif isinstance(node, ir.Until):
            first, last = _point(node.end, today, "back", today)
            end = first - timedelta(days=1) if node.before else last
            # "Till the 10th": the month up to it; "till friday": the week.
            # Up to a whole stretch ("before november") has no start.
            begin: date | None = None
            if isinstance(node.end, ir.Date):  # "before the 15th": from the 1st
                begin = _month_start(first)
            elif isinstance(node.end, ir.Weekday):
                begin = first - timedelta(days=first.weekday())
            if begin is not None and begin > end:
                begin = None  # "before the 1st": nothing of that month
            return Span(begin, min(end, today))
        else:
            start, end = _point(node, today, "back", today)
            if (
                isinstance(node, (ir.Calendar, ir.Month, ir.Year, ir.Quarter))
                and start <= today <= end
            ):
                end = today  # a stretch in progress stops at today
        if start > today:
            raise _UnclearError("that hasn't started yet: there is nothing to look up.")
        if end > today + FAR_AHEAD:
            raise _UnclearError("most of it is still to come; ask which year is meant.")
        return Span(start, end)

    if policy == SPREAD:
        if isinstance(node, (ir.Month, ir.Date)):
            return MonthOf(_month_start(_point(node, today, "near", anchor)[0]))
        if isinstance(node, ir.Edge) and node.month is not None:  # "from the start of june"
            return MonthOf(_month_start(_point(node, today, "near", anchor)[0]))
        if isinstance(node, (ir.Calendar, ir.Edge)) and getattr(node, "unit", None) == "month":
            return MonthOf(_month_start(_point(node, today, "back", anchor)[0]))
        if isinstance(node, ir.Offset):  # "starting now", "from next week"
            return MonthOf(_month_start(_point(node, today, "back", anchor)[0]))
        raise _UnclearError("a spread starts in a month: ask which month.")

    if policy in (COMING, PERIOD, DUE) and isinstance(node, ir.Since) and node.after:
        # "After the 20th": the day after it, still to come.
        start = _point(node.start, today, "forward", anchor)[1] + timedelta(days=1)
        if policy == DUE or start < today:
            raise _UnclearError("that has already gone." if start < today else "ask which day.")
        return Day(start)
    if policy in (COMING, PERIOD, DUE) and isinstance(node, ir.Since):
        # "Since the 1st": a start already behind, said as such.
        start = _point(node.start, today, "back", anchor)[0]
        if start < _add_months(_month_start(today), -1):
            raise _UnclearError(
                "that start is long past, and every occurrence since would be added: "
                "confirm the start with the user."
            )
        return Day(min(start, today))
    if not isinstance(node, (ir.Offset, ir.Weekday, ir.Date, ir.Edge, ir.Calendar, ir.Month)):
        raise _UnclearError("this needs one day: ask which day.")
    if policy == DUE and isinstance(node, (ir.Calendar, ir.Month)):
        first, last = _point(node, today, "forward", anchor)
        if last < today:
            raise _UnclearError("that has already gone.")
        return Day(last)
    if policy == PERIOD and (
        isinstance(node, (ir.Calendar, ir.Month))
        or (isinstance(node, ir.Edge) and node.edge == "start")
    ):
        first, last = _point(node, today, "forward", anchor)
        if last < today:
            raise _UnclearError("that has already gone.")
        return Day(first)  # "from this month": from its first day
    way: Way = "back" if policy == PAST else "forward"
    if (
        way == "forward"
        and isinstance(node, ir.Date)
        and node.month is not None
        and node.year is None
        and node.year_rel is None
        and _point(node, today, "near", today)[0] < today
    ):
        # "From 5 nov", said on 14 Dec: most likely a date gone by, not next
        # November. Only the user knows.
        raise _UnclearError(
            f"{node.day} {calendar.month_abbr[node.month]} has gone this year; ask whether they "
            "mean next year."
        )
    if policy == PAST and isinstance(node, (ir.Calendar, ir.Month)):
        raise _UnclearError("this needs one day, not a whole stretch: ask which day.")
    start, _ = _point(node, today, way, anchor)
    if policy == PAST and start > today:
        raise _UnclearError(NOT_YET)
    if policy in (COMING, PERIOD, DUE) and start < today:
        if (
            isinstance(node, (ir.Calendar, ir.Month))
            and _point(node, today, way, anchor)[1] >= today
        ):
            start = today  # "from this month", "starting this week": from now
        else:
            raise _UnclearError("that has already gone.")
    return Day(start)
