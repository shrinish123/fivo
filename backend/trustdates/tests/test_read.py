"""The reader: date phrases in a message, read by code."""

from __future__ import annotations

import time
from datetime import date

import pytest

from trustdates import gen, ir, lex, read, resolve

T = date(2026, 12, 13)  # a Sunday


def nodes(said: str, message: str, today: date = T) -> list[ir.Node]:
    found = read.find(said, [message], today)
    assert isinstance(found, read.Found), found.reason
    return list(found.nodes)


def refused(said: str, message: str, today: date = T) -> read.Refused:
    found = read.find(said, [message], today)
    assert isinstance(found, read.Refused), found
    return found


# --- the grammar covers every template ----------------------------------------


@pytest.mark.parametrize("lang,said,node", list(gen.phrases()))
def test_every_template_phrase_reads_as_its_structure(lang: str, said: str, node: ir.Node) -> None:
    got = nodes(said, f"spent on {said} please")
    want = resolve.resolve(node, T, resolve.LOOKUP)
    assert want in [resolve.resolve(n, T, resolve.LOOKUP) for n in got], [ir.dump(n) for n in got]


# --- what a phrase reads as ---------------------------------------------------


@pytest.mark.parametrize(
    "message,said,want",
    [
        ("show spending from the 10th onwards", "from the 10th onwards", ir.Since(ir.Date(10))),
        ("spends from 1 to 15 nov", "1 to 15 nov", ir.Range(ir.Date(1), ir.Date(15, 11))),
        (
            "1 nov to 15 dec ka kharcha",
            "1 nov to 15 dec",
            ir.Range(ir.Date(1, 11), ir.Date(15, 12)),  # each number with its own month
        ),
        ("navambar ki 15 ko 500 diye", "navambar ki 15", ir.Date(15, 11)),
        ("15 of november", "15 of november", ir.Date(15, 11)),
        ("do navambar ko 300", "do navambar", ir.Date(2, 11)),
        ("baant do agle mahine se", "agle mahine se", ir.Since(ir.Calendar("month", "next"))),
        ("pichle 15 din ka kharcha", "pichle 15 din", ir.Rolling(15, "day")),
        ("गेल्या ३० दिवसांचा खर्च दाखव", "गेल्या ३० दिवसांचा", ir.Rolling(30, "day")),
        ("log 900 dinner on 12/11", "12/11", ir.Date(12, 11)),
        ("15 tak bhar dunga", "15 tak", ir.Until(ir.Date(15))),
        ("till friday", "till friday", ir.Until(ir.Weekday(4))),
        ("before the 15th", "before the 15th", ir.Until(ir.Date(15), before=True)),
        ("15 tareekh se pehle", "15 tareekh se pehle", ir.Until(ir.Date(15), before=True)),
        ("1 nov se aaj tak", "1 nov se aaj tak", ir.Since(ir.Date(1, 11))),
        ("15 se 20 tak ka kharcha", "15 se 20 tak", ir.Range(ir.Date(15), ir.Date(20))),
        ("जानेवारीपासून दर महिन्याला 500", "जानेवारीपासून", ir.Since(ir.Month(1))),
        ("this year so far", "this year so far", ir.Calendar("year", "this")),
        ("end of november bill", "end of november", ir.Edge("end", "month", month=11)),
        ("in june", "june", ir.Month(6)),
        ("spent 500 in may", "in may", ir.Month(5)),
        ("spent on sat 300", "sat", ir.Weekday(5)),
        ("orders from last week", "from last week", ir.Calendar("week", "last")),
        ("since monday", "since monday", ir.Since(ir.Weekday(0))),
        ("pichle mahine ki 5 tareekh", "pichle mahine ki 5 tareekh", ir.Date(5, month_rel="last")),
        ("between 1 and 5 dec", "between 1 and 5 dec", ir.Range(ir.Date(1), ir.Date(5, 12))),
        ("this coming friday dinner", "this coming friday", ir.Weekday(4, rel="next")),
        ("show november 2019", "november 2019", ir.Month(11, year=2019)),
        ("electricity bill for november 1200", "november", ir.Month(11)),
        ("electricity bill 5 nov 2000", "5 nov", ir.Date(5, 11)),  # 2000: an amount
        ("chai 20 yesterday", "yesterday", ir.Offset(1, "day")),
        ("kal 20 ka samosa", "kal", ir.Offset(1, "day")),
        ("spent 300 yesterday after work", "yesterday", ir.Offset(1, "day")),
        ("what is last month's total", "last month", ir.Calendar("month", "last")),
        ("mai kal auto ke 100 diye", "kal", ir.Offset(1, "day")),
        ("कल बादाम 500", "कल", ir.Offset(1, "day")),
        ("compare this month to last month", "this month", ir.Calendar("month", "this")),
        ("compare this month to last month", "last month", ir.Calendar("month", "last")),
        ("2 din pehle 450 ka zomato order", "2 din pehle", ir.Offset(2, "day")),  # not 450 days
        ("add 60 for parking this morning", "this morning", ir.Offset(0, "day")),
        (
            "पुढच्या महिन्याच्या ५ तारखेपासून दर महिन्याला ८००",
            "पुढच्या महिन्याच्या ५ तारखेपासून",
            ir.Since(ir.Date(5, month_rel="next")),
        ),
        ("paid 300 friday last week", "friday last week", ir.Weekday(4, week="last")),
        # How long and how often are not dates, and don't taint one beside them.
        (
            "laptop 60000 spread over 6 months from this month",
            "from this month",
            ir.Calendar("month", "this"),
        ),
        (
            "rd 2000 per month from 1st april 2027",
            "from 1st april 2027",
            ir.Since(ir.Date(1, 4, year=2027)),
        ),
        (
            "12 mahine mein baant do agle mahine se",
            "agle mahine se",
            ir.Since(ir.Calendar("month", "next")),
        ),
        ("ஒவ்வொரு மாசமும் 1ஆம் தேதி வாடகை 15000", "1ஆம் தேதி", ir.Date(1)),
        ("రేపటి నుండి ప్రతి రోజు పాలు 60", "రేపటి నుండి", ir.Since(ir.Offset(1, "day", "future"))),
        ("badminton court 800 every saturday", "every saturday", ir.Weekday(5)),
        # Parts of a month, edges of a year, minutes ago.
        (
            "first week of november expenses",
            "first week of november",
            ir.Range(ir.Date(1, 11), ir.Date(7, 11)),
        ),
        (
            "second half of last month",
            "second half of last month",
            ir.Range(ir.Date(16, month_rel="last"), ir.Edge("end", "month", "last")),
        ),
        (
            "macbook spread from the start of this FY",
            "from the start of this fy",
            ir.Since(ir.Edge("start", "fy", "this")),
        ),
        ("auto 40 20 mins ago", "20 mins ago", ir.Offset(0, "day")),
        ("முந்தாநேற்று சாப்பாடு 350", "முந்தாநேற்று", ir.Offset(2, "day")),
        # From the first review of the reader.
        ("paid rent 15000 on 12-11-2025", "12-11-2025", ir.Date(12, 11, year=2025)),
        ("chai 50 on 5-nov", "5 nov", ir.Date(5, 11)),
        (
            "from last month till date",
            "from last month till date",
            ir.Since(ir.Calendar("month", "last")),
        ),
        ("from 3 days ago till now", "from 3 days ago till now", ir.Since(ir.Offset(3, "day"))),
        ("compare last month to this month", "this month", ir.Calendar("month", "this")),
        ("august ka total?", "august", ir.Month(8)),
        ("gym 500 weekly on mondays", "mondays", ir.Weekday(0)),
        # From the set 5 run.
        (
            "course fee 8k, spread over 4 months, start may",
            "start may",
            ir.Edge("start", "month", month=5),
        ),
        ("march se shuru karke 30k ka trip", "march se shuru karke", ir.Since(ir.Month(3))),
        ("how much did i spend yesterdy", "yesterdy", ir.Offset(1, "day")),
        ("what did i spend in 2025", "in 2025", ir.Year(2025)),
        (
            "how much did i spend over the weekend",
            "over the weekend",
            ir.Calendar("weekend", "this"),
        ),
        ("paid 999 for gym on 5", "on 5", ir.Date(5)),
        (
            "spread 75k starting the month after next",
            "starting the month after next",
            ir.Since(ir.Offset(2, "month", "future")),
        ),
        (
            "nov ke pehle hafte mein kitna",
            "nov ke pehle hafte",
            ir.Range(ir.Date(1, 11), ir.Date(7, 11)),
        ),
        (
            "मागच्या महिन्याच्या पहिल्या आठवड्यात किती",
            "मागच्या महिन्याच्या पहिल्या आठवड्यात",
            ir.Range(ir.Date(1, month_rel="last"), ir.Date(7, month_rel="last")),
        ),
        (
            "pichle mahine ke aakhri hafte",
            "pichle mahine ke aakhri hafte",
            ir.Range(ir.Edge("end", "month", "last", shift=-6), ir.Edge("end", "month", "last")),
        ),
        ("mangal ko dawai 450 li", "mangal", ir.Weekday(1)),
        # From the second review of the reader.
        ("rent paid on the 5th. november budget 3000", "on the 5th", ir.Date(5)),
        ("what did I spend on dec 12 night", "dec 12", ir.Date(12, 12)),
        ("came back yesterday, cab 300", "yesterday", ir.Offset(1, "day")),
        ("paid this yesterday, 400", "yesterday", ir.Offset(1, "day")),
        ("spends next to next week", "next to next week", ir.Calendar("week", "next", 2)),
    ],
)
def test_a_phrase_reads_as_the_user_meant(message: str, said: str, want: ir.Node) -> None:
    got = nodes(said, message)
    assert want in got, [ir.dump(n) for n in got]


