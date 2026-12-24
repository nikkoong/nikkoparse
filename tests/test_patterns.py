"""Learning patterns from examples, and what they then find."""

from __future__ import annotations

import time

import pytest

from core.documents import Doc
from core.errors import PatternError
from core.extractor import read_cell, try_field
from core.fields import add_example, new_field, teach
from core.patterns import Example, check_pattern, find_all, label_for, learn
from tests.conftest import as_docs
from tests.payslips import PAYSLIPS

DOCS = as_docs(PAYSLIPS)
FIRST = "2026-01.pdf"
BONUS = "2026-02.pdf"


def _values(value: str, nth: int = 0, file: str = FIRST) -> list[str | None]:
    """What every payslip gives after picking one value in one of them."""
    text, at = PAYSLIPS[file], -1
    for _ in range(nth + 1):
        at = text.index(value, at + 1)
    field = new_field("Field")
    field["value_type"] = None
    add_example(field, file, value, at)
    teach(field, DOCS)
    field["examples"] = []  # so that only the pattern can answer
    return [row["value"] for row in try_field(field, DOCS)]


class TestLearn:
    @pytest.mark.parametrize(
        ("value", "nth", "expected"),
        [
            ("1041", 0, ["1041", "1077", "1102"]),
            ("$2,030.41", 0, ["$2,030.41", "$2,244.53", "$2,030.41"]),
            ("(401.39)", 0, ["(401.39)", "(377.02)", "(401.39)"]),
            ("80.00", 0, ["80.00", "76.50", "80.00"]),
            ("2,520.00", 0, ["2,520.00", "2,409.75", "2,520.00"]),
            ("16/01/2026", 0, ["16/01/2026", "13/02/2026", "13/03/2026"]),
            ("Robin Sample", 0, ["Robin Sample"] * 3),
            ("Cedar & Pine Workshop Ltd.", 0, ["Cedar & Pine Workshop Ltd."] * 3),
        ],
    )
    def test_one_example_is_enough(self, value: str, nth: int, expected: list[str]) -> None:
        assert _values(value, nth) == expected

    def test_second_column_is_not_confused_with_the_first(self) -> None:
        """The two amounts are equal in January, and only their place tells them apart."""
        assert _values("2,520.00", 1) == ["2,520.00", "4,929.75", "7,449.75"]

    def test_a_row_that_is_missing_stays_missing(self) -> None:
        assert _values("300.00", 0, BONUS) == [None, "300.00", None]

    def test_a_vague_label_does_not_win_by_matching_more(self) -> None:
        texts = {
            "a.pdf": "Statement Date: March 1, 2026\nDue Date: March 20, 2026",
            "b.pdf": "Statement Date: April 1, 2026\nDue Date: April 20, 2026",
            "c.pdf": "Smudged Dote ?? \nDue Date: May 20, 2026",
        }
        _, patterns = learn([Example("a.pdf", "March 1, 2026", None)], texts)
        field = {**new_field("Statement Date"), "regex_patterns": patterns}
        assert [r["value"] for r in try_field(field, as_docs(texts))] == ["March 1, 2026", "April 1, 2026", None]

    def test_ocr_smudges_between_label_and_value(self) -> None:
        texts = {"a.pdf": "Ref: A-1", "b.pdf": "Ref:  ~~  A-2"}
        _, patterns = learn([Example("a.pdf", "A-1", None)], texts)
        assert find_all(patterns[0]["pattern"], texts["b.pdf"])[0].value == "A-2"

    def test_a_second_example_covers_another_layout(self) -> None:
        texts = {"a.pdf": "Total due: $5.00\nTax: $1.00", "b.pdf": "Tax: $2.00\nPlease pay $9.00"}
        field = new_field("Total")
        field["value_type"] = None
        add_example(field, "a.pdf", "$5.00", None)
        add_example(field, "b.pdf", "$9.00", None)
        teach(field, as_docs(texts))
        field["examples"] = []
        assert [r["value"] for r in try_field(field, as_docs(texts))] == ["$5.00", "$9.00"]

    def test_value_that_is_not_in_the_text(self) -> None:
        assert learn([Example("a.pdf", "nowhere", None)], {"a.pdf": "something else"}) == ("text", [])

    def test_own_patterns_survive_new_examples(self) -> None:
        field = new_field("Ref")
        field["regex_patterns"] = [{"type": "custom", "pattern": r"Mine (\d+)"}]
        add_example(field, "a.pdf", "A-1", None)
        teach(field, as_docs({"a.pdf": "Ref: A-1"}))
        assert field["regex_patterns"][0]["pattern"] == r"Mine (\d+)"
        assert len(field["regex_patterns"]) == 2


