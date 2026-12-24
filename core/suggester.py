"""Suggesting fields: labelled values that the project's documents share."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from dataclasses import replace
from typing import Any, NamedTuple

import regex as re

from core.documents import Doc
from core.extractor import read_cell
from core.fields import learn_patterns, new_field
from core.known_fields import KNOWN_FIELDS
from core.patterns import GAP, Example, is_record
from core.values import detect_type, value_pattern

SAMPLE = 12
LIMIT = 24
LAYOUTS = 12

Spots = dict[tuple[str, int], str]

_SEGMENT = re.compile(r"[^\s](?:[^\n]*?\S)??(?=[^\S\n]{2,}|[^\S\n]*$)", re.MULTILINE)
_LABEL = re.compile(r"(?=.*[^\W\d_]{2})[^\W\d_][\w &/'’().,#%-]{1,44}")


def _pairs(text: str) -> list[tuple[str, str, int]]:
    """Every "Label: value" and "Label    value" in a text, with the value's position."""
    pairs = []
    lines = text.split("\n")
    start = 0
    for n, line in enumerate(lines):
        parts = [(m.group(), start + m.start()) for m in _SEGMENT.finditer(line)]
        above = lines[n - 1] if n else ""
        below = lines[n + 1] if n + 1 < len(lines) else ""
        if is_record(above, line, below):
            headings = [(m.group(), m.start(), m.end()) for m in _SEGMENT.finditer(above)]
            for value, at in parts:
                left, right = at - start, at - start + len(value)
                over = [name for name, a, b in headings if a < right and b > left]
                if len(over) == 1:
                    pairs.append((over[0], value, at))
            start += len(line) + 1
            continue
        start += len(line) + 1
        for i, (part, at) in enumerate(parts):
            head, colon, tail = part.partition(":")
            if colon and tail.strip() and not re.match(r"//|\d\d\b", tail):
                offset = len(head) + 1 + len(tail) - len(tail.lstrip())
                pairs.append((head.strip(), tail.strip(), at + offset))
            elif i + 1 < len(parts):
                value, where = parts[i + 1]
                after = parts[i + 2] if i + 2 < len(parts) else ("", 0)
                if detect_type(value) == "percent" and detect_type(after[0]) == "money":
                    value, where = after  # "Sales tax   4.5%   $4.25": the amount, not the rate
                # Without a colon, only something that looks like data counts
                if colon or detect_type(value) != "text" or re.fullmatch(r"(?=\S*\d)[\w/#*-]{4,}", value):
                    pairs.append((part.rstrip(" :.#"), value, where))
    return [(label, value, at) for label, value, at in pairs if _LABEL.fullmatch(label) and len(value) <= 80]


def _known(label: str) -> int | None:
    """Where a label stands in the list of known fields, most useful first."""
    # "Tax (8%)" and "VAT 8 %" are the tax
    text = re.sub(r"\([^)]*\)|\d+(?:[.,]\d+)?\s*%", " ", label.lower())
    text = " ".join(re.sub(r"[^\w#&/ -]", " ", text).split())
    for rank, known in enumerate(KNOWN_FIELDS):
        if text == known.label.lower() or text in known.wordings or text in known.labels:
            return rank
    return None


# -- Rows of tables ------------------------------------------------------------

# A day, or a quantity in a column of its own, at the start of a line
_ENTRY = re.compile(
    r"\s*(?:\d{1,3}(?=\s{2,})|\d{1,2}[-/.]\d{1,2}(?:[-/.]\d{2,4})?"
    r"|\d{1,2}[ -](?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*"
    r"|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.? \d{1,2})(?!\w)",
    re.IGNORECASE,
)


def _row_names(line: str) -> tuple[str, ...]:
    """The names on a line that reads as a row: words, each with an amount after them.

    There are two where tables stand side by side.
    """
    names, name = [], None
    for cell in re.split(r"\s{2,}", line.strip()):
        kind = detect_type(cell)
        if kind == "text" and re.search(r"[^\W\d_]{2}", cell):
            name = " ".join(re.findall(r"[^\W\d_]+", cell.lower()))
        elif name and kind in ("money", "number"):
            names.append(name)
            name = None
    return tuple(names)


_Row = tuple[int, tuple[str, ...], int, int]  # line number, names, start, end


