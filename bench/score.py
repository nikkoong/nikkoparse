"""Reading the made-up documents through ``core`` and counting what comes out right."""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from bench import engine
from bench.documents import DocSet, Spot, find_value
from core import liteparse

OUTCOMES = ("right", "missing", "wrong_flagged", "wrong_unflagged")
PER_LAYOUT = ("redesign", "mixed_vendors", "twins")


def read_sets(sets: list[DocSet], work: Path) -> dict[str, dict[str, engine.Doc]]:
    """Every PDF as LiteParse reads it, parsed once and then taken from the cache."""
    cache = work / "parsed"
    cache.mkdir(parents=True, exist_ok=True)
    version = str(liteparse.version()).encode()

    def parse(path: Path) -> dict[str, Any]:
        stored = cache / f"{hashlib.sha256(version + path.read_bytes()).hexdigest()}.json"
        if stored.exists():
            return json.loads(stored.read_text(encoding="utf-8"))
        # LiteParse writes its output beside the PDF, so give it a copy
        copy = stored.with_suffix(".pdf")
        copy.write_bytes(path.read_bytes())
        data = engine.parse(copy)
        copy.with_suffix(".json").replace(stored)
        copy.unlink()
        return data

    with ThreadPoolExecutor(3) as pool:
        raws = {
            s.name: {d.name: pool.submit(parse, d.path) for d in s.documents}
            for s in sets
        }
        docs = {
            s.name: {d.name: engine.Doc(d.name, raws[s.name][d.name].result(), d.layout) for d in s.documents}
            for s in sets
        }
    for of_one_set in docs.values():
        engine.arrange(of_one_set)
    return docs


def click(doc: engine.Doc, spot: Spot) -> tuple[str, int] | None:
    """What a person clicking a spot would pick: the text there and its position.

    Returns:
        None if the value cannot be found in the text, as after bad OCR.
    """
    found = find_value(spot.value, doc.text)
    word = engine.word_at(doc, spot.page, spot.x, spot.y)
    if word:
        for m in found:
            if m.start() < word[1] and m.end() > word[0]:
                return m.group(), m.start()

    # Without positions: the line of text most like the line it was drawn on
    drawn = set(spot.line.split())
    lines: dict[int, list[Any]] = {}
    for m in found:
        lines.setdefault(doc.text.rfind("\n", 0, m.start()) + 1, []).append(m)

    def likeness(start: int) -> float:
        words = set(doc.text[start:].partition("\n")[0].split())
        return len(words & drawn) / len(words | drawn)

    if not lines:
        return None
    matches = lines[max(lines, key=likeness)]
    if spot.nth >= len(matches):
        return None
    return matches[spot.nth].group(), matches[spot.nth].start()


def _tidy(value: str) -> str:
    return " ".join(value.split())


def _judge(cell: engine.Cell, truth: Spot | None) -> str:
    want = None if truth is None else _tidy(truth.value)
    got = None if cell.value is None else _tidy(cell.value)
    if got == want:
        return "right"
    if got is None:
        return "missing"
    return "wrong_flagged" if cell.flagged else "wrong_unflagged"


def _starts(docset: DocSet, per_layout: bool) -> list[list[str]]:
    """Which documents to pick in, one list for each try."""
    if not per_layout:
        return [[d.name] for d in docset.documents]
    groups: dict[str, list[str]] = {}
    for d in docset.documents:
        groups.setdefault(d.layout, []).append(d.name)
    rounds = max(len(names) for names in groups.values())
    return [[names[i % len(names)] for names in groups.values()] for i in range(rounds)]


