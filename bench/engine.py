"""Everything the benchmark asks of ``core``, so that a change there is made here."""

from __future__ import annotations

import importlib
import importlib.util
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from types import ModuleType
from typing import Any, NamedTuple

from core import columns, liteparse
from core.documents import Doc as Seen
from core.extractor import read_cell
from core.fields import add_example, new_field, teach
from core.suggester import suggest


def _optional(name: str) -> ModuleType | None:
    """A module of ``core`` that may not have been written yet."""
    return importlib.import_module(name) if importlib.util.find_spec(name) else None


geometry = _optional("core.geometry")
layouts = _optional("core.layouts")


@dataclass
class Doc:
    """A document as LiteParse read it, with the layout it was drawn in."""

    name: str
    raw: dict[str, Any]
    layout: str

    @cached_property
    def text(self) -> str:
        return liteparse.text_of(self.raw)

    @cached_property
    def words(self) -> list[Any]:
        return geometry.read_words(self.raw) if geometry else []

    found: str | None = None  # the layout the app would put it in, set by ``arrange``

    @cached_property
    def seen(self) -> Seen:
        return Seen(self.name, self.text, self.found, lambda: columns.Page(self.words, self.text))


class Cell(NamedTuple):
    value: str | None
    start: int | None
    flagged: bool


def parse(pdf: Path) -> dict[str, Any]:
    return liteparse.parse_pdf(pdf)


def word_at(doc: Doc, page: int, x: float, y: float) -> tuple[int, int] | None:
    """The text offsets of the word under a point, where geometry can tell."""
    for w in doc.words:
        if w.page == page and w.x0 - 1 <= x <= w.x1 + 1 and w.y0 - 1 <= y <= w.y1 + 1:
            return w.start, w.end
    return None


def arrange(docs: dict[str, Doc]) -> None:
    """Group a project's documents, as adding them to the app would."""
    for name, layout in (group(docs) or {}).items():
        docs[name].found = layout


def learn(label: str, picks: list[tuple[str, str, int]], docs: dict[str, Doc]) -> dict[str, Any]:
    """A field taught by picking (document, value, position) in turn."""
    field = new_field(label)
    field["value_type"] = None
    seen = {name: d.seen for name, d in docs.items()}
    for name, value, position in picks:
        add_example(field, name, value, position)
        teach(field, seen, [seen[name].layout])
    return field


def read(field: dict[str, Any], doc: Doc) -> Cell:
    cell = read_cell(field, doc.seen)
    return Cell(cell["value"], cell["start"], bool(cell["unsure"]))


def suggestions(docs: dict[str, Doc]) -> list[dict[str, Any]]:
    """The fields that would be offered for a new project."""
    return suggest([], {name: d.seen for name, d in docs.items()})


def group(docs: dict[str, Doc]) -> dict[str, str] | None:
    """A layout for every document, or None while there is no grouping."""
    return layouts.group({name: d.text for name, d in docs.items()}, {}) if layouts else None
