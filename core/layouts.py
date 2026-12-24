"""Which documents are laid out alike.

What documents of one layout share is mostly their fixed wording: headings, labels
and whatever is at the top. So a document is reduced to those words, and joins the
layout whose usual words are closest to its own.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from functools import lru_cache
from typing import Any

import regex as re

# How alike a document and a layout have to be, from 0 to 1
ALIKE = 0.45
# A line shaped like this many others, with a number or date in it, is a row of a table
_TABLE_ROWS = 5
# A cell with more words than this is running text
_PROSE = 10
# Words in the first lines tell layouts apart better than those further down
_TOP_LINES = 3
_TOP_WEIGHT = 4

# Numbers, dates and month names change from one document to the next
_VALUE = re.compile(
    r"\d+(?:[.,:/-]\d+)*"
    r"|\b(?:january|february|march|april|may|june|july|august|september|october|november|december"
    r"|jan|feb|mar|apr|jun|jul|aug|sept?|oct|nov|dec)\b",
    re.IGNORECASE,
)


@lru_cache(maxsize=4096)
def _traits(text: str) -> frozenset[tuple[str, int]]:
    """What marks a document's layout: words and pairs of words, the top ones several times."""
    lines = [line.strip() for line in text.split("\n") if line.strip()]
    cells = [re.split(r"\s{2,}", line) for line in lines]
    shapes = [tuple(bool(_VALUE.search(c)) for c in row) for row in cells]
    times = Counter(shapes)
    weights: dict[str, int] = {}
    for n, (line, row, shape) in enumerate(zip(lines, cells, shapes)):
        if len(row) > 1 and any(shape) and times[shape] >= _TABLE_ROWS:
            continue
        if any(len(cell.split()) > _PROSE for cell in row):
            continue
        words = re.findall(r"[^\W\d_]{3,}", _VALUE.sub(" ", line.lower()))
        weight = _TOP_WEIGHT if n < _TOP_LINES else 1
        following = words[1:]
        for trait in [*words, *(f"{a} {b}" for a, b in zip(words, following))]:
            weights[trait] = max(weights.get(trait, 0), weight)
    return frozenset((trait, n) for trait, weight in weights.items() for n in range(weight))


def group(texts: Mapping[str, str], existing: Mapping[str, str]) -> dict[str, str]:
    """The layout of every document.

    Args:
        texts: Text of each document.
        existing: Layout ids of the documents already placed. They do not move.

    Returns:
        ``existing`` plus an id for every other document in ``texts``, in their
        order: that of the closest layout, or a new one ("l1", "l2"...).
    """
    placed = dict(existing)
    sizes: Counter[str] = Counter()
    seen: dict[str, Counter[tuple[str, int]]] = {}  # per layout, how many documents have each trait
    usual: dict[str, set[tuple[str, int]]] = {}  # the traits at least half of them have
    last = max((int(i[1:]) for i in existing.values() if i[1:].isdigit()), default=0)

    def add(layout: str, traits: frozenset[tuple[str, int]]) -> None:
        sizes[layout] += 1
        seen.setdefault(layout, Counter()).update(traits)
        usual.pop(layout, None)

    for name, layout in existing.items():
        if name in texts:
            add(layout, _traits(texts[name]))

    for name, text in texts.items():
        if name in placed:
            continue
        traits = _traits(text)
        best, score = "", 0.0
        for layout, counts in seen.items():
            if layout not in usual:
                usual[layout] = {t for t, n in counts.items() if 2 * n >= sizes[layout]}
            shared = len(traits & usual[layout])
            if shared:
                # How much of the document is usual here, and how much of what is usual it has
                alike = (shared / len(traits) + shared / len(usual[layout])) / 2
                if alike > score:
                    best, score = layout, alike
        if score < ALIKE:
            last += 1
            best = f"l{last}"
        placed[name] = best
        add(best, traits)
    return placed


def assign(files: list[dict[str, Any]], layouts: list[dict[str, str]], texts: Mapping[str, str]) -> None:
    """Give every file that has text a layout, and record the layouts that are new.

    Files that have one keep it. ``files`` and ``layouts`` are a project's, and
    are changed in place.
    """
    placed = {f["filename"]: f["layout"] for f in files if f["layout"]}
    groups = group(texts, placed)
    for f in files:
        f["layout"] = f["layout"] or groups.get(f["filename"])
    known = {one["id"] for one in layouts}
    for layout in dict.fromkeys(groups.values()):
        if layout not in known:
            members = [texts[name] for name, there in groups.items() if there == layout and name in texts]
            layouts.append({"id": layout, "name": new_name(layout, members, layouts)})


def new_name(layout: str, texts: Sequence[str], layouts: Sequence[dict[str, str]]) -> str:
    """What to call a new layout, unlike the names that are taken."""
    base = name_for(texts) or f"Layout {layout[1:]}"
    taken = {one["name"].casefold() for one in layouts}
    name, n = base, 2
    while name.casefold() in taken:
        name, n = f"{base} ({n})", n + 1
    return name


def name_for(texts: Sequence[str]) -> str:
    """A name for a layout: the first words that nearly all its documents have, or ""."""
    if not texts:
        return ""
    pages = [dict.fromkeys(" ".join(cell.split()) for cell in re.split(r"\n|\s{2,}", text.strip())) for text in texts]
    held = Counter(cell.casefold() for page in pages for cell in page)
    for cell in pages[0]:
        # Four in five, so that one badly scanned page does not spoil it
        if 5 * held[cell.casefold()] >= 4 * len(texts) and re.search(r"[^\W\d_]{3}", cell):
            return cell if len(cell) <= 40 else cell[:41].rsplit(" ", 1)[0][:40]
    return ""
