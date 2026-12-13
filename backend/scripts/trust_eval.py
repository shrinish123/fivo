"""Held-out evaluation of the structured contract, against words only.

For each held-out question (written by someone who never saw this code or
its descriptions), Haiku reads the user's message and returns every date
phrase it finds: the exact words, the structure, and the same words in
plain English. Then, for the same answer:

- structured: the checker judges the structure against the words; if it
  passes, ``trustdates.resolve`` turns it into dates;
- words only: the English words go to the current resolver (PR #24).

Each turn is placed in the 2x2 table: was the model's structure right (by
the held-out answer), and did the checker accept it.

    python scripts/trust_eval.py <heldout.py> [runs] [--only LANG]

Needs the fivo-dates backend on PYTHONPATH for the words-only side.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

import anthropic

from trustdates import check, ir, resolve

MODEL = "claude-haiku-5-5"
IST = ZoneInfo("Asia/Kolkata")

DESCRIPTION = """\
Read the date expressions in the user's message. You never work out a calendar
date: you copy the user's words and describe what they say.

For each date expression give:
- role: what the date is for. "period" (a stretch to look up), "when" (the day
  something already happened), "start" (when something repeating starts),
  "spread_from" (the first month a purchase is counted from), "bought" (the
  day a purchase was made).
- said: the user's words for it, copied exactly, in their language and script.
  The whole expression, nothing around it.
- as: its structure (below). Every number, month, weekday, year or word like
  "last" in the structure must come from a word in `said`. Put nothing in that
  the user did not say: no year unless they said one.
- english: the same expression in plain English words.
- unclear: true if the words could mean two different days and a person would
  have to ask (then still give your best structure).

Structures (JSON, "type" first):
- offset: a count before or after today. {"type":"offset","count":3,"unit":"day","dir":"past"}
  units: day, week, month, year. dir: past or future. Today is count 0.
- weekday: {"type":"weekday","day":"tue"} with optional "rel":"last|this|next",
  or "week":"last|this|next" when the user named the week ("tuesday next week").
- date: a day of a month. {"type":"date","day":9} with optional "month":1-12 or
  "month_rel":"last|this|next", and optional "year" or "year_rel".
  A stretch still in progress ("this month", "this year") already stops at
  today: words like "so far" add nothing to it.
- edge: first or last day. {"type":"edge","edge":"start","unit":"year","rel":"next"}
- calendar: a whole week, weekend, month, quarter or year. {"type":"calendar","unit":"month","rel":"next"}
  "back":2 for the one before the last one.
- month: a named month. {"type":"month","month":3} with optional "rel", "year", "year_rel".
- year: {"type":"year","year":2019}
- rolling: a count of units up to today. {"type":"rolling","count":10,"unit":"week"}
- range: {"type":"range","start":<point>,"end":<point>}
- since: {"type":"since","start":<point>}   until: {"type":"until","end":<point>}
  A point is any of offset, weekday, date, edge, calendar, month, year.

