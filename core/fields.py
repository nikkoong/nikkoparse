"""Changing a project's fields."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping
from typing import Any

from core.errors import NikkoParseError, NotFoundError
from core.migrate import value_type as known_type
from core.patterns import check_pattern, merge
from core.storage import Project, clean_name

Field = dict[str, Any]


def new_field(label: str, value_type: str = "text") -> Field:
    """An empty field. Its id is set when it joins a project."""
    return {
        "field_id": "",
        "label": clean_name(label)[:80],
        "value_type": known_type(value_type),
        "regex_patterns": [],
        "examples": [],
        "manual_values": {},
        "checked": {},
    }


def find_field(project: Project, field_id: str) -> Field:
    """A field by its id."""
    for field in project["schema"]:
        if field["field_id"] == field_id:
            return field
    raise NotFoundError("That field does not exist.")


def insert_field(project: Project, field: Field, index: int | None = None) -> Field:
    """Add a field to a project, giving it an id nothing else has."""
    plain = unicodedata.normalize("NFKD", field["label"]).encode("ascii", "ignore").decode().lower()
    base = field["field_id"] or re.sub(r"[^a-z0-9]+", "_", plain).strip("_")[:50] or "field"
    used = {f["field_id"] for f in project["schema"]}
    field_id, n = base, 2
    while field_id in used:
        field_id, n = f"{base}_{n}", n + 1
    field["field_id"] = field_id
    fields = project["schema"]
    fields.insert(len(fields) if index is None else max(0, min(index, len(fields))), field)
    return field


def clean_patterns(patterns: object) -> list[dict[str, str]]:
    """Check patterns that came from outside.

    Raises:
        NikkoParseError: One of them cannot be used.
    """
    if not isinstance(patterns, list) or len(patterns) > 10:
        raise NikkoParseError("Patterns have to be a short list.")
    out = []
    for p in patterns:
        if not isinstance(p, dict):
            raise NikkoParseError("Each pattern needs a type and a pattern.")
        kind = p.get("type")
        kind = kind if isinstance(kind, str) and re.fullmatch(r"\w{1,20}", kind) else "custom"
        out.append({"type": kind, "pattern": check_pattern(p.get("pattern"))})
    return out


def restore_field(data: object) -> Field:
    """Rebuild a field the user has just deleted, checking every part of it."""
    if not isinstance(data, dict):
        raise NikkoParseError("That is not a field.")
    field = new_field(str(data.get("label") or ""), str(data.get("value_type") or "text"))
    field_id = str(data.get("field_id") or "")
    field["field_id"] = field_id if re.fullmatch(r"[\w-]{1,80}", field_id) else ""
    field["regex_patterns"] = clean_patterns(data.get("regex_patterns") or [])
    examples, manual = data.get("examples") or [], data.get("manual_values") or {}
    try:
        for e in examples:
            add_example(field, str(e["file"]), str(e["value"]), e.get("position"))
        field["manual_values"] = {str(k): str(v) for k, v in manual.items()}
    except (TypeError, KeyError, AttributeError) as e:
        raise NikkoParseError("That is not a field.") from e
    return field


def add_example(field: Field, filename: str, value: str, position: object) -> None:
    """Record the value someone picked in a document, replacing any earlier pick there."""
    value = value.strip()
    if not value or len(value) > 500:
        raise NikkoParseError("Pick a value of up to 500 characters.")
    field["examples"] = [e for e in field["examples"] if e["file"] != filename]
    field["examples"].append(
        {"file": filename, "value": value, "position": position if isinstance(position, int) else None}
    )
    field["manual_values"].pop(filename, None)


def teach(field: Field, texts: Mapping[str, str]) -> None:
    """Work out the field's patterns again after its examples changed."""
    if field["examples"]:
        merge(field, texts)
