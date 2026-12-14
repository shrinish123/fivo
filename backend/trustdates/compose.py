"""One date said in pieces, put together by code.

A user often says a date in two places: "next month se SIP, 10 tareekh ko",
"last year's total, jan to dec". The model passes each piece's words (each
found and read by ``read``); this module joins what they read as, by a few
fixed rules, and joins nothing else:

- a month and a day of it: "next month" + "the 10th", "june" + "5 tareekh";
- a year and what it holds: "last year" + "jan to dec", "2025" + "june";
- a week and a day of it: "last week" + "friday";
- two ends of one stretch, in the order said: "oct" + "nov", "monday" +
  "yesterday" (from the first to the last).

A start said on either piece ("agle mahine se") stays a start. Pieces that
don't fit these rules don't make a date, and the model asks the user.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from itertools import product

from trustdates import ir

# Fields of a point that a year fills in.
_YEAR_FIELDS = ("year", "year_rel")


def _year(node: ir.Node) -> dict[str, object] | None:
    """What a year piece fills in: a year by number, or one counted from
    this one ("last year")."""
    if isinstance(node, ir.Year):
        # A financial year holds April to December of its first year and
        # January to March of the next.
        return {"year": node.year, "fy": node.fy}
    if isinstance(node, ir.Calendar) and node.unit == "year" and node.back == 1:
        return {"year_rel": node.rel}
    return None


def _with_year(point: ir.Node, year: dict[str, object]) -> ir.Node | None:
    """A month or a day of a month, given the year it had none of."""
    year = dict(year)
    if year.pop("fy", False):
        month = getattr(point, "month", None)
        if not isinstance(month, int):
            return None
        assert isinstance(year["year"], int)
        year["year"] = year["year"] + (1 if month < 4 else 0)
    if isinstance(point, ir.Month) and point.rel is None:
        free = point.year is None and point.year_rel is None
        return replace(point, **year) if free else None  # type: ignore[arg-type]
    if isinstance(point, ir.Date) and point.month is not None:
        free = point.year is None and point.year_rel is None
        return replace(point, **year) if free else None  # type: ignore[arg-type]
    return None


def _pair(a: ir.Node, b: ir.Node) -> ir.Node | None:
    """``a`` and ``b`` as one date, in this order of roles, or None."""
    # A month, and a bare day of it.
    if isinstance(b, ir.Date) and b.month is None and b.month_rel is None and b.year is None:
        if isinstance(a, ir.Month) and a.rel is None:
            return ir.Date(b.day, a.month, year=a.year, year_rel=a.year_rel)
        if isinstance(a, ir.Calendar) and a.unit == "month" and a.back == 1:
            return ir.Date(b.day, month_rel=a.rel)
    # A year, and what it holds.
    if (year := _year(a)) is not None:
        if isinstance(b, ir.Range):
            start, end = _with_year(b.start, year), _with_year(b.end, year)
            if start is not None and end is not None:
                return ir.Range(start, end)  # type: ignore[arg-type]
            return None
        return _with_year(b, year)
    # A week, and a day of it.
    if (
        isinstance(a, ir.Calendar)
        and a.unit == "week"
        and a.back == 1
        and isinstance(b, ir.Weekday)
        and b.rel is None
        and b.week is None
    ):
        return ir.Weekday(b.day, week=a.rel)
    return None


def _join(a: ir.Node, b: ir.Node) -> ir.Node | None:
    """Two pieces as one date, either way round. A start ("se", "from")
    said on one piece is kept; said on both, they don't join."""
    starts = [n for n in (a, b) if isinstance(n, ir.Since)]
    if len(starts) > 1:
        return None
    after = bool(starts) and starts[0].after
    inner_a = a.start if isinstance(a, ir.Since) else a
    inner_b = b.start if isinstance(b, ir.Since) else b
    if isinstance(inner_a, (ir.Until, ir.Rolling)) or isinstance(inner_b, (ir.Until, ir.Rolling)):
        return None
    joined = _pair(inner_a, inner_b) or _pair(inner_b, inner_a)
    if joined is None and not starts and _ends(inner_a, inner_b):
        # "oct" + "nov", "yesterday" + "today": one stretch, first to last.
        # A field that needs one day refuses it.
        joined = ir.Range(inner_a, inner_b)  # type: ignore[arg-type]
    if joined is None:
        return None
    try:
        ir._validate(joined.start if isinstance(joined, ir.Range) else joined)
        if isinstance(joined, ir.Range):
            ir._validate(joined.end)
    except ir.InvalidStructureError:
        return None
    if starts:
        if not isinstance(joined, ir._POINTS):
            return None
        return ir.Since(joined, after=after)
    return joined


_DAYS = (ir.Offset, ir.Weekday, ir.Date)


def _months(node: ir.Node) -> bool:
    return isinstance(node, ir.Month) or (isinstance(node, ir.Calendar) and node.unit == "month")


def _ends(a: ir.Node, b: ir.Node) -> bool:
    """Two ends of one stretch of the same kind: two days ("monday" and
    "yesterday") or two months ("oct" and "nov"). A week and a day, or a
    month and a day, are not."""
    return (isinstance(a, _DAYS) and isinstance(b, _DAYS)) or (_months(a) and _months(b))


def compose(pieces: Sequence[Sequence[ir.Node]]) -> list[ir.Node]:
    """Every date the pieces make together, one reading of each piece at a
    time. Empty when they don't make one."""
    out: list[ir.Node] = []
    for combo in product(*pieces):
        node: ir.Node | None = combo[0]
        for nxt in combo[1:]:
            node = _join(node, nxt) if node is not None else None
        if node is not None and node not in out:
            out.append(node)
    return out