def test_a_word_with_two_meanings_keeps_both_for_the_field_to_settle() -> None:
    got = nodes("kal", "kal auto 100")
    assert ir.Offset(1, "day") in got and ir.Offset(1, "day", "future") in got


# --- what is refused ----------------------------------------------------------


@pytest.mark.parametrize(
    "message,said,why",
    [
        ("spent 200 the day before yesterday", "yesterday", "longer phrase"),
        ("how much did i spend last to last week", "last week", "longer phrase"),
        ("spends from 1 to 15 nov", "15 nov", "part of"),
        ("1 nov to 15 nov", "1 nov", "part of"),
        ("navambar ki 15 ko 500 diye", "navambar", "part of"),
        ("pichle 15 din ka kharcha", "last two weeks", "isn't in the user's messages"),
        ("paid 650 for a cab on 20 dec", "2025-12-20", "isn't in the user's messages"),
        ("pichle mahine ke aakhri hafte", "pichle mahine", "part of"),
        ("aaj kal sab mehenga", "aaj", "next to"),
        ("paid 500 yesterday", "500 yesterday", "more than the date"),
        ("auto yesterday please", "auto yesterday", "aren't part of a date"),
        ("spends from 1 to 15 nov", "1 nov", "isn't in the user's messages"),
    ],
)
def test_words_that_are_not_one_whole_date_are_refused(message: str, said: str, why: str) -> None:
    assert why in refused(said, message).reason