If there is no date expression, return an empty list.
"""

TOOL = {
    "name": "dates",
    "description": "Report the date expressions in the user's message.",
    "input_schema": {
        "type": "object",
        "properties": {
            "dates": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "role": {
                            "type": "string",
                            "enum": ["period", "when", "start", "spread_from", "bought"],
                        },
                        "said": {"type": "string"},
                        "as": {"type": "object"},
                        "english": {"type": "string"},
                        "unclear": {"type": "boolean"},
                    },
                    "required": ["role", "said", "as", "english"],
                },
            }
        },
        "required": ["dates"],
    },
}

# Each real tool argument has one role; the model's label is only a hint, so
# a date it labelled differently still counts for the field.
ROLE = {"lookup": "period", "expense": "when", "recurring": "start", "spread": "spread_from"}
ALSO = {
    "lookup": ("when", "start"),
    "expense": ("bought",),
    "recurring": ("when",),
    "spread": ("start",),
}


def _mine(case: dict[str, Any], found: list[dict[str, Any]]) -> list[dict[str, Any]]:
    kind = case["kind"]
    first = [d for d in found if d.get("role") == ROLE[kind]]
    return first or [d for d in found if d.get("role") in ALSO[kind]]


def half(case_id: str) -> str:
    """A fixed split: fix only what "dev" shows, report "test" untouched."""
    import zlib

    return "test" if zlib.crc32(case_id.encode()) % 2 == 0 else "dev"


POLICY = {
    "lookup": resolve.LOOKUP,
    "expense": resolve.PAST,
    "recurring": resolve.COMING,
    "spread": resolve.SPREAD,
}


def _key() -> str:
    from app.config import settings

    return settings.anthropic_api_key


def extract(client: anthropic.Anthropic, message: str) -> list[dict[str, Any]]:
    reply = client.messages.create(
        model=MODEL,
        max_tokens=1200,
        system=DESCRIPTION,
        tools=[TOOL],
        tool_choice={"type": "tool", "name": "dates"},
        messages=[{"role": "user", "content": message}],
        extra_body={"thinking": {"type": "disabled"}},
    )
    for block in reply.content:
        if block.type == "tool_use":
            return list(block.input.get("dates", []))
    return []


# --- answers as the held-out file writes them -----------------------------


def as_answer(result: resolve.Result) -> tuple[Any, ...]:
    if isinstance(result, resolve.Day):
        return ("day", result.day)
    if isinstance(result, resolve.Span):
        return ("range", result.start, result.end)
    if isinstance(result, resolve.MonthOf):
        return ("month", result.first)
    return ("ask",)


def same(got: tuple[Any, ...], want: tuple[Any, ...]) -> bool:
    if got == want:
        return True
    kinds = {got[0], want[0]}
    if kinds == {"day", "range"}:
        d, r = (got, want) if got[0] == "day" else (want, got)
        return r[1] == r[2] == d[1]
    if kinds == {"day", "month"}:
        d, m = (got, want) if got[0] == "day" else (want, got)
        return d[1].replace(day=1) == m[1]
    return False


def right(got: tuple[Any, ...], wants: list[tuple[Any, ...]]) -> bool:
    return any(same(got, w) for w in wants)


# --- the two contracts ------------------------------------------------------


def structured(case: dict[str, Any], found: list[dict[str, Any]], message: str, today: date):
    """(model's own answer ignoring the checker, checker verdict, final answer)."""
    mine = _mine(case, found)
    if not mine:
        return ("ask",), None, ("ask",)
    pick = mine[0]
    try:
        node = ir.parse(pick.get("as"))
    except ir.InvalidStructureError as exc:
        return ("invalid", str(exc)[:60]), None, ("ask",)
    anchor = today
    if case["kind"] == "spread":
        for d in found:
            if d.get("role") == "bought":
                try:
                    bought = resolve.resolve(ir.parse(d["as"]), today, resolve.PAST)
                    if isinstance(bought, resolve.Day):
                        anchor = bought.day
                except ir.InvalidStructureError:
                    pass
    # The model's "unclear" is a hint only: the field's policy settles a
    # choice the rules cover ("the 30th" is the latest 30th so far).
    model = as_answer(resolve.resolve(node, today, POLICY[case["kind"]], anchor))
    verdict = check.check(
        pick.get("said", ""), node, [message], start=case["kind"] in ("recurring", "spread")
    )
    final = model if verdict.ok else ("ask",)
    return model, verdict, final


def words_only(case: dict[str, Any], found: list[dict[str, Any]], message: str, today: date):
    """The current resolver (PR #24) on the model's English words."""
    from app.agent import dates as old

    mine = _mine(case, found)
    if not mine:
        return ("ask",)
    words = mine[0].get("english", "")
    now = datetime.combine(today, datetime.now(IST).timetz())
    said = old.Said(now, old.years_in([message], today))
    try:
        if case["kind"] == "lookup":
            start, end = old.open_period(words, said)
            return ("range", start, end) if start else ("ask",)
        if case["kind"] == "expense":
            return ("day", old.moment(words, said).date())
        if case["kind"] == "recurring":
            return ("day", old.day(words, said, "forward", month_ok=True, starts="named"))
        return ("month", old.month(words, said, near=today))
    except old.DateError:
        return ("ask",)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("heldout")
    ap.add_argument("runs", nargs="?", type=int, default=1)
    ap.add_argument("--only")
    ap.add_argument("--out")
    ap.add_argument("--half", choices=["dev", "test", "both"], default="both")
    a = ap.parse_args()
    spec = importlib.util.spec_from_file_location("heldout", a.heldout)
    module = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    cases = [
        c
        for c in module.CASES
        if (not a.only or c["lang"] == a.only) and (a.half == "both" or half(c["id"]) == a.half)
    ]
    today = datetime.now(IST).date()
    client = anthropic.Anthropic(api_key=_key(), max_retries=3)

    def one(case: dict[str, Any]) -> dict[str, Any]:
        try:
            found = extract(client, case["say"])
        except Exception as exc:  # noqa: BLE001
            return {"case": case, "error": f"{type(exc).__name__}: {exc}"[:120]}
        wants = case["expect"](today)
        model, verdict, final = structured(case, found, case["say"], today)
        old = words_only(case, found, case["say"], today)
        return {
            "case": case,
            "found": found,
            "wants": wants,
            "model": model,
            "accepted": None if verdict is None else verdict.ok,
            "reasons": () if verdict is None else verdict.reasons,
            "final": final,
            "old": old,
        }

    with ThreadPoolExecutor(6) as ex:
        rows = list(ex.map(one, [c for c in cases for _ in range(a.runs)]))

    table = Counter()
    outcome = {"structured": Counter(), "words only": Counter()}
    by_lang: dict[str, Counter] = defaultdict(Counter)
    errors = 0
    for r in rows:
        if "error" in r:
            errors += 1
            continue
        wants, should_ask = r["wants"], [("ask",)] in [[w] for w in r["wants"]]
        model_right = right(r["model"], wants)
        if r["accepted"] is None:
            cell = "no structure (model asked or gave none)"
        else:
            cell = f"model {'right' if model_right else 'wrong'}, checker {'accepted' if r['accepted'] else 'rejected'}"
        table[cell] += 1
        for name, got in (("structured", r["final"]), ("words only", r["old"])):
            if right(got, wants):
                outcome[name]["right (asked where it should)" if got == ("ask",) else "right"] += 1
            elif got == ("ask",):
                outcome[name]["asked where an answer existed"] += 1
            else:
                outcome[name]["WRONG DATE"] += 1
        by_lang[r["case"]["lang"]]["structured right"] += right(r["final"], wants)
        by_lang[r["case"]["lang"]]["words-only right"] += right(r["old"], wants)
        by_lang[r["case"]["lang"]]["n"] += 1
        del should_ask

    n = len(rows) - errors
    print(
        f"as of {today:%a %d %b %Y}: {n} turns ({len(cases)} cases x {a.runs}), {errors} errors, model {MODEL}"
    )
    print("\n2x2 (structured contract):")
    for k, v in sorted(table.items()):
        print(f"  {v:4}  {k}")
    for name, c in outcome.items():
        print(f"\n{name}:")
        for k, v in c.most_common():
            print(f"  {v:4}  {k}")
    print("\nby language (structured / words only, of n):")
    for lang, c in sorted(by_lang.items()):
        print(f"  {lang:9} {c['structured right']:3} / {c['words-only right']:3}  of {c['n']}")

    def show(r: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": r["case"]["id"],
            "say": r["case"]["say"],
            "want": [list(map(str, w)) for w in r["wants"]],
            "model": list(map(str, r["model"])),
            "accepted": r["accepted"],
            "reasons": list(r["reasons"]),
            "final": list(map(str, r["final"])),
            "old": list(map(str, r["old"])),
            "found": r["found"],
        }

    if a.out:
        json.dump(
            [show(r) for r in rows if "error" not in r],
            open(a.out, "w"),
            ensure_ascii=False,
            indent=1,
            default=str,
        )


if __name__ == "__main__":
    sys.exit(main())
