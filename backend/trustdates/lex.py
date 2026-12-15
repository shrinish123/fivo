"""Words to typed tokens, from one word list per language.

A token is a run of the user's words with what it can mean, as a list of
readings. Each reading is a small set of facts: "kal" reads as one day past
or one day future; "pichle" as ``rel=last``; "15" as the number 15. Words
that join or bound a date carry a ``link`` fact saying where they sit:
``to`` between two ends, ``since`` before its point, ``since_after`` after
it ("somvar se"), and so on (see ``read``).

Languages are data: ``lexicon/<lang>.toml``. Adding a language means adding
a file, not code. All files are loaded together, so mixed speech ("pichle
week ka total") works.

Lookups stay flat as the lists grow: phrases are found by their words in a
dict, stems by their first letters, so the cost of a word does not depend
on how many words the lists hold.
"""

from __future__ import annotations

import re
import tomllib
import unicodedata
from dataclasses import dataclass, field
from functools import cache, lru_cache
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
    r"|\d{1,2}-\d{1,2}-\d{2,4}(?![\d:])"  # 12-11-2025 ("12-11" alone may be a range)
    r"|\d{1,2}:\d{2}"  # 8:30
    r"|\d+(?:st|nd|rd|th)?"  # 15, 28th
    r"|w\.e\.f"  # "with effect from"
    r"|[^\s\d.,!?;:()\"'“”‘’/\-–—]+"  # a word, in any script
    r"|[-–—]"  # a dash, which joins a range
)
_MAX_PHRASE = 5
# Links that may be written fused to the end of the word before them
# ("जानेवारीपासून": January + from).
_AFTER_LINKS = ("since_after", "until_after", "after_after")


@dataclass(frozen=True)
class Token:
    text: str  # as written, normalised
    start: int  # character offsets in the normalised text
    end: int
    kind: Literal["date", "filler", "clock", "unknown"]
    readings: tuple[Reading, ...] = ()

    def links(self) -> frozenset[str]:
        """Where this word can sit as a link ("to", "since", ...)."""
        return frozenset(v for r in self.readings for k, v in r if k == "link")

    @property
    def optional(self) -> bool:
        """A word that may carry no meaning at all ("in" in "in june")."""
        return any(not r for r in self.readings)


@dataclass
class _Entry:
    words: tuple[str, ...]
    readings: list[Reading] = field(default_factory=list)
    stem: bool = False  # may match the start of a longer word ("महिन्यात" by "महिन")
    endings: set[str] = field(default_factory=set)  # what may follow it in one word


@dataclass(frozen=True)
class _Lexicon:
    phrases: dict[tuple[str, ...], _Entry]
    stems: dict[str, list[_Entry]]  # by their first two letters, longest first
    after_links: tuple[tuple[str, Reading], ...]  # fused links, longest first
    fillers: frozenset[str]
    clocks: frozenset[str]
    lists: dict[str, frozenset[str]]
    # The listed ``typo`` words, by each form with one letter dropped:
    # "yesterdy" finds "yesterday" in a lookup or two.
    near: dict[str, frozenset[str]]


# Chat shorthand that the word splitter would cut in two ("2day" is not
# "2 day").
_SHORTHAND = [
    (re.compile(r"\b2day\b"), "today"),
    (re.compile(r"\b2(?:moro|morow|morrow|mrw)\b"), "tomorrow"),
    (re.compile(r"\b2nite\b"), "tonight"),
]


_DASHED = re.compile(r"(?<=\d)-(?=[^\W\d_])|(?<=[^\W\d_])-(?=\d)")


def normalise(text: str) -> str:
    """Lower case, one form per character, digits in ASCII, shorthand
    written out."""
    text = unicodedata.normalize("NFC", text).lower()
    text = "".join(_DIGITS.get(ch, ch) for ch in text)
    for pattern, full in _SHORTHAND:
        text = pattern.sub(full, text)
    # "FY2024-25", "fy 24-25": the financial year by the year it starts in.
    text = _FY.sub(lambda m: f"fyfrom {_full_year(m[1])}", text)
    # "24h": hours, only glued to the number ("h" alone is Hinglish "hai").
    text = _HOURS.sub(r"\1 hours", text)
    # "5-nov", "05-nov-2025": a dash between a number and a word is a space.
    return _DASHED.sub(" ", text)


_HOURS = re.compile(r"\b(\d{1,3})h\b")
_FY = re.compile(r"\bfy\s*'?(\d{4}|\d{2})\s*[-–/]\s*(\d{2,4})\b")


def _full_year(y: str) -> int:
    return int(y) if len(y) == 4 else 2000 + int(y)


def _split(text: str) -> list[tuple[str, int, int]]:
    return [(m.group(), m.start(), m.end()) for m in _WORD.finditer(text)]