def test_a_message_with_no_date_words_has_no_date_to_lose() -> None:
    assert not read.has_dates("auto 100")
    assert not read.has_dates("decided to add 300 lunch")
    assert read.has_dates("pichle mahine ke aakhri hafte")
    assert read.has_dates("spent 200 the other day")  # unread, but a date word


def test_a_relative_date_from_an_earlier_day_is_asked_about() -> None:
    old = read.Line("kal auto 100", day=date(2026, 12, 10))
    found = read.find("kal", [old, "and the receipt?"], T)
    assert isinstance(found, read.Refused) and "Thu 10 Dec" in found.reason
    fixed = read.Line("auto 100 on 5 dec", day=date(2026, 12, 10))
    assert isinstance(read.find("5 dec", [fixed], T), read.Found)


def test_a_day_and_month_from_another_month_is_asked_about() -> None:
    old = read.Line("rent rule starting 2 jan", day=date(2026, 12, 30))
    found = read.find("starting 2 jan", [old, "add that"], date(2027, 1, 5))
    assert isinstance(found, read.Refused) and "30 Dec" in found.reason


def test_a_line_written_by_code_about_the_past_never_means_tomorrow() -> None:
    found = read.find("kal", [read.Line("kal", past=True), "haan auto 100"], T)
    assert isinstance(found, read.Found) and found.nodes == (ir.Offset(1, "day"),)


def test_the_latest_line_with_the_words_is_read() -> None:
    lines: list[str | read.Line] = [
        read.Line("kal 100 auto", day=date(2026, 12, 10)),
        "kal 200 chai",
    ]
    assert isinstance(read.find("kal", lines, T), read.Found)


# --- a number that may be the amount ------------------------------------------


