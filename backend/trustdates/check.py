"""Is a structure what the user said?

The model passes ``said`` (the user's own words for a date, copied) and
``node`` (the structure it read from them). The check makes four mechanical
claims and nothing more:

1. The words are the user's: ``said`` is a run of words in one of their
   messages, cut at word boundaries.
2. Every value in the structure comes from a word in ``said``: a 15 needs a
   "15" or "pandrah", a year needs a year word, "last" needs "last" or
   "pichle".
3. Every date word in ``said`` is used by the structure: "last to last
   week" read as just "last week" leaves a word unexplained.
4. ``said`` doesn't cut a longer date phrase out of the message: "yesterday"
   taken from "the day before yesterday", or "the 10th" from "the 10th
   onwards".

It never decides which calendar day is meant; ``resolve`` does that.

When unsure it rejects. A wrong rejection costs the model one question to
the user; a wrong acceptance costs a wrong answer.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from trustdates import ir, lex


@dataclass(frozen=True)
class Verdict:
    ok: bool
    reasons: tuple[str, ...] = ()

    def __bool__(self) -> bool:
        return self.ok


def _surfaces(tokens: Sequence[lex.Token]) -> list[str]:
    return [t.text for t in tokens]


def _same(s: lex.Token, m: lex.Token) -> bool:
    """A span word against a message word: the same, or the message word
    with a case ending the span left off ("நாள்" for "நாள்ல"), reading the
    same."""
    if s.text == m.text:
        return True
    return (
        len(s.text) >= 3
        and m.text.startswith(s.text)
        and s.readings == m.readings
        and s.kind == "date"
    )


def _find(span: list[lex.Token], messages: Sequence[str]) -> tuple[list[lex.Token], int] | None:
    """The message tokens and the index where ``span`` starts, latest
    message first."""
    for message in reversed(messages):
        toks = lex.tokens(message)
        for i in range(len(toks) - len(span) + 1):
            if all(_same(s, m) for s, m in zip(span, toks[i : i + len(span)], strict=True)):
                return toks, i
    return None


def start_at(at: int, end: int, step: int) -> int:
    """The index right next to the span on one side."""
    return at - 1 if step < 0 else end


def _complete(tokens: Sequence[lex.Token]) -> bool:
    return any(t.complete for t in tokens)


def _beyond(toks: list[lex.Token], i: int, step: int) -> list[lex.Token]:
    """The run of date words starting at ``i`` going in ``step``, stopping
    at a word that is not about dates."""
    out: list[lex.Token] = []
    while 0 <= i < len(toks) and toks[i].kind in ("date", "filler", "clock"):
        if toks[i].kind == "date":
            out.append(toks[i])
        i += step
    return out


def _neighbour(toks: list[lex.Token], i: int, step: int) -> int | None:
    """The next date word from ``i`` in ``step``, skipping fillers and
    clock words; None at a word that isn't about dates."""
    while 0 <= i < len(toks):
        if toks[i].kind == "date" and not toks[i].optional:
            return i
        if toks[i].kind not in ("filler", "clock", "date"):
            return None
        i += step
    return None


def _opens(token: lex.Token) -> bool:
    """A word that only says where something starts ("from", "since",
    "starting", "se")."""
    return (
        bool(token.readings)
        and all(r in ({("connector", "since")}, {("connector", "range")}) for r in token.readings)
        and {("connector", "since")} in token.readings
    )