def score_fields(docset: DocSet, docs: dict[str, engine.Doc], per_layout: bool) -> dict[str, Any]:
    """Pick each field once, or once in each layout, and check every other document.

    Returns:
        Counts over all cells: each outcome, ``needless`` for right values that
        were flagged, ``unpickable`` for picks that could not be made, and the
        same outcomes for each field under ``fields``.
    """
    total: Counter[str] = Counter()
    by_field: dict[str, Counter[str]] = {}
    for key in docset.fields:
        counts = by_field[key] = Counter()
        for names in _starts(docset, per_layout):
            picks = []
            for d in docset.documents:
                if d.name in names and key in d.fields:
                    picked = click(docs[d.name], d.fields[key])
                    if picked:
                        picks.append((d.name, *picked))
                    else:
                        counts["unpickable"] += 1
            if not picks:
                continue
            field = engine.learn(key, picks, docs)
            chosen = {name for name, _, _ in picks}
            for d in docset.documents:
                if d.name in chosen:
                    continue
                cell = engine.read(field, docs[d.name])
                outcome = _judge(cell, d.fields.get(key))
                counts[outcome] += 1
                counts["needless"] += outcome == "right" and cell.flagged
        total.update(counts)
    return {
        "cells": sum(total[o] for o in OUTCOMES),
        **{k: total[k] for k in (*OUTCOMES, "needless", "unpickable")},
        "fields": {k: dict(v) for k, v in by_field.items()},
    }


def _in_row(doc: engine.Doc, position: int, rows: list[list[str]]) -> bool:
    """Whether a position is on a line that is a row of a table."""
    start = doc.text.rfind("\n", 0, position) + 1
    line = "".join(doc.text[start:].partition("\n")[0].split())
    return any(all("".join(cell.split()) in line for cell in row) for row in rows)


def score_suggestions(docset: DocSet, docs: dict[str, engine.Doc]) -> dict[str, Any]:
    """How many offered fields are wanted ones, and how many are rows of a table."""
    spots = {
        key: {d.name: click(docs[d.name], d.fields[key]) for d in docset.documents if key in d.fields}
        for key in docset.fields
    }
    offered = engine.suggestions(docs)
    true_fields: set[str] = set()
    matching = table_rows = 0
    for field in offered:
        cells = {d.name: engine.read(field, docs[d.name]) for d in docset.documents}
        # The same words at the same place in at least three documents in four
        same = [
            key
            for key, wanted in spots.items()
            if wanted
            and 4
            * sum(
                1
                for name, pick in wanted.items()
                if pick
                and cells[name].value == _tidy(pick[0])
                and cells[name].start == pick[1]
            )
            >= 3 * len(wanted)
        ]
        true_fields.update(same)
        matching += bool(same)
        found = [(d, cells[d.name].start) for d in docset.documents if cells[d.name].start is not None]
        in_rows = sum(_in_row(docs[d.name], at, d.rows) for d, at in found if at is not None)
        table_rows += 2 * in_rows > len(found)
    return {
        "offered": len(offered),
        "matching": matching,
        "true_fields": len(true_fields),
        "of_fields": len(docset.fields),
        "table_rows": table_rows,
        "labels": [f["label"] for f in offered],
    }


def score_layouts(sets: list[DocSet], docs: dict[str, dict[str, engine.Doc]]) -> dict[str, Any] | None:
    """Group all the documents of the given sets together and compare with the truth."""
    together = {f"{s.name}/{d.name}": docs[s.name][d.name] for s in sets for d in s.documents}
    groups = engine.group(together)
    if groups is None:
        return None
    truths: dict[str, set[str]] = {}
    found: dict[str, set[str]] = {}
    for name, doc in together.items():
        truths.setdefault(groups[name], set()).add(doc.layout)
        found.setdefault(doc.layout, set()).add(groups[name])
    return {
        "documents": len(together),
        "true_layouts": len(found),
        "groups": len(truths),
        "mixed_groups": sum(len(t) > 1 for t in truths.values()),
        "split_layouts": sorted(layout for layout, g in found.items() if len(g) > 1),
    }


def score_set(docset: DocSet, docs: dict[str, engine.Doc], per_layout: bool) -> dict[str, Any]:
    """Everything measured on one set."""
    result = {"one_pick": score_fields(docset, docs, False), "suggestions": score_suggestions(docset, docs)}
    if per_layout and docset.name in PER_LAYOUT:
        result["per_layout"] = score_fields(docset, docs, True)
    return result