@pytest.mark.parametrize(
    "message,said,amount",
    [
        ("spent 15 nov", "15 nov", "15"),
        ("paid 500 on 15 nov", "15 nov", None),
        ("15 tareekh ko auto", "15 tareekh", None),
        ("spent 300 on the 15th", "the 15th", None),
        ("spent on 15th nov", "15th nov", None),
        ("1 to 15 nov ka kharcha", "1 to 15 nov", None),
        ("spent 15 nov on a pizza", "15 nov", "15"),  # "a" is no amount
    ],
)
def test_a_plain_number_with_no_other_amount_is_flagged(
    message: str, said: str, amount: str | None
) -> None:
    found = read.find(said, [message], T)
    assert isinstance(found, read.Found)
    assert found.amount == amount


# --- dates left out of a draft ------------------------------------------------


@pytest.mark.parametrize(
    "message,saids,left",
    [
        ("kal 500 ka petrol aur parso 200 ka khana", ["kal"], ["parso"]),
        ("auto 100 yesterday", [], ["yesterday"]),
        ("laptop 60000 bought on 5 november", ["5 nov"], []),
        ("chai 20, and how much last week?", [], []),  # a stretch dates nothing
        ("electricity bill for november 1200", [], []),
        ("start a monthly sip of 5000", [], []),
        ("sun pharma 300", [], []),
        ("I may have spent 200 on chai", [], []),
        ("got 5000 from 2 clients, add it as income", [], []),
        ("कालिंदीपासून 500 घेतले", [], []),
        ("sat sau ka petrol bharwaya", [], []),  # "saat sau": 700
        ("auto 100 today", [], []),  # a draft is dated today anyway
    ],
)
def test_a_day_left_out_of_a_draft_is_found(
    message: str, saids: list[str], left: list[str]
) -> None:
    assert read.left_out(message, saids) == left


# --- resolving ----------------------------------------------------------------


def test_this_friday_for_something_coming_is_the_one_to_come() -> None:
    result = resolve.resolve(ir.Weekday(4, rel="this"), T, resolve.COMING)  # said on a Sunday
    assert result == resolve.Day(date(2026, 12, 18))


def test_till_a_day_looks_up_its_month_up_to_it() -> None:
    node = ir.Until(ir.Date(10, month_rel="this"))
    assert resolve.resolve(node, T, resolve.LOOKUP) == resolve.Span(
        date(2026, 12, 1), date(2026, 12, 10)
    )
    before = ir.Until(ir.Month(11), before=True)
    assert resolve.resolve(before, T, resolve.LOOKUP) == resolve.Span(None, date(2026, 10, 31))


def test_a_start_this_week_or_year_is_from_today() -> None:
    wednesday = date(2026, 12, 2)
    for unit in ("week", "year", "quarter"):
        node = ir.Calendar(unit, "this")
        assert resolve.resolve(node, wednesday, resolve.COMING) == resolve.Day(wednesday), unit


def test_a_range_into_a_stretch_in_progress_stops_at_today() -> None:
    node = ir.Range(ir.Calendar("month", "last"), ir.Calendar("month", "this"))
    assert resolve.resolve(node, T, resolve.LOOKUP) == resolve.Span(date(2026, 11, 1), T)


def test_the_edge_of_a_named_month() -> None:
    end = resolve.resolve(ir.Edge("end", "month", month=11), T, resolve.PAST)
    assert end == resolve.Day(date(2026, 11, 30))
    spread = resolve.resolve(ir.Since(ir.Edge("start", "month", month=6)), T, resolve.SPREAD)
    assert isinstance(spread, resolve.Ask)  # a spread starts in a month, not "since"
    start = resolve.resolve(ir.Edge("start", "month", month=6), T, resolve.SPREAD, T)
    assert start == resolve.MonthOf(date(2026, 6, 1))


# --- speed --------------------------------------------------------------------


def test_reading_costs_time_in_the_message_not_the_word_lists() -> None:
    message = (
        "kal 500 ka petrol aur parso 200 ka khana, pichle hafte ka total, and from 1 to 15 nov "
        "the swiggy orders, since monday 300 auto, गेल्या ३० दिवसांचा खर्च"
    )
    read.read.cache_clear()
    lex.tokens.cache_clear()
    start = time.perf_counter()
    for i in range(200):
        read.read(f"{message} {i}")  # a new text each time: nothing cached
    per = (time.perf_counter() - start) / 200
    assert per < 0.01, f"{per * 1000:.2f} ms per message"
    # Stem lookups go by first letters, not through every stem.
    assert max(len(g) for g in lex._lexicon().stems.values()) < 40


# --- third review: pieces, "after", tighter reading -----------------------------


