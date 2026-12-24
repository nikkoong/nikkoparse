"""Filling in the table: one value per field and document."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from core.documents import all_texts
from core.errors import PatternError
from core.patterns import Example, find_all, locate
from core.storage import Project

MAX_CHOICES = 8


def read_cell(field: dict[str, Any], filename: str, text: str) -> dict[str, Any]:
    """Find a field's value in one document.

    What the user typed wins, then the value they picked in this very document,
    then the first pattern that finds anything.

    Returns:
        ``value`` and ``status`` (typed, picked, found or missing), ``start`` and
        ``end`` of the value in the text if it is there, and ``choices``: the
        different values the pattern found, when there was more than one.
        ``unsure`` is set when the value deserves a look: there were choices, or
        only a second-best pattern found anything.
    """
    cell: dict[str, Any] = {"value": None, "status": "missing", "start": None, "end": None, "choices": [], "unsure": False}

    matches = []
    fallback = False
    for n, pattern in enumerate(field["regex_patterns"]):
        try:
            matches = find_all(pattern["pattern"], text)
        except PatternError as e:
            cell["error"] = str(e)
            continue
        if matches:
            fallback = n > 0 and pattern["type"] != "custom"
            break
    if matches:
        first = matches[0]
        cell.update(value=first.value, status="found", start=first.start, end=first.end)
        choices = list(dict.fromkeys(" ".join(m.value.split()) for m in matches))
        cell["choices"] = choices[:MAX_CHOICES] if len(choices) > 1 else []
        cell["unsure"] = fallback or len(choices) > 1

    picked = [e for e in field["examples"] if e["file"] == filename]
    typed = field["manual_values"].get(filename)
    if typed is not None:
        _set(cell, typed, "typed", text, None)
    elif picked:
        _set(cell, picked[-1]["value"], "picked", text, picked[-1].get("position"))
    if cell["value"]:
        # Scans leave wide gaps inside values
        cell["value"] = " ".join(cell["value"].split())
    return cell


def _set(cell: dict[str, Any], value: str, status: str, text: str, position: int | None) -> None:
    if value != cell["value"] or position not in (None, cell["start"]):
        at = locate(Example("", value, position), text) if value else None
        cell.update(start=at, end=None if at is None else at + len(value))
    cell.update(value=value, status=status, unsure=False)


def read_table(project_id: str, project: Project) -> list[dict[str, Any]]:
    """Every readable document as a row of cells, keyed by field id."""
    texts = all_texts(project_id, project)
    return [
        {"filename": name, "cells": {f["field_id"]: read_cell(f, name, text) for f in project["schema"]}}
        for name, text in texts.items()
    ]


def try_field(field: dict[str, Any], texts: Mapping[str, str]) -> list[dict[str, Any]]:
    """What a field would find, without saving anything."""
    return [{"filename": name, **read_cell(field, name, text)} for name, text in texts.items()]
