"""Documents."""

from __future__ import annotations

from flask import Blueprint, Response, jsonify, request

from core import documents, geometry, storage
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


@files_bp.get("/projects/<project_id>/files/<path:filename>/pages")
def get_pages(project_id: str, filename: str) -> Response:
    """The size of every page, and where on them each word of the text is.

    A word is [start, end, page, x0, y0, x1, y1, group]: offsets in the text,
    the page from 1, its box in points from the top left, and the number shared
    by words that are taken together.
    """
    entry = documents.find_file(storage.load_project(project_id), filename)
    raw = documents.document_raw(project_id, filename)
    sizes = geometry.page_sizes(raw)
    words = geometry.read_words(raw)
    return jsonify({
        "pages": [{"number": n, "width": w, "height": h} for n, (w, h) in enumerate(sizes, 1)],
        "has_images": bool(entry["has_pdf"] and words and all(w and h for w, h in sizes)),
        "words": [
            [w.start, w.end, w.page, *(round(v, 2) for v in (w.x0, w.y0, w.x1, w.y1)), w.group] for w in words
        ],
    })


@files_bp.get("/projects/<project_id>/files/<path:filename>/pages/<int:n>")
def get_page(project_id: str, filename: str, n: int) -> Response:
    """A picture of one page."""
    return Response(documents.page_picture(project_id, filename, n), mimetype="image/png")


@files_bp.delete("/projects/<project_id>/files/<path:filename>")
def remove_file(project_id: str, filename: str) -> Response:
    """Take a document out of a project."""
    documents.remove_document(project_id, filename)
    return jsonify({})