def test_pieces_of_one_date_are_joined_by_fixed_rules() -> None:
    from trustdates import compose

    start = nodes("agle mahine se", "agle mahine se SIP, 10 tareekh ko")
    day = nodes("10 tareekh", "agle mahine se SIP, 10 tareekh ko")
    assert compose.compose([start, day]) == [ir.Since(ir.Date(10, month_rel="next"))]
    year = nodes("last year", "last year's total, jan to dec")
    months = nodes("jan to dec", "last year's total, jan to dec")
    assert compose.compose([year, months]) == [
        ir.Range(ir.Month(1, year_rel="last"), ir.Month(12, year_rel="last"))
    ]
    assert compose.compose([[ir.Calendar("week", "last")], [ir.Weekday(4)]]) == [
        ir.Weekday(4, week="last")
    ]
    assert compose.compose([[ir.Month(6)], [ir.Date(5)]]) == [ir.Date(5, 6)]
    # Pieces no rule joins make no date.
    assert compose.compose([[ir.Calendar("week", "last")], [ir.Date(5)]]) == []
    assert compose.compose([[ir.Since(ir.Month(6))], [ir.Since(ir.Date(5))]]) == []


def test_after_a_day_starts_the_day_after_it() -> None:
    (node,) = nodes("after the 10th", "spends after the 10th")
    assert node == ir.Since(ir.Date(10), after=True)
    assert resolve.resolve(node, T, resolve.LOOKUP) == resolve.Span(date(2026, 12, 11), T)
    assert resolve.resolve(node, date(2026, 12, 5), resolve.COMING) == resolve.Day(
        date(2026, 12, 11)
    )


@pytest.mark.parametrize(
    "message",
    ["1/2 kg rice 60", "3/4 of it was food", "bought the sun hat", "at the march rally"],
)
def test_words_that_only_look_like_dates_are_not_read(message: str) -> None:
    assert read.read(message).phrases == ()


def test_a_short_ordinary_word_after_on_is_still_a_date() -> None:
    assert [p.text for p in read.read("paid on sat").phrases] == ["sat"]


def test_a_phrase_does_not_cross_a_comma_but_a_year_may_follow_one() -> None:
    assert [p.text for p in read.read("last week, of which 200 was food").phrases] == ["last week"]
    (node,) = nodes("nov 5, 2025", "paid on nov 5, 2025")
    assert node == ir.Date(5, 11, year=2025)


def test_typos_are_read_only_for_listed_words() -> None:
    assert lex.tokens("yesterdy")[0].kind == "date"
    for word in ("person", "manual", "machine", "sundae"):
        assert lex.tokens(word)[0].kind == "unknown", word


def test_the_latest_line_with_the_words_decides() -> None:
    # "kal" is unclear in the latest line; the older one is about something else.
    assert isinstance(read.find("kal", ["kal auto 100", "kal 15 nov"], T), read.Refused)


def test_a_named_day_said_earlier_is_asked_about_only_if_its_year_moves() -> None:
    gone = read.Line("rent from 10 dec", day=date(2026, 12, 3))  # coming then, gone now
    assert isinstance(read.find("10 dec", [gone], T), read.Refused)
    same = read.Line("auto 100 on 5 dec", day=date(2026, 12, 10))
    assert isinstance(read.find("5 dec", [same], T), read.Found)


def test_a_bare_day_before_its_borrowed_month_runs_from_the_month_before() -> None:
    (node,) = nodes("28 to 3 nov", "spent 28 to 3 nov")
    assert resolve.resolve(node, T, resolve.LOOKUP) == resolve.Span(
        date(2026, 10, 28), date(2026, 11, 3)
    )


def test_a_piece_of_a_month_needs_the_month_just_before_or_after() -> None:
    assert read._piece("w1", ir.Calendar("month", "last", 2)) is None


def test_a_start_whose_day_has_gone_this_year_is_asked_about() -> None:
    assert isinstance(resolve.resolve(ir.Date(5, 11), T, resolve.COMING), resolve.Ask)
    assert resolve.resolve(ir.Date(5, 1), T, resolve.COMING) == resolve.Day(date(2027, 1, 5))


def test_a_vague_day_counts_as_left_out() -> None:
    assert read.left_out("spent 200 the other day", []) == ["the other day"]
    assert read.left_out("auto 100 every day", []) == []


def test_a_start_word_left_off_is_marked_for_start_fields_only() -> None:
    found = read.find("the 10th", ["show spending from the 10th onwards"], T)
    assert isinstance(found, read.Found) and found.unstarted == "from the 10th onwards"
    gone = read.Line("rent from 10 dec", day=date(2026, 12, 3))
    assert isinstance(read.find("10 dec", [gone], T), read.Refused)  # still checked


