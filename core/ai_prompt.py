"""Asking an AI assistant for patterns, by copy and paste.

Nothing here contacts anyone. The app builds a prompt for the user to copy, which
does contain text from their documents, and reads the reply they paste back.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

import regex as re

from core.errors import NikkoParseError
from core.fields import Field, clean_patterns, new_field

MAX_DOCUMENTS = 3
MAX_CHARS = 6000

_PROMPT = """Write regular expressions that pull values out of the documents below.

Reply with JSON only, in this form:
{{"fields": [{{"label": "Account Number", "value_type": "text", "pattern": "Account Number:\\\\s*([\\\\w-]+)"}}]}}

Rules:
- Python syntax. Case is ignored, and ^ and $ match at line ends.
- The first capture group is the value, and the first match in a document is used.
- Anchor each pattern to the wording around the value, not to the value itself, so
  that it works in similar documents.
- The same pattern has to work in every document below.
- value_type is one of text, money, number, percent, date, date_range.
{wanted}
{documents}"""


def build_prompt(fields: list[Field], texts: Mapping[str, str]) -> str:
    """The text to paste into an AI assistant."""
    wanted = "- Choose the fields that would be most useful in a spreadsheet.\n"
    if fields:
        lines = []
        for f in fields:
            seen = "; ".join(f'"{e["value"]}" in {e["file"]}' for e in f["examples"][:3])
            lines.append(f"- {f['label']} ({f['value_type']})" + (f", for example {seen}" if seen else ""))
        wanted = "\nThe fields:\n" + "\n".join(lines) + "\n"
    documents = "\n".join(
        f"--- {name} ---\n{_shorten(text)}\n" for name, text in list(texts.items())[:MAX_DOCUMENTS]
    )
    return _PROMPT.format(wanted=wanted, documents=documents)


def _shorten(text: str) -> str:
    text = re.sub(r"\n{3,}", "\n\n", re.sub(r"[^\S\n]{12,}", " " * 12, text)).strip()
    if len(text) <= MAX_CHARS:
        return text
    return f"{text[: MAX_CHARS * 2 // 3]}\n[...]\n{text[-MAX_CHARS // 3 :]}"


def read_reply(reply: str) -> list[Field]:
    """Fields from an assistant's reply.

    Raises:
        NikkoParseError: It has none that can be used.
    """
    start, end = reply.find("{"), reply.rfind("}")
    if 0 <= reply.find("[") < start or start < 0:
        start, end = reply.find("["), reply.rfind("]")
    try:
        data: Any = json.loads(reply[start : end + 1])
    except ValueError as e:
        raise NikkoParseError(
            "That is not valid JSON. Copy the assistant's whole reply and paste it again."
        ) from e
    if isinstance(data, dict):
        data = data.get("fields") or data.get("schema")
    if not isinstance(data, list) or not data:
        raise NikkoParseError("There are no fields in that reply.")

    fields = []
    for item in data[:100]:
        if not isinstance(item, dict) or not item.get("label"):
            raise NikkoParseError("Every field needs a label.")
        field = new_field(str(item["label"]), str(item.get("value_type") or "text"))
        patterns = item.get("regex_patterns") or [{"pattern": item.get("pattern") or item.get("regex")}]
        try:
            field["regex_patterns"] = [{**p, "type": "custom"} for p in clean_patterns(patterns)]
        except NikkoParseError as e:
            raise NikkoParseError(f"{field['label']}: {e}") from e
        fields.append(field)
    return fields
