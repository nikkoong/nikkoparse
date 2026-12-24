"""Suggested fields."""

from __future__ import annotations

from core.fields import add_example, new_field, teach
from core.suggester import suggest
from tests.conftest import as_docs
from tests.payslips import PAYSLIPS

DOCS = as_docs(PAYSLIPS)


class TestSuggest:
    def test_finds_labelled_values(self) -> None:
        found = {s["label"]: s for s in suggest([], DOCS)}
        assert found["Net Pay"]["samples"] == ["$2,030.41", "$2,244.53"]
        assert found["Cheque No"]["samples"] == ["1041", "1077", "1102"]
        assert found["Employee ID"]["value_type"] == "text"
        assert found["Pay Date"]["value_type"] == "date"

    def test_a_persons_name_is_not_a_label(self) -> None:
        assert "Robin Sample" not in {s["label"] for s in suggest([], DOCS)}

    def test_existing_fields_are_not_suggested_again(self) -> None:
        field = new_field("Take-home")
        field["value_type"] = None
        add_example(field, "2026-01.pdf", "$2,030.41", None)
        teach(field, DOCS)
        assert "Net Pay" not in {s["label"] for s in suggest([field], DOCS)}

    def test_each_place_is_suggested_once(self) -> None:
        texts = {"a.pdf": "Statement Date: March 1, 2026", "b.pdf": "Statement Date: April 1, 2026"}
        assert [s["label"] for s in suggest([], as_docs(texts))] == ["Statement Date"]

    def test_nothing_to_go_on(self) -> None:
        assert suggest([], {}) == []
        assert suggest([], as_docs({"a.pdf": ""})) == []


class TestRowsOfTables:
    def test_entries_are_left_out_and_standing_lines_stay(self) -> None:
        shops = ["Corner Bakery", "Hill Garage", "Lake Books", "Mill Cafe", "North Cycles", "Oak Pharmacy"]
        texts = {}
        for n in range(6):
            rows = "".join(f"0{d} Jun    {shops[(n + d) % 6]}    {10 * n + d}.50\n" for d in range(1, 4))
            items = "".join(f"{d}    {shops[(n * 2 + d) % 6]}    {n + d}.25\n" for d in range(1, 3))
            texts[f"{n}.pdf"] = f"Opening balance    ${n}00.00\n\n{rows}\n{items}\nSales tax    ${n}.10\n"
        assert sorted(s["label"] for s in suggest([], as_docs(texts))) == ["Opening balance", "Sales tax"]

    def test_fields_of_two_layouts_are_joined(self) -> None:
        docs = as_docs({"a.pdf": "Total: $1.00", "b.pdf": "Total: $2.00"}, "l1")
        docs.update(as_docs({"c.pdf": "Gesamtbetrag: 3,00 €", "d.pdf": "Gesamtbetrag: 4,00 €"}, "l2"))
        [field] = suggest([], docs)
        assert (field["label"], field["found"]) == ("Grand Total", 4)
        assert [p["layout"] for p in field["regex_patterns"]] == ["l1", "l2"]

    def test_the_amount_beside_a_rate_is_offered(self) -> None:
        bills = {f"{n}.pdf": f"Delivery      $2{n}.40\nSales tax     4.5%     $4.2{n}\n" for n in range(4)}
        found = {s["label"]: s for s in suggest([], as_docs(bills))}
        assert found["Sales tax"]["samples"] == ["$4.20", "$4.21", "$4.22"]

    def test_a_number_with_letters_and_one_without_are_joined(self) -> None:
        ours = as_docs({f"a{n}.pdf": f"Invoice number: INV-10{n}\nShipping       $1{n}.00\n" for n in range(3)}, "l1")
        theirs = as_docs({f"b{n}.pdf": f"Invoice no: 220{n}\nCarriage     $4{n}.00\n" for n in range(3)}, "l2")
        docs = {**ours, **theirs}
        (field,) = [s for s in suggest([], docs) if s["label"] == "Invoice Number"]
        assert (field["value_type"], field["found"]) == ("text", 6)
