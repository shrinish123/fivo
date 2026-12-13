"""Words to typed tokens, from one word list per language.

A token is a run of the user's words with what it can mean, as a list of
readings. Each reading is a small set of facts, the same facts a structure
claims (see ``ir.facts``): "kal" reads as one day past or one day future;
"to" reads as a range connector; "15" reads as the number 15.

Languages are data: ``lexicon/<lang>.toml``. Adding a language means adding
a file, not code. All files are loaded together, so mixed speech ("pichle
week ka total") works.
"""

from __future__ import annotations

import re
import tomllib
import unicodedata
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import Any, Literal

Reading = frozenset[tuple[str, Any]]

_DIR = Path(__file__).parent / "lexicon"

# Digits in the scripts the lexicons cover, read as 0-9.
_DIGITS = {
    **{chr(0x0966 + i): str(i) for i in range(10)},  # Devanagari
    **{chr(0x09E6 + i): str(i) for i in range(10)},  # Bengali
    **{chr(0x0BE6 + i): str(i) for i in range(10)},  # Tamil
    **{chr(0x0C66 + i): str(i) for i in range(10)},  # Telugu
}
_WORD = re.compile(
    r"\d{4}-\d{1,2}-\d{1,2}"  # 2026-12-05
    r"|\d{1,2}/\d{1,2}(?:/\d{2,4})?(?![\d:])"  # 12/11, 12/11/2025
    r"|\d{1,2}\.\d{1,2}\.\d{2,4}(?![\d:])"  # 12.11.2025 ("1.2 lakh" is an amount)
    r"|\d{1,2}:\d{2}"  # 8:30
    r"|\d+(?:st|nd|rd|th)?"  # 15, 28th
    r"|[^\s\d.,!?;:()\"'“”‘’/\-–—]+"  # a word, in any script
    r"|[-–—]"  # a dash, which joins a range
)
_MAX_PHRASE = 5


@dataclass(frozen=True)
class Token:
    text: str  # as written, normalised
    start: int  # character offsets in the normalised text
    end: int
    kind: Literal["date", "filler", "clock", "unknown"]
    readings: tuple[Reading, ...] = ()

    @property
    def complete(self) -> bool:
        """Whether this token can name a time by itself, or with a number:
        a unit, month, weekday, edge, year, or a word like "yesterday"."""
        return any(
            {k for k, _ in r} & {"unit", "month", "weekday", "edge", "year"} for r in self.readings
        )

    @property
    def optional(self) -> bool:
        """A word that may carry no meaning at all ("in" in "in june")."""
        return any(not r for r in self.readings)

    @property
    def binary_connector(self) -> bool:
        """A word that only ever joins two ends ("to", "and")."""
        return bool(self.readings) and all(r == {("connector", "range")} for r in self.readings)


@dataclass
class _Entry:
    words: tuple[str, ...]
    readings: list[Reading] = field(default_factory=list)
    stem: bool = False  # may match the start of a longer word ("महिन्यात" by "महिन")
    endings: set[str] = field(default_factory=set)  # what may follow it in one word


# Chat shorthand that the word splitter would cut in two ("2day" is not
# "2 day").
_SHORTHAND = [
    (re.compile(r"\b2day\b"), "today"),
    (re.compile(r"\b2(?:moro|morow|morrow|mrw)\b"), "tomorrow"),
    (re.compile(r"\b2nite\b"), "tonight"),
]


def normalise(text: str) -> str:
    """Lower case, one form per character, digits in ASCII, shorthand
    written out."""
    text = unicodedata.normalize("NFC", text).lower()
    text = "".join(_DIGITS.get(ch, ch) for ch in text)
    for pattern, full in _SHORTHAND:
        text = pattern.sub(full, text)
    return text


def _split(text: str) -> list[tuple[str, int, int]]:
    return [(m.group(), m.start(), m.end()) for m in _WORD.finditer(text)]


@cache
def _lexicon() -> tuple[
    dict[tuple[str, ...], _Entry], list[_Entry], frozenset[str], frozenset[str]
]:
    """(phrases by their words, entries that may match a word's start,
    filler words, clock words) from every lexicon file."""
    phrases: dict[tuple[str, ...], _Entry] = {}
    fillers: set[str] = set()
    clocks: set[str] = set()

    def add(
        say: str, reading: dict[str, Any], stem: bool, endings: frozenset[str] = frozenset()
    ) -> None:
        words = tuple(w for w, _, _ in _split(normalise(say)))
        if not words:
            return
        entry = phrases.setdefault(words, _Entry(words))
        if stem and len(words) == 1 and len(words[0]) >= 3:
            entry.stem = True
            entry.endings |= endings
        value = frozenset(reading.items())
        if value not in entry.readings:
            entry.readings.append(value)

    for path in sorted(_DIR.glob("*.toml")):
        data = tomllib.loads(path.read_text(encoding="utf-8"))
        stem = bool(data.get("stems", False))
        # A stem matches a longer word only when the rest is one of these
        # (a case ending, a postposition): "दिनों" by "दिन", never "दिनेश".
        endings = frozenset(
            normalise(w) for w in [*data.get("endings", []), *data.get("fillers", [])]
        )
        fillers.update(normalise(w) for w in data.get("fillers", []))
        clocks.update(normalise(w) for w in data.get("clock", []))
        for category, key_type in (
            ("number", int),
            ("weekday", int),
            ("month", int),
            ("unit", str),
            ("rel", str),
            ("dir", str),
            ("edge", str),
            ("connector", str),
        ):
            for value, words in data.get(category, {}).items():
                for say in words:
                    add(say, {category: key_type(value)}, stem, endings)
        for item in data.get("phrase", []):
            for say in item["say"]:
                for reading in item["mean"]:
                    add(say, reading, stem, endings)
    stems = [e for e in phrases.values() if e.stem]
    stems.sort(key=lambda e: -len(e.words[0]))
    return phrases, stems, frozenset(fillers), frozenset(clocks)


