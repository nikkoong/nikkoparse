"""Finding values with patterns, and working out patterns from examples.

A pattern is a regular expression whose first group is the value. When someone
picks a value in a document, ``learn`` writes several candidates from what
surrounds it, tries them on the project's documents, and keeps the ones that
work.
"""

from __future__ import annotations

from collections.abc import Mapping
from functools import lru_cache
from typing import NamedTuple

import regex as re

from core.errors import PatternError
from core.values import detect_type, kinds_for, value_pattern

# A plain number: combining the module's own flag objects is slow
FLAGS = int(re.IGNORECASE | re.MULTILINE)
TIME_LIMIT = 1.0  # seconds a pattern may spend on one document
MAX_MATCHES = 50
SAMPLE = 40  # documents to try candidates on
MAX_PATTERNS = 3


class Match(NamedTuple):
    """A value found in a document's text."""

    value: str
    start: int
    end: int


class Example(NamedTuple):
    """A value someone picked, and where."""

    file: str
    value: str
    position: int | None


def check_pattern(pattern: object) -> str:
    """Return the pattern if it can be used.

    Raises:
        PatternError: It cannot, with the reason.
    """
    if not isinstance(pattern, str) or not pattern.strip():
        raise PatternError("The pattern is empty.")
    if len(pattern) > 2000:
        raise PatternError("The pattern is too long.")
    try:
        compiled = re.compile(pattern, FLAGS)
    except re.error as e:
        raise PatternError(f"The pattern is not valid: {e}.") from e
    if compiled.search(""):
        raise PatternError("The pattern matches nothing at all, so it would match everywhere.")
    return pattern


@lru_cache(maxsize=4096)
def compiled(pattern: str) -> re.Pattern[str]:
    """A pattern ready to run. Kept, as the same ones run on every document."""
    return re.compile(pattern, FLAGS)


def find_all(pattern: str, text: str) -> list[Match]:
    """Every value a pattern finds, in reading order.

    Raises:
        PatternError: The pattern is invalid or too slow.
    """
    found = []
    try:
        for m in compiled(pattern).finditer(text, timeout=TIME_LIMIT):
            group = 1 if m.re.groups and m.group(1) is not None else 0
            value = m.group(group)
            start = m.start(group) + len(value) - len(value.lstrip())
            value = value.strip().rstrip(",;:")
            if value:
                found.append(Match(value, start, start + len(value)))
            if len(found) >= MAX_MATCHES:
                break
    except TimeoutError as e:
        raise PatternError("The pattern takes too long to run. Make it more specific.") from e
    except re.error as e:
        raise PatternError(f"The pattern is not valid: {e}.") from e
    return found


def locate(example: Example, text: str) -> int | None:
    """Where an example is in its document, trusting its position only if it fits."""
    if example.position is not None and text.startswith(example.value, example.position):
        return example.position
    at = text.find(example.value)
    return at if at >= 0 else None


# -- Learning ----------------------------------------------------------------

# What may stand between a label and its value. OCR adds ~ and | for smudges and rules.
GAP = r"[\s:#.~|_\-–—]*"


def words_pattern(text: str) -> str:
    """Some words as a pattern that forgives spacing and changing digits."""
    return r"\s+".join(re.sub(r"\d+", r"\\d+", re.escape(w)) for w in text.split())


class _Place(NamedTuple):
    before: str  # same line, up to the value
    after: str  # same line, past the value
    above: list[str]  # the lines over it, nearest first
    below: str  # the next line
    line: int


def _place(text: str, start: int, end: int) -> _Place:
    line_start = text.rfind("\n", 0, start) + 1
    line_end = text.find("\n", end)
    above = text[: max(line_start - 1, 0)].split("\n")[::-1] if line_start else []
    return _Place(
        text[line_start:start],
        text[end : line_end if line_end >= 0 else len(text)],
        above,
        text[line_end + 1 :].partition("\n")[0] if line_end >= 0 else "",
        text.count("\n", 0, start),
    )


def _label_before(before: str) -> str:
    """The words just before a value: "Due Date" in "Paid   Due Date:   "."""
    segment = re.split(r"\s{3,}|\t", before.rstrip(" \t:#.-–—$€£"))[-1]
    # In "Total $5.00 Tax $1.00", only "Tax" belongs to the second amount
    segment = re.split(r"[$€£]?\d[\d.,]*%?\s+(?=[^\W\d])", segment)[-1]
    return " ".join(segment.split()[-6:])


