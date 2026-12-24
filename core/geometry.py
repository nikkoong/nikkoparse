"""Where the text that patterns run on sits on the page.

LiteParse gives each page twice: as laid-out text, and as items with a box each.
``read_words`` ties the two together, so that a position in the text can be drawn
on the page and a click on the page can be turned into a position.
"""

from __future__ import annotations

from bisect import bisect_left
from collections import Counter, defaultdict
from collections.abc import Sequence
from itertools import accumulate
from typing import Any, NamedTuple

import regex as re

from core.liteparse import text_of
from core.values import value_pattern

# Kinds of value that are kept together. Where two match the same text, the earlier wins.
_KINDS = ("date_range", "date", "percent", "money", "number", "code")
_VALUES = [re.compile(value_pattern(kind), re.IGNORECASE) for kind in _KINDS]
# A run of plain words longer than this, or one with the end of a sentence in it, is prose
_SHORT_RUN = 6
_SENTENCE = re.compile(r"[^\W\d_]{3}[.!?;] ")
_TIME = re.compile(r"\d:\d")
# How wide letters are in most fonts, as a share of the height; the rest are about 0.55
_WIDTHS = {
    c: width
    for chars, width in (("ijl.,:;'|!", 0.25), (" ftrI()[]/-\"", 0.32), ("ABCDEFGHKNOPQRSTUVXYZw", 0.7), ("mMW@%", 0.87))
    for c in chars
}
_EVEN = re.compile("cour|mono|consol|menlo|typewriter", re.IGNORECASE)  # fonts with one width for all
# How many characters a column may wander in the laid-out text
_DRIFT = 4


class Word(NamedTuple):
    """A piece of text and the box it was printed in."""

    start: int  # offsets in text_of(raw)
    end: int
    page: int  # from 1
    x0: float  # PDF points, from the top left
    y0: float
    x1: float
    y1: float
    confidence: float  # 1.0 for text that was not read by OCR
    group: int  # words that a click should take together


class _Piece(NamedTuple):
    """A word of an item, with its share of the item's box."""

    text: str
    at: int  # in the item's text, without the space around it
    item: int
    x0: float
    y0: float
    x1: float
    y1: float
    confidence: float
    edges: list[float]  # where each character begins, and the last one ends


class _Item(NamedTuple):
    text: str
    words: list[_Piece]


def _pages(raw: dict[str, Any]) -> list[dict[str, Any]]:
    pages = raw.get("pages") if isinstance(raw, dict) else None
    return [p for p in pages if isinstance(p, dict)] if isinstance(pages, list) else []


def page_sizes(raw: dict[str, Any]) -> list[tuple[float, float]]:
    """Width and height of every page in points, zero where the file does not say."""
    return [(float(p.get("width") or 0), float(p.get("height") or 0)) for p in _pages(raw)]


def read_words(raw: dict[str, Any]) -> list[Word]:
    """Every word that has a position, in text order. Empty if there are no positions."""
    text = text_of(raw)
    words: list[Word] = []
    cursor = groups = 0
    for number, page in enumerate(_pages(raw), 1):
        content = str(page.get("text") or "")
        at = text.find(content, cursor) if content else -1
        if at < 0:
            continue
        cursor = at + len(content)
        items = [i for n, item in enumerate(page.get("text_items") or []) if (i := _split(item, n))]
        aligned = sorted(_align(content, items))
        for run in _runs(content, aligned):
            for group in _grouped(run):
                for offset, p, start, end in group:
                    words.append(
                        Word(
                            at + offset + start,
                            at + offset + end,
                            number,
                            p.edges[start],
                            p.y0,
                            p.edges[end],
                            p.y1,
                            p.confidence,
                            groups,
                        )
                    )
                groups += 1
    return sorted(words)


