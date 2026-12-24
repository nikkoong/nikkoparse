"""Documents."""

from __future__ import annotations

from flask import Blueprint, Response, jsonify, request

from core import documents, storage
from core.errors import NikkoParseError

files_bp = Blueprint("files", __name__)


@files_bp.post("/projects/<project_id>/files")
def add_files(project_id: str) -> Response:
    """Read uploaded PDFs into a project, and say how each one went."""
    uploads = [f for f in request.files.getlist("files") if f.filename]
    if not uploads:
        raise NikkoParseError("Choose a PDF to add.")
    password = request.form.get("password") or None
    return jsonify(
        [documents.add_document(project_id, f.filename or "", f.stream, password) for f in uploads]
    )


@files_bp.get("/projects/<project_id>/files/<path:filename>/text")
def get_file_text(project_id: str, filename: str) -> Response:
    """The text of one document."""
    documents.find_file(storage.load_project(project_id), filename)
    return jsonify({"filename": filename, "text": documents.document_text(project_id, filename)})


@files_bp.get("/projects/<project_id>/files/<path:filename>/pages/<int:n>")
def get_page(project_id: str, filename: str, n: int) -> Response:
    """A picture of one page."""
    return Response(documents.page_picture(project_id, filename, n), mimetype="image/png")


@files_bp.delete("/projects/<project_id>/files/<path:filename>")
def remove_file(project_id: str, filename: str) -> Response:
    """Take a document out of a project."""
    documents.remove_document(project_id, filename)
    return jsonify({})
