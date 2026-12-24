"""Changing a project's fields."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping
from typing import Any

from core import columns
from core.documents import Doc
from core.errors import NikkoParseError, NotFoundError
from core.migrate import value_type as known_type
from core.patterns import SAMPLE, Example, check_pattern, hits, learn, locate, misses
from core.storage import Project, clean_name
from core.values import detect_type

Field = dict[str, Any]

# Room for a few patterns in each of many layouts
MAX_PATTERNS = 200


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


def clean_patterns(patterns: object) -> list[dict[str, Any]]:
    """Check patterns that came from outside.

    Raises:
        NikkoParseError: One of them cannot be used.
    """
    if not isinstance(patterns, list) or len(patterns) > MAX_PATTERNS:
        raise NikkoParseError("Patterns have to be a short list.")
    out = []
    for p in patterns:
        if not isinstance(p, dict):
            raise NikkoParseError("Each pattern needs a type and a pattern.")
        kind = p.get("type")
        kind = kind if isinstance(kind, str) and re.fullmatch(r"\w{1,20}", kind) else "custom"
        layout = p.get("layout")
        if layout is not None and not (isinstance(layout, str) and re.fullmatch(r"l\d{1,6}", layout)):
            raise NikkoParseError("That is not a layout.")
        clean: dict[str, Any] = {"type": kind, "pattern": check_pattern(p.get("pattern")), "layout": layout}
        if kind == "column":
            if p.get("edge") not in ("left", "right", "under"):
                raise NikkoParseError("A column rule needs a left, right or under edge.")
            clean["edge"] = p["edge"]
            clean["at"], clean["from"] = _points(p.get("at")), _points(p.get("from"))
        out.append(clean)
    return out


def _points(value: object) -> float:
    """A distance on a page, from outside."""
    if type(value) not in (int, float) or not -20000 < value < 20000:  # type: ignore[operator]
        raise NikkoParseError("A column rule needs its place on the page.")
    return float(value)  # type: ignore[arg-type]


def restore_field(data: object) -> Field:
    """Rebuild a field the user has just deleted, checking every part of it."""
    if not isinstance(data, dict):
        raise NikkoParseError("That is not a field.")
    field = new_field(str(data.get("label") or ""), str(data.get("value_type") or "text"))
    field_id = str(data.get("field_id") or "")
    field["field_id"] = field_id if re.fullmatch(r"[\w-]{1,80}", field_id) else ""
    field["regex_patterns"] = clean_patterns(data.get("regex_patterns") or [])
    examples, manual = data.get("examples") or [], data.get("manual_values") or {}
    checked = data.get("checked") or {}
    try:
        for e in examples:
            add_example(field, str(e["file"]), str(e["value"]), e.get("position"))
        field["manual_values"] = {str(k): str(v) for k, v in manual.items()}
        field["checked"] = {str(k): str(v) for k, v in checked.items()}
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


def teach(field: Field, docs: Mapping[str, Doc], layouts: Iterable[str | None] | None = None) -> None:
    """Work out the field's patterns again after its examples changed.

    Each layout learns from its own examples and documents. Only that layout's
    learned patterns are replaced, and they are kept if nothing new comes out.

    Args:
        field: The field to teach.
        docs: The project's documents.
        layouts: Those to teach. All that have an example, if not given.
    """
    examples: dict[str | None, list[Example]] = {}
    for e in field["examples"]:
        if e["file"] in docs:
            examples.setdefault(docs[e["file"]].layout, []).append(Example(e["file"], e["value"], e.get("position")))
    for layout in examples if layouts is None else list(layouts):
        if layout in examples:
            _learn_layout(field, layout, examples[layout], docs)
    if field["value_type"] is None:
        field["value_type"] = detect_type(field["examples"][-1]["value"] if field["examples"] else "")


def _learn_layout(field: Field, layout: str | None, examples: list[Example], docs: Mapping[str, Doc]) -> None:
    here = {name: d for name, d in docs.items() if d.layout == layout}
    field["value_type"], learned = learn_patterns(examples, here, field["value_type"])
    if learned:
        kept = [p for p in field["regex_patterns"] if p.get("layout") != layout or p["type"] == "custom"]
        field["regex_patterns"] = kept + [{**p, "layout": layout} for p in learned]


def learn_patterns(
    examples: list[Example], docs: Mapping[str, Doc], given: str | None
) -> tuple[str, list[dict[str, Any]]]:
    """Work out patterns, by words and by column, from examples of one layout.

    Args:
        examples: Values picked in some of the documents.
        docs: The documents of the layout.
        given: The type of value, or None to work it out.

    Returns:
        The value type and the patterns, the better supported first.
    """
    texts = {name: d.text for name, d in docs.items()}
    kind, learned = learn(examples, texts, given)
    if not learned and given:
        learned = learn(examples, texts)[1]  # this layout may write it another way
    return kind, _with_column(learned, examples, docs, kind)


def _with_column(
    learned: list[dict[str, str]], examples: list[Example], docs: Mapping[str, Doc], kind: str
) -> list[dict[str, Any]]:
    """Add column rules to the word patterns, ahead of them if they get as many examples right.

    One rule is enough unless the examples stand in different places, as where
    two arrangements of the same words were taken for one layout.
    """
    placed = [(e, docs[e.file], at) for e in examples if (at := locate(e, docs[e.file].text)) is not None]

    sample = list(docs.values())[:SAMPLE]

    def right(rule: dict[str, Any]) -> set[int]:
        """Which examples a rule gets right."""
        answers = ((n, e, columns.find(rule, doc.page, kind)[0]) for n, (e, doc, _) in enumerate(placed))
        return {n for n, e, found in answers if found and found[0].value == " ".join(e.value.split())}

    rules = [r for e, doc, at in placed for r in columns.rules_for(doc.page, e.value, at, kind)]
    # Those that get no example right are dropped; ties go to what finds something in more documents
    useful = [(hit, sum(1 for d in sample if columns.find(r, d.page, kind)[0]), r) for r in rules if (hit := right(r))]
    chosen: list[dict[str, Any]] = []
    covered: set[int] = set()
    while useful:
        hit, _, best = max(useful, key=lambda one: (len(one[0] - covered), one[1]))
        if not hit - covered:
            break
        chosen.append(best)
        covered |= hit
    if not chosen:
        return list(learned)
    if len(covered) == len(placed):
        # The words are a second opinion, so those that mislead in an example are left out
        learned = [p for p in learned if not any(misses(p, e, doc.text) for e, doc, _ in placed)]
    by_words = sum(1 for e, doc, _ in placed if hits(learned, e, doc.text))
    return [*chosen, *learned] if len(covered) >= by_words else [*learned, *chosen]
