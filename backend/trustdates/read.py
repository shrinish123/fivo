"""Date phrases in a message, read by code.

A model never writes a date, or a date's structure. It copies the user's
words for a date into a tool argument; ``find`` locates those words in the
user's messages and returns what code read them as. Code decides where a
phrase starts and ends, which number goes with which month, and what a
word like "se" or "onwards" does; the model only picks which phrase goes in
which field.

The grammar is the same for every language; only the words differ
(``lex``). It has two layers:

- A *point* is a run of date words read as one ``ir`` point: "last friday",
  "15 nov 2025", "pichle mahine ki 5 tareekh". Which point a set of words
  makes is fixed by which kinds of word are present ("rel" and "unit" make
  a calendar stretch; "number", "unit" and "dir" an offset).
- A *compound* joins points with link words, by where those words sit:
  "X to Y", "from X to Y", "X se Y tak" (a range); "since X", "X onwards",
  "X se" (since); "till X", "X tak", "before X" (until).

A message is split into runs of date words, and each run into phrases that
read as much of it as possible. A word the grammar can't fit is *unread*;
a phrase next to one is *tainted*: code isn't sure where it ends, so a
field asking for it is refused and the model asks the user.

Reading a message costs time in its length only: words are looked up in
dicts, and the grammar is fixed, so longer word lists don't slow it down.
"""

from __future__ import annotations

import calendar
import itertools
import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from typing import Any

from trustdates import ir, lex, resolve

_UNITS = ("day", "week", "month", "year")
_CLOCK_UNITS = ("minute", "hour")
# Parts of a month: first and last day, or None for the month's last.
_PARTS = {
    "w1": (1, 7),
    "w2": (8, 14),
    "w3": (15, 21),
    "w4": (22, 28),
    "h1": (1, 15),
    "h2": (16, None),
}
_STRETCHES = ("week", "weekend", "month", "quarter", "year", "fy")
_MAX_POINT = 6  # date words in one point
_MAX_PHRASE = 14  # date words in one phrase


# ---------------------------------------------------------------------------
# What a message holds
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Parse:
    node: ir.Node
    core: tuple[int, int]  # the first and last token that carry meaning
    # For a range: the tokens of each end ("1 nov" and "15 dec").
    ends: tuple[tuple[int, int], tuple[int, int]] | None = None


@dataclass(frozen=True)
class Phrase:
    first: int  # token indices, inclusive
    last: int
    text: str
    parses: tuple[Parse, ...]
    tainted: str | None = None  # a word right beside it that couldn't be read with it
    # A plain number in it that may instead be the amount, when no other
    # number in the message could be ("spent 15 nov": the 15th, or ₹15?).
    amount: str | None = None


@dataclass(frozen=True)
class Message:
    text: str  # normalised
    tokens: tuple[lex.Token, ...]
    phrases: tuple[Phrase, ...]
    unread: tuple[int, ...]  # date words no phrase holds and that can't be left out

    def words(self, first: int, last: int) -> str:
        return self.text[self.tokens[first].start : self.tokens[last].end]


# ---------------------------------------------------------------------------
# Points
# ---------------------------------------------------------------------------


def _build(facts: dict[str, Any]) -> list[ir.Node]:
    """The points a set of facts makes. Which point is fixed by which kinds
    of fact are present; anything else makes none."""
    f = dict(facts)
    if "year" in f and not date.today().year - 10 <= f["year"] <= date.today().year + 1:
        return []  # "electricity bill 5 nov 2000": an amount, not the year
    f.pop("ordword", None)  # "pehli": a day only next to "tarikh" or in a range
    marked = bool(f.pop("ordinal", False)) | bool(f.pop("daymark", False))
    keys = frozenset(f)
    n: Any = f.get("number")
    unit: Any = f.get("unit")
    rel: Any = f.get("rel")
    out: list[ir.Node] = []
    if not marked:
        if keys == {"number", "unit", "dir"} and unit in _CLOCK_UNITS:
            out.append(ir.Offset(0, "day"))  # "20 mins ago": today
        elif keys == {"number", "unit", "dir"} and unit in _UNITS:
            out.append(ir.Offset(n, unit, f["dir"]))
        elif keys == {"number", "unit"} and n == 0 and unit == "day":
            out.append(ir.Offset(0, "day"))
        elif keys == {"rel", "number", "unit"} and rel == "last" and unit in _UNITS:
            out.append(ir.Rolling(n, unit))
        elif keys == {"rel", "number", "unit"} and rel == "last" and unit == "hour" and n >= 1:
            out.append(ir.Rolling(_hour_days(n), "day"))  # "last 24 hours"
        elif keys in ({"rel", "unit"}, {"rel", "unit", "back"}) and unit in _STRETCHES:
            out.append(ir.Calendar(unit, rel, f.get("back", 1)))
        elif keys == {"weekday"}:
            out.append(ir.Weekday(f["weekday"]))
        elif keys == {"weekday", "rel"}:
            out.append(ir.Weekday(f["weekday"], rel=rel))
        elif keys == {"weekday", "rel", "unit"} and unit == "week":
            out.append(ir.Weekday(f["weekday"], week=rel))
        elif keys == {"month"}:
            out.append(ir.Month(f["month"]))
        elif keys == {"month", "rel"}:
            out.append(ir.Month(f["month"], rel=rel))
        elif keys == {"month", "year"}:
            out.append(ir.Month(f["month"], year=f["year"]))
        elif keys == {"month", "rel", "unit"} and unit == "year":
            out.append(ir.Month(f["month"], year_rel=rel))
        elif keys == {"year"}:
            out.append(ir.Year(f["year"]))
        elif keys == {"unit", "year", "fystart"} and unit == "fy":
            out.append(ir.Year(f["year"], fy=True))  # "FY2024-25" ("FY 2025" is asked about)
        elif keys <= {"quarter_n", "unit", "rel"} and "quarter_n" in keys:
            if unit in ("fy", "year", None):
                fy = {"fy": True, "year": False, None: None}[unit]
                out.append(ir.Quarter(f["quarter_n"], fy=fy, rel=rel))
        elif keys == {"unit"} and unit == "weekend":
            out.append(ir.Calendar("weekend", "this"))  # "over the weekend": the latest one
        elif keys == {"every", "weekday"}:
            out.append(ir.Weekday(f["weekday"]))  # "every saturday": the next one, for a start
        elif keys in ({"edge", "unit"}, {"edge", "unit", "rel"}) and unit in (
            "week",
            "month",
            "quarter",
            "year",
            "fy",
        ):
            out.append(ir.Edge(f["edge"], unit, rel))
        elif keys == {"edge", "month"}:
            out.append(ir.Edge(f["edge"], "month", month=f["month"]))
    if isinstance(n, int) and 1 <= n <= 31:
        rest = keys - {"number"}
        if rest == {"month"}:
            out.append(ir.Date(n, f["month"]))
        elif rest == {"month", "year"}:
            out.append(ir.Date(n, f["month"], year=f["year"]))
        elif rest == {"month", "rel", "unit"} and unit == "year":
            out.append(ir.Date(n, f["month"], year_rel=rel))
        elif marked and not rest:
            out.append(ir.Date(n))
        elif marked and rest == {"rel", "unit"} and unit == "month":
            out.append(ir.Date(n, month_rel=rel))
    valid = []
    for node in out:
        try:
            for part in (node.start, node.end) if isinstance(node, ir.Range) else (node,):
                ir._validate(part)
        except ir.InvalidStructureError:
            continue
        valid.append(node)
    return valid


