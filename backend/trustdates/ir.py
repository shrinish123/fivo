"""The structured form of a date expression.

A model reads the user's words and writes this structure; it never writes a
calendar date. Code checks the structure against the words (``check``) and
turns it into dates (``resolve``).

Every node is small and explicit: what was said, not what it means on a
calendar. "last friday" is ``Weekday(day=4, rel="last")``; which Friday that
is depends on today and on what the field is for, and that is the resolver's
job.

The JSON form is what a tool argument carries::

    {"type": "rolling", "count": 15, "unit": "day"}
"""

from __future__ import annotations

from dataclasses import dataclass, fields
from typing import Any, Literal, cast

Rel = Literal["last", "this", "next"]
Unit = Literal["day", "week", "month", "year"]
CalendarUnit = Literal["week", "weekend", "month", "quarter", "year", "fy"]

RELS = ("last", "this", "next")
WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


class InvalidStructureError(ValueError):
    """The structure is not well formed. The message says what is wrong."""


@dataclass(frozen=True)
class Offset:
    """A count of units before or after today: "3 days ago", "in 2 weeks",
    "yesterday" (1 day past), "today" (0 days)."""

    count: int
    unit: Unit
    dir: Literal["past", "future"] = "past"


@dataclass(frozen=True)
class Weekday:
    """ "friday", "last friday", "this monday", "friday last week"."""

    day: int  # 0 = Monday
    rel: Rel | None = None
    week: Rel | None = None


@dataclass(frozen=True)
class Date:
    """A day of a month: "the 5th", "3 nov", "5th of last month", "3 march 2025"."""

    day: int
    month: int | None = None
    month_rel: Rel | None = None
    year: int | None = None
    year_rel: Rel | None = None


@dataclass(frozen=True)
class Edge:
    """The first or last day of a week, month or year: "end of last month"."""

    edge: Literal["start", "end"]
    unit: Literal["week", "month", "year"]
    rel: Rel | None = None


@dataclass(frozen=True)
class Calendar:
    """A whole calendar stretch: "last week", "this month", "next year",
    "last to last week" (back=2)."""

    unit: CalendarUnit
    rel: Rel
    back: int = 1


@dataclass(frozen=True)
class Month:
    """A named month: "june", "last december", "june 2025"."""

    month: int
    rel: Rel | None = None
    year: int | None = None
    year_rel: Rel | None = None


@dataclass(frozen=True)
class Year:
    """A year by number: "2025"."""

    year: int


@dataclass(frozen=True)
class Rolling:
    """A count of units up to today: "last 7 days", "past 2 weeks"."""

    count: int
    unit: Unit


Point = Offset | Weekday | Date | Edge | Calendar | Month | Year


@dataclass(frozen=True)
class Range:
    """From one point to another: "1 to 15 nov", "monday to friday last week"."""

    start: Point
    end: Point


@dataclass(frozen=True)
class Since:
    """From a point up to today: "since monday", "from the 10th onwards"."""

    start: Point


@dataclass(frozen=True)
class Until:
    """Everything up to a point: "till 5 nov" (5 Nov included), or with
    ``before``, "before november" (November left out)."""

    end: Point
    before: bool = False


Node = Point | Range | Since | Until | Rolling

_TYPES: dict[str, type] = {
    "offset": Offset,
    "weekday": Weekday,
    "date": Date,
    "edge": Edge,
    "calendar": Calendar,
    "month": Month,
    "year": Year,
    "rolling": Rolling,
    "range": Range,
    "since": Since,
    "until": Until,
}
_NAMES = {cls: name for name, cls in _TYPES.items()}
_POINTS = (Offset, Weekday, Date, Edge, Calendar, Month, Year)


# ---------------------------------------------------------------------------
# JSON in and out
# ---------------------------------------------------------------------------


def parse(data: Any) -> Node:
    """A node from its JSON form. Raises ``InvalidStructureError`` with a message
    the model can act on."""
    if not isinstance(data, dict):
        raise InvalidStructureError("A date structure is a JSON object with a 'type'.")
    kind = data.get("type")
    cls = _TYPES.get(kind) if isinstance(kind, str) else None
    if cls is None:
        raise InvalidStructureError(f"Unknown type {kind!r}. Use one of: {', '.join(_TYPES)}.")
    known = {f.name for f in fields(cls)}
    extra = set(data) - known - {"type"}
    if extra:
        raise InvalidStructureError(f"'{kind}' has no field {', '.join(sorted(extra))}.")
    values: dict[str, Any] = {}
    for f in fields(cls):
        if f.name not in data or data[f.name] is None:
            continue
        value = data[f.name]
        if f.name in ("start", "end"):
            value = parse(value)
            if not isinstance(value, _POINTS):
                raise InvalidStructureError(
                    f"'{kind}.{f.name}' must be a single point, not {value}."
                )
        elif f.name == "day" and cls is Weekday and isinstance(value, str):
            if value[:3].lower() not in WEEKDAYS:
                raise InvalidStructureError(f"Unknown weekday {value!r}.")
            value = WEEKDAYS.index(value[:3].lower())
        values[f.name] = value
    try:
        node = cast(Node, cls(**values))
    except TypeError as exc:
        raise InvalidStructureError(f"'{kind}' is missing a field: {exc}") from None
    _validate(node)
    return node


