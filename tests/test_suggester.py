"""Suggested fields."""

from __future__ import annotations

from core.fields import add_example, new_field, teach
from core.suggester import suggest
from tests.payslips import PAYSLIPS


class TestSuggest:
    def test_finds_labelled_values(self) -> None:
        found = {s["label"]: s for s in suggest([], PAYSLIPS)}
        assert found["Net Pay"]["samples"] == ["$2,030.41", "$2,244.53"]
        assert found["Cheque No"]["samples"] == ["1041", "1077", "1102"]
        assert found["Employee ID"]["value_type"] == "text"
        assert found["Pay Date"]["value_type"] == "date"

    def test_a_persons_name_is_not_a_label(self) -> None:
        assert "Robin Sample" not in {s["label"] for s in suggest([], PAYSLIPS)}

    def test_existing_fields_are_not_suggested_again(self) -> None:
        field = new_field("Take-home")
        field["value_type"] = None
        add_example(field, "2026-01.pdf", "$2,030.41", None)
        teach(field, PAYSLIPS)
        assert "Net Pay" not in {s["label"] for s in suggest([field], PAYSLIPS)}

    def test_each_place_is_suggested_once(self) -> None:
        texts = {"a.pdf": "Statement Date: March 1, 2026", "b.pdf": "Statement Date: April 1, 2026"}
        assert [s["label"] for s in suggest([], texts)] == ["Statement Date"]

    def test_nothing_to_go_on(self) -> None:
        assert suggest([], {}) == []
        assert suggest([], {"a.pdf": ""}) == []