@cache
def _lexicon() -> _Lexicon:
    phrases: dict[tuple[str, ...], _Entry] = {}
    fillers: set[str] = set()
    clocks: set[str] = set()
    lists: dict[str, set[str]] = {}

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
        for key in (
            "ordinary",
            "back",
            "during",
            "dayon",
            "dayon_after",
            "attrib_before",
            "attrib_after",
            "hourmark",
            "typo",
            "measure",
            "forward",
        ):
            lists.setdefault(key, set()).update(normalise(w) for w in data.get(key, []))
        for say in data.get("daymark", []):
            add(say, {"daymark": True}, stem, endings)
        for say in data.get("every", []):
            add(say, {"every": True}, False)
        for say in data.get("vague", []):
            add(say, {"vague": True}, False)  # a date only the user can pin down
        for category, key_type in (
            ("number", int),
            ("weekday", int),
            ("month", int),
            ("unit", str),
            ("rel", str),
            ("dir", str),
            ("edge", str),
            ("link", str),
            ("nth", int),
        ):
            for value, words in data.get(category, {}).items():
                for say in words:
                    add(say, {category: key_type(value)}, stem, endings)
        for item in data.get("phrase", []):
            for say in item["say"]:
                for reading in item["mean"]:
                    add(say, reading, stem, endings)

    stems: dict[str, list[_Entry]] = {}
    for entry in phrases.values():
        if entry.stem:
            stems.setdefault(entry.words[0][:2], []).append(entry)
    for group in stems.values():
        group.sort(key=lambda e: -len(e.words[0]))
    after = sorted(
        (
            (k[0], r)
            for k, e in phrases.items()
            if len(k) == 1 and len(k[0]) >= 2
            for r in e.readings
            if any(("link", kind) in r for kind in _AFTER_LINKS)
        ),
        key=lambda x: -len(x[0]),
    )
    near: dict[str, set[str]] = {}
    for word in {normalise(w) for w in lists.get("typo", set())}:
        # Only listed words: long date words with no ordinary word one slip
        # away ("person" is not "parson", "manual" not "mangal").
        if (word,) in phrases and len(word) >= _NEAR_MIN:
            for variant in {word, *_drops(word)}:
                near.setdefault(variant, set()).add(word)
    return _Lexicon(
        phrases,
        stems,
        tuple(after),
        frozenset(fillers),
        frozenset(clocks),
        {k: frozenset(v) for k, v in lists.items()},
        {k: frozenset(v) for k, v in near.items()},
    )


_NEAR_MIN = 6


def _drops(word: str) -> set[str]:
    return {word[:i] + word[i + 1 :] for i in range(len(word))}


def _one_off(a: str, b: str) -> bool:
    """One letter added, dropped, changed, or two side by side swapped."""
    if a == b or abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        diff = [i for i in range(len(a)) if a[i] != b[i]]
        if len(diff) == 1:
            return True
        return (
            len(diff) == 2
            and diff[1] == diff[0] + 1
            and a[diff[0]] == b[diff[1]]
            and a[diff[1]] == b[diff[0]]
        )
    short, long_ = (a, b) if len(a) < len(b) else (b, a)
    return any(long_[:i] + long_[i + 1 :] == short for i in range(len(long_)))


def _typo(word: str, lex: _Lexicon) -> str | None:
    """The one date word ``word`` is a slip of ("yesterdy", "wendesday")."""
    if len(word) < _NEAR_MIN:
        return None
    found = set(lex.near.get(word, ()))
    for variant in _drops(word):
        found |= lex.near.get(variant, set())
    found = {w for w in found if _one_off(word, w)}
    return found.pop() if len(found) == 1 else None


def words(text: str) -> list[str]:
    """The words of a text, normalised, as the tokeniser splits them."""
    return [w for w, _, _ in _split(normalise(text))]


def listed(key: str) -> frozenset[str]:
    """A top-level word list, across languages: ``ordinary`` (a date word
    that is often an ordinary word: "may", "ye"), ``back`` (a start that
    points back: "since"), ``during`` (before a stretch, meaning in it:
    "orders from last week")."""
    return _lexicon().lists.get(key, frozenset())