def dump(node: Node) -> dict[str, Any]:
    """The JSON form of a node, with fields left at their default omitted."""
    out: dict[str, Any] = {"type": _NAMES[type(node)]}
    for f in fields(node):
        value = getattr(node, f.name)
        if value is None or value == f.default:
            continue
        if f.name in ("start", "end"):
            value = dump(value)
        elif f.name == "day" and isinstance(node, Weekday):
            value = WEEKDAYS[value]
        out[f.name] = value
    return out


def _check(ok: bool, message: str) -> None:
    if not ok:
        raise InvalidStructureError(message)


def _int(value: Any, low: int, high: int, name: str) -> None:
    _check(
        isinstance(value, int) and not isinstance(value, bool) and low <= value <= high,
        f"{name} must be a whole number from {low} to {high}.",
    )


def _rel(value: Any, name: str) -> None:
    _check(value is None or value in RELS, f"{name} must be one of {', '.join(RELS)}.")


def _validate(node: Node) -> None:
    if isinstance(node, Offset):
        _int(node.count, 0, 999, "offset.count")
        _check(
            node.unit in ("day", "week", "month", "year"), "offset.unit: day, week, month or year."
        )
        _check(node.dir in ("past", "future"), "offset.dir: past or future.")
    elif isinstance(node, Weekday):
        _int(node.day, 0, 6, "weekday.day")
        _rel(node.rel, "weekday.rel")
        _rel(node.week, "weekday.week")
        _check(not (node.rel and node.week), "weekday: give rel or week, not both.")
    elif isinstance(node, Date):
        _int(node.day, 1, 31, "date.day")
        if node.month is not None:
            _int(node.month, 1, 12, "date.month")
        _rel(node.month_rel, "date.month_rel")
        _check(not (node.month and node.month_rel), "date: give month or month_rel, not both.")
        if node.year is not None:
            _int(node.year, 1900, 2100, "date.year")
        _rel(node.year_rel, "date.year_rel")
        _check(not (node.year and node.year_rel), "date: give year or year_rel, not both.")
    elif isinstance(node, Edge):
        _check(node.edge in ("start", "end"), "edge.edge: start or end.")
        _check(node.unit in ("week", "month", "year"), "edge.unit: week, month or year.")
        _rel(node.rel, "edge.rel")
    elif isinstance(node, Calendar):
        _check(
            node.unit in ("week", "weekend", "month", "quarter", "year", "fy"),
            "calendar.unit: week, weekend, month, quarter, year or fy (April to March).",
        )
        _check(node.rel in RELS, "calendar.rel: last, this or next.")
        _int(node.back, 1, 12, "calendar.back")
        _check(node.back == 1 or node.rel == "last", "calendar.back is only for 'last'.")
    elif isinstance(node, Month):
        _int(node.month, 1, 12, "month.month")
        _rel(node.rel, "month.rel")
        if node.year is not None:
            _int(node.year, 1900, 2100, "month.year")
        _rel(node.year_rel, "month.year_rel")
        _check(not (node.year and node.year_rel), "month: give year or year_rel, not both.")
    elif isinstance(node, Year):
        _int(node.year, 1900, 2100, "year.year")
    elif isinstance(node, Rolling):
        _int(node.count, 1, 999, "rolling.count")
        _check(
            node.unit in ("day", "week", "month", "year"),
            "rolling.unit: day, week, month or year.",
        )


# ---------------------------------------------------------------------------
# What a structure claims the user said
# ---------------------------------------------------------------------------

Fact = tuple[str, Any]


def facts(node: Node) -> frozenset[Fact]:
    """Every value the structure claims came from the user's words. The
    checker requires each one to be backed by a word in the span, and every
    word in the span to be backed by the structure."""
    out: set[Fact] = set()

    def rel(value: Rel | None, unit: str | None = None) -> None:
        if value is not None:
            out.add(("rel", value))
            if unit is not None:
                out.add(("unit", unit))

    def year(value: int | None, relative: Rel | None) -> None:
        if value is not None:
            out.add(("year", value))
        rel(relative, "year")

    if isinstance(node, Offset):
        out |= {("number", node.count), ("unit", node.unit)}
        if node.count:
            out.add(("dir", node.dir))
    elif isinstance(node, Weekday):
        out.add(("weekday", node.day))
        rel(node.rel)
        rel(node.week, "week")
    elif isinstance(node, Date):
        out.add(("number", node.day))
        if node.month is not None:
            out.add(("month", node.month))
        rel(node.month_rel, "month")
        year(node.year, node.year_rel)
    elif isinstance(node, Edge):
        out |= {("edge", node.edge), ("unit", node.unit)}
        rel(node.rel)
    elif isinstance(node, Calendar):
        out |= {("unit", node.unit), ("rel", node.rel)}
        if node.back > 1:
            out.add(("back", node.back))
    elif isinstance(node, Month):
        out.add(("month", node.month))
        rel(node.rel)
        year(node.year, node.year_rel)
    elif isinstance(node, Year):
        out.add(("year", node.year))
    elif isinstance(node, Rolling):
        out |= {("rel", "last"), ("number", node.count), ("unit", node.unit)}
    elif isinstance(node, Range):
        out |= facts(node.start) | facts(node.end) | {("connector", "range")}
    elif isinstance(node, Since):
        out |= facts(node.start) | {("connector", "since")}
    elif isinstance(node, Until):
        out |= facts(node.end) | {("connector", "before" if node.before else "until")}
    return frozenset(out)
