"""Cases from the first code review of the checked-phrase design."""

from __future__ import annotations

from datetime import date

from trustdates import check, ir, resolve

WED = date(2026, 12, 9)


def node(data: dict[str, object]) -> ir.Node:
    return ir.parse(data)


# --- the left-out finder ----------------------------------------------------


def test_ordinary_words_are_not_dates() -> None:
    for message in [
        "I may have spent 200 on chai",
        "sun pharma 300",
        "jan aushadhi 120",
        "start a monthly sip of 5000",
        "paid this month's rent 15000",
        "bought a phone for 30000, spread over next 6 months",
    ]:
        assert check.uncovered(message, []) == [], message


def test_a_month_after_in_is_a_date() -> None:
    assert check.uncovered("spent 500 in may", []) != []


def test_a_span_covers_the_long_form_of_its_words() -> None:
    assert check.uncovered("laptop 60000 bought on 5 november", ["5 nov"]) == []


# --- a year the user said can't be dropped -----------------------------------


def test_a_year_after_a_month_belongs_to_the_date() -> None:
    november = node({"type": "month", "month": 11})
    assert not check.check("november", november, ["show november 2019"]).ok
    day = node({"type": "date", "day": 15, "month": 11})
    assert not check.check("15 nov", day, ["spent on 15 nov 2025"]).ok
    with_year = node({"type": "month", "month": 11, "year": 2019})
    assert check.check("november 2019", with_year, ["show november 2019"]).ok


def test_an_amount_after_a_relative_date_is_still_an_amount() -> None:
    yesterday = node({"type": "offset", "count": 1, "unit": "day", "dir": "past"})
    assert check.check("yesterday", yesterday, ["paid 2000 yesterday"]).ok


# --- starts --------------------------------------------------------------------


def test_this_weekend_looks_back_only_for_a_lookup() -> None:
    weekend = node({"type": "calendar", "unit": "weekend", "rel": "this"})
    assert resolve.resolve(weekend, WED, resolve.COMING) == resolve.Day(date(2026, 12, 12))
    assert resolve.resolve(weekend, WED, resolve.LOOKUP) == resolve.Span(
        date(2026, 12, 5), date(2026, 12, 6)
    )


def test_a_budget_from_this_month_starts_on_the_first() -> None:
    month = node({"type": "calendar", "unit": "month", "rel": "this"})
    assert resolve.resolve(month, WED, resolve.PERIOD) == resolve.Day(date(2026, 12, 1))
    nxt = node({"type": "calendar", "unit": "month", "rel": "next"})
    assert resolve.resolve(nxt, WED, resolve.PERIOD) == resolve.Day(date(2027, 1, 1))
    last = node({"type": "calendar", "unit": "month", "rel": "last"})
    assert isinstance(resolve.resolve(last, WED, resolve.PERIOD), resolve.Ask)


def test_since_points_back_and_from_points_forward() -> None:
    first = ir.Date(day=1)
    assert resolve.resolve(ir.Since(start=first), WED, resolve.COMING) == resolve.Day(
        date(2026, 12, 1)
    )
    assert resolve.resolve(first, WED, resolve.COMING) == resolve.Day(date(2027, 1, 1))


def test_a_start_long_past_is_asked_about() -> None:
    june = ir.Since(start=ir.Date(day=1, month=6))
    assert isinstance(resolve.resolve(june, WED, resolve.COMING), resolve.Ask)


# --- second review --------------------------------------------------------------

SUN = date(2026, 12, 13)


def test_before_leaves_the_point_out() -> None:
    nov = ir.Month(month=11)
    assert resolve.resolve(ir.Until(nov, before=True), SUN, resolve.LOOKUP) == resolve.Span(
        None, date(2026, 10, 31)
    )
    assert resolve.resolve(ir.Until(nov), SUN, resolve.LOOKUP) == resolve.Span(
        None, date(2026, 11, 30)
    )


def test_a_deadline_is_the_last_day_of_its_stretch() -> None:
    month = ir.Calendar(unit="month", rel="this")
    assert resolve.resolve(month, SUN, resolve.DUE) == resolve.Day(date(2026, 12, 31))
    week = ir.Calendar(unit="week", rel="next")
    assert resolve.resolve(week, SUN, resolve.DUE) == resolve.Day(date(2026, 12, 20))


def test_small_amounts_beside_a_date_are_amounts() -> None:
    yesterday = node({"type": "offset", "count": 1, "unit": "day", "dir": "past"})
    for message, said in [
        ("chai 20 yesterday", "yesterday"),
        ("chai 20 kal", "kal"),
        ("kal 20 ka samosa", "kal"),
    ]:
        assert check.check(said, yesterday, [message]).ok, message
    monday = node({"type": "weekday", "day": "mon"})
    assert check.check("monday", monday, ["chai 15 monday"]).ok


def test_ordinary_words_beside_a_date_are_not_part_of_it() -> None:
    yesterday = node({"type": "offset", "count": 1, "unit": "day", "dir": "past"})
    last_month = node({"type": "calendar", "unit": "month", "rel": "last"})
    assert check.check("last month", last_month, ["what is last month's total"]).ok
    for message in [
        "auto 100 yesterday and lunch 200",
        "spent 300 yesterday after work",
        "yesterday to the market 300",
    ]:
        assert check.check("yesterday", yesterday, [message]).ok, message
    assert not check.check("yesterday", yesterday, ["yesterday till today"]).ok


def test_a_stem_needs_a_known_ending() -> None:
    kal = node({"type": "offset", "count": 1, "unit": "day", "dir": "past"})
    for message in ["कल बादाम 500", "कल दिनेश को 500 दिए", "कल सालाना फीस 2000"]:
        assert check.check("कल", kal, [message]).ok, message


def test_a_year_far_off_after_a_month_is_an_amount() -> None:
    day = node({"type": "date", "day": 5, "month": 11})
    assert check.check("5 nov", day, ["electricity bill 5 nov 2000"]).ok
