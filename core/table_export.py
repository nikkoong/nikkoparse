"""The table as a file for a spreadsheet."""

from __future__ import annotations

import csv
import io
import json
from typing import Any

from core.storage import Project
from core.values import day_first, tidy


def build_rows(project: Project, table: list[dict[str, Any]], tidied: bool) -> list[list[str]]:
    """A heading row, then one row per document.

    Args:
        project: The project, for its fields.
        table: Rows from ``read_table``.
        tidied: Write 1234.50 for "$1,234.50" and 2026-01-14 for "January 14, 2026".
    """
    fields = project["schema"]
    columns = []
    for field in fields:
        values = [row["cells"][field["field_id"]]["value"] or "" for row in table]
        if tidied:
            order = day_first(values) if field["value_type"] == "date" else None
            values = [tidy(v, field["value_type"], order) if v else "" for v in values]
        columns.append(values)
    heading = ["Document", *(f["label"] for f in fields)]
    return [heading] + [[row["filename"], *(c[i] for c in columns)] for i, row in enumerate(table)]


def _harmless(value: str) -> str:
    """Stop a spreadsheet from running text that came out of a document as a formula."""
    if value[:1] in ("=", "@", "\t", "\r") or (value[:1] in ("+", "-") and not _numeric(value)):
        return "'" + value
    return value


def _numeric(value: str) -> bool:
    return not any(c.isalpha() or c in "=!|(" for c in value)


def to_delimited(rows: list[list[str]], delimiter: str) -> str:
    """CSV or TSV text."""
    out = io.StringIO()
    writer = csv.writer(out, delimiter=delimiter, lineterminator="\r\n" if delimiter == "," else "\n")
    writer.writerows([_harmless(" ".join(v.split())) for v in row] for row in rows)
    return out.getvalue()


def to_json(rows: list[list[str]]) -> str:
    """A list of objects, one per document."""
    heading, *body = rows
    keys: list[str] = []
    for name in heading:
        key, n = name, 2
        while key in keys:
            key, n = f"{name} {n}", n + 1
        keys.append(key)
    return json.dumps([dict(zip(keys, row)) for row in body], indent=2, ensure_ascii=False)
