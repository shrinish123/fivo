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