def test_after_words_in_each_language_start_the_day_after() -> None:
    (node,) = nodes("जानेवारीनंतरचा", "जानेवारीनंतरचा खर्च")  # "after January"
    assert node == ir.Since(ir.Month(1), after=True)
    (node,) = nodes("pandrah tarikh ke baad", "pandrah tarikh ke baad kitna gaya")
    assert node == ir.Since(ir.Date(15), after=True)


def test_two_days_or_two_months_join_as_one_stretch() -> None:
    from trustdates import compose

    assert compose.compose([[ir.Month(10)], [ir.Month(11)]]) == [
        ir.Range(ir.Month(10), ir.Month(11))
    ]
    assert compose.compose([[ir.Calendar("week", "last")], [ir.Date(5, 11)]]) == []


# --- coverage round: phrases from sets 7 and 8 --------------------------------


@pytest.mark.parametrize(
    "said,message,want",
    [
        (
            "first ten days of last month",
            "show the first ten days of last month",
            resolve.Span(date(2026, 11, 1), date(2026, 11, 10)),
        ),
        (
            "week 2 of last month",
            "week 2 of last month",
            resolve.Span(date(2026, 11, 8), date(2026, 11, 14)),
        ),
        (
            "is mahine pehli se dasvi tarikh tak",
            "is mahine pehli se dasvi tarikh tak kya gaya",
            resolve.Span(date(2026, 12, 1), date(2026, 12, 10)),
        ),
        ("15 din se", "15 din se petrol", resolve.Span(date(2026, 11, 29), T)),
        ("పదిహేను రోజులుగా", "పదిహేను రోజులుగా పెట్రోల్", resolve.Span(date(2026, 11, 29), T)),
        ("ஒரு மாசமா", "ஒரு மாசமா பெட்ரோல்", resolve.Span(date(2026, 11, 14), T)),
        (
            "trailing twelve months",
            "trailing twelve months spend",
            resolve.Span(date(2025, 12, 14), T),
        ),
        (
            "Q3 of this financial year",
            "how much in Q3 of this financial year",
            resolve.Span(date(2026, 10, 1), T),
        ),
        (
            "FY2024-25",
            "ITR prep: need FY2024-25 total",
            resolve.Span(date(2024, 4, 1), date(2025, 3, 31)),
        ),
        ("fy 24-25", "expenses for fy 24-25", resolve.Span(date(2024, 4, 1), date(2025, 3, 31))),
        ("முந்தாநேத்து", "முந்தாநேத்து 500", resolve.Span(date(2026, 12, 11), date(2026, 12, 11))),
        ("आजच", "आजच घेतला", resolve.Span(T, T)),
        (
            "இந்த வருஷம் ஜனவரிலேர்ந்து இதுவரை",
            "இந்த வருஷம் ஜனவரிலேர்ந்து இதுவரை மருந்துக்கு",
            resolve.Span(date(2026, 1, 1), T),
        ),
        (
            "এই আর্থিক বছরে এখন পর্যন্ত",
            "এই আর্থিক বছরে এখন পর্যন্ত মোট খরচ",
            resolve.Span(date(2026, 4, 1), T),
        ),
    ],
)
def test_coverage_phrases_read_as_meant(said: str, message: str, want: resolve.Span) -> None:
    got = [resolve.resolve(n, T, resolve.LOOKUP) for n in nodes(said, message)]
    assert want in got, got


def test_the_last_day_of_every_month_starts_at_this_months_end() -> None:
    (node,) = nodes("last day of every month", "emi 4500 on the last day of every month")
    assert resolve.resolve(node, T, resolve.COMING) == resolve.Day(date(2026, 12, 31))


def test_a_quarter_with_no_year_kind_is_asked_about() -> None:
    (node,) = nodes("Q3", "how much in Q3")
    assert isinstance(resolve.resolve(node, T, resolve.LOOKUP), resolve.Ask)


def test_two_weeks_is_still_a_count_not_week_two() -> None:
    (node,) = nodes("2 weeks ago", "spent 2 weeks ago")
    assert node == ir.Offset(2, "week")


# --- fifth review -------------------------------------------------------------


