"""Bring projects saved by older versions up to date, one version at a time.

Version 1 kept a field's rules in several places: ``regex``, ``suggested_regex``
or ``regex_patterns``; one ``example_value`` or a list of ``examples``; and typed
corrections both in the field (``manual_values``) and in ``extracted/*.json``.
Version 2 keeps ``regex_patterns``, ``examples`` and ``manual_values``.

Version 3 adds layouts, identifies files by their contents, records whether a
copy of each PDF is kept, and remembers the values the user has checked.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from core import layouts, liteparse
from core.errors import UnreadableDataError

logger = logging.getLogger(__name__)

VERSION = 3
VALUE_TYPES = ("text", "money", "number", "percent", "date", "date_range")
_OLD_TYPES = {"dollar": "money", "currency": "money", "integer": "number", "float": "number"}


def value_type(name: object) -> str:
    """The current name of a value type, whatever it used to be called."""
    text = str(name or "").lower()
    text = _OLD_TYPES.get(text, text)
    return text if text in VALUE_TYPES else "text"


def version_of(project: dict[str, Any]) -> int:
    """Which version saved a project.

    Raises:
        UnreadableDataError: It is not a version that can be opened here.
    """
    version = project.get("version", 1)
    if type(version) is not int or version < 1:
        raise UnreadableDataError("This project's version number cannot be understood. Nothing has been changed.")
    if version > VERSION:
        raise UnreadableDataError(
            "This project was saved by a newer version of nikkoParse. Update nikkoParse to open it."
        )
    return version


def migrate_project(old: dict[str, Any], folder: Path) -> dict[str, Any]:
    """Convert an older project to the current version. ``old`` is not changed."""
    project = old
    if version_of(project) == 1:
        project = _from_version_1(project, folder)
    if project["version"] == 2:
        project = _from_version_2(project)
        layouts.assign(project["files"], project["layouts"], _stored_texts(project["files"], folder))
    return project


def _stored_texts(files: list[dict[str, Any]], folder: Path) -> dict[str, str]:
    """The text of each document that was read, as far as it can be had."""
    texts = {}
    for f in files:
        stem = f["filename"].rsplit(".", 1)[0]
        if not f["parsed"] or stem in ("", ".", "..") or "/" in stem:
            continue
        try:
            raw = json.loads((folder / "raw" / f"{stem}.json").read_text(encoding="utf-8"))
            texts[f["filename"]] = liteparse.text_of(raw)
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            logger.warning("A document with no readable text was not given a layout")
    return texts


def _from_version_2(old: dict[str, Any]) -> dict[str, Any]:
    new_keys = {"sha256": None, "layout": None, "layout_by_hand": False, "has_pdf": False}
    return {
        **old,
        "version": 3,
        "keep_pdfs": True,
        "layouts": [],
        "files": [{**f, **new_keys} for f in old["files"]],
        "schema": [
            {**f, "regex_patterns": [{**p, "layout": None} for p in f["regex_patterns"]], "checked": {}}
            for f in old["schema"]
        ],
    }


def _from_version_1(old: dict[str, Any], folder: Path) -> dict[str, Any]:
    files = [
        {
            "filename": f["filename"],
            "parsed": bool(f.get("parsed")) and not f.get("parse_failed"),
            "added_at": f.get("parse_date") or old.get("created_at", ""),
            "error": f.get("parse_error"),
        }
        for f in old.get("files", [])
        if f.get("filename")
    ]
    overrides = _read_overrides(folder)
    fields: list[dict[str, Any]] = []
    used: set[str] = set()
    for n, f in enumerate(old.get("schema", [])):
        field = _migrate_field(f, n, overrides)
        while field["field_id"] in used:
            field["field_id"] += "_2"
        used.add(field["field_id"])
        fields.append(field)
    return {
        "version": 2,
        "id": folder.name,
        "name": old.get("name") or folder.name,
        "created_at": old.get("created_at", ""),
        "files": files,
        "schema": fields,
    }


def _migrate_field(old: dict[str, Any], index: int, overrides: dict[str, dict[str, str]]) -> dict[str, Any]:
    field_id = str(old.get("field_id") or f"field_{index + 1}")

    patterns = [
        {"type": str(p.get("type") or "specific"), "pattern": p["pattern"]}
        for p in old.get("regex_patterns") or []
        if isinstance(p, dict) and p.get("pattern")
    ]
    single = old.get("regex") or old.get("suggested_regex")
    if single and all(p["pattern"] != single for p in patterns):
        patterns.append({"type": "specific", "pattern": single})
    # Version 1 always tried labelled patterns first and bare values last
    order = {"label_anchored": 0, "value_only": 2, "fallback": 2}
    patterns.sort(key=lambda p: order.get(p["type"], 1))

    examples = [
        {"file": e["file"], "value": str(e["value"]), "position": e.get("position")}
        for e in old.get("examples") or []
        if isinstance(e, dict) and e.get("file") and e.get("value")
    ]
    if not examples and old.get("example_value") and old.get("example_file"):
        examples = [{"file": old["example_file"], "value": str(old["example_value"]), "position": None}]

    # Selecting text used to be recorded twice, as an example and as a correction
    picked = {(e["file"], e["value"]) for e in examples}
    manual = {
        name: str(value)
        for name, value in {**overrides.get(field_id, {}), **(old.get("manual_values") or {})}.items()
        if value is not None and (name, str(value)) not in picked
    }
    return {
        "field_id": field_id,
        "label": str(old.get("label") or field_id),
        "value_type": value_type(old.get("value_type")),
        "regex_patterns": patterns,
        "examples": examples,
        "manual_values": manual,
    }


def _read_overrides(folder: Path) -> dict[str, dict[str, str]]:
    """Corrections version 1 stored next to the extracted values, by field."""
    found: dict[str, dict[str, str]] = {}
    for path in (folder / "extracted").glob("*.extracted.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            for field_id, cell in data["extracted"].items():
                if cell.get("overridden") and cell.get("override_value") is not None:
                    found.setdefault(field_id, {})[data["filename"]] = str(cell["override_value"])
        except (OSError, ValueError, KeyError, AttributeError):
            logger.warning("Skipped old results in %s", path.name)
    return found