def _ordered(combo: Sequence[lex.Reading]) -> bool:
    """Whether the words sit in an order that makes one point: a plain
    number next to the unit, month or day marker it counts ("2 din pehle",
    not "din pehle 450"); a year next to its month or day; "last" before
    what it qualifies; "ago" or "in" at an edge."""
    used = [dict(r) for r in combo if r]

    def has(k: int, keys: set[str]) -> bool:
        return 0 <= k < len(used) and bool(keys & set(used[k]))

    for k, r in enumerate(used):
        own = set(r)
        if own == {"number"} and not (
            has(k - 1, {"unit", "month", "daymark"}) or has(k + 1, {"unit", "month", "daymark"})
        ):
            return False
        if (
            own == {"year"}
            and len(used) > 1
            and not (has(k - 1, {"month", "number", "unit"}) or has(k + 1, {"month"}))
        ):
            return False
        if own == {"rel"} and not (
            has(k + 1, {"unit", "weekday", "month", "number", "quarter_n"})
            # Said after: "teen mahine pichle wale" (the last three months).
            or (k == len(used) - 1 and k >= 2 and has(k - 1, {"unit"}) and has(k - 2, {"number"}))
        ):
            return False
        if own == {"dir"} and 0 < k < len(used) - 1:
            return False
    return True


def _piece(code: str, month: ir.Node) -> ir.Range | None:
    """The days of a piece of a month: w1-w4 (the Nth week), wl (its last
    seven days), h1 and h2 (its halves), fN (its first N days)."""
    first: int
    last: int | None
    if code.startswith("f"):
        first, last = 1, int(code[1:])
    else:
        first, last = (1, None) if code == "wl" else _PARTS[code]
    if isinstance(month, ir.Month) and month.rel is None and month.year_rel is None:
        m, y = month.month, month.year
        if y is not None:  # a known month: its last day is known
            end_day = calendar.monthrange(y, m)[1]
            lo = end_day - 6 if code == "wl" else first
            return ir.Range(ir.Date(lo, m, year=y), ir.Date(last or end_day, m, year=y))
        end: ir.Point = ir.Date(last, m) if last else ir.Edge("end", "month", month=m)
        start: ir.Point = (
            ir.Edge("end", "month", month=m, shift=-6) if code == "wl" else ir.Date(first, m)
        )
        return ir.Range(start, end)
    if isinstance(month, ir.Calendar) and month.unit == "month" and month.back == 1:
        rel = month.rel
        end = ir.Date(last, month_rel=rel) if last else ir.Edge("end", "month", rel)
        start = (
            ir.Edge("end", "month", rel, shift=-6)
            if code == "wl"
            else ir.Date(first, month_rel=rel)
        )
        return ir.Range(start, end)
    return None


def _keys(token: lex.Token) -> list[set[str]]:
    return [{k for k, _ in r} for r in token.readings]


def _how_long(a: lex.Token, b: lex.Token) -> bool:
    """Two words that say how long or how often, never when: "6 months",
    "12 mahine", "every month", "per week"."""
    counts = any(k and k <= {"number", "year"} for k in _keys(a)) or any(
        k == {"every"} for k in _keys(a)
    )
    return counts and any(k == {"unit"} for k in _keys(b))


def _bare_day(token: lex.Token) -> int | None:
    """A number alone that could be a day of the month ("1" in "1 to 15 nov")."""
    for r in token.readings:
        if {k for k, _ in r} in ({"number"}, {"number", "ordword"}):
            n = dict(r)["number"]
            if isinstance(n, int) and 1 <= n <= 31:
                return n
    return None


def _plain_day(p: Parse) -> bool:
    """A bare number read as a day only because a link bounds it ("15 tak")."""
    return isinstance(p.node, ir.Date) and p.node.month is None and p.core[0] == p.core[1]


def _safe_to_leave(token: lex.Token) -> bool:
    """A date word that may be left out of every phrase without making the
    message unreadable: an amount ("paid 500"), an ordinary word ("I may"),
    a word that may mean nothing ("in"), a link with nothing to join, or a
    day marker on its own."""
    if token.text in lex.listed("ordinary") or token.optional:
        return True
    if all({k for k, _ in r} in ({"rel"}, {"dir"}, {"nth"}) for r in token.readings):
        # "came back yesterday", "पहिला हप्ता": a qualifier with nothing to qualify
        return True
    return all(
        {k for k, _ in r} <= {"number", "year", "ordword", "nth"}
        or {k for k, _ in r} <= {"link", "daymark", "every"}
        for r in token.readings
    )