@cache
def listed(key: str) -> frozenset[str]:
    """A top-level word list, across languages: ``during`` (before a whole
    stretch or a named day, "during": "orders from last week"), ``back``
    (a start that points back: "since the 1st"), ``ambiguous`` (a date word
    that is also an ordinary word: "may", "sun")."""
    words: set[str] = set()
    for path in sorted(_DIR.glob("*.toml")):
        data = tomllib.loads(path.read_text(encoding="utf-8"))
        words.update(normalise(w) for w in data.get(key, []))
    return frozenset(words)


def during_words() -> frozenset[str]:
    return listed("during")


def _number(word: str) -> tuple[Reading, ...] | None:
    """Readings of a word written in digits."""
    if m := re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", word):
        y, mo, d = (int(g) for g in m.groups())
        return (frozenset({("year", y), ("month", mo), ("number", d)}),)
    if m := re.fullmatch(r"(\d{1,2})[/.](\d{1,2})(?:[/.](\d{2,4}))?", word):
        # Day first, as written in India. "12/11" is 12 November; the other
        # reading is not offered, so a model that read it the American way
        # is caught.
        d, mo = int(m[1]), int(m[2])
        if not (1 <= d <= 31 and 1 <= mo <= 12):
            return None
        reading = {("number", d), ("month", mo)}
        if m[3]:
            y = int(m[3])
            reading.add(("year", y + 2000 if y < 100 else y))
        return (frozenset(reading),)
    if m := re.fullmatch(r"(\d+)(st|nd|rd|th)?", word):
        n = int(m[1])
        if m[2] is None and 1900 <= n <= 2100:
            return (frozenset({("year", n)}), frozenset({("number", n)}))
        return (frozenset({("number", n)}),)
    return None


def tokens(text: str) -> list[Token]:
    """The tokens of a text, longest phrase first."""
    norm = normalise(text)
    words = _split(norm)
    phrases, stems, fillers, clocks = _lexicon()
    out: list[Token] = []
    i = 0
    while i < len(words):
        word, start, end = words[i]
        # The longest phrase from the lexicon that starts here.
        for size in range(min(_MAX_PHRASE, len(words) - i), 1, -1):
            key = tuple(w for w, _, _ in words[i : i + size])
            if key in phrases:
                out.append(
                    Token(
                        " ".join(key),
                        start,
                        words[i + size - 1][2],
                        "date",
                        tuple(phrases[key].readings),
                    )
                )
                i += size
                break
        else:
            out.append(_one(word, start, end, phrases, stems, fillers, clocks))
            i += 1
    return _clocks(out)


def _one(
    word: str,
    start: int,
    end: int,
    phrases: dict[tuple[str, ...], _Entry],
    stems: list[_Entry],
    fillers: frozenset[str],
    clocks: frozenset[str],
) -> Token:
    if re.fullmatch(r"\d{1,2}:\d{2}", word) or word in clocks:
        return Token(word, start, end, "clock")
    if (entry := phrases.get((word,))) is not None:
        return Token(word, start, end, "date", tuple(entry.readings))
    if (readings := _number(word)) is not None:
        return Token(word, start, end, "date", readings)
    if word in fillers:
        return Token(word, start, end, "filler")
    for entry in stems:  # longest stem first
        if word.startswith(entry.words[0]):
            readings = tuple(entry.readings)
            tail = word[len(entry.words[0]) :]
            fused = any(
                tail.endswith(k[0]) and any(("connector", "since") in r for r in e.readings)
                for k, e in phrases.items()
                if len(k) == 1 and len(k[0]) >= 4
            )
            if tail not in entry.endings and not fused:
                continue
            rest = phrases.get((tail,)) or next(
                (
                    e
                    for k, e in phrases.items()
                    if len(k) == 1
                    and len(k[0]) >= 4
                    and tail.endswith(k[0])
                    and any(("connector", "since") in r for r in e.readings)
                ),
                None,
            )
            if rest is not None and any(("connector", "since") in r for r in rest.readings):
                # "जानेवारीपासून": the month and "from" in one word.
                readings = tuple(r | c for r in readings for c in rest.readings)
            return Token(word, start, end, "date", readings)
    if re.fullmatch(r"\d+(am|pm)", word):
        return Token(word, start, end, "clock")
    return Token(word, start, end, "unknown")


def _clocks(out: list[Token]) -> list[Token]:
    """A number just before "pm" or "baje" is an hour, not a date."""
    for i in range(1, len(out)):
        if out[i].kind == "clock" and out[i - 1].kind == "date":
            if all({k for k, _ in r} <= {"number", "year"} for r in out[i - 1].readings):
                prev = out[i - 1]
                out[i - 1] = Token(prev.text, prev.start, prev.end, "clock")
    return out
