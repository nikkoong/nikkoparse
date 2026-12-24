"""The table: reading it, correcting it and exporting it."""

from __future__ import annotations

from urllib.parse import quote

from flask import Blueprint, Response, jsonify, request

from api.common import body, text
from core import table_export
from core.documents import all_docs, find_file
from core.errors import NikkoParseError
from core.extractor import read_cell, read_results, read_table
from core.fields import find_field
from core.storage import editing, load_project

results_bp = Blueprint("results", __name__)


@results_bp.get("/projects/<project_id>/results")
def get_results(project_id: str) -> Response:
    """Every value in every document."""
    return jsonify(read_results(project_id, load_project(project_id)))


@results_bp.put("/projects/<project_id>/results/<field_id>/<path:filename>")
def set_value(project_id: str, field_id: str, filename: str) -> Response:
    """Correct one value by typing it. Blank means the document has none."""
    value = " ".join(text(body(), "value").split())[:500]
    with editing(project_id) as project:
        find_file(project, filename)
        find_field(project, field_id)["manual_values"][filename] = value
    return jsonify({})


@results_bp.delete("/projects/<project_id>/results/<field_id>/<path:filename>")
def clear_value(project_id: str, field_id: str, filename: str) -> Response:
    """Go back to the value that was found."""
    with editing(project_id) as project:
        find_field(project, field_id)["manual_values"].pop(filename, None)
    return jsonify({})


@results_bp.put("/projects/<project_id>/checked")
def set_checked(project_id: str) -> Response:
    """Confirm, or take back, that a field's values in some documents are right.

    What is confirmed is the value as it is now, or that there is none.
    """
    data = body()
    filenames, checked = data.get("filenames"), data.get("checked")
    if not isinstance(filenames, list) or not all(isinstance(n, str) for n in filenames):
        raise NikkoParseError("filenames has to be a list of names.")
    if not isinstance(checked, bool):
        raise NikkoParseError("checked has to be true or false.")
    with editing(project_id) as project:
        field = find_field(project, text(data, "field_id"))
        docs = all_docs(project_id, project)
        for filename in filenames:
            find_file(project, filename)
            if not checked:
                field["checked"].pop(filename, None)
            elif filename in docs:
                field["checked"][filename] = read_cell(field, docs[filename])["value"] or ""
    return jsonify({})


@results_bp.get("/projects/<project_id>/export")
def export_table(project_id: str) -> Response:
    """The table as csv, tsv or json. ``tidy=1`` writes plain numbers and dates."""
    project = load_project(project_id)
    rows = table_export.build_rows(project, read_table(project_id, project), request.args.get("tidy") == "1")
    kind = request.args.get("format", "csv")
    if kind == "json":
        content, mime = table_export.to_json(rows), "application/json"
    elif kind == "tsv":
        content, mime = table_export.to_delimited(rows, "\t"), "text/tab-separated-values"
    elif kind == "csv":
        # Excel needs the mark at the start to read accents correctly
        content, mime = "\ufeff" + table_export.to_delimited(rows, ","), "text/csv"
    else:
        raise NikkoParseError("Export can be csv, tsv or json.")
    response = Response(content, mimetype=mime)
    if kind != "tsv":
        name = quote(f"{project['name']}.{kind}".replace("/", "-"))
        response.headers["Content-Disposition"] = f"attachment; filename*=UTF-8''{name}"
    return response