class _Run:
    """One run of date words, read with a chart: every stretch of its date
    words is read once."""

    def __init__(self, tokens: Sequence[lex.Token], items: list[int]) -> None:
        self.tokens = tokens
        self.items = items  # token indices of the run's date words
        self._points: dict[tuple[int, int], list[Parse]] = {}
        self._nodes: dict[tuple[int, int], list[Parse]] = {}

    def tok(self, i: int) -> lex.Token:
        return self.tokens[self.items[i]]

    def links(self, i: int) -> frozenset[str]:
        return self.tok(i).links()

    def points(self, a: int, b: int) -> list[Parse]:
        """Points made by items a..b-1."""
        if (a, b) in self._points:
            return self._points[a, b]
        out: list[Parse] = []
        if 0 < b - a <= _MAX_POINT:
            options = [
                [r for r in self.tok(i).readings if not any(k == "link" for k, _ in r)]
                for i in range(a, b)
            ]
            if all(options):
                seen: set[tuple[ir.Node, tuple[int, int]]] = set()
                for combo in itertools.product(*options):
                    used = [a + k for k, r in enumerate(combo) if r]
                    if not used:
                        continue
                    clash = False
                    facts: dict[str, Any] = {}
                    for r in combo:
                        for key, v in r:
                            if key in facts and key not in ("daymark", "ordinal"):
                                clash = True  # a marker may repeat ("1ஆம் தேதி")
                            facts[key] = v
                    if clash or not _ordered(combo):
                        continue
                    core = (self.items[used[0]], self.items[used[-1]])
                    for node in _build(facts):
                        if (node, core) not in seen:
                            seen.add((node, core))
                            out.append(Parse(node, core))
        if (
            b - a == 1
            and self.tok(a).text.isdigit()
            and (day := _bare_day(self.tok(a))) is not None
        ):
            before = self.items[a] - 1
            if before >= 0 and self.tokens[before].text in lex.listed("dayon"):
                out.append(Parse(ir.Date(day), (self.items[a], self.items[a])))  # "on 5"
        self._points[a, b] = out
        return out

    def _bounded(self, a: int, b: int, *, leading_since: bool = False) -> list[Parse]:
        """What a link can bound: a point, or a bare day ("15 tak", "till
        15", "15 se"): bounded by such a link, a number up to 31 is a day.
        After a leading "from" or "since" it isn't ("from 2 clients")."""
        out = self.nodes(a, b)
        if leading_since:
            return out
        if b - a == 1 and (day := _bare_day(self.tok(a))) is not None:
            out = [*out, Parse(ir.Date(day), (self.items[a], self.items[a]))]
        return out

    def _ends(self, a: int, b: int) -> list[tuple[ir.Point | None, int | None, Parse | None]]:
        """What items a..b-1 can be as one end of a range: a point, or a
        bare day number that borrows its month from the other end."""
        out: list[tuple[ir.Point | None, int | None, Parse | None]] = [
            (p.node, None, p) for p in self.points(a, b) if isinstance(p.node, ir._POINTS)
        ]
        if b - a == 1 and (day := _bare_day(self.tok(a))) is not None:
            out.append((None, day, None))
        return out

    def _range(self, a: int, b: int) -> Iterator[Parse]:
        opener = self.links(a)
        starts: list[tuple[int, str | None]] = [(a, None)]
        if "open" in opener:
            starts.append((a + 1, self.tok(a).text))
        stops = [b]
        if b - a >= 3 and "until_after" in self.links(b - 1):
            stops.append(b - 1)
        for s, opened in starts:
            for e in stops:
                for k in range(s + 1, e - 1):
                    joins = self.links(k)
                    if not (
                        "to" in joins
                        or "since_after" in joins
                        or ("and" in joins and opened == "between")
                    ):
                        continue
                    if opened == "between" and "and" not in joins:
                        continue
                    for p1, d1, q1 in self._ends(s, k):
                        for p2, d2, q2 in self._ends(k + 1, e):
                            start = p1 if p1 is not None else self._borrow(d1, p2)
                            end = p2 if p2 is not None else self._borrow(d2, p1)
                            if d1 is not None and d2 is not None and (opened or e < b):
                                start, end = ir.Date(d1), ir.Date(d2)  # "15 se 20 tak"
                            if start is None or end is None:
                                continue
                            lo = q1.core[0] if q1 else self.items[s]
                            hi = q2.core[1] if q2 else self.items[e - 1]
                            yield Parse(
                                ir.Range(start, end),
                                (lo, hi),
                                (
                                    (lo, q1.core[1] if q1 else self.items[k - 1]),
                                    (q2.core[0] if q2 else self.items[k + 1], hi),
                                ),
                            )

    def _part(self, a: int, b: int) -> list[str]:
        """A piece of a month said by items a..b-1: "first week", "pichle"
        aside, "aakhri hafte" (the last week), "second half"."""
        out = []
        options = [list(self.tok(i).readings) for i in range(a, b)]
        for combo in itertools.product(*options):
            facts = [dict(r) for r in combo if r]
            keys = sorted(k for f in facts for k in f)
            merged = {k: v for f in facts for k, v in f.items()}
            if keys == ["part"]:
                out.append(merged["part"])
            elif keys == ["nth", "unit"] and merged["unit"] == "week" and 1 <= merged["nth"] <= 4:
                out.append(f"w{merged['nth']}")
            elif keys == ["edge", "unit"] and merged["unit"] == "week":
                out.append("wl" if merged["edge"] == "end" else "w1")
            elif (
                keys == ["nth", "number", "unit"]
                and merged["unit"] == "day"
                and merged["nth"] == 1
                and 1 <= merged["number"] <= 28
                and set(facts[0]) == {"nth"}
            ):
                out.append(f"f{merged['number']}")  # "first ten days"
            elif (
                keys == ["number", "unit"]
                and merged["unit"] == "week"
                and 1 <= merged["number"] <= 4
                and facts[0] == {"unit": "week"}
            ):
                out.append(f"w{merged['number']}")  # "week 2", not "2 weeks"
        return out

    def _parts(self, a: int, b: int) -> Iterator[Parse]:
        """A piece of a month and the month, in either order: "first week of
        november", "nov ke pehle hafte", "गत মাসের শেষ সপ্তাহে"."""
        core = (self.items[a], self.items[b - 1])
        for k in range(a + 1, b):
            for (pa, pb), (ma, mb) in (((a, k), (k, b)), ((k, b), (a, k))):
                if pb - pa > 3:
                    continue
                for code in self._part(pa, pb):
                    for month in self.points(ma, mb):
                        node = _piece(code, month.node)
                        if node is not None:
                            yield Parse(node, core)

    def _counted(self, a: int, b: int) -> Parse | None:
        """A count of units up to today, said with "since": "15 din se",
        "दिवसांपासून" (the last 15 days)."""
        if not self.links(b - 1) & {"since_after", "sofar"}:
            return None
        if self.tok(b - 1).text in lex.listed("forward"):
            return None  # "3 months onwards": from then on, not up to today
        n = _bare_day(self.tok(a)) if self.tok(a).text.isdigit() else None
        n = n or next(
            (dict(r)["number"] for r in self.tok(a).readings if {k for k, _ in r} == {"number"}),
            None,
        )
        unit = next(
            (dict(r)["unit"] for r in self.tok(a + 1).readings if {k for k, _ in r} == {"unit"}),
            None,
        )
        if not isinstance(n, int) or not 1 <= n <= 999 or unit not in _UNITS:
            return None
        return Parse(ir.Rolling(n, unit), (self.items[a], self.items[b - 1]))

    def _month_range(self, a: int, b: int) -> Iterator[Parse]:
        """A month and a range of its days, in either order: "is mahine
        pehli se dasvi tarikh tak", "1 to 10 of last month"."""
        core = (self.items[a], self.items[b - 1])
        for k in range(a + 1, b):
            for (ma, mb), (ra, rb) in (((a, k), (k, b)), ((k, b), (a, k))):
                for m in self.points(ma, mb):
                    month = m.node
                    for r in self._range(ra, rb):
                        node = r.node
                        assert isinstance(node, ir.Range)
                        ends = (node.start, node.end)
                        if not all(
                            isinstance(e, ir.Date) and e.month is None and e.month_rel is None
                            for e in ends
                        ):
                            continue
                        fill: dict[str, Any]
                        if isinstance(month, ir.Month) and month.rel is None:
                            fill = {
                                "month": month.month,
                                "year": month.year,
                                "year_rel": month.year_rel,
                            }
                        elif (
                            isinstance(month, ir.Calendar)
                            and month.unit == "month"
                            and month.back == 1
                        ):
                            fill = {"month_rel": month.rel}
                        else:
                            continue
                        s, e = (ir.Date(x.day, **fill) for x in ends)  # type: ignore[union-attr]
                        yield Parse(ir.Range(s, e), core)

    @staticmethod
    def _borrow(day: int | None, other: ir.Point | None) -> ir.Point | None:
        """A bare day number as a range end, when the other end is a day of
        a month ("1 to 15 nov"): a date whose month the resolver lends."""
        if day is None or not isinstance(other, ir.Date):
            return None
        return ir.Date(day)  # "1 to 15 nov", "5 se 15 tarikh": the other end lends the month

    def nodes(self, a: int, b: int) -> list[Parse]:
        """Everything items a..b-1 can read as, whole."""
        if (a, b) in self._nodes:
            return self._nodes[a, b]
        out: list[Parse] = []
        if 0 < b - a <= _MAX_PHRASE:
            out += self.points(a, b)
            first, last = self.links(a), self.links(b - 1)
            during = self.tok(a).text in lex.listed("during")
            # Before the point: "since monday", "from the 10th", "till friday".
            if b - a >= 2:
                for p in self._bounded(
                    a + 1,
                    b,
                    leading_since=bool(first & {"since", "after"})
                    and not first & {"until", "before"},
                ):
                    if "after" in first and isinstance(p.node, ir._POINTS):
                        # "after the 10th": from the 11th
                        out.append(Parse(ir.Since(p.node, after=True), (self.items[a], p.core[1])))
                    if "since" in first:
                        if during and isinstance(p.node, _STRETCH_NODES):
                            out.append(p)  # "orders from last week": during it
                        elif isinstance(p.node, ir.Since):
                            out.append(Parse(p.node, (self.items[a], p.core[1])))
                        elif isinstance(p.node, ir._POINTS):
                            out.append(Parse(ir.Since(p.node), (self.items[a], p.core[1])))
                    if "sofar" in first and _to_today(p.node):
                        out.append(
                            Parse(p.node, (self.items[a], p.core[1]))
                        )  # "so far this month"
                    if not isinstance(p.node, ir._POINTS):
                        continue
                    if "until" in first:
                        out.append(Parse(ir.Until(p.node), (self.items[a], p.core[1])))
                    if "before" in first:
                        out.append(
                            Parse(ir.Until(p.node, before=True), (self.items[a], p.core[1]))
                        )
            # After the point: "somvar se", "the 10th onwards", "15 tak", "1 nov till date".
            if b - a >= 2:
                for p in self._bounded(a, b - 1) if b - 1 > a else []:
                    point = p.node if isinstance(p.node, ir._POINTS) else None
                    core = (p.core[0], self.items[b - 1])
                    if "since_after" in last:
                        if point is not None:
                            out.append(Parse(ir.Since(point), core))
                        elif isinstance(p.node, ir.Since):
                            out.append(Parse(p.node, core))  # "from the 10th onwards"
                    if "sofar" in last:
                        if _to_today(p.node):
                            out.append(Parse(p.node, p.core))  # "this year so far"
                        elif point is not None:
                            out.append(Parse(ir.Since(point), core))
                        elif isinstance(p.node, ir.Since):
                            out.append(Parse(p.node, core))
                    if point is not None and "after_after" in last and not _plain_day(p):
                        out.append(Parse(ir.Since(point, after=True), core))  # "15 ke baad"
                    if point is not None and "until_after" in last:
                        out.append(Parse(ir.Until(point), core))
                    if point is not None and "before_after" in last:
                        out.append(Parse(ir.Until(point, before=True), core))
            if b - a == 3 and (counted := self._counted(a, b)) is not None:
                out.append(counted)
            if b - a >= 3:
                out += self._range(a, b)
            if b - a >= 4:
                out += self._month_range(a, b)
            if b - a >= 2:
                out += self._parts(a, b)
        unique: dict[tuple[ir.Node, tuple[int, int]], Parse] = {}
        for p in out:
            unique.setdefault((p.node, p.core), p)
        self._nodes[a, b] = list(unique.values())
        return self._nodes[a, b]

    def segment(self) -> tuple[list[tuple[int, int]], list[int], set[int]]:
        """The phrases that read the most of this run: fewest words left
        unread, then the most date words read (ordinary words only break a
        tie), then the fewest phrases. Words
        that say how long or how often ("6 months", "every week") are read
        as that: not a date, and not unread."""
        m = len(self.items)
        best: list[_Best] = [((0, 0, 0, 0), [], [], set()) for _ in range(m + 1)]
        for i in range(m - 1, -1, -1):
            score, spans, unread, how = best[i + 1]
            safe = _safe_to_leave(self.tok(i))
            choice: _Best = (
                (score[0] - (0 if safe else 1), score[1], score[2], score[3]),
                spans,
                unread if safe else [i, *unread],
                how,
            )
            if i + 1 < m and _how_long(self.tok(i), self.tok(i + 1)):
                s2, sp2, un2, how2 = best[i + 2]
                # Read as how long: counted as read, so "4 months, start may"
                # isn't taken as "months start" (the start of a month).
                chunk: _Best = ((s2[0], s2[1] + 2, s2[2] + 2, s2[3]), sp2, un2, how2 | {i, i + 1})
                if chunk[0] > choice[0]:
                    choice = chunk
            for j in range(i + 1, min(m, i + _MAX_PHRASE) + 1):
                if not self.nodes(i, j):
                    continue
                if j - i == 1 and self.tok(i).text in lex.listed("ordinary"):
                    before = self.items[i] - 1
                    if before < 0 or self.tokens[before].text not in lex.listed("dayon"):
                        continue  # "the sun hat", "at the march": no date; "on sat" is
                s2, sp2, un2, how2 = best[j]
                # Ordinary words ("a", "do") count only to break a tie: "do navambar"
                # keeps its day, but "nov on a" never beats "15 nov".
                plain = sum(self.tok(k).text not in lex.listed("ordinary") for k in range(i, j))
                option: _Best = (
                    (s2[0], s2[1] + plain, s2[2] + (j - i), s2[3] - 1),
                    [(i, j), *sp2],
                    un2,
                    how2,
                )
                if option[0] > choice[0]:
                    choice = option
            best[i] = choice
        return best[0][1], best[0][2], best[0][3]


