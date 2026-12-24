"""Tying words in the text to places on the page."""

from __future__ import annotations

from typing import Any

from core import geometry
from core.liteparse import text_of


def item(text: str, x: float, y: float, confidence: float = 1.0) -> dict[str, Any]:
    """An item in a typewriter font, five points wide per character and ten high."""
    box = {"x": x, "y": y, "width": 5.0 * len(text), "height": 10.0}
    return {"text": text, **box, "confidence": confidence, "font_name": "Courier"}


def page(text: str, *items: dict[str, Any]) -> dict[str, Any]:
    return {"width": 612, "height": 792, "text": text, "text_items": list(items)}


def groups(raw: dict[str, Any]) -> list[str]:
    """The words a click would take, group by group."""
    text = text_of(raw)
    out: dict[int, list[str]] = {}
    for w in geometry.read_words(raw):
        out.setdefault(w.group, []).append(text[w.start : w.end])
    return [" ".join(words) for words in out.values()]


def placed(raw: dict[str, Any]) -> list[tuple[str, float, float]]:
    text = text_of(raw)
    return [(text[w.start : w.end], w.x0, w.y0) for w in geometry.read_words(raw)]


class TestPositions:
    def test_words_share_the_width_of_their_item(self):
        raw = {"pages": [page("Total due", item("Total due", 100, 20, 0.5))]}
        total, due = geometry.read_words(raw)
        assert (total.start, total.end, total.page) == (0, 5, 1)
        assert (total.x0, total.y0, total.x1, total.y1) == (100, 20, 125, 30)
        assert (due.x0, due.x1) == (130, 145)
        assert due.confidence == 0.5

    def test_narrow_letters_take_less_room(self):
        raw = {"pages": [page("ill WWW", {**item("ill WWW", 0, 0), "font_name": "Helvetica"})]}
        ill, www = geometry.read_words(raw)
        assert ill.x1 - ill.x0 < 0.4 * (www.x1 - www.x0)
        assert (ill.x0, round(www.x1, 6)) == (0, 35)

    def test_offsets_run_across_pages_and_empty_ones_are_skipped(self):
        raw = {"pages": [page("One", item("One", 0, 0)), page(""), page("Two", item("Two", 0, 0))]}
        assert [(w.start, w.page) for w in geometry.read_words(raw)] == [(0, 1), (4, 3)]
        assert text_of(raw)[4:7] == "Two"

    def test_items_need_not_be_in_the_order_of_the_text(self):
        raw = {
            "pages": [
                page(
                    "Fee      5.00\nTax      5.00",
                    item("5.00", 90, 30),
                    item("Tax", 0, 30),
                    item("5.00", 90, 10),
                    item("Fee", 0, 10),
                )
            ]
        }
        assert [y for word, _, y in placed(raw) if word == "5.00"] == [10, 30]

    def test_repeats_in_columns_that_are_out_of_step(self):
        # The second column is printed a little higher than the first
        text = "alpha  same     same\nbeta   same     same"
        raw = {
            "pages": [
                page(
                    text,
                    item("alpha", 0, 20),
                    item("same", 35, 20),
                    item("same", 80, 16),
                    item("beta", 0, 40),
                    item("same", 35, 40),
                    item("same", 80, 36),
                )
            ]
        }
        assert [(x, y) for word, x, y in placed(raw) if word == "same"] == [(35, 20), (80, 16), (35, 40), (80, 36)]

    def test_words_that_the_text_runs_together(self):
        raw = {"pages": [page("Amount:$45.00", item("Amount:", 0, 0), item("$45.00", 36, 0))]}
        assert [(word, x) for word, x, _ in placed(raw)] == [("Amount:", 0), ("$45.00", 36)]

    def test_what_is_not_in_the_text_is_left_out(self):
        raw = {"pages": [page("Seen", item("Seen", 0, 0), item("Unseen", 0, 20))]}
        assert [word for word, _, _ in placed(raw)] == ["Seen"]

    def test_text_running_up_the_page_keeps_the_whole_box(self):
        sideways = {"text": "Form 9", "x": 5, "y": 100, "width": 8, "height": 60}
        words = geometry.read_words({"pages": [page("Form 9", sideways)]})
        assert [(w.x0, w.x1) for w in words] == [(5, 13), (5, 13)]

    def test_nothing_without_positions(self):
        assert geometry.read_words({"text": "Total 5.00"}) == []
        assert geometry.read_words({"pages": [{"text": "Total 5.00"}]}) == []
        assert geometry.read_words({"pages": [page("Total", {"text": "Total"})]}) == []

    def test_page_sizes(self):
        assert geometry.page_sizes({"pages": [page(""), {"text": "x"}]}) == [(612, 792), (0, 0)]


class TestGroups:
    def one(self, text: str) -> list[str]:
        return groups({"pages": [page(text, item(text, 0, 0))]})

    def test_a_value_in_a_sentence_stands_alone(self):
        assert self.one("Please pay $48.10 by March 3, 2025.") == ["Please pay", "$48.10", "by", "March 3, 2025", "."]

    def test_a_short_run_of_words_is_one(self):
        assert self.one("Cedar & Pine Workshop Ltd.") == ["Cedar & Pine Workshop Ltd."]
        assert self.one("Account Number: 40218-77305-2") == ["Account Number:", "40218-77305-2"]

    def test_prose_is_taken_word_by_word(self):
        words = ["Thank", "you", "for", "your", "visit", "today.", "Call"]
        assert self.one(" ".join(words)) == words

    def test_ranges_percents_and_times(self):
        assert self.one("01/01/2025 - 01/30/2025") == ["01/01/2025 - 01/30/2025"]
        assert self.one("VAT 8%") == ["VAT", "8%"]
        assert self.one("Open 9:27") == ["Open 9:27"]

    def test_punctuation_is_cut_from_a_value(self):
        words = geometry.read_words({"pages": [page("(8%)", item("(8%)", 0, 0))]})
        assert [(w.start, w.end, w.x0, w.x1) for w in words] == [(0, 1, 0, 5), (1, 3, 5, 15), (3, 4, 15, 20)]

    def test_a_date_split_between_items(self):
        # The text can leave a wide gap where the page has an ordinary space
        raw = {"pages": [page("September     15, 2025", item("September", 0, 0), item("15, 2025", 50, 0))]}
        assert groups(raw) == ["September 15, 2025"]

    def test_columns_are_not_joined(self):
        raw = {"pages": [page("Gross pay      Net pay", item("Gross pay", 0, 0), item("Net pay", 200, 0))]}
        assert groups(raw) == ["Gross pay", "Net pay"]


class TestLines:
    def test_words_between_takes_any_overlap(self):
        words = geometry.read_words({"pages": [page("one two three", item("one two three", 0, 0))]})
        assert [w.start for w in geometry.words_between(words, 2, 5)] == [0, 4]
        assert geometry.words_between(words, 3, 4) == []

    def test_line_of_follows_a_tilt_and_stays_on_one_page(self):
        first = page(
            "a b c\nd",
            item("c", 200, 8),
            item("a", 0, 0),
            item("b", 100, 4),
            item("d", 0, 25),
        )
        words = geometry.read_words({"pages": [first, page("e", item("e", 0, 0))]})
        text = "a b c\nd\ne"
        line = geometry.line_of(words, next(w for w in words if text[w.start] == "b"))
        assert [text[w.start] for w in line] == ["a", "b", "c"]