@pytest.mark.parametrize(
    "message",
    [
        "few weeks ago paid 3000 for shoes",
        "paid 500 some days back",
        "kuch hafte pehle 2000 ka jacket",
        "कुछ दिन पहले 500 दिए",
        "কয়েক দিন আগে 500 দিলাম",
        "சில நாள் முன்பு 500 கொடுத்தேன்",
        "కొన్ని రోజుల క్రితం 500 ఇచ్చాను",
        "काही दिवस आधी 500 दिले",
    ],
)
def test_a_count_no_one_gave_with_ago_counts_as_left_out(message: str) -> None:
    assert read.left_out(message, [])


def test_a_unit_alone_is_not_left_out() -> None:
    assert read.left_out("புது TV 48k — மாசம் 6000 வீதம் போடு", []) == []


@pytest.mark.parametrize(
    "message",
    ["phone 12000 ka, 4 kisht, pehli agle mahine", "बीमा 12000, चार किस्त, पहली अगले महीने"],
)
def test_an_ordinal_word_beside_a_month_is_no_day(message: str) -> None:
    found = [p for p in read.read(message).phrases]
    assert all(not isinstance(q.node, ir.Date) for p in found for q in p.parses), [
        (p.text, [ir.dump(q.node) for q in p.parses]) for p in found
    ]


@pytest.mark.parametrize(
    "message", ["dusra wala 300 ka tha", "chhati ka xray 800", "पहली बार 500 खर्च किया"]
)
def test_an_ordinal_word_alone_is_not_a_left_out_day(message: str) -> None:
    assert read.left_out(message, []) == []


def test_a_single_year_fy_is_asked_about() -> None:
    assert isinstance(read.find("FY 2025", ["ITR for FY 2025"], T), read.Refused)


def test_an_fy_with_months_keeps_its_years() -> None:
    from trustdates import compose

    fy = nodes("FY2024-25", "need FY2024-25 numbers")
    months = nodes("jan to mar", "just jan to mar")
    (joined,) = compose.compose([fy, months])
    assert resolve.resolve(joined, T, resolve.LOOKUP) == resolve.Span(
        date(2025, 1, 1), date(2025, 3, 31)
    )


def test_a_month_range_keeps_last_years_month() -> None:
    got = {
        resolve.resolve(n, T, resolve.LOOKUP)
        for n in nodes(
            "pehli se dasvi tarikh tak pichle saal january",
            "pehli se dasvi tarikh tak pichle saal january",
        )
    }
    assert got == {resolve.Span(date(2025, 1, 1), date(2025, 1, 10))}


def test_n_days_ago_is_not_the_first_n_days() -> None:
    got = [resolve.resolve(n, T, resolve.LOOKUP) for n in nodes("10 din pehle", "10 din pehle")]
    assert resolve.Span(date(2026, 12, 3), date(2026, 12, 3)) in got


def test_n_months_onwards_is_no_count_to_today() -> None:
    found = read.find("3 months onwards", ["emi 5000, 3 months onwards"], T)
    assert isinstance(found, read.Refused) or not any(
        isinstance(n, ir.Rolling) for n in found.nodes
    )


def test_a_plain_number_before_baad_is_no_date() -> None:
    assert read.left_out("chai 20 baad mein dunga", []) == []


def test_one_digit_slashes_are_a_date_only_after_on() -> None:
    assert read.read("paid 1/2 rent 6000").phrases == ()
    (node,) = nodes("5/1", "paid on 5/1")
    assert node == ir.Date(5, 1)


def test_beech_is_not_a_filler_any_more() -> None:
    assert isinstance(
        read.find("december ke beech", ["december ke beech mein kitna"], T), read.Refused
    )


def test_a_day_still_to_come_is_not_left_out_of_spending() -> None:
    message = "got snacks worth 900 for tomorrow's party"
    assert read.left_out(message, [], past=True) == []
    assert read.left_out(message, []) == ["tomorrow"]
    assert read.left_out("chai 20 yesterday", [], past=True) == ["yesterday"]


_EVERYDAY = date(2026, 12, 15)