# A segmentation: (score, phrases, unread words, how-long words).
_Best = tuple[tuple[int, int, int, int], list[tuple[int, int]], list[int], set[int]]
_SENTENCE_END = re.compile(r"[.!?;\n]")
_YEAR = re.compile(r"\d{4}")


def _breaks(norm: str, before: lex.Token, after: lex.Token) -> bool:
    """Whether the text between two words ends a run of date words: a
    sentence end, or a comma ("last week, of which") unless a year follows
    it ("nov 5, 2025")."""
    gap = norm[before.end : after.start]
    return bool(_SENTENCE_END.search(gap)) or ("," in gap and not _YEAR.fullmatch(after.text))


_STRETCH_NODES = (ir.Calendar, ir.Month, ir.Year, ir.Quarter, ir.Offset, ir.Rolling)


@lru_cache(maxsize=4096)
def read(text: str) -> Message:
    """Every date phrase in a text."""
    tokens = lex.tokens(text)
    norm = lex.normalise(text)
    phrases: list[Phrase] = []
    unread: list[int] = []
    i = 0
    while i < len(tokens):
        if tokens[i].kind != "date":
            i += 1
            continue
        j = i
        while (
            j < len(tokens)
            and tokens[j].kind in ("date", "filler", "clock")
            and (j == i or not _breaks(norm, tokens[j - 1], tokens[j]))
        ):
            j += 1
        items = [k for k in range(i, j) if tokens[k].kind == "date"]
        run = _Run(tokens, items)
        spans, left, how = run.segment()
        unread += [items[k] for k in left]
        found = []
        for a, b in spans:
            parses = tuple(run.nodes(a, b))
            first, last = items[a], items[b - 1]
            found.append(Phrase(first, last, norm[tokens[first].start : tokens[last].end], parses))
        # A phrase right beside a date word that couldn't be read with it,
        # or beside another phrase, may be a piece of something longer.
        covered = {k for a, b in spans for k in range(a, b)}
        for n, (a, b) in enumerate(spans):
            beside = []
            for k in (a - 1, b):
                if (
                    0 <= k < len(items)
                    and k not in how
                    and (k in covered or not _safe_to_leave(run.tok(k)))
                ):
                    beside.append(run.tok(k).text)
            if beside:
                found[n] = Phrase(
                    found[n].first, found[n].last, found[n].text, found[n].parses, beside[0]
                )
        phrases += found
        i = j
    return Message(norm, tokens, tuple(_amounts(tokens, phrases)), tuple(unread))