def _amount(token: lex.Token, beside: lex.Token) -> bool:
    """A bare number next to the span that is not part of the date: too
    big to be a day of the month, or next to a word a number doesn't go
    with ("paid 20 yesterday", "baant do agle mahine"). Next to a month,
    weekday or unit ("15 nov", "3 days") it may be the date's own number."""
    if re.fullmatch(r"\d+(st|nd|rd|th)", token.text):
        return False  # "the 5th" is a day, never an amount
    if not token.readings or not all(
        {k for k, _ in r} <= {"number", "year"} for r in token.readings
    ):
        return False
    years = [v for r in token.readings for k, v in r if k == "year"]
    if years and any("month" in {k for k, _ in r} for r in beside.readings):
        # "november 2019": the date's own year. "5 nov 2000" for a bill is
        # more likely an amount: a year that far off is not taken as one.
        return not any(abs(int(y) - date.today().year) <= 10 for y in years)
    numbers = [v for r in token.readings for k, v in r if k == "number"]
    if numbers and all(isinstance(n, int) and n > 31 for n in numbers):
        return True
    # Only a month, or a unit without its own number, takes one: "15 nov",
    # "3 days". "Yesterday" and "kal" carry theirs, so "chai 20 yesterday"
    # is an amount beside a date.
    return not any(
        ({k for k, _ in r} & {"unit", "month"}) and "number" not in {k for k, _ in r}
        for r in beside.readings
    )


# Structures that are a whole stretch or a named day: "from" before them
# means "during" ("orders from last week", "the order from 3 days ago").
_STRETCH = (ir.Calendar, ir.Month, ir.Year, ir.Offset, ir.Rolling)


def check(said: str, node: ir.Node, messages: Sequence[str], *, start: bool = False) -> Verdict:
    """``start``: the field is where something starts (a rule, a spread),
    so "from X" or "X se" means X."""
    span = lex.tokens(said)
    if not span:
        return Verdict(False, ("'said' is empty: copy the user's words for the date.",))
    found = _find(span, messages)
    if found is None:
        text = lex.normalise(" ".join(said.split()))
        if any(text in lex.normalise(" ".join(m.split())) for m in messages):
            return Verdict(
                False, (f"'{said}' is part of a longer date phrase: pass the whole phrase.",)
            )
        return Verdict(
            False, (f"'{said}' isn't in the user's messages: copy their words exactly.",)
        )
    toks, at = found
    reasons: list[str] = []

    # Every word in the span is about dates.
    unknown = [t.text for t in span if t.kind == "unknown"]
    if unknown:
        reasons.append(
            f"'{said}' has words that aren't a date ({', '.join(unknown)}): pass only the date words, "
            "or ask the user if these are part of the date."
        )

    # Every word is used by the structure, and every value has a word.
    required = ir.facts(node)
    if start and not isinstance(node, (ir.Range, ir.Until)):
        required |= {("connector", "since")}
    provided: set[tuple[str, object]] = set()
    during = lex.during_words()
    for t in span:
        if t.kind != "date":
            continue
        if t.text in during and isinstance(node, _STRETCH):
            continue  # "from last week": during it
        fits = [r for r in t.readings if r <= required]
        if not fits:
            meanings = " or ".join(_show(r) for r in t.readings)
            reasons.append(f"'{t.text}' means {meanings}, which the structure doesn't say.")
        for r in fits:
            provided |= r
    optional = (
        {("connector", "since")}
        if start and not isinstance(node, (ir.Range, ir.Since, ir.Until))
        else set()
    )
    for fact in sorted(required - provided - optional, key=str):
        reasons.append(
            f"The structure has {_show(frozenset({fact}))}, but no word in '{said}' says so."
        )

    # The span is not a piece of a longer date phrase.
    end = at + len(span)
    for side, start_i, step in (("before", at - 1, -1), ("after", end, 1)):
        edge = span[0] if step < 0 else span[-1]
        if start and (
            _opens(edge) or (step > 0 and any(("connector", "since") in r for r in edge.readings))
        ):
            continue  # "from 5th jan", "agle hafte se", "जानेवारीपासून": what is beyond isn't the date
        n = _neighbour(toks, start_i, step)
        if n is None:
            continue
        near = toks[n]
        beside = edge if n == start_i else toks[n - step]
        if _amount(near, beside):
            continue  # "paid 500 yesterday": the 500 is the amount
        if near.text in lex.listed("ordinary"):
            continue  # "what is last month's total": "is" is Hinglish only
        if step > 0 and near.text in lex.listed("leads") and not _beyond(toks, n + step, step):
            continue  # "yesterday after work": "after" leads into what follows
        if step < 0 and near.text in lex.listed("trails"):
            continue  # "went back last week": "back" trails what comes before
        if start and _opens(near):
            continue  # "starting this sunday": the start of the thing, said apart
        if near.text in lex.during_words() and isinstance(node, _STRETCH):
            continue  # "orders from last week": during it
        if near.binary_connector:
            other = _beyond(toks, n + step, step)
            if _complete(span) and _complete(other):
                continue  # two phrases joined: "this month to last month", one at a time
        reasons.append(
            f"'{said}' leaves out '{near.text}' {side} it: pass the whole date phrase as the user said it."
        )
    return Verdict(not reasons, tuple(reasons))


