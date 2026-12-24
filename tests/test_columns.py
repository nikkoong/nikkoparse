"""Finding values by their place on the page."""

from __future__ import annotations

from typing import Any, ClassVar

from core import columns
from core.documents import Doc
from core.extractor import read_cell
from core.fields import add_example, new_field, teach
from core.geometry import Word

# What is printed: rows of (x, text), the rows 20 points apart
Printed = list[list[tuple[float, str]]]


def document(name: str, *pages: Printed, tilt: float = 0.0, confidence: float = 1.0) -> Doc:
    """A document whose words are where they are said to be, 5 points to a character."""
    words, lines, at = [], [], 0
    for page, printed in enumerate(pages, 1):
        for n, row in enumerate(printed):
            for i, (x, text) in enumerate(row):
                y = 40 + 20 * n + tilt * x
                words.append(Word(at, at + len(text), page, x, y, x + 5 * len(text), y + 8, confidence, at))
                at += len(text) + (3 if i < len(row) - 1 else 1)
            lines.append("   ".join(text for _, text in row))
    text = "\n".join(lines)
    return Doc(name, text, "l1", lambda: columns.Page(words, text))


def payslip(current: str | None, to_date: str, tax: str = "90.00", shift: float = 0.0) -> Printed:
    """Two amounts in columns beside a name, the first sometimes left blank."""
    bonus = [(40, "Bonus"), *([(225 - 5 * len(current), current)] if current else []), (325 - 5 * len(to_date), to_date)]
    rows = [[(40, "Item"), (195, "Current"), (310, "YTD")], bonus, [(40, "Tax"), (200, tax), (300, tax)]]
    return [[(x + shift, text) for x, text in row] for row in rows]


def picked(docs: dict[str, Doc], name: str, value: str) -> dict[str, Any]:
    field = new_field("Field")
    field["value_type"] = None
    add_example(field, name, value, docs[name].text.index(value))
    teach(field, docs)
    return field


class TestColumnRule:
    docs: ClassVar[dict[str, Doc]] = {
        "a": document("a", payslip("500.00", "700.00")),
        "b": document("b", payslip("650.00", "1,350.00", shift=12)),
        "c": document("c", payslip(None, "1,350.00")),
    }

    def test_a_blank_column_stays_blank(self) -> None:
        field = picked(self.docs, "a", "500.00")
        assert field["regex_patterns"][0]["type"] == "column"
        cells = {name: read_cell(field, doc) for name, doc in self.docs.items()}
        assert cells["b"]["value"] == "650.00"  # printed further to the right
        assert not cells["b"]["unsure"]
        # The words alone would take the year's figure, so it is marked
        assert cells["c"]["value"] is None or cells["c"]["why"] == "disagree"

    def test_a_tilted_page(self) -> None:
        field = picked(self.docs, "a", "500.00")
        tilted = document("t", payslip("810.00", "900.00"), tilt=0.02)
        assert read_cell(field, tilted)["value"] == "810.00"

    def test_a_row_named_twice_offers_both(self) -> None:
        field = picked(self.docs, "a", "500.00")
        rows = payslip("500.00", "700.00")
        twice = document("d", [*rows, [(40, "Bonus"), (195, "25.00"), (295, "60.00")]])
        cell = read_cell(field, twice)
        assert (cell["value"], cell["why"]) == ("500.00", "several")
        assert cell["choices"] == ["500.00", "25.00"]

    def test_positions_repeat_on_the_second_page(self) -> None:
        field = picked(self.docs, "a", "500.00")
        cover = [[(40, "Summary"), (195, "1.00"), (295, "2.00")]]
        cell = read_cell(field, document("p", cover, payslip("810.00", "900.00")))
        assert (cell["value"], cell["unsure"]) == ("810.00", False)

    def test_a_value_under_its_heading(self) -> None:
        def record(ref: str, day: str) -> Printed:
            return [[(40, "Customer"), (200, "Reference"), (320, "Issued")], [(40, "Sam Example"), (200, ref), (320, day)]]

        docs = {"a": document("a", record("AB-1", "01/02/2026")), "b": document("b", record("CD-22", "03/04/2026"))}
        field = picked(docs, "a", "01/02/2026")
        rule = field["regex_patterns"][0]
        assert (rule["type"], rule["edge"]) == ("column", "under")
        assert read_cell(field, docs["b"])["value"] == "03/04/2026"

    def test_two_arrangements_of_the_same_words(self) -> None:
        def across(room: str, rate: str) -> Printed:
            return [[(40, "Room"), (120, "Rate"), (240, "Tax")], [(40, room), (120, rate), (240, "9.90")]]

        def down(room: str, rate: str) -> Printed:
            return [[(40, "Room"), (120, room)], [(40, "Rate"), (120, rate)], [(40, "Tax"), (120, "7.70")]]

        docs = {
            "a": document("a", across("101", "80.00")), "b": document("b", down("102", "95.00")),
            "c": document("c", across("103", "60.00")), "d": document("d", down("104", "75.00")),
        }  # fmt: skip
        field = picked(docs, "a", "80.00")
        add_example(field, "b", "95.00", docs["b"].text.index("95.00"))
        teach(field, docs)
        assert [read_cell(field, docs[n])["value"] for n in "abcd"] == ["80.00", "95.00", "60.00", "75.00"]

    def test_words_that_mislead_in_an_example_have_no_say(self) -> None:
        """On the first payslip both columns are the same, so either could be meant."""
        docs = {
            "a": document("a", payslip("500.00", "500.00")), "b": document("b", payslip("650.00", "1,150.00")),
            "c": document("c", payslip("700.00", "1,850.00")),
        }  # fmt: skip
        field = picked(docs, "b", "1,150.00")
        add_example(field, "a", "500.00", docs["a"].text.rindex("500.00"))
        teach(field, docs)
        cell = read_cell(field, docs["c"])
        assert (cell["value"], cell["unsure"]) == ("1,850.00", False)

    def test_the_place_of_a_date_in_a_sentence_means_nothing(self) -> None:
        def letter(name: str, day: str) -> Printed:
            text = f"for {name}, issued on"
            return [[(40, "Invoice"), (80, "2980"), (105, text), (110 + 5 * len(text), day)]]

        docs = {"a": document("a", letter("Jo", "01/02/2026")), "b": document("b", letter("Alexandra", "03/04/2026"))}
        field = picked(docs, "a", "01/02/2026")
        assert all(p["type"] != "column" for p in field["regex_patterns"])
        cell = read_cell(field, docs["b"])
        assert (cell["value"], cell["unsure"]) == ("03/04/2026", False)

    def test_a_single_value_beside_its_name(self) -> None:
        """A scan may run the words of two lines together, but not their places."""
        docs = {
            "a": document("a", [[(40, "Delivery"), (200, "31.41")]]),
            "b": document("b", [[(40, "Delivery"), (200, "35.98"), (260, "4.90")]]),
        }
        field = picked(docs, "a", "31.41")
        cell = read_cell(field, docs["b"])
        assert (cell["value"], cell["unsure"]) == ("35.98", False)

    def test_a_smudged_reading_is_flagged(self) -> None:
        field = picked(self.docs, "a", "500.00")
        cell = read_cell(field, document("s", payslip("500.00", "700.00"), confidence=0.6))
        assert (cell["why"], cell["unsure"], cell["attention"]) == ("scan", True, True)

    def test_documents_without_positions(self) -> None:
        field = picked(self.docs, "a", "500.00")
        assert read_cell(field, Doc("old", self.docs["a"].text, "l1"))["value"] == "500.00"