def _plain_number(token: lex.Token) -> bool:
    """A number in digits with nothing saying it is a day ("15", not
    "15th"; not "a" or "two", which are rarely amounts)."""
    return (
        token.text.isdigit()
        and bool(token.readings)
        and all({k for k, _ in r} <= {"number", "year"} for r in token.readings)
    )


def _amounts(tokens: Sequence[lex.Token], phrases: list[Phrase]) -> list[Phrase]:
    """Mark phrases whose plain number may be the amount instead: when no
    number outside any phrase could be the amount, "spent 15 nov" is the
    15th of November or ₹15 in November, and only the user knows."""
    inside = {k for p in phrases for k in range(p.first, p.last + 1)}
    if any(_plain_number(t) for k, t in enumerate(tokens) if k not in inside):
        return phrases
    out = []
    for p in phrases:
        span = tokens[p.first : p.last + 1]
        if any("daymark" in {k for r in t.readings for k, _ in r} for t in span):
            out.append(p)  # "15 tareekh": said to be a day
            continue
        if not all(isinstance(q.node, ir._POINTS) for q in p.parses):
            out.append(p)  # "1 to 15 nov", "15 tak": the links make it a date
            continue
        plain = next((t.text for t in span if _plain_number(t)), None)
        out.append(Phrase(p.first, p.last, p.text, p.parses, p.tainted, plain))
    return out