def _split(item: Any, number: int) -> _Item | None:
    """One item as words, with its width shared out between the characters."""
    try:
        text = str(item["text"])
        x, y, width, height = (float(item[key]) for key in ("x", "y", "width", "height"))
        confidence = float(item.get("confidence", 1.0))
    except (KeyError, TypeError, ValueError):
        return None
    if not text.strip():
        return None
    # Text running up or down the page cannot be shared out from left to right
    upright = height <= 2 * width or len(text) <= 2
    even = _EVEN.search(str(item.get("font_name") or ""))
    widths = [1.0 if even else _WIDTHS.get(c, 0.55) for c in text]
    each = width / sum(widths)
    edges = [x + w * each for w in accumulate(widths, initial=0.0)]
    lead = len(text) - len(text.lstrip())
    words = []
    for m in re.finditer(r"\S+", text):
        # Each word of text that runs up the page is as wide as the whole
        n = len(m.group())
        own = edges[m.start() : m.end() + 1] if upright else [x + width * i / n for i in range(n + 1)]
        words.append(_Piece(m.group(), m.start() - lead, number, own[0], y, own[-1], y + height, confidence, own))
    return _Item(text.strip(), words)


def _runs(text: str, aligned: Sequence[tuple[int, _Piece]]) -> list[list[tuple[int, _Piece]]]:
    """Words printed one space apart, which may come from more than one item."""
    runs: list[list[tuple[int, _Piece]]] = []
    for at, piece in aligned:
        if runs:
            before, last = runs[-1][-1]
            height = max(last.y1 - last.y0, piece.y1 - piece.y0)
            near = last.item == piece.item or (
                -height <= piece.x0 - last.x1 <= height and abs(piece.y0 - last.y0) <= height / 2
            )
            if near and "\n" not in text[before:at]:
                runs[-1].append((at, piece))
                continue
        runs.append([(at, piece)])
    return runs


# Part of a word: where the word is in the text, the word, and a slice of it
_Part = tuple[int, _Piece, int, int]


def _grouped(run: Sequence[tuple[int, _Piece]]) -> list[list[_Part]]:
    """A run of words, cut and gathered into what a click should take."""
    text = " ".join(p.text for _, p in run)
    values: list[tuple[int, int]] = []
    found = [(m.start(1), m.end(1), rank) for rank, p in enumerate(_VALUES) for m in p.finditer(text)]
    # The longest first: a whole date before the numbers in it. A colon between digits makes a time.
    for start, end, _ in sorted(found, key=lambda f: (f[0] - f[1], f[2])):
        if _TIME.search(text[max(start - 2, 0) : start + 1]) or _TIME.search(text[end - 1 : end + 2]):
            continue
        if all(end <= a or start >= b for a, b in values):
            values.append((start, end))

    def parts(start: int, end: int) -> list[_Part]:
        """The words and pieces of words between two places in the run's text."""
        out, offset = [], 0
        for at, p in run:
            a, b = max(start - offset, 0), min(end - offset, len(p.text))
            if a < b:
                out.append((at, p, a, b))
            offset += len(p.text) + 1
        return out

    groups = []
    done = 0
    for start, end in [*sorted(values), (len(text), len(text))]:
        plain = [(done + m.start(), done + m.end()) for m in re.finditer(r"\S+", text[done:start])]
        # Punctuation left beside a value is not part of the words around it
        worded = [n for n, (a, b) in enumerate(plain) if any(c.isalnum() for c in text[a:b])]
        first, after = (worded[0], worded[-1] + 1) if worded else (len(plain), len(plain))
        groups += [parts(*s) for s in plain[:first]]
        if words := plain[first:after]:
            prose = len(words) > _SHORT_RUN or _SENTENCE.search(text[words[0][0] : words[-1][1]])
            groups += [parts(*s) for s in words] if prose else [parts(words[0][0], words[-1][1])]
        groups += [parts(*s) for s in plain[after:]]
        if start < end:
            groups.append(parts(start, end))
        done = end
    return groups


