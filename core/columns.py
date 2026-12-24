"""Finding a value by where it stands on the page.

The patterns of ``core.patterns`` go by the words around a value, which breaks
down where a column is blank or a scan spaces its text unevenly. A column rule
goes by position. It names a row and says how far across the page the value's
left or right edge is, or names a heading and says how far below it the value is.

A rule is ``{"type": "column", "pattern": <regex for the whole name>, "edge":
"left" | "right" | "under", "at": points, "from": points}``. ``from`` is where the
name began on the page the rule came from, so that a page printed or scanned a
little further left or right still fits.
"""

from __future__ import annotations

from bisect import bisect_right
from collections import Counter, defaultdict
from collections.abc import Sequence
from functools import cached_property
from typing import Any, NamedTuple

import regex as re

from core import geometry
from core.patterns import Match, compiled, words_pattern
from core.values import PATTERNS, WHOLE

TOLERANCE = 8.0  # points an edge may be off
CLEARLY = 4.0  # points the next nearest value has to be further off
_APART = 1.0  # a gap this many times the height of the text separates two cells
_HEADINGS_WITHIN = 3.0  # lines' heights between a row and the headings over it
_VALUE = re.compile("|".join(PATTERNS[k] for k in ("date_range", "date", "percent", "money", "code")), re.IGNORECASE)
_AT_MOST = 50
# Slopes a scanner may give a page, up to about 1.5 degrees, and the height of a row
_SLOPES = [n / 500 for n in range(-13, 14)]
_BAND = 4.0


class Cell(NamedTuple):
    """One value, or a run of words that names something, and where it is printed."""

    start: int
    end: int
    text: str
    page: int
    x0: float
    y0: float
    x1: float
    y1: float
    is_value: bool


class Page:
    """A document's words with their positions, arranged as rows of cells."""

    def __init__(self, words: Sequence[geometry.Word], text: str) -> None:
        self.words = list(words)
        self._text = text

    def confidence(self, start: int, end: int) -> float:
        """How sure the reading of a span of the text is: 1.0 unless it was read by OCR."""
        first = max(bisect_right(self._starts, start) - 1, 0)
        sure = [w.confidence for w in geometry.words_between(self.words[first : first + 40], start, end)]
        return min(sure, default=1.0)

    @cached_property
    def _starts(self) -> list[int]:
        return [w.start for w in self.words]

    @cached_property
    def rows(self) -> list[list[Cell]]:
        """The visual lines of every page, top to bottom, each from left to right."""
        rows: list[list[Cell]] = []
        placed: set[int] = set()
        by_page: defaultdict[int, list[geometry.Word]] = defaultdict(list)
        for w in self.words:
            by_page[w.page].append(w)
        for number in sorted(by_page):
            here = _level(by_page[number])
            for word in sorted(here, key=lambda w: (w.y0, w.x0)):
                if word.start in placed:
                    continue
                line = [w for w in geometry.line_of(here, word) if w.start not in placed]
                placed.update(w.start for w in line)
                rows.append(self._cells(line))
        return rows

    def _cells(self, line: list[geometry.Word]) -> list[Cell]:
        runs: list[tuple[bool, list[geometry.Word]]] = []
        for i, w in enumerate(line):
            # The words of one value share a group
            group = [x for x in line if x.group == w.group]
            value = _VALUE.fullmatch(self._spelled(group)) is not None
            if runs and i:
                last = line[i - 1]
                near = w.x0 - last.x1 <= _APART * (w.y1 - w.y0)
                if (value and runs[-1][0] and w.group == last.group) or (not value and not runs[-1][0] and near):
                    runs[-1][1].append(w)
                    continue
            runs.append((value, [w]))
        return [
            Cell(
                ws[0].start,
                max(w.end for w in ws),
                self._spelled(ws),
                ws[0].page,
                min(w.x0 for w in ws),
                min(w.y0 for w in ws),
                max(w.x1 for w in ws),
                max(w.y1 for w in ws),
                value,
            )
            for value, ws in runs
        ]

    def _spelled(self, words: Sequence[geometry.Word]) -> str:
        return " ".join(self._text[min(w.start for w in words) : max(w.end for w in words)].split())


def _level(words: list[geometry.Word]) -> list[geometry.Word]:
    """The words of a page with the tilt of a crooked scan taken out.

    The right slope is the one that gathers the words into the tightest rows.
    """

    def gathered(slope: float) -> int:
        rows = Counter(round((w.y0 + w.y1 - slope * (w.x0 + w.x1)) / 2 / _BAND) for w in words)
        return sum(n * n for n in rows.values())

    straight = gathered(0.0)
    slope = max(_SLOPES, key=gathered)
    # A straight page stays as it is
    if gathered(slope) <= 1.05 * straight:
        return words
    return [w._replace(y0=w.y0 - slope * (w.x0 + w.x1) / 2, y1=w.y1 - slope * (w.x0 + w.x1) / 2) for w in words]


def _edge(cell: Cell, edge: str) -> float:
    return cell.x1 if edge == "right" else cell.x0


def _names_a_row(row: list[Cell], i: int) -> bool:
    """Whether a cell can name a row. "kWh" after an amount is its unit, not a name."""
    cell = row[i]
    if cell.is_value or not re.search(r"[^\W\d_]{2}", cell.text):
        return False
    return not (i and row[i - 1].is_value and cell.x0 - row[i - 1].x1 <= _APART * (cell.y1 - cell.y0))