def is_record(above: str, line: str, below: str) -> bool:
    """Whether a line is a single row whose cells are named by the headings over it.

    Nothing else in such a row, a person's name for example, describes its values.
    In a table of amounts the first cell does, so that is not a record.
    """
    if below.strip() or re.search(r"[\d:]", above) or not re.search(r"\S\s{2,}\S", above):
        return False
    cells = re.split(r"\s{2,}", line.strip())
    amounts = sum(1 for c in cells if detect_type(c) in ("money", "number"))
    return len(cells) > 1 and (re.search(r"\d", cells[0]) is not None or amounts < 2)


def _under_headings(place: _Place, value: str) -> bool:
    return (
        bool(place.above)
        and is_record(place.above[0], place.before + value + place.after, place.below)
        and _heading_above(place, 1) is not None
    )


def _heading_above(place: _Place, width: int) -> tuple[str, int] | None:
    """The column heading over a value, with how many lines up it is."""
    left = len(place.before)
    right = left + width
    for up, line in enumerate(place.above[:12], 1):
        for m in re.finditer(r"\S+(?: \S+)*", line):
            if m.start() < right and m.end() > left and not re.search(r"\d", m.group()):
                return m.group().strip(":"), up
    return None


# The name at the start of a table row
_ROW = re.compile(r"\s*([^\W\d_][^\n]*?)(?=\s{2,}|:|\s+[$€£]?\d)")


def _candidates(text: str, start: int, value: str, value_type: str) -> list[tuple[str, str]]:
    """Patterns that might find this value again, as (kind, pattern), best first."""
    place = _place(text, start, start + len(value))
    out: list[tuple[str, str]] = []
    kinds = kinds_for(value, value_type)

    label = _label_before(place.before)
    if re.search(r"[^\W\d_]{2}|#", label):
        words = label.split()
        for n in dict.fromkeys((len(words), 3, 2, 1)):
            if n <= len(words):
                for kind in kinds:
                    phrase = words_pattern(" ".join(words[-n:]))
                    # Shortened, "Statement Date" would also match any other date
                    name = "label" if n == len(words) else "part"
                    out.append((name, rf"(?<!\w){phrase}{GAP}{value_pattern(kind)}"))

    # A table row, with other columns in between
    row = _ROW.match(place.before)
    if row and " ".join(row[1].split()) != label:
        nth = len(re.findall(r"\s{2,}", place.before[row.end(1) :].rstrip() + "  "))
        for kind in kinds:
            name = words_pattern(row[1])
            if not place.after.strip():
                out.append(("row", rf"^\s*{name}\b[^\n]*?[^\S\n]{value_pattern(kind)}[^\S\n]*$"))
            skip = rf":?(?:[^\S\n]{{2,}}\S+(?: \S+)*){{{max(nth - 1, 0)}}}"
            out.append(("row", rf"^\s*{name}{skip}[^\S\n]{{2,}}{value_pattern(kind)}"))

    # Under a heading, alone or in a column. The value has to sit about as far
    # across the line as it does here.
    alone = _under_headings(place, value)
    if alone:
        out = [("part" if name == "label" else name, pattern) for name, pattern in out]
    if alone or not label or "  " in place.before:
        heading = _heading_above(place, len(value))
        if heading:
            name, up = heading
            low = max(len(place.before) - 10, 0)
            lines = r"[^\n]*\n" + (rf"(?:[^\n]*\n){{0,{up}}}?" if up > 1 else "")
            for kind in kinds:
                across = rf"[^\n]{{{low},{len(place.before) + 10}}}?"
                out.append(("label" if alone else "heading", rf"(?<!\w){words_pattern(name)}{lines}{across}{value_pattern(kind)}"))

    # No label at all: the look of the value, if it is distinctive enough
    if re.search(r"\d", value) and value_type == "text" and re.search(r"[^\W\d_]|[-/]", value):
        shape = re.sub(r"\d+", lambda m: rf"\d{{{len(m.group())}}}", re.escape(value).replace(r"\-", "-"))
        out.append(("shape", rf"(?<![\w-])({shape})(?![\w-])"))
    elif value_type in ("date", "date_range", "percent"):
        out.append(("shape", value_pattern(value_type)))
    if place.line < 6:
        for kind in kinds:
            start_of = rf"\A(?:[^\n]*\n){{{place.line}}}[^\S\n]*"
            if not place.before.strip():
                out.append(("top", start_of + value_pattern(kind)))
    return out