def _number(word: str) -> tuple[Reading, ...] | None:
    """Readings of a word written in digits."""
    if m := re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", word):
        y, mo, d = (int(g) for g in m.groups())
        return (frozenset({("year", y), ("month", mo), ("number", d), ("ordinal", True)}),)
    if m := re.fullmatch(r"(\d{1,2})[/.-](\d{1,2})(?:[/.-](\d{2,4}))?", word):
        # Day first, as written in India. "12/11" is 12 November; the other
        # reading is not offered.
        d, mo = int(m[1]), int(m[2])
        if not (1 <= d <= 31 and 1 <= mo <= 12):
            return None
        reading = {("number", d), ("month", mo), ("ordinal", True)}
        if m[3]:
            y = int(m[3])
            reading.add(("year", y + 2000 if y < 100 else y))
        return (frozenset(reading),)
    if m := re.fullmatch(r"(\d+)(st|nd|rd|th)?", word):
        n = int(m[1])
        if m[2] is not None:
            return (frozenset({("number", n), ("ordinal", True)}),)  # "the 5th": a day
        if 1900 <= n <= 2100:
            return (frozenset({("year", n)}), frozenset({("number", n)}))
        return (frozenset({("number", n)}),)
    return None


@lru_cache(maxsize=4096)
def tokens(text: str) -> tuple[Token, ...]:
    """The tokens of a text, longest phrase first."""
    norm = normalise(text)
    words = _split(norm)
    lex = _lexicon()
    out: list[Token] = []
    i = 0
    while i < len(words):
        word, start, end = words[i]
        # The longest phrase from the lexicon that starts here.
        for size in range(min(_MAX_PHRASE, len(words) - i), 1, -1):
            key = tuple(w for w, _, _ in words[i : i + size])
            # A phrase never spans punctuation: "last week, of which" is not
            # "last week of".
            joined = all(
                not norm[words[k][2] : words[k + 1][1]].strip() for k in range(i, i + size - 1)
            )
            if joined and key in lex.phrases:
                out.append(
                    Token(
                        " ".join(key),
                        start,
                        words[i + size - 1][2],
                        "date",
                        tuple(lex.phrases[key].readings),
                    )
                )
                i += size
                break
        else:
            out.extend(_one(word, start, end, lex))
            i += 1
    return tuple(_measures(_clocks(out), norm, words))


def _one(word: str, start: int, end: int, lex: _Lexicon) -> list[Token]:
    if re.fullmatch(r"\d{1,2}:\d{2}", word) or word in lex.clocks:
        return [Token(word, start, end, "clock")]
    if (entry := lex.phrases.get((word,))) is not None:
        return [Token(word, start, end, "date", tuple(entry.readings))]
    if (readings := _number(word)) is not None:
        return [Token(word, start, end, "date", readings)]
    if word in lex.fillers:
        return [Token(word, start, end, "filler")]
    for entry in lex.stems.get(word[:2], ()):  # longest stem first
        stem = entry.words[0]
        if not word.startswith(stem):
            continue
        tail = word[len(stem) :]
        link = next(
            (
                (w, r)
                for w, r in lex.after_links
                if tail.endswith(w) and (tail[: -len(w)] == "" or tail[: -len(w)] in entry.endings)
            ),
            None,
        )  # "जानेवारीपासून", never "कालिंदीपासून" (Kalindi)
        if tail not in entry.endings and link is None:
            continue
        if link is None:
            return [Token(word, start, end, "date", tuple(entry.readings))]
        # "जानेवारीपासून": the month, then "from", as two tokens.
        cut = end - len(link[0])
        return [
            Token(word[: cut - start], start, cut, "date", tuple(entry.readings)),
            Token(link[0], cut, end, "date", (link[1],)),
        ]
    if re.fullmatch(r"\d+(am|pm)", word):
        return [Token(word, start, end, "clock")]
    if (meant := _typo(word, lex)) is not None:
        return [Token(word, start, end, "date", tuple(lex.phrases[(meant,)].readings))]
    return [Token(word, start, end, "unknown")]


def _measures(out: list[Token], norm: str, words: list[tuple[str, int, int]]) -> list[Token]:
    """Two one-digit numbers with a slash are a date only after "on" or
    "dated" ("on 5/1"): otherwise they may be a fraction ("paid 1/2 rent",
    "1/2 kg")."""
    before = {start: words[k - 1][0] for k, (_, start, _) in enumerate(words) if k > 0}
    for i, t in enumerate(out):
        if (
            t.kind == "date"
            and re.fullmatch(r"\d/\d", t.text)
            and before.get(t.start) not in listed("dayon")
        ):
            out[i] = Token(t.text, t.start, t.end, "unknown")
    return out


def _clocks(out: list[Token]) -> list[Token]:
    """A number just before "pm" or "baje" is an hour, not a date."""
    for i in range(1, len(out)):
        if (
            out[i].kind == "clock"
            and (out[i].text in listed("hourmark") or re.fullmatch(r"\d+(am|pm)", out[i].text))
            and out[i - 1].kind == "date"
            and all({k for k, _ in r} <= {"number", "year"} for r in out[i - 1].readings)
        ):
            prev = out[i - 1]
            out[i - 1] = Token(prev.text, prev.start, prev.end, "clock")
    return out
