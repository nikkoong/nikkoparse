"""Layouts: renaming, merging and moving documents between them."""

from __future__ import annotations

from flask import Blueprint, Response, jsonify

from api.common import body, text
from core import arrange
from core.storage import editing

layouts_bp = Blueprint("layouts", __name__)


@layouts_bp.patch("/projects/<project_id>/layouts/<layout_id>")
def rename_layout(project_id: str, layout_id: str) -> Response:
    """Change a layout's name."""
    name = text(body(), "name")
    with editing(project_id) as project:
        layout = arrange.rename(project, layout_id, name)
    return jsonify(layout)


@layouts_bp.post("/projects/<project_id>/layouts/<layout_id>/merge")
def merge_layouts(project_id: str, layout_id: str) -> Response:
    """Join one layout into another."""
    into = text(body(), "into")
    with editing(project_id) as project:
        arrange.merge(project_id, project, layout_id, into)
    return jsonify(project["layouts"])


@layouts_bp.patch("/projects/<project_id>/files/<path:filename>/layout")
def move_file(project_id: str, filename: str) -> Response:
    """Move a document to another layout, or to a new one."""
    target = text(body(), "layout")
    with editing(project_id) as project:
        entry = arrange.move(project_id, project, filename, target)
    return jsonify(entry)