# ---------------------------------------------------------------------------
# Finding the model's words
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Line:
    """A line the user wrote, or code wrote for them."""

    text: str
    day: date | None = None  # the user's date when it was written; None: today
    past: bool = False  # written by code, about the past only (a call's offer of yesterday)


@dataclass(frozen=True)
class Found:
    said: str
    nodes: tuple[ir.Node, ...]  # one, or more where the words allow more ("kal")
    line: Line
    amount: str | None = None  # a number in it that may be the amount instead (``Phrase``)
    alone: bool = False  # an ordinary word read as a date only because the model passed it
    # The phrase with its start word left off ("next month" of "starting next
    # month"): the same date for a field that holds a start, and only there.
    unstarted: str | None = None


@dataclass(frozen=True)
class Refused:
    reason: str


def _same(s: lex.Token, m: lex.Token) -> bool:
    """A word of ``said`` against a word of the message: the same, or the
    message word with a case ending left off ("நாள்" for "நாள்ல")."""
    if s.text == m.text:
        return s.kind == m.kind or "clock" not in (s.kind, m.kind)
    return (
        s.kind == "date"
        and len(s.text) >= 3
        and m.text.startswith(s.text)
        and s.readings == m.readings
    )


def _trim(tokens: Sequence[lex.Token]) -> list[lex.Token]:
    out = list(tokens)
    while out and out[0].kind in ("filler", "clock"):
        out.pop(0)
    while out and out[-1].kind in ("filler", "clock"):
        out.pop()
    return out


def _fixed(node: ir.Node) -> bool:
    """A node of named days only, counted from no day: "5 dec", "june",
    "end of november", "1 to 15 nov"."""
    if isinstance(node, ir.Range):
        return _fixed(node.start) and _fixed(node.end)
    if isinstance(node, ir.Since):
        return _fixed(node.start)
    if isinstance(node, ir.Until):
        return _fixed(node.end)
    if isinstance(node, ir.Date):
        return node.month is not None and node.year_rel is None
    if isinstance(node, ir.Month):
        return node.rel is None and node.year_rel is None
    if isinstance(node, ir.Edge):
        return node.month is not None
    return isinstance(node, ir.Year)  # a quarter is counted from today's year


_POLICIES = (resolve.LOOKUP, resolve.PAST, resolve.COMING, resolve.PERIOD, resolve.DUE)


def _relative(node: ir.Node, said_on: date, today: date) -> bool:
    """Whether a node's days may differ between the day it was said and
    today. Words counted from a day ("kal", "last week") always may. Named
    days may when their year moves: "10 dec", said on 3 Dec, was coming;
    read on 14 Dec it has gone."""
    if not _fixed(node):
        return True
    return any(
        resolve.resolve(node, said_on, p) != resolve.resolve(node, today, p) for p in _POLICIES
    )


def _occurrences(span: list[lex.Token], message: Message) -> Iterator[tuple[int, int]]:
    toks = message.tokens
    for i in range(len(toks) - len(span) + 1):
        if all(_same(s, m) for s, m in zip(span, toks[i : i + len(span)], strict=True)):
            yield i, i + len(span) - 1


def find(said: str, lines: Sequence[str | Line], today: date) -> Found | Refused:
    """What the user's words ``said`` read as, from the latest line that has
    them. Refused, with a reason the model can act on, when they aren't the
    user's words, aren't a whole date phrase, or can't be read."""
    span = _trim(lex.tokens(said))
    if not span:
        return Refused("'said' is empty: copy the user's words for the date.")
    for raw in reversed(lines):
        line = raw if isinstance(raw, Line) else Line(raw)
        message = read(line.text)
        refused: Refused | None = None
        for lo, hi in _occurrences(span, message):
            outcome = _at(said, lo, hi, message, line, today)
            if isinstance(outcome, Found):
                return outcome
            refused = refused or outcome
        if refused is not None:
            # The latest line with the words decides: an older copy of them
            # may be about something else.
            return refused
    text = lex.normalise(" ".join(said.split()))
    whole = re.compile(r"(?<![^\W\d_])" + re.escape(text) + r"(?![^\W\d_])")
    for raw in lines:
        line_text = raw.text if isinstance(raw, Line) else raw
        if whole.search(lex.normalise(" ".join(line_text.split()))):
            return Refused(
                f"'{said}' is cut from a longer phrase in the user's message: pass the "
                "whole phrase."
            )
    return Refused(
        f"'{said}' isn't in the user's messages. Copy their own words for the date exactly; "
        "never write a date yourself."
    )