def _first(pattern: str, text: str) -> Match | None:
    try:
        found = find_all(pattern, text)
    except PatternError:
        return None
    return found[0] if found else None


def learn(
    examples: list[Example], texts: Mapping[str, str], value_type: str | None = None
) -> tuple[str, list[dict[str, str]]]:
    """Work out patterns from examples.

    A candidate has to find every example it can be checked on. Among those, one
    that also finds something in more documents is better; ties go to the more
    specific kind. Further patterns are kept only for documents the earlier ones
    miss.

    Returns:
        The value type and up to three patterns, best first. There may be none.
    """
    placed = [(e, texts[e.file], at) for e in examples if e.file in texts and (at := locate(e, texts[e.file])) is not None]
    if not placed:
        return value_type or detect_type(examples[-1].value if examples else ""), []
    kind = value_type or _common_type([e.value for e in examples])

    candidates: dict[str, str] = {}
    for example, text, at in placed:
        for name, pattern in _candidates(text, at, example.value, kind):
            candidates.setdefault(pattern, name)

    sample = dict(list(texts.items())[:SAMPLE])
    rank = {"label": 0, "part": 1, "row": 2, "heading": 3, "shape": 4, "top": 5}
    scored = []
    for order, (pattern, name) in enumerate(candidates.items()):
        right = sum(1 for e, text, _ in placed if (m := _first(pattern, text)) and m.value == e.value)
        if not right:
            continue
        found = {f for f, text in sample.items() if _first(pattern, text)}
        # Something that means several things on one page is a weak guide
        loose = name in ("shape", "part") and any(
            len({m.value for m in _all(pattern, text)}) > 1 for text in sample.values()
        )
        if loose:
            continue
        scored.append(((right, len(found) if name in ("label", "part", "row") else len(found) - 0.5, -rank[name], -order), pattern, name, found))
    scored.sort(key=lambda s: s[0], reverse=True)

    chosen: list[dict[str, str]] = []
    covered: set[str] = set()
    for (right, *_), pattern, name, found in scored:
        wrong = right < len(placed)
        if chosen and (not found - covered or wrong):
            # A later example that the first pattern misses still earns its own
            missed = [e for e, text, _ in placed if not hits(chosen, e, text)]
            if not any((m := _first(pattern, texts[e.file])) and m.value == e.value for e in missed):
                continue
        chosen.append({"type": "label" if name == "part" else name, "pattern": pattern})
        covered |= found
        if len(chosen) == MAX_PATTERNS:
            break
    return kind, chosen


def _all(pattern: str, text: str) -> list[Match]:
    try:
        return find_all(pattern, text)
    except PatternError:
        return []


def hits(patterns: list[dict[str, str]], example: Example, text: str) -> bool:
    """Whether the first pattern that finds anything finds the example."""
    for p in patterns:
        if m := _first(p["pattern"], text):
            return m.value == example.value
    return False


def misses(pattern: dict[str, str], example: Example, text: str) -> bool:
    """Whether a pattern finds something else than the example in its document."""
    m = _first(pattern["pattern"], text)
    return m is not None and " ".join(m.value.split()) != " ".join(example.value.split())


def _common_type(values: list[str]) -> str:
    kinds = {detect_type(v) for v in values}
    if len(kinds) == 1:
        return kinds.pop()
    return "money" if kinds == {"money", "number"} else "text"


def _table_like(place: _Place) -> bool:
    """Whether a value shares its line with a row name and other columns."""
    return len(re.findall(r"\s{2,}", place.before.strip())) >= 1 and not place.after.strip(" \t")


def label_for(example: Example, text: str) -> str:
    """A name for a value, from the words around it."""
    at = locate(example, text)
    if at is None:
        return ""
    place = _place(text, at, at + len(example.value))
    label = _label_before(place.before)
    row = _ROW.match(place.before)
    tabular = _table_like(place) and detect_type(example.value) != "text"
    named = re.search(r"[^\W\d_]{2}", label) is not None
    alone = _under_headings(place, example.value)
    if alone or not named or (row and row[1] != label and tabular):
        heading = _heading_above(place, len(example.value))
        name = heading[0] if heading else ""
        in_row = row is not None and name and not alone and (tabular or detect_type(example.value) != "text")
        label = f"{row[1]} {name.lower()}" if row and in_row else name or label
    label = label.strip(" :.-#")[:60]
    if not re.search(r"[^\W\d_]{2}", label):
        return ""
    return label.title() if label.isupper() or label.islower() else label
