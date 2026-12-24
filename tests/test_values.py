"""Recognising and tidying values."""

from __future__ import annotations

import pytest
import regex as re

from core.values import (
    day_first,
    detect_type,
    parse_date,
    parse_number,
    tidy,
    value_pattern,
)


class TestDetectType:
    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            ("$1,234.56", "money"),
            ("-$118.40", "money"),
            ("(1,204.18)", "money"),
            ("€12", "money"),
            ("99.00", "money"),
            ("612", "number"),
            ("1,048", "number"),
            ("4.5%", "percent"),
            ("January 14, 2026", "date"),
            ("14 Jan 2026", "date"),
            ("2026-01-14", "date"),
            ("1/14/26", "date"),
            ("12/12/2025 - 01/12/2026", "date_range"),
            ("Dec 12, 2025 to Jan 12, 2026", "date_range"),
            ("40218-77305-2", "text"),
            ("0042", "text"),
            ("123456789", "text"),
            ("Robin Sample", "text"),
            ("", "text"),
        ],
    )
    def test_detect_type(self, value: str, expected: str) -> None:
        assert detect_type(value) == expected


class TestValuePattern:
    @pytest.mark.parametrize(
        ("kind", "text", "expected"),
        [
            ("money", "Total $1,234.56.", "$1,234.56"),
            ("money", "Credit -$20.00", "-$20.00"),
            ("money", "Tax (377.02)  (1,204.18)", "(377.02)"),
            ("money", "Betrag 1.234,56 €", "1.234,56 €"),
            ("money", "Tax 4.5%  $5.35", "$5.35"),
            ("number", "Used 1,048 kWh", "1,048"),
            ("date", "Due April        5,  2026", "April        5,  2026"),
            ("code", "No. JVP-20260114, paid", "JVP-20260114"),
        ],
    )
    def test_finds_the_whole_value(self, kind: str, text: str, expected: str) -> None:
        match = re.search(value_pattern(kind), text, re.IGNORECASE | re.MULTILINE)
        assert match is not None
        assert match.group(1) == expected

    def test_text_stops_at_the_next_column(self) -> None:
        match = re.search("Name: " + value_pattern("text"), "Name: Robin Sample     Page 1", re.MULTILINE)
        assert match is not None
        assert match.group(1) == "Robin Sample"


class TestTidy:
    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            ("$1,234.50", 1234.5),
            ("1.234,50 €", 1234.5),
            ("1,234", 1234.0),
            ("12,5", 12.5),
            ("1'234.50", 1234.5),
            ("1,234,567", 1234567.0),
            ("(1,204.18)", -1204.18),
            ("-$118.40", -118.4),
            ("$20.00 CR", -20.0),
            ("$20.00-", -20.0),
            ("n/a", None),
        ],
    )
    def test_parse_number(self, value: str, expected: float | None) -> None:
        assert parse_number(value) == expected

    @pytest.mark.parametrize(
        ("value", "days_first", "expected"),
        [
            ("January 14, 2026", None, "2026-01-14"),
            ("April        5,  2026", None, "2026-04-05"),
            ("14 Jan 26", None, "2026-01-14"),
            ("2026/1/4", None, "2026-01-04"),
            ("03/04/2026", True, "2026-04-03"),
            ("03/04/2026", False, "2026-03-04"),
            ("03/04/2026", None, None),
            ("05/05/2026", None, "2026-05-05"),
            ("31/02/2026", True, None),
        ],
    )
    def test_parse_date(self, value: str, days_first: bool | None, expected: str | None) -> None:
        assert parse_date(value, days_first) == expected

    def test_the_column_settles_the_order_of_day_and_month(self) -> None:
        assert day_first(["03/04/2026", "16/04/2026"]) is True
        assert day_first(["03/04/2026", "04/16/2026"]) is False
        assert day_first(["03/04/2026"]) is None
        assert day_first(["16/04/2026", "04/16/2026"]) is None

    def test_unclear_dates_are_left_alone(self) -> None:
        assert tidy("03/04/2026", "date") == "03/04/2026"

    def test_money_and_other_numbers(self) -> None:
        assert tidy("$1,234.5", "money") == "1234.50"
        assert tidy("$0.1532", "money") == "0.1532"
        assert tidy("4.5%", "percent") == "4.5"
        assert tidy("unknown", "money") == "unknown"


def test_a_date_does_not_start_inside_an_amount() -> None:
    found = re.search(value_pattern("date"), "$412.81 August 31, 2025", re.IGNORECASE)
    assert found and found[1] == "August 31, 2025"
