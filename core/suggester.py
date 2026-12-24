"""Suggesting fields: labelled values that the project's documents share."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from typing import Any

import regex as re

from core.fields import new_field
from core.known_fields import KNOWN_FIELDS
from core.patterns import GAP, Example, find_all, is_record, learn
from core.values import detect_type, value_pattern

SAMPLE = 12
LIMIT = 24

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
                # Without a colon, only something that looks like data counts
                if colon or detect_type(value) != "text" or re.fullmatch(r"(?=\S*\d)[\w/#*-]{4,}", value):
                    pairs.append((part.rstrip(" :.#"), value, where))
    return [(label, value, at) for label, value, at in pairs if _LABEL.fullmatch(label) and len(value) <= 80]


def _known(label: str) -> int | None:
    """Where a label stands in the list of known fields, most useful first."""
    text = " ".join(re.sub(r"[^\w#&/ -]", " ", label.lower()).split())
    for rank, known in enumerate(KNOWN_FIELDS):
        if text in known.wordings or text == known.label.lower():
            return rank
    return None


def suggest(fields: list[dict[str, Any]], texts: Mapping[str, str]) -> list[dict[str, Any]]:
    """Fields the user could add with one click.

    Args:
        fields: The project's fields, so they are not suggested again.
        texts: The project's documents.

    Returns:
        New fields, most useful first. Each has ``found`` (documents it finds a
        value in), ``of`` (documents tried) and ``samples``.
    """
    sample = dict(list(texts.items())[:SAMPLE])
    if not sample:
        return []

    seen: dict[str, list[Example]] = {}
    names: dict[str, Counter[str]] = {}
    for name, text in sample.items():
        here = set()
        for label, value, at in _pairs(text):
            key = re.sub(r"\W+", " ", label.lower()).strip()
            if key in here:
                continue  # a label that repeats on a page means different things
            here.add(key)
            seen.setdefault(key, []).append(Example(name, value, at))
            names.setdefault(key, Counter())[label] += 1

    taken = [_where(f["regex_patterns"], sample) for f in fields]
    taken += [_picked(f["examples"]) for f in fields]
    labels = {f["label"].lower() for f in fields}
    enough = max(1, len(sample) // 2)
    out: list[tuple[tuple[float, ...], dict[str, Any]]] = []

    def offer(label: str, kind: str, patterns: list[dict[str, str]], known: int | None) -> None:
        where = _where(patterns, sample)
        found = [" ".join(v.split()) for v in where.values()]
        if len(found) < enough or label.lower() in labels or any(_same(where, t) for t in taken):
            return
        taken.append(where)
        labels.add(label.lower())
        field = {**new_field(label, kind), "regex_patterns": patterns}
        field["found"], field["of"] = len(found), len(sample)
        field["samples"] = list(dict.fromkeys(found))[:3]
        steady = len(field["samples"]) > 1 or len(sample) == 1
        out.append(((known is None, -len(found), not steady, known or 0), field))

    for key, examples in seen.items():
        if len(examples) < enough:
            continue
        # The odd one out should not decide how a value is matched
        kinds = Counter(detect_type(e.value) for e in examples)
        kind = kinds.most_common(1)[0][0]
        usable = [e for e in examples if detect_type(e.value) == kind]
        kind, patterns = learn(usable[:4], sample, kind)
        if patterns:
            label = names[key].most_common(1)[0][0]
            known = _known(label)
            offer(label, kind, patterns[:1], known)

    # Wordings from the list that run straight into their value: "Total due $5"
    for rank, entry in enumerate(KNOWN_FIELDS):
        forms = ["code"] if entry.value_type == "text" else [entry.value_type]
        if entry.value_type == "text" and re.search(r"name|address|company|landlord|tenant", entry.label.lower()):
            continue  # too free-form to guess at without a colon or a column
        words = "|".join(re.escape(w).replace(r"\ ", r"\s+") for w in entry.wordings)
        for form in forms:
            pattern = rf"(?<!\w)(?:{words}){GAP}{value_pattern(form)}"
            offer(entry.label, entry.value_type, [{"type": "label", "pattern": pattern}], rank)

    out.sort(key=lambda item: item[0])
    return [field for _, field in out[:LIMIT]]


def _same(a: Spots, b: Spots) -> bool:
    """Whether two fields land on the same places often enough to be one field."""
    return 2 * len(a.keys() & b.keys()) >= min(len(a), len(b)) > 0


def _where(patterns: list[dict[str, str]], texts: Mapping[str, str]) -> Spots:
    """Where patterns land: the value at each filename and position."""
    spots = {}
    for name, text in texts.items():
        for p in patterns:
            if found := find_all(p["pattern"], text):
                spots[name, found[0].start] = found[0].value
                break
    return spots


def _picked(examples: list[dict[str, Any]]) -> Spots:
    return {(e["file"], e.get("position") or 0): e["value"] for e in examples}