def _show(reading: frozenset[tuple[str, object]]) -> str:
    parts = []
    for key, value in sorted(reading, key=str):
        if key == "weekday":
            value = ir.WEEKDAYS[int(value)]  # type: ignore[call-overload]
        parts.append(f"{key}={value}")
    return "{" + ", ".join(parts) + "}"


def uncovered(message: str, spans: Sequence[str]) -> list[str]:
    """Date phrases in a message that none of ``spans`` covers: a date the
    model left out of its tool call. A run of bare numbers is not counted,
    since amounts look the same."""
    toks = lex.tokens(message)
    covered = [False] * len(toks)
    for said in spans:
        span = lex.tokens(said)
        for i in range(len(toks) - len(span) + 1):
            # Matched the way ``check`` finds a span ("nov" for "november").
            if span and all(
                _same(s, m) for s, m in zip(span, toks[i : i + len(span)], strict=True)
            ):
                for j in range(i, i + len(span)):
                    covered[j] = True

    def bare(t: lex.Token) -> bool:  # a number alone, which may be an amount ("5th" is a day)
        return (
            bool(t.readings)
            and all({k for k, _ in r} <= {"number", "year"} for r in t.readings)
            and not re.fullmatch(r"\d+(st|nd|rd|th)", t.text)
        )

    def keys(t: lex.Token) -> set[str]:
        return {k for r in t.readings for k, _ in r}

    ambiguous = lex.listed("ambiguous")

    def named(run: list[lex.Token], before: lex.Token | None, after: lex.Token | None) -> bool:
        """A date, not a duration or an ordinary word: a month, weekday, a
        word like "yesterday", a day said as "5th", an edge of a stretch, or
        a unit with "last", "ago" and the like. Not "12 months" or "next 6
        months" (how long), "this month's rent" (which rent), or "may" and
        "sun" standing alone ("I may have", "Sun Pharma")."""
        if not run:
            return False
        has = set().union(*(keys(t) for t in run))
        if (
            after is not None
            and after.text == "s"
            and "unit" in has
            and not has & {"number", "dir"}
        ):
            return False  # "this month's rent"
        if {"unit", "number"} <= has and any(
            ("rel", "next") in r for t in run for r in t.readings
        ):
            return False  # "over the next 6 months"
        if (
            len(run) == 1
            and run[0].text in ambiguous
            and (before is None or before.kind not in ("date", "filler"))
        ):
            return False
        for t in run:
            if keys(t) & {"month", "weekday"} or re.fullmatch(r"\d+(st|nd|rd|th)", t.text):
                return True
            if "edge" in keys(t) and has & {"unit", "month"}:
                return True
            # "Today" left out is harmless: a draft is dated today anyway.
            if any({"dir", "number"} <= {k for k, _ in r} for r in t.readings):
                return True
        return "unit" in has and bool(has & {"rel", "dir", "back"})

    out: list[str] = []
    i = 0
    while i < len(toks):
        if toks[i].kind != "date" or covered[i] or toks[i].optional:
            i += 1
            continue
        j = i
        run: list[lex.Token] = []
        while (
            j < len(toks)
            and not covered[j]
            and (toks[j].kind == "filler" or (toks[j].kind == "date" and not toks[j].optional))
        ):
            if toks[j].kind == "date":
                run.append(toks[j])
            j += 1
        while run and bare(run[-1]):
            run.pop()
        while run and bare(run[0]):
            run.pop(0)
        if named(run, toks[i - 1] if i > 0 else None, toks[j] if j < len(toks) else None):
            out.append(" ".join(t.text for t in run))
        i = max(j, i + 1)
    return out
