"""Test phrases generated from the lexicons, and their mutants.

Each lexicon file carries templates: a phrase pattern with slots and the
structure it means. ``phrases()`` fills the slots from that language's own
words. ``mutants()`` changes one thing in a structure (a number, a "last",
a unit, a weekday, a month, a year added, a qualifier dropped); the checker
must reject every mutant against the original words.
"""

from __future__ import annotations

import contextlib
import itertools
import random
import re
import tomllib
from collections.abc import Iterator
from dataclasses import fields, replace
from pathlib import Path
from typing import Any, cast

from trustdates import ir

_DIR = Path(__file__).parent / "lexicon"
_SLOT = re.compile(r"\{(\w+?)(\d?)(?::([^}]+))?\}")
_ORDINAL = {1: "st", 2: "nd", 3: "rd"}


def _ordinal(n: int) -> str:
    return f"{n}{'th' if 10 <= n % 100 <= 20 else _ORDINAL.get(n % 10, 'th')}"


def _choices(lexicon: dict[str, Any], name: str, spec: str | None) -> list[tuple[str, Any]]:
    """(word as said, value in the structure) for one slot."""
    if name in ("number", "ordinal", "year"):
        low, high = (int(x) for x in (spec or "1-28").split("-"))
        values = range(low, high + 1)
        if name == "ordinal":
            return [(_ordinal(n), n) for n in values]
        out = [(str(n), n) for n in values]
        if name == "number":  # and the language's own number words
            for value, words in lexicon.get("number", {}).items():
                if low <= int(value) <= high and int(value) > 1:
                    out += [(w, int(value)) for w in words[:1]]
        return out
    table = lexicon.get(name, {})
    allowed = set(spec.split(",")) if spec else None
    out = []
    for value, words in table.items():
        if allowed is None or value in allowed:
            typed: Any = int(value) if name in ("weekday", "month") else value
            out += [(w, typed) for w in words[:2]]
    return out


def _fill(template: Any, values: dict[str, Any]) -> Any:
    if isinstance(template, dict):
        return {k: _fill(v, values) for k, v in template.items()}
    if isinstance(template, str) and (m := re.fullmatch(r"\{(\w+)\}", template)):
        return values[m[1]]
    return template


def phrases(per_template: int = 40, seed: int = 7) -> Iterator[tuple[str, str, ir.Node]]:
    """(language, phrase, structure) from every template of every lexicon."""
    pick = random.Random(seed)
    for path in sorted(_DIR.glob("*.toml")):
        lexicon = tomllib.loads(path.read_text(encoding="utf-8"))
        lang = lexicon["lang"]
        for template in lexicon.get("template", []):
            slots = _SLOT.findall(template["say"])
            pools = [_choices(lexicon, name, spec) for name, _, spec in slots]
            combos = list(itertools.product(*pools))
            pick.shuffle(combos)
            for combo in combos[:per_template]:
                said = template["say"]
                values: dict[str, Any] = {}
                for (name, idx, spec), (word, value) in zip(slots, combo, strict=True):
                    said = said.replace(
                        "{" + name + idx + (":" + spec if spec else "") + "}", word, 1
                    )
                    values[name + idx] = value
                if "weekday2" in values and values["weekday2"] <= values["weekday"]:
                    continue
                data = _fill(template["ir"], values)
                yield lang, said, ir.parse(_weekday_names(data))
        for item in lexicon.get("phrase", []):  # words like "yesterday", for an offset
            for reading in item["mean"]:
                if (
                    {"number", "unit"} <= set(reading)
                    and set(reading) <= {"number", "unit", "dir"}
                    and ("dir" in reading or reading["number"] == 0)
                ):
                    node = ir.Offset(
                        reading["number"], reading["unit"], reading.get("dir", "past")
                    )
                    for say in item["say"]:
                        yield lang, say, node


def _weekday_names(data: Any) -> Any:
    if isinstance(data, dict):
        out = {k: _weekday_names(v) for k, v in data.items()}
        if out.get("type") == "weekday" and isinstance(out.get("day"), int):
            out["day"] = ir.WEEKDAYS[out["day"]]
        return out
    return data


_OTHER_REL = {"last": "next", "this": "last", "next": "this"}


def mutants(node: ir.Node) -> Iterator[tuple[str, ir.Node]]:
    """(what changed, mutant) for every single-field change that alters
    what was said."""
    if isinstance(node, (ir.Range, ir.Since, ir.Until)):
        for f in fields(node):
            inner = getattr(node, f.name)
            if not isinstance(inner, ir._POINTS):
                continue
            for what, m in mutants(inner):
                if isinstance(m, ir._POINTS):
                    yield f"{f.name}.{what}", replace(cast(Any, node), **{f.name: m})
        if isinstance(node, ir.Until):
            yield "before flipped", ir.Until(node.end, before=not node.before)
        if isinstance(node, ir.Range):
            yield "since instead of range", ir.Since(node.start)
            yield "until instead of range", ir.Until(node.end)
            yield "start only", node.start
            yield "end only", node.end
        else:
            yield "point instead", node.start if isinstance(node, ir.Since) else node.end
        return
    for f in fields(node):
        value = getattr(node, f.name)
        if f.name in ("count", "day", "back") and isinstance(value, int):
            for delta in (-1, 1):
                v = value + delta
                if f.name == "day" and isinstance(node, ir.Weekday):
                    v %= 7
                with contextlib.suppress(ir.InvalidStructureError):
                    yield (
                        f"{f.name} {value}->{v}",
                        ir.parse({**ir.dump(node), f.name: _wd(node, f.name, v)}),
                    )
        elif f.name in ("month", "year") and value is not None:
            v = value % 12 + 1 if f.name == "month" else value - 1
            yield f"{f.name} {value}->{v}", replace(cast(Any, node), **{f.name: v})
        elif f.name in ("rel", "week", "month_rel", "year_rel") and value is not None:
            yield (
                f"{f.name} {value}->{_OTHER_REL[value]}",
                replace(cast(Any, node), **{f.name: _OTHER_REL[value]}),
            )
            if f.name != "rel" or not isinstance(node, ir.Calendar):
                yield f"{f.name} dropped", replace(cast(Any, node), **{f.name: None})
        elif f.name == "unit":
            for other in ("day", "week", "month", "year"):
                if other != value:
                    with contextlib.suppress(ir.InvalidStructureError):
                        yield f"unit {value}->{other}", ir.parse({**ir.dump(node), "unit": other})
        elif f.name == "dir":
            yield (
                "dir flipped",
                replace(cast(Any, node), dir="future" if value == "past" else "past"),
            )
    # Values added that were never said.
    if isinstance(node, (ir.Date, ir.Month)) and node.year is None and node.year_rel is None:
        yield "year added", replace(cast(Any, node), year=2025)
        yield "year_rel added", replace(cast(Any, node), year_rel="next")
    if isinstance(node, ir.Weekday) and node.rel is None and node.week is None:
        yield "rel added", replace(cast(Any, node), rel="last")
    if isinstance(node, ir.Date) and node.month is None and node.month_rel is None:
        yield "month added", replace(cast(Any, node), month=6)
    if isinstance(node, ir.Calendar) and node.back == 1 and node.rel == "last":
        yield "back added", replace(cast(Any, node), back=2)


def _wd(node: ir.Node, name: str, value: int) -> Any:
    return ir.WEEKDAYS[value] if isinstance(node, ir.Weekday) and name == "day" else value