def _at(said: str, lo: int, hi: int, message: Message, line: Line, today: date) -> Found | Refused:
    toks = message.tokens
    others = [t.text for t in toks[lo : hi + 1] if t.kind == "unknown"]
    if others:
        return Refused(
            f"'{said}' has words that aren't part of a date ({', '.join(others)}): pass only "
            "the date words."
        )
    unread = [toks[k].text for k in message.unread if lo <= k <= hi]
    if unread:
        return Refused(
            f"'{said}' can't be read as a date ({', '.join(unread)} isn't understood there). "
            "Ask the user which day they mean."
        )
    inside = [p for p in message.phrases if p.first <= hi and lo <= p.last]
    if not inside:
        if ko := _ko_day(lo, hi, message):
            return Found(said, (ko,), line)  # "5 ko"
        alone = _alone(lo, hi, message)
        if alone:
            return Found(said, alone, line, alone=True)  # "august ka total"
        return Refused(
            f"'{said}' isn't a date. If it is the user's date, ask them which day they mean."
        )
    if len(inside) > 1:
        return Refused(
            f"'{said}' holds more than one date ({'; '.join(p.text for p in inside)}): pass each "
            "in the field it belongs to, or ask the user."
        )
    phrase = inside[0]
    parses = [p for p in phrase.parses if lo <= p.core[0] and p.core[1] <= hi]
    if not (phrase.first <= lo and hi <= phrase.last):
        return Refused(
            f"'{said}' has more than the date ('{phrase.text}'): pass only the date words."
        )
    unstarted: str | None = None
    if not parses and (bare := _unstarted(lo, hi, phrase, message)) is not None:
        # The start word left off: read the rest alone, then run every check
        # below on it as on any phrase.
        parses = [Parse(n, (lo, hi)) for n in bare[0]]
        unstarted = bare[1]
    if not parses:
        half = _half(lo, hi, phrase, today)
        if half is None:
            return Refused(f"'{said}' is part of '{phrase.text}': pass exactly '{phrase.text}'.")
        parses = half
    if phrase.tainted is not None:
        return Refused(
            f"'{said}' sits right next to '{phrase.tainted}', which can't be read with it. Ask "
            "the user which day they mean."
        )
    nodes = tuple(dict.fromkeys(p.node for p in parses))
    if line.past:
        nodes = tuple(n for n in nodes if not (isinstance(n, ir.Offset) and n.dir == "future"))
    if (
        line.day is not None
        and line.day < today
        and any(_relative(n, line.day, today) for n in nodes)
    ):
        return Refused(
            f"'{said}' was said on {line.day:%a} {line.day.day} {line.day:%b}, so it may not mean "
            "the same day now. Ask the user which day they mean."
        )
    return Found(said, nodes, line, phrase.amount, unstarted=unstarted)


def _start_marker(token: lex.Token) -> bool:
    """A word that only says something starts: "starting", "from", "se",
    "ஆரம்பம்", "শুরু"."""
    if token.kind == "filler":
        return True
    return bool(token.readings) and all(
        r in (frozenset({("link", k)}) for k in ("since", "since_after", "open"))
        or r == frozenset({("edge", "start")})
        for r in token.readings
    )


def _unstarted(
    lo: int, hi: int, phrase: Phrase, message: Message
) -> tuple[tuple[ir.Node, ...], str] | None:
    """The words ``lo..hi`` read on their own, when all the phrase has
    besides them are start words. With the whole phrase's text."""
    outside = [k for k in range(phrase.first, phrase.last + 1) if not lo <= k <= hi]
    if not outside or not all(_start_marker(message.tokens[k]) for k in outside):
        return None
    inner = read(message.words(lo, hi))
    if len(inner.phrases) != 1 or inner.unread:
        return None
    nodes = tuple(dict.fromkeys(p.node for p in inner.phrases[0].parses))
    return (nodes, phrase.text) if nodes else None


# Whole stretches: "last month to this month" may be two months to compare.
_WHOLE = (ir.Calendar, ir.Month, ir.Year, ir.Quarter)


def _dated_beside(lo: int, hi: int, message: Message) -> bool:
    """Whether a date word sits next to words lo..hi, fillers skipped."""
    toks = message.tokens
    for step, k in ((-1, lo - 1), (1, hi + 1)):
        while 0 <= k < len(toks) and toks[k].kind == "filler":
            k += step
        if 0 <= k < len(toks) and toks[k].kind == "date":
            return True
    return False


def _count(number: lex.Token, unit: lex.Token) -> ir.Rolling | None:
    """A number and a unit ("7 days", "24 hrs"): the last that many."""
    n = next((dict(r)["number"] for r in number.readings if {k for k, _ in r} == {"number"}), None)
    u = next((dict(r)["unit"] for r in unit.readings if {k for k, _ in r} == {"unit"}), None)
    if not isinstance(n, int) or not 1 <= n <= 999:
        return None
    if u == "hour":
        return ir.Rolling(_hour_days(n), "day")
    return ir.Rolling(n, u) if u in _UNITS else None


def _ko_day(lo: int, hi: int, message: Message) -> ir.Date | None:
    """A day said as "5 ko" (on the 5th), read only when the model passes
    exactly it: in a message "3 ko 500 diye" is to three people."""
    toks = message.tokens
    after = hi + 1 if hi == lo else hi  # "ko" is a filler, trimmed from the words passed
    if after >= len(toks) or after != lo + 1 or toks[after].text not in lex.listed("dayon_after"):
        return None
    day = _bare_day(toks[lo]) if toks[lo].text.isdigit() else None
    return None if day is None else ir.Date(day)


def attributive(said: str, lines: Sequence[str | Line]) -> bool:
    """Whether the user's words for a day describe something else in their
    message: "tomorrow's party", "for tomorrow", "parso wali party"."""
    span = _trim(lex.tokens(said))
    for line in lines:
        message = read(line.text if isinstance(line, Line) else line)
        toks = message.tokens
        for a, b in _occurrences(span, message) if span else ():
            before = toks[a - 1].text if a > 0 else None
            after = toks[b + 1].text if b + 1 < len(toks) else None
            if before in lex.listed("attrib_before") or after in lex.listed("attrib_after"):
                return True
    return False