def _items(docs: Mapping[str, Doc]) -> dict[str, list[tuple[int, int]]]:
    """Where the rows of tables are: entries that differ from document to document.

    Rows stand together, one below the next. One that nearly every document has
    exactly once, a subtotal or a standing charge, is a field like any other. A
    line that starts with a day or a quantity is an entry whatever it says.
    """
    rows: dict[str, list[_Row]] = {}
    entries: dict[str, list[tuple[int, int]]] = {}
    once: Counter[str] = Counter()
    for doc_name, doc in docs.items():
        lines = doc.text.split("\n")
        names = [_row_names(line) for line in lines]
        found, dated = [], []
        start = 0
        for n, line in enumerate(lines):
            end = start + len(line)
            if names[n] and _ENTRY.match(line):
                dated.append((start, end))
            elif names[n] and (_near(names, n, -1) or _near(names, n, 1)):
                found.append((n, names[n], start, end))
            start = end + 1
        rows[doc_name], entries[doc_name] = found, dated
        once.update(name for name, times in Counter(n for row in names for n in row).items() if times == 1)
    # With one or two documents there is no telling, so only known names stay
    steady = {name for name, n in once.items() if len(docs) > 2 and 5 * n >= 4 * len(docs)}
    return {doc_name: entries[doc_name] + _passing(found, steady) for doc_name, found in rows.items()}


def _passing(rows: list[_Row], steady: set[str]) -> list[tuple[int, int]]:
    """Which rows of one document are passing entries of a list.

    Where most rows standing together come and go, so does the rest of the list,
    even a row that happens to turn up everywhere.
    """
    blocks: list[list[_Row]] = []
    for row in rows:
        if blocks and blocks[-1][-1][0] == row[0] - 1:
            blocks[-1].append(row)
        else:
            blocks.append([row])
    found = []
    for block in blocks:
        stays = [any(name in steady for name in names) for _, names, _, _ in block]
        listed = 2 * stays.count(False) > len(block)
        found += [
            (start, end)
            for (_, names, start, end), stay in zip(block, stays)
            if all(_known(name) is None for name in names) and (listed or not stay)
        ]
    return found


def _near(names: list[tuple[str, ...]], n: int, step: int) -> bool:
    """Whether another row is next to this one, or one blank line away."""
    for i in (n + step, n + 2 * step):
        if 0 <= i < len(names) and names[i]:
            return True
    return False


# -- Suggesting ----------------------------------------------------------------


class _Found(NamedTuple):
    """A field that one layout's documents offer."""

    label: str
    known: int | None
    kind: str
    patterns: list[dict[str, Any]]
    spots: Spots