@pytest.mark.parametrize(
    ("said", "line", "start", "end"),
    [
        ("past 24 hrs", "what did i spend in the past 24 hrs", date(2026, 12, 14), _EVERYDAY),
        ("last 24h", "spends in the last 24h", date(2026, 12, 14), _EVERYDAY),
        ("last 48 hours", "last 48 hours total", date(2026, 12, 13), _EVERYDAY),
        ("past day", "spent in the past day", date(2026, 12, 14), _EVERYDAY),
        ("pichle 24 ghante", "pichle 24 ghante ka kharcha", date(2026, 12, 14), _EVERYDAY),
        ("पिछले 24 घंटे", "पिछले 24 घंटे का खर्च", date(2026, 12, 14), _EVERYDAY),
        ("गेल्या 24 तासांत", "गेल्या 24 तासांत खर्च", date(2026, 12, 14), _EVERYDAY),
        ("கடந்த 24 மணி நேரம்", "கடந்த 24 மணி நேரம் செலவு", date(2026, 12, 14), _EVERYDAY),
        ("7 days", "show 7 days", date(2026, 12, 9), _EVERYDAY),
        ("30 days", "spends for 30 days", date(2026, 11, 16), _EVERYDAY),
        ("last 3 mths", "last 3 mths total", date(2026, 9, 16), _EVERYDAY),
        ("so far this month", "how much so far this month", date(2026, 12, 1), _EVERYDAY),
        ("this month so far", "this month so far", date(2026, 12, 1), _EVERYDAY),
        ("ystrdy", "what did i spend ystrdy", date(2026, 12, 14), date(2026, 12, 14)),
        ("earlier today", "spent earlier today", _EVERYDAY, _EVERYDAY),
        ("sat", "what did i spend sat", date(2026, 12, 12), date(2026, 12, 12)),
        ("मागच्या महिन्याचं", "मागच्या महिन्याचं खर्च", date(2026, 11, 1), date(2026, 11, 30)),
        ("கடைசி 15 நாளா", "கடைசி 15 நாளா செலவு", date(2026, 12, 1), _EVERYDAY),
        ("aaj tak", "aaj tak kitna kharch hua", None, _EVERYDAY),
    ],
)
def test_an_everyday_phrase_is_read(said: str, line: str, start: date | None, end: date) -> None:
    found = read.find(said, [line], _EVERYDAY)
    assert isinstance(found, read.Found), found.reason
    assert [resolve.resolve(n, _EVERYDAY, resolve.LOOKUP) for n in found.nodes] == [
        resolve.Span(start, end)
    ]


@pytest.mark.parametrize(("said", "line"), [("7 days", "show 7 days"), ("aaj tak", "aaj tak")])
def test_a_count_or_so_far_alone_is_for_lookups_only(said: str, line: str) -> None:
    found = read.find(said, [line], _EVERYDAY)
    assert isinstance(found, read.Found) and found.alone


def test_a_day_with_ko_is_a_day_but_an_amount_is_not() -> None:
    found = read.find("5 ko", ["rent 5 ko jaata hai"], _EVERYDAY)
    assert isinstance(found, read.Found) and found.nodes == (ir.Date(5),)
    assert isinstance(read.find("500 ko", ["500 ko bheja"], _EVERYDAY), read.Refused)


def test_h_alone_is_not_hours() -> None:
    assert isinstance(read.find("kal", ["kal h 500 chai ka"], _EVERYDAY), read.Found)
    assert read.left_out("paise h 300", []) == []


def test_a_count_in_a_message_is_not_the_last_that_many() -> None:
    assert read.left_out("will pay rent 15000 in 2 days", [], past=True) == ["in 2 days"]
    found = read.find("in 3 months", ["loan due in 3 months"], _EVERYDAY)
    assert isinstance(found, read.Found)
    assert all(
        isinstance(resolve.resolve(n, _EVERYDAY, resolve.LOOKUP), resolve.Ask) for n in found.nodes
    )


@pytest.mark.parametrize(
    ("said", "line"),
    [
        ("2 weeks", "next 2 weeks spend"),
        ("2 hafte", "agle 2 hafte ka kharcha"),
        ("so far", "how much so far in december"),
    ],
)
def test_words_alone_beside_a_date_word_are_refused(said: str, line: str) -> None:
    assert isinstance(read.find(said, [line], _EVERYDAY), read.Refused)


def test_n_ko_in_a_message_is_not_a_left_out_day() -> None:
    assert read.left_out("3 ko 500 diye", []) == []
    assert read.left_out("mujhe 10 ko 100-100 dene h", []) == []


def test_a_day_still_to_come_counts_unless_it_describes_something_else() -> None:
    assert read.left_out("will pay rent 15000 tomorrow", [], past=True) == ["tomorrow"]
    assert not read.attributive("tomorrow", ["will pay rent 15000 tomorrow"])
    assert read.attributive("tomorrow", ["got snacks worth 900 for tomorrow's party"])
    assert read.attributive("parso", ["parso wali party ke liye cake 800"])