class TestLabelFor:
    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            ("1041", "Cheque No"),
            ("$2,030.41", "Net Pay"),
            ("E-00417", "Employee ID"),
            ("16/01/2026", "Pay Date"),
            ("(1,204.18)", "Income tax year to date"),
            ("Cedar & Pine Workshop Ltd.", ""),
        ],
    )
    def test_label_for(self, value: str, expected: str) -> None:
        assert label_for(Example(FIRST, value, None), PAYSLIPS[FIRST]) == expected


class TestCheckPattern:
    @pytest.mark.parametrize("pattern", ["", "  ", "(", r"\d*", None, 5, "a" * 2001])
    def test_unusable_patterns(self, pattern: object) -> None:
        with pytest.raises(PatternError):
            check_pattern(pattern)

    def test_a_slow_pattern_is_stopped(self) -> None:
        started = time.monotonic()
        with pytest.raises(PatternError, match="too long"):
            find_all(r"(?:(?:a|a)+)+$", "a" * 60 + "b")
        assert time.monotonic() - started < 5


class TestReadCell:
    def _field(self) -> dict:
        field = new_field("Total", "money")
        field["regex_patterns"] = [{"type": "label", "pattern": r"Total (\S+)"}]
        return field

    def test_typed_beats_picked_beats_found(self) -> None:
        field, text = self._field(), "Total $1.00 or $2.00"
        assert read_cell(field, Doc("a.pdf", text))["status"] == "found"
        add_example(field, "a.pdf", "$2.00", 15)
        picked = read_cell(field, Doc("a.pdf", text))
        assert (picked["value"], picked["status"], picked["start"]) == ("$2.00", "picked", 15)
        field["manual_values"]["a.pdf"] = "$3.00"
        typed = read_cell(field, Doc("a.pdf", text))
        assert (typed["value"], typed["status"], typed["start"]) == ("$3.00", "typed", None)

    def test_typed_blank_means_there_is_none(self) -> None:
        field = self._field()
        field["manual_values"]["a.pdf"] = ""
        assert read_cell(field, Doc("a.pdf", "Total $1.00"))["value"] == ""

    def test_position_covers_the_value(self) -> None:
        cell = read_cell(self._field(), Doc("a.pdf", "x Total $1.00"))
        assert "x Total $1.00"[cell["start"] : cell["end"]] == "$1.00"

    def test_several_candidates_are_flagged(self) -> None:
        cell = read_cell(self._field(), Doc("a.pdf", "Total $1.00\nTotal $2.00"))
        assert cell["value"] == "$1.00"
        assert cell["choices"] == ["$1.00", "$2.00"]
        assert cell["unsure"]

    def test_a_fallback_is_flagged(self) -> None:
        field = self._field()
        field["regex_patterns"].append({"type": "top", "pattern": r"^(\$\S+)"})
        assert read_cell(field, Doc("a.pdf", "$4.00"))["unsure"]

    def test_wide_gaps_inside_a_value_are_closed(self) -> None:
        field = new_field("Due", "date")
        field["regex_patterns"] = [{"type": "label", "pattern": r"Due (.+)"}]
        assert read_cell(field, Doc("a.pdf", "Due April    5,  2026"))["value"] == "April 5, 2026"