def _fits(cell: Cell, kind: str) -> bool:
    return kind == "text" or WHOLE[kind].fullmatch(cell.text) is not None


def _name(cell: Cell) -> str:
    return cell.text.strip(" :.")


def find(rule: dict[str, Any], page: Page, kind: str) -> tuple[list[Match], bool]:
    """What a column rule finds.

    Returns:
        The values, in reading order, and whether the row or heading it names is there.
    """
    found: list[Match] = []
    named = False
    edge, at, was = rule["edge"], rule["at"], rule["from"]
    try:
        name = compiled(rule["pattern"])
        for n, row in enumerate(page.rows):
            for i, cell in enumerate(row):
                if cell.is_value or not name.fullmatch(_name(cell), timeout=0.1):
                    continue
                named = True
                if edge == "under":
                    value = _under(page.rows[n + 1 :], cell, at, kind)
                else:
                    value = _along(row, i, edge, at + cell.x0 - was, kind)
                if value and len(found) < _AT_MOST:
                    found.append(Match(value.text, value.start, value.end))
    except (TimeoutError, re.error):
        return [], False
    return found, named


def _along(row: list[Cell], i: int, edge: str, expected: float, kind: str) -> Cell | None:
    """The value after a name whose edge is nearest where it should be, if clearly so."""
    candidates = []
    for j in range(i + 1, len(row)):
        if _names_a_row(row, j) and kind != "text":
            break  # the next table begins
        if _fits(row[j], kind):
            candidates.append((abs(_edge(row[j], edge) - expected), row[j]))
    candidates.sort(key=lambda c: c[0])
    if not candidates or candidates[0][0] > TOLERANCE:
        return None
    if len(candidates) > 1 and candidates[1][0] - candidates[0][0] < CLEARLY:
        return None
    return candidates[0][1]


def _under(rows: list[list[Cell]], heading: Cell, at: float, kind: str) -> Cell | None:
    """The value below a heading, about as far down as it was and overlapping it."""
    height = heading.y1 - heading.y0
    slack = max(TOLERANCE, height)
    best: Cell | None = None
    for row in rows:
        for cell in row:
            if (
                cell.page == heading.page
                and abs(cell.y0 - heading.y0 - at) <= slack
                and min(cell.x1, heading.x1) - max(cell.x0, heading.x0) > 0
                and _fits(cell, kind)
                and (best is None or abs(cell.y0 - heading.y0 - at) < abs(best.y0 - heading.y0 - at))
            ):
                best = cell
    return best


def _headings_over(rows: list[list[Cell]], n: int, cell: Cell) -> Cell | None:
    """The heading over a value, if its row is a single record under a row of headings.

    A row of a table has others below it in the same column, no further apart
    than it is from the headings, or starts with a name and holds several amounts.
    """
    height = cell.y1 - cell.y0
    top = min(c.y0 for c in rows[n])
    if n == 0 or top - max(c.y1 for c in rows[n - 1]) > _HEADINGS_WITHIN * height:
        return None
    above = rows[n - 1]
    if len(above) < 2 or any(c.is_value or c.page != cell.page for c in above):
        return None
    amounts = sum(c.is_value and WHOLE["money"].fullmatch(c.text) is not None for c in rows[n])
    if amounts > 1 and not rows[n][0].is_value:
        return None
    over = [c for c in above if min(c.x1, cell.x1) - max(c.x0, cell.x0) > 0]
    if len(over) != 1:
        return None
    pitch = 1.5 * (cell.y0 - over[0].y0)
    for row in rows[n + 1 : n + 3]:
        if any(
            c.page == cell.page and c.is_value and c.y0 - cell.y0 <= pitch and min(c.x1, cell.x1) > max(c.x0, cell.x0)
            for c in row
        ):
            return None
    return over[0]


def rules_for(page: Page, value: str, start: int, kind: str) -> list[dict[str, Any]]:
    """Column rules that might find the value picked at ``start``, the likelier first."""
    end = start + len(value)
    for n, row in enumerate(page.rows):
        for i, cell in enumerate(row):
            if not (cell.start < end and start < cell.end):
                continue
            if cell.text != " ".join(value.split()) or not _fits(cell, kind):
                return []
            heading = _headings_over(page.rows, n, cell)
            if heading:
                return [_rule(heading, "under", cell.y0 - heading.y0)]
            name = next((row[j] for j in range(i - 1, -1, -1) if _names_a_row(row, j)), None)
            # In a sentence the place depends on the words before it, which are enough there
            before = row[i - 1] if i else cell
            in_words = i and not before.is_value and cell.x0 - before.x1 <= _APART * (cell.y1 - cell.y0)
            if name is None or in_words:
                return []
            # Amounts usually line up on the right, but not in every document
            edges = ("right", "left") if kind in ("money", "number", "percent") else ("left", "right")
            return [_rule(name, edge, _edge(cell, edge)) for edge in edges]
    return []


def _rule(name: Cell, edge: str, at: float) -> dict[str, Any]:
    pattern = words_pattern(_name(name))
    return {"type": "column", "pattern": pattern, "edge": edge, "at": round(at, 1), "from": round(name.x0, 1)}