def _hour_days(hours: int) -> int:
    """The calendar days a count of hours back from now touches: "the last
    24 hours" is yesterday and today, since a spend has a day, not a time."""
    return -(-hours // 24) + 1


def _to_today(node: ir.Node) -> bool:
    """A stretch that already runs to today: "this year", "last 7 days"."""
    return isinstance(node, ir.Rolling) or (isinstance(node, ir.Calendar) and node.rel == "this")


def _alone(lo: int, hi: int, message: Message) -> tuple[ir.Node, ...]:
    """Words that are not read as a date in a message, read as one because
    the model passed exactly them, for a lookup only: an ordinary word
    ("august", "may"); a count ("7 days", "24 hrs"), in a message how long
    something lasts, passed alone the last that many; "so far" alone
    ("aaj tak"), everything up to today."""
    toks = message.tokens
    words = [k for k in range(lo, hi + 1) if toks[k].kind == "date"]
    if not words or _dated_beside(lo, hi, message):
        return ()  # "next 2 weeks", "so far in december": not alone in the message
    run = _Run(toks, words)
    if len(words) == 2:
        count = _count(toks[words[0]], toks[words[1]])
        return () if count is None else (count,)
    if len(words) != 1:
        return ()
    token = toks[words[0]]
    if token.readings and all(r == frozenset({("link", "sofar")}) for r in token.readings):
        return (ir.Until(ir.Offset(0, "day")),)
    if token.text not in lex.listed("ordinary"):
        return ()
    return tuple(
        p.node for p in run.points(0, 1) if isinstance(p.node, (ir.Month, ir.Weekday))
    )  # "august", "sat"


def _half(lo: int, hi: int, phrase: Phrase, today: date) -> list[Parse] | None:
    """One end of a range, taken on its own: when the range can't be what
    was meant ("this month to last month" ends before it starts), or when
    both ends are whole stretches ("compare last month to this month")."""
    out = []
    for p in phrase.parses:
        if p.ends is None or not isinstance(p.node, ir.Range):
            continue
        stretches = isinstance(p.node.start, _WHOLE) and isinstance(p.node.end, _WHOLE)
        if not stretches and not isinstance(
            resolve.resolve(p.node, today, resolve.LOOKUP), resolve.Ask
        ):
            return None  # a real range of days: one end of it is not the date
        ends = list(zip(p.ends, (p.node.start, p.node.end), strict=True))
        for n, ((a, b), point) in enumerate(ends):
            (oa, ob), _ = ends[1 - n]
            if not (lo <= a and b <= hi) or (lo <= oa and ob <= hi):
                continue  # said must hold this end and not the other
            if isinstance(point, ir.Date) and point.month is None and point.month_rel is None:
                continue  # a bare day that borrowed its month from the other end
            out.append(Parse(point, (a, b)))
    return out or None


# ---------------------------------------------------------------------------
# Dates left out
# ---------------------------------------------------------------------------


def _day_like(node: ir.Node) -> bool:
    """A node that names a day ("yesterday", "friday", "the 5th"), or a
    start from one: what a draft would be dated by."""
    if isinstance(node, ir.Since):
        return _day_like(node.start)
    if isinstance(node, ir.Offset):
        return node.count > 0  # "today" left out is harmless: a draft is dated today
    return isinstance(node, (ir.Weekday, ir.Date, ir.Edge))


def left_out(text: str, saids: Sequence[str], *, past: bool = False) -> list[str]:
    """Day phrases in ``text`` that none of ``saids`` touches: a date the
    model left out of a draft. A whole stretch ("last week", "november")
    is not counted; it rarely dates one thing. A listed vague date ("the
    other day", "kuch din pehle") is counted: the user said when, and only
    they can say which day. With ``past`` (a draft of spending), a day
    that can only be still to come ("tomorrow's party") is not counted:
    it can't date what was spent, so it belongs to something else."""
    message = read(text)
    touched: set[int] = set()
    for said in saids:
        span = _trim(lex.tokens(said))
        if span:
            for lo, hi in _occurrences(span, message):
                touched.update(range(lo, hi + 1))
    out = [
        p.text
        for p in message.phrases
        if any(_day_like(q.node) for q in p.parses)
        and not touched & set(range(p.first, p.last + 1))
        and not (
            past and all(_ahead(q.node) for q in p.parses) and _describes(p.first, p.last, message)
        )
    ]
    for k in message.unread:
        token = message.tokens[k]
        if k in touched:
            continue
        if any(("vague", True) in r for r in token.readings) or _vague_count(k, message):
            out.append(token.text)  # "the other day", "a few days ago": only the user knows
    return out


def _describes(first: int, last: int, message: Message) -> bool:
    toks = message.tokens
    before = toks[first - 1].text if first > 0 else None
    after = toks[last + 1].text if last + 1 < len(toks) else None
    return before in lex.listed("attrib_before") or after in lex.listed("attrib_after")


def _ahead(node: ir.Node) -> bool:
    """A day that can only be still to come: "tomorrow", "in 3 days"."""
    if isinstance(node, ir.Since):
        return _ahead(node.start)
    return isinstance(node, ir.Offset) and node.dir == "future" and node.count > 0


def _vague_count(k: int, message: Message) -> bool:
    """A unit that nothing could read, with "ago" or "back" right after it
    ("few weeks ago", "कुछ दिन पहले", "சில நாள் முன்பு"): a day the user
    didn't count. A unit alone ("மாசம் 6000", 6000 a month) is not."""
    token, toks = message.tokens[k], message.tokens
    if not any({key for key, _ in r} == {"unit"} for r in token.readings):
        return False
    nxt = next((t for t in toks[k + 1 :] if t.kind != "filler"), None)
    return nxt is not None and any(("dir", "past") in r for r in nxt.readings)


def has_dates(text: str) -> bool:
    """Whether a text has any date words a phrase holds or nothing could
    read: if not, a draft from it has no date to lose."""
    message = read(text)
    return bool(message.phrases or message.unread)
