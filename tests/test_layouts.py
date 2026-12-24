"""Telling which documents are laid out alike."""

from __future__ import annotations

import random

from core import layouts


def power_bill(n: int) -> str:
    return (
        f"Juniper Valley Power\n\nAccount Number:    40218-77305-2\nStatement Date:    March {n + 1}, 2025\n\n"
        f"Electricity supply      {400 + n} kWh      ${60 + n}.10\nTotal Amount Due      ${90 + n}.55"
    )


def invoice(n: int) -> str:
    things = ["Oak shelf", "Pine desk", "Hinge set", "Varnish", "Delivery", "Drawer runner", "Plinth", "Worktop"]
    rows = "".join(f"{thing}    {n % 3 + 1}    $12.00    $12.00\n" for thing in random.Random(n).sample(things, 6))
    return (
        f"Alder Joinery    INVOICE\nBill to\nInvoice number    INV-{1000 + n}\n\n"
        f"Item    Qty    Unit price    Total\n{rows}Subtotal    $72.00\nTotal    $77.76"
    )


def one_by_one(texts: dict[str, str]) -> dict[str, str]:
    placed: dict[str, str] = {}
    for count in range(1, len(texts) + 1):
        placed = layouts.group(dict(list(texts.items())[:count]), placed)
    return placed


class TestGroup:
    def test_each_layout_is_kept_together_in_any_order(self):
        texts = {f"bill{n}": power_bill(n) for n in range(8)} | {f"inv{n}": invoice(n) for n in range(8)}
        for seed in range(5):
            names = random.Random(seed).sample(list(texts), len(texts))
            for placed in (one_by_one({n: texts[n] for n in names}), layouts.group({n: texts[n] for n in names}, {})):
                assert len({placed[n] for n in names if n.startswith("bill")}) == 1
                assert len({placed[n] for n in names if n.startswith("inv")}) == 1
                assert len(set(placed.values())) == 2

    def test_a_single_document_gets_its_own(self):
        assert layouts.group({"a": power_bill(1)}, {}) == {"a": "l1"}

    def test_the_rows_of_a_table_do_not_count(self):
        def statement(words: list[str]) -> str:
            rows = "".join(f"03/0{n}    {word} {word[::-1]}    -12.00\n" for n, word in enumerate(words, 1))
            return f"Placeholder Credit Union\nStatement period\nDate    Description    Amount\n{rows}Ending balance    $5.00"

        texts = {
            "a": statement(["grocer", "bakery", "florist", "garage", "cycles"]),
            "b": statement(["optics", "travel", "records", "tailor", "studio"]),
        }
        assert layouts.group(texts, {}) == {"a": "l1", "b": "l1"}

    def test_placed_documents_do_not_move(self):
        texts = {"a": power_bill(1), "b": power_bill(2), "c": power_bill(3)}
        assert layouts.group(texts, {"a": "l7", "b": "l2"}) in (
            {"a": "l7", "b": "l2", "c": "l7"},
            {"a": "l7", "b": "l2", "c": "l2"},
        )

    def test_a_new_id_is_one_not_used_before(self):
        texts = {"a": power_bill(1), "b": invoice(1)}
        assert layouts.group(texts, {"a": "l4", "gone": "l9"})["b"] == "l10"

    def test_documents_without_words_are_left_apart(self):
        assert layouts.group({"a": "", "b": "12 34"}, {}) == {"a": "l1", "b": "l2"}


class TestName:
    def test_the_first_line_they_share(self):
        texts = ["Page 1\nJuniper Valley Power    Bill\nRobin", "Sheet 2\njuniper valley power\nAlex"]
        assert layouts.name_for(texts) == "Juniper Valley Power"
        assert layouts.name_for([power_bill(1), power_bill(2)]) == "Juniper Valley Power"

    def test_one_odd_document_in_five_is_forgiven(self):
        assert layouts.name_for([power_bill(n) for n in range(4)] + ["Jumper Volley Pouer"]) == "Juniper Valley Power"

    def test_long_lines_are_cut_between_words(self):
        assert layouts.name_for(["The Amalgamated Society of Placeholder Gardeners and Friends"]) == (
            "The Amalgamated Society of Placeholder"
        )

    def test_nothing_shared(self):
        assert layouts.name_for(["Alpha", "Omega"]) == ""
        assert layouts.name_for(["12/03/2025"]) == ""
        assert layouts.name_for([]) == ""
