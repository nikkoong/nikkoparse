"""Fields: adding, teaching, editing and suggesting them."""

from __future__ import annotations

from flask import Blueprint, Response, jsonify

from api.common import body, text
from core import ai_prompt
from core.documents import all_texts, find_file
from core.errors import NikkoParseError
from core.extractor import try_field
from core.fields import (
    add_example,
    clean_patterns,
    find_field,
    insert_field,
    new_field,
    restore_field,
    teach,
)
from core.migrate import VALUE_TYPES
from core.patterns import Example, label_for
from core.storage import clean_name, editing, load_project
from core.suggester import suggest

fields_bp = Blueprint("fields", __name__)


@fields_bp.get("/projects/<project_id>/suggestions")
def get_suggestions(project_id: str) -> Response:
    """Fields the documents seem to share."""
    project = load_project(project_id)
    return jsonify(suggest(project["schema"], all_texts(project_id, project)))


@fields_bp.post("/projects/<project_id>/fields/preview")
def preview_field(project_id: str) -> Response:
    """What picking a value would find in every document. Saves nothing."""
    data = body()
    project = load_project(project_id)
    texts = all_texts(project_id, project)
    filename, value = text(data, "file"), text(data, "value")
    find_file(project, filename)
    if data.get("field_id"):
        field = find_field(project, data["field_id"])
        label = field["label"]
    else:
        field = new_field("New")
        field["value_type"] = None
        label = label_for(Example(filename, value.strip(), data.get("position")), texts.get(filename, ""))
    add_example(field, filename, value, data.get("position"))
    teach(field, texts)
    return jsonify({"label": label, "value_type": field["value_type"], "rows": try_field(field, texts)})


@fields_bp.post("/projects/<project_id>/fields")
def pick_value(project_id: str) -> Response:
    """Add a field from a value picked in a document, or teach an existing one."""
    data = body()
    with editing(project_id) as project:
        find_file(project, text(data, "file"))
        if data.get("field_id"):
            field = find_field(project, data["field_id"])
        else:
            field = new_field(text(data, "label"))
            field["value_type"] = None
        add_example(field, data["file"], text(data, "value"), data.get("position"))
        teach(field, all_texts(project_id, project))
        if not field["field_id"]:
            insert_field(project, field)
    return jsonify(field)


@fields_bp.post("/projects/<project_id>/fields/accept")
def accept_suggestions(project_id: str) -> Response:
    """Add suggested fields, or put back a deleted one at ``index``."""
    data = body()
    if not isinstance(data.get("fields"), list) or not data["fields"]:
        raise NikkoParseError("There are no fields to add.")
    added = [restore_field(f) for f in data["fields"][:100]]
    index = data.get("index")
    with editing(project_id) as project:
        for field in added:
            insert_field(project, field, index if isinstance(index, int) else None)
    return jsonify(added)


@fields_bp.patch("/projects/<project_id>/fields/<field_id>")
def update_field(project_id: str, field_id: str) -> Response:
    """Change a field's label, type, patterns or place in the table."""
    data = body()
    with editing(project_id) as project:
        field = find_field(project, field_id)
        if "label" in data:
            field["label"] = clean_name(data["label"])[:80]
        if "value_type" in data:
            if data["value_type"] not in VALUE_TYPES:
                raise NikkoParseError("That is not a type of value.")
            if data["value_type"] != field["value_type"]:
                field["value_type"] = data["value_type"]
                teach(field, all_texts(project_id, project))
        if "regex_patterns" in data:
            field["regex_patterns"] = clean_patterns(data["regex_patterns"])
        if isinstance(data.get("index"), int):
            project["schema"].remove(field)
            insert_field(project, field, data["index"])
    return jsonify(field)


@fields_bp.delete("/projects/<project_id>/fields/<field_id>")
def delete_field(project_id: str, field_id: str) -> Response:
    """Delete a field, returning it so that the deletion can be undone."""
    with editing(project_id) as project:
        field = find_field(project, field_id)
        index = project["schema"].index(field)
        project["schema"].remove(field)
    return jsonify({"field": field, "index": index})


@fields_bp.post("/projects/<project_id>/patterns/try")
def try_patterns(project_id: str) -> Response:
    """What some patterns find in every document. Saves nothing."""
    field = new_field("Trial")
    field["regex_patterns"] = clean_patterns(body().get("regex_patterns"))
    return jsonify(try_field(field, all_texts(project_id, load_project(project_id))))


@fields_bp.get("/projects/<project_id>/ai-prompt")
def get_ai_prompt(project_id: str) -> Response:
    """A prompt to copy into an AI assistant. It contains document text."""
    project = load_project(project_id)
    texts = all_texts(project_id, project)
    if not texts:
        raise NikkoParseError("Add a document first.")
    return jsonify({"prompt": ai_prompt.build_prompt(project["schema"], texts)})


@fields_bp.post("/projects/<project_id>/ai-reply")
def read_ai_reply(project_id: str) -> Response:
    """Take in an assistant's reply. Fields that exist get the new patterns."""
    fields = ai_prompt.read_reply(text(body(), "reply"))
    updated = 0
    with editing(project_id) as project:
        by_label = {f["label"].casefold(): f for f in project["schema"]}
        for field in fields:
            existing = by_label.get(field["label"].casefold())
            if existing:
                existing["regex_patterns"] = field["regex_patterns"]
                updated += 1
            else:
                insert_field(project, field)
    return jsonify({"added": len(fields) - updated, "updated": updated})
