"""The checker, tested without a model.

- Every phrase generated from the lexicons is accepted with its own
  structure (no false rejections inside the word lists).
- Every single-field mutant of that structure is rejected, unless it means
  the same dates (an equivalent mutant) or the words themselves mean both
  ("kal" is yesterday or tomorrow; the field's policy decides).

A mutant that is accepted and means other dates is a false acceptance: a
wrong date the checker would let through.
"""

from __future__ import annotations

from collections import Counter
from datetime import date

import pytest

from trustdates import check, gen, ir, lex, resolve

TODAYS = [
    date(2026, 12, 14),
    date(2027, 3, 1),
    date(2026, 12, 31),
    date(2028, 2, 29),
    date(2026, 11, 30),
]
POLICIES = [resolve.LOOKUP, resolve.PAST, resolve.COMING, resolve.SPREAD]
PHRASES = list(gen.phrases(per_template=12))


def _same_dates(a: ir.Node, b: ir.Node) -> bool:
    return all(
        resolve.resolve(a, t, p, anchor=t) == resolve.resolve(b, t, p, anchor=t)
        for t in TODAYS
        for p in POLICIES
    )


def _both_meanings(said: str, a: ir.Node, b: ir.Node) -> bool:
    """The difference between two structures is exactly a choice between
    two readings of one word ("kal": past or future)."""
    diff = ir.facts(a) ^ ir.facts(b)
    for t in lex.tokens(said):
        for r1 in t.readings:
            for r2 in t.readings:
                if r1 != r2 and diff <= (r1 ^ r2):
                    return True
    return False


@pytest.mark.parametrize("lang,said,node", PHRASES, ids=[f"{lang}:{s}" for lang, s, _ in PHRASES])
def test_a_generated_phrase_is_accepted_with_its_structure(
    lang: str, said: str, node: ir.Node
) -> None:
    verdict = check.check(said, node, [f"hello {said} thanks"])
    assert verdict, verdict.reasons


def test_every_mutant_is_rejected_unless_it_means_the_same() -> None:
    escaped: list[tuple[str, str, dict[str, object]]] = []
    ambiguous: Counter[str] = Counter()
    equivalent = caught = 0
    for _lang, said, node in PHRASES:
        messages = [f"hello {said} thanks"]
        for what, mutant in gen.mutants(node):
            if mutant == node:
                continue
            if not check.check(said, mutant, messages):
                caught += 1
            elif _both_meanings(said, node, mutant):
                ambiguous[said] += 1
            elif _same_dates(node, mutant):
                equivalent += 1
            else:
                escaped.append((said, what, ir.dump(mutant)))
    print(f"\nmutants caught {caught}, equivalent {equivalent}, ambiguous words {dict(ambiguous)}")
    assert not escaped, f"{len(escaped)} false acceptances, e.g. {escaped[:10]}"


@pytest.mark.parametrize(
    "said,node,message",
    [
        # Taken out of a longer phrase.
        ("yesterday", ir.Offset(1, "day", "past"), "spent 200 the day before yesterday"),
        ("the 10th", ir.Date(10), "show spending from the 10th onwards"),
        ("last week", ir.Calendar("week", "last"), "how much did i spend last to last week"),
        ("15 nov", ir.Date(15, 11), "spends from 1 to 15 nov"),
        # Not the user's words.
        ("last two weeks", ir.Rolling(2, "week"), "pichle 15 din ka kharcha"),
        ("2025-12-20", ir.Date(20, 12, year=2025), "paid 650 for a cab on 20 dec"),
    ],
)
def test_a_span_that_is_not_the_whole_phrase_or_not_theirs_is_rejected(
    said: str, node: ir.Node, message: str
) -> None:
    assert not check.check(said, node, [message])


@pytest.mark.parametrize(
    "said,node,message",
    [
        ("this month", ir.Calendar("month", "this"), "compare this month to last month"),
        ("last month", ir.Calendar("month", "last"), "compare this month to last month"),
        ("in june", ir.Month(6), "how much did i spend in june"),
        ("june", ir.Month(6), "how much did i spend in june"),
        ("pichle 15 din", ir.Rolling(15, "day"), "pichle 15 din ka kharcha dikhao"),
        ("गेल्या ३० दिवसांचा", ir.Rolling(30, "day"), "गेल्या ३० दिवसांचा खर्च दाखव"),
        ("12/11", ir.Date(12, 11), "log 900 dinner on 12/11"),
    ],
)
def test_the_whole_phrase_in_the_users_words_is_accepted(
    said: str, node: ir.Node, message: str
) -> None:
    verdict = check.check(said, node, [message])
    assert verdict, verdict.reasons


@pytest.mark.parametrize(
    "said,node,message",
    [
        ("pichle 15 din", ir.Rolling(14, "day"), "pichle 15 din ka kharcha"),
        ("agle mahine", ir.Calendar("month", "last"), "agle mahine ka kharcha batao"),
        ("12/11", ir.Date(11, 12), "log 900 dinner on 12/11"),
        ("june", ir.Month(6, year=2027), "spread over 6 months from june"),
        ("last friday", ir.Weekday(4), "what did i spend last friday"),
        ("friday", ir.Weekday(4, rel="last"), "what did i spend on friday"),
        ("last weekend", ir.Weekday(5, rel="last"), "spent 2000 at the mall last weekend"),
    ],
)
def test_a_structure_that_says_something_else_is_rejected(
    said: str, node: ir.Node, message: str
) -> None:
    assert not check.check(said, node, [message])