def _in_layout(docs: Mapping[str, Doc], taken: list[Spots]) -> list[_Found]:
    """The fields that documents of one layout share."""
    seen: dict[str, list[Example]] = {}
    names: dict[str, Counter[str]] = {}
    for name, doc in docs.items():
        here = set()
        for label, value, at in _pairs(doc.text):
            key = re.sub(r"\W+", " ", label.lower()).strip()
            if key in here:
                continue  # a label that repeats on a page means different things
            here.add(key)
            seen.setdefault(key, []).append(Example(name, value, at))
            names.setdefault(key, Counter())[label] += 1

    enough = max(1, len(docs) // 2)
    items = _items(docs)
    out: list[_Found] = []

    def offer(label: str, kind: str, patterns: list[dict[str, Any]], known: int | None) -> None:
        spots = _where(patterns, kind, docs)
        if len(spots) < enough or any(_same(spots, t) for t in taken):
            return
        in_rows = sum(any(a <= at < b for a, b in items[name]) for name, at in spots)
        if 2 * in_rows > len(spots):
            return
        taken.append(spots)
        out.append(_Found(label, known, kind, patterns, spots))

    for key, examples in seen.items():
        if len(examples) < enough:
            continue
        # The odd one out should not decide how a value is matched
        kind = Counter(detect_type(e.value) for e in examples).most_common(1)[0][0]
        usable = [e for e in examples if detect_type(e.value) == kind]
        kind, patterns = learn_patterns(usable[:4], docs, kind)
        if patterns:
            label = names[key].most_common(1)[0][0]
            # The first way by words, and by column if there is one
            words = [p for p in patterns if p["type"] != "column"][:1]
            offer(label, kind, [p for p in patterns if p in words or p["type"] == "column"], _known(label))

    # Wordings from the list that run straight into their value: "Total due $5"
    for rank, entry in enumerate(KNOWN_FIELDS):
        forms = ["code"] if entry.value_type == "text" else [entry.value_type]
        if entry.value_type == "text" and re.search(r"name|address|company|landlord|tenant", entry.label.lower()):
            continue  # too free-form to guess at without a colon or a column
        words_of = "|".join(re.escape(w).replace(r"\ ", r"\s+") for w in entry.wordings)
        for form in forms:
            pattern = rf"(?<!\w)(?:{words_of}){GAP}{value_pattern(form)}"
            offer(entry.label, entry.value_type, [{"type": "label", "pattern": pattern}], rank)
    return out


def suggest(fields: list[dict[str, Any]], docs: Mapping[str, Doc]) -> list[dict[str, Any]]:
    """Fields the user could add with one click.

    Each layout is looked at by itself. What two layouts call the same, or what
    the list of known fields says is the same, becomes one field.

    Args:
        fields: The project's fields, so they are not suggested again.
        docs: The project's documents.

    Returns:
        New fields, most useful first. Each has ``found`` (documents it finds a
        value in), ``of`` (documents tried) and ``samples``.
    """
    layouts: dict[str | None, dict[str, Doc]] = {}
    for name, doc in docs.items():
        layouts.setdefault(doc.layout, {})[name] = doc
    largest = sorted(layouts.items(), key=lambda item: -len(item[1]))[:LAYOUTS]

    labels = {f["label"].lower() for f in fields}
    known = {rank for f in fields if (rank := _known(f["label"])) is not None}
    joined: dict[object, list[tuple[str | None, _Found]]] = {}
    tried = 0
    for layout, members in largest:
        sample = dict(list(members.items())[:SAMPLE])
        tried += len(sample)
        taken = [_taken(f, sample) for f in fields]
        for found in _in_layout(sample, taken):
            if found.label.lower() in labels or found.known in known:
                continue
            name = found.label.lower() if found.known is None else KNOWN_FIELDS[found.known].label
            # A rate and an amount of the same name are two things, but one company
            # may number its invoices 1042 and another INV-1042
            coded = found.known is not None and KNOWN_FIELDS[found.known].value_type == "text"
            alike = "text" if coded else "money"
            key = (name, alike if found.kind == "number" else found.kind)
            parts = joined.setdefault(key, [])
            if all(there != layout for there, _ in parts):
                parts.append((layout, found))

    out: list[tuple[tuple[float, ...], dict[str, Any]]] = []
    for parts in joined.values():
        first = parts[0][1]
        written = {part.label.lower() for _, part in parts}
        label = first.label if len(written) == 1 or first.known is None else KNOWN_FIELDS[first.known].label
        if label.lower() in labels:
            continue
        labels.add(label.lower())
        kinds = Counter(part.kind for _, part in parts)
        kind = "text" if "text" in kinds else kinds.most_common(1)[0][0]
        values = [" ".join(v.split()) for _, part in parts for v in part.spots.values()]
        field = new_field(label, kind)
        field["regex_patterns"] = [{**p, "layout": layout} for layout, part in parts for p in part.patterns]
        field["found"], field["of"] = len(values), tried
        field["samples"] = list(dict.fromkeys(values))[:3]
        steady = len(field["samples"]) > 1 or tried == 1
        out.append(((first.known is None, -len(values), not steady, first.known or 0), field))

    out.sort(key=lambda item: item[0])
    return [field for _, field in out[:LIMIT]]


def _same(a: Spots, b: Spots) -> bool:
    """Whether two fields land on the same places often enough to be one field."""
    return 2 * len(a.keys() & b.keys()) >= min(len(a), len(b)) > 0


def _where(patterns: list[dict[str, Any]], kind: str, docs: Mapping[str, Doc]) -> Spots:
    """Where patterns land: the value at each filename and position."""
    field = {**new_field("Trial", kind), "regex_patterns": patterns}
    return _taken(field, {name: replace(doc, layout=None) for name, doc in docs.items()})


def _taken(field: dict[str, Any], docs: Mapping[str, Doc]) -> Spots:
    """The places a field's values are at."""
    cells = ((name, read_cell(field, doc)) for name, doc in docs.items())
    return {(name, c["start"]): c["value"] for name, c in cells if c["start"] is not None}
