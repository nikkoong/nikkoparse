"""Filling in the table: one value per field and document."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from typing import Any

from core import columns
from core.documents import Doc, all_docs
from core.errors import PatternError
from core.patterns import Example, Match, find_all, locate
from core.storage import Project

MAX_CHOICES = 8
MAX_GUESSES = 4
# Below this, a word read by OCR is worth a look
SURE = 0.91


def patterns_for(field: dict[str, Any], layout: str | None) -> list[dict[str, Any]]:
    """The patterns that apply to documents of one layout, in the order to try them.

    Patterns with no layout were written by hand or come from an older version.
    Those from an older version serve only while the layout has none of its own.
    Patterns of other layouts never apply.
    """
    shared = [p for p in field["regex_patterns"] if not p.get("layout")]
    own = [p for p in field["regex_patterns"] if layout and p.get("layout") == layout]
    return [p for p in shared if p["type"] == "custom"] + own if own else shared


def read_cell(field: dict[str, Any], doc: Doc) -> dict[str, Any]:
    """Find a field's value in one document.

    What the user typed wins, then the value they picked in this very document,
    then the first pattern of its layout that finds anything.

    Returns:
        ``value`` and ``status`` (typed, picked, found or missing), ``start`` and
        ``end`` of the value in the text if it is there, and ``choices``: the
        different values the pattern found, when there was more than one.
        ``why`` says what makes a value doubtful, and ``unsure`` is then set.
        ``checked`` is set while the value is the one the user confirmed, and
        ``attention`` when the cell is still waiting for them. ``guesses`` are
        places to offer when the layout has no patterns yet.
    """
    cell: dict[str, Any] = {
        "value": None, "status": "missing", "start": None, "end": None, "choices": [], "why": None, "guesses": [],
    }  # fmt: skip
    patterns = patterns_for(field, doc.layout)
    matches = _find(cell, patterns, field["value_type"], doc)
    if matches and doc.page.confidence(cell["start"], cell["end"]) < SURE:
        cell["why"] = cell["why"] or "scan"

    picked = [e for e in field["examples"] if e["file"] == doc.name]
    typed = field["manual_values"].get(doc.name)
    if typed is not None:
        _set(cell, typed, "typed", doc.text, None)
    elif picked:
        _set(cell, picked[-1]["value"], "picked", doc.text, picked[-1].get("position"))
    elif not matches and not patterns:
        cell["guesses"] = _guesses(field, doc)
    if cell["value"]:
        # Scans leave wide gaps inside values
        cell["value"] = " ".join(cell["value"].split())
    confirmed = field.get("checked", {}).get(doc.name)
    cell["unsure"] = cell["why"] is not None
    cell["checked"] = confirmed is not None and confirmed == (cell["value"] or "")
    cell["attention"] = (
        not cell["checked"]
        and cell["status"] in ("found", "missing")
        and (cell["value"] is None or cell["unsure"] or "error" in cell)
    )
    return cell


def _find(cell: dict[str, Any], patterns: list[dict[str, Any]], kind: str, doc: Doc) -> list[Match]:
    """Fill a cell from the patterns: by the words around the value, and by its column.

    The two are a second opinion on each other. Where they disagree, the one
    listed first is taken, which is the one the examples supported better.
    """
    words: list[Match] = []
    fallback = False
    column: list[Match] = []
    named = column_first = False
    for n, pattern in enumerate(patterns):
        if pattern["type"] == "column":
            if not column:
                column, here = columns.find(pattern, doc.page, kind)
                named = named or here
                column_first = bool(column) and not words
        elif not words:
            try:
                words = find_all(pattern["pattern"], doc.text)
            except PatternError as e:
                cell["error"] = str(e)
                continue
            earlier = any(p["type"] != "column" for p in patterns[:n])
            fallback = bool(words) and earlier and pattern["type"] != "custom"
    matches = column if column and (column_first or not words) else words
    if not matches:
        return []
    first = matches[0]
    cell.update(value=first.value, status="found", start=first.start, end=first.end)
    choices = _distinct(matches)
    if column and words:
        if _distinct(column)[0] != _distinct(words)[0]:
            cell.update(choices=_distinct([column[0], words[0]]), why="disagree")
            if not column_first:
                cell["choices"].reverse()
            return matches
        # Both ways agree, which settles which of several matches by words is meant.
        # A row that is there twice by its column too stays open.
        choices = _distinct(column)
    if len(choices) > 1:
        cell.update(choices=choices[:MAX_CHOICES], why="several")
    elif column and words:
        return matches
    elif words and named:
        cell["why"] = "disagree"  # its row is there, with nothing in the column
    elif words and fallback:
        cell["why"] = "fallback"
    return matches


def _distinct(matches: list[Match]) -> list[str]:
    return list(dict.fromkeys(" ".join(m.value.split()) for m in matches))


def _guesses(field: dict[str, Any], doc: Doc) -> list[dict[str, Any]]:
    """What the patterns of other layouts would find here."""
    found: dict[str, int] = {}
    for pattern in field["regex_patterns"]:
        if pattern["type"] == "column":
            matches = columns.find(pattern, doc.page, field["value_type"])[0]
        else:
            try:
                matches = find_all(pattern["pattern"], doc.text)
            except PatternError:
                continue
        for m in matches[:1]:
            found.setdefault(" ".join(m.value.split()), m.start)
    return [{"value": value, "start": start} for value, start in list(found.items())[:MAX_GUESSES]]


def _set(cell: dict[str, Any], value: str, status: str, text: str, position: int | None) -> None:
    if value != cell["value"] or position not in (None, cell["start"]):
        at = locate(Example("", value, position), text) if value else None
        cell.update(start=at, end=None if at is None else at + len(value))
    cell.update(value=value, status=status, why=None)


def read_table(project_id: str, project: Project) -> list[dict[str, Any]]:
    """Every readable document as a row of cells, keyed by field id."""
    return [
        {
            "filename": name,
            "layout": doc.layout,
            "cells": {f["field_id"]: read_cell(f, doc) for f in project["schema"]},
        }
        for name, doc in all_docs(project_id, project).items()
    ]


def read_results(project_id: str, project: Project) -> dict[str, Any]:
    """The table, its layouts, and what is left to check."""
    rows = read_table(project_id, project)
    counts = Counter(f["layout"] for f in project["files"] if f["parsed"])
    return {
        "fields": project["schema"],
        "layouts": [{**one, "count": counts[one["id"]]} for one in project["layouts"]],
        "rows": rows,
        "gaps": find_gaps(project["schema"], rows),
    }


def find_gaps(fields: list[dict[str, Any]], rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The cells still waiting for the user, in the order best dealt with.

    First one entry for each field and layout with no patterns, as one answer
    there fills ``count`` cells; then doubtful values; then other missing ones.
    """
    new: dict[tuple[str, str | None], dict[str, Any]] = {}
    unsure, missing = [], []
    for row in rows:
        for field in fields:
            field_id, filename = field["field_id"], row["filename"]
            cell = row["cells"][field_id]
            if not cell["attention"]:
                continue
            entry = {"field_id": field_id, "filename": filename}
            if cell["value"] is None and not patterns_for(field, row["layout"]):
                gap = new.setdefault((field_id, row["layout"]), {**entry, "reason": "layout", "count": 0})
                gap["count"] += 1
            elif cell["unsure"]:
                unsure.append({**entry, "reason": "unsure"})
            else:
                missing.append({**entry, "reason": "missing"})
    return sorted(new.values(), key=lambda gap: -gap["count"]) + unsure + missing


def try_field(field: dict[str, Any], docs: Mapping[str, Doc]) -> list[dict[str, Any]]:
    """What a field would find, without saving anything."""
    return [{"filename": name, **read_cell(field, doc)} for name, doc in docs.items()]
