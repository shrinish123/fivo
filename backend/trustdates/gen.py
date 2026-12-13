"""Test phrases generated from the lexicons.

Each lexicon file carries templates: a phrase pattern with slots and the
structure it means. ``phrases()`` fills the slots from that language's own
words; the reader must read every one as its structure.
"""

from __future__ import annotations

import itertools
import random
import re
import tomllib
from collections.abc import Iterator
from pathlib import Path
from typing import Any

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