def _align(text: str, items: Sequence[_Item]) -> list[tuple[int, _Piece]]:
    """Find each word of each item in the page's text. Those not found are left out.

    The text is laid out roughly as the page is: top to bottom, and each column of
    the page starting at about the same character. So the text is read in order, and
    where several items could come next, the highest one that belongs at that
    character position is taken. Items that occur only once show where that is.
    """
    lines = text.split("\n")
    starts = list(accumulate((len(line) + 1 for line in lines), initial=0))
    tokens = [(n, m.start(), m.group()) for n, line in enumerate(lines) for m in re.finditer(r"\S+", line)]
    unused: defaultdict[str, list[_Item]] = defaultdict(list)  # by first word, highest first
    for item in sorted(items, key=lambda i: (i.words[0].y0, i.words[0].x0)):
        unused[item.words[0].text].append(item)

    taken = bytearray(len(text))
    found: list[tuple[int, _Piece]] = []

    def fits(n: int, col: int, word: str) -> list[_Item]:
        """The unused items that are written in line n starting at this word."""
        at = starts[n] + col
        return [
            i
            for i in unused.get(word, ())
            if lines[n].startswith(i.text, col)
            and not lines[n][col + len(i.text) : col + len(i.text) + 1].strip()
            and not any(taken[at : at + len(i.text)])
        ]

    def take(n: int, col: int, item: _Item) -> None:
        at = starts[n] + col
        unused[item.words[0].text].remove(item)
        taken[at : at + len(item.text)] = b"\x01" * len(item.text)
        found.extend((at + piece.at, piece) for piece in item.words)

    # First the items that can only go in one place, the longest of them first. They
    # also show how character positions relate to distances across the page.
    places: defaultdict[str, list[tuple[int, int]]] = defaultdict(list)
    for n, col, word in tokens:
        for item in fits(n, col, word):
            places[item.text].append((n, col))
    times = Counter(item.text for item in items)
    across: dict[int, float] = {}
    for item in sorted(items, key=lambda i: -len(i.text)):
        if times[item.text] == 1 and len(places.get(item.text, ())) == 1:
            n, col = places[item.text][0]
            if item in fits(n, col, item.words[0].text):
                take(n, col, item)
                across[col] = item.words[0].x0
    known = sorted(across)
    pieces = [p for item in items for p in item.words]
    char = sum(p.x1 - p.x0 for p in pieces) / max(sum(len(p.text) for p in pieces), 1)

    def expected(col: int) -> float | None:
        i = bisect_left(known, col)
        near = known[max(i - 1, 0) : i + 1]
        if not near:
            return None
        if len(near) == 2:
            a, b = near
            return across[a] + (across[b] - across[a]) * (col - a) / (b - a)
        return across[near[0]] + (col - near[0]) * char

    unmatched = []
    for n, col, word in tokens:
        if taken[starts[n] + col]:
            continue
        candidates = fits(n, col, word)
        if not candidates:
            unmatched.append((starts[n] + col, word))
            continue
        x = expected(col) if len(candidates) > 1 else None
        if x is not None:
            off = [abs(i.words[0].x0 - x) for i in candidates]
            candidates = [i for i, d in zip(candidates, off) if d <= min(off) + _DRIFT * char]
        top = candidates[0].words[0]
        level = [i for i in candidates if i.words[0].y0 - top.y0 <= (top.y1 - top.y0) / 2]
        take(n, col, max(level, key=lambda i: len(i.text)))

    # Words the text runs together or spreads out, such as a label and the value right after it
    left = sorted((p for group in unused.values() for i in group for p in i.words), key=lambda p: (p.y0, p.x0))
    for at, word in unmatched:
        for piece in list(left):
            inside = word.find(piece.text)
            if inside >= 0:
                found.append((at + inside, piece))
                left.remove(piece)
                word = word[:inside] + "\0" * len(piece.text) + word[inside + len(piece.text) :]
    return found


def words_between(words: Sequence[Word], start: int, end: int) -> list[Word]:
    """The words that overlap a span of the text."""
    return [w for w in words if w.start < end and w.end > start]


def line_of(words: Sequence[Word], word: Word) -> list[Word]:
    """The words on the same visual line as one of them, from left to right."""
    page = sorted((w for w in words if w.page == word.page), key=lambda w: (w.x0, w.start))
    here = page.index(word)
    line = [word]
    # Outwards from the word, comparing neighbours, so that a tilted scan is followed
    for side in (page[here + 1 :], page[:here][::-1]):
        last = word
        for w in side:
            tolerance = 0.5 * min(w.y1 - w.y0, last.y1 - last.y0)
            if abs((w.y0 + w.y1) - (last.y0 + last.y1)) / 2 <= tolerance:
                line.append(w)
                last = w
    return sorted(line, key=lambda w: (w.x0, w.start))
