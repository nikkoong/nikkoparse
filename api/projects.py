"""Projects."""

from __future__ import annotations

from pathlib import Path

from flask import Blueprint, Response, jsonify

from api.common import body, text
from core import documents, liteparse, storage
from core.errors import NikkoParseError

projects_bp = Blueprint("projects", __name__)

SAMPLES = Path(__file__).resolve().parent.parent / "samples"


@projects_bp.get("/status")
def get_status() -> Response:
    """Whether LiteParse is ready, and where data is kept."""
    folder, home = storage.data_dir(), Path.home()
    shown = f"~/{folder.relative_to(home)}" if home in folder.parents else str(folder)
    return jsonify({"liteparse": liteparse.version(), "data_dir": shown})


@projects_bp.get("/projects")
def list_projects() -> Response:
    """Every project."""
    return jsonify(storage.list_projects())


@projects_bp.post("/projects")
def create_project() -> tuple[Response, int]:
    """Make a project."""
    return jsonify(storage.create_project(text(body(), "name"))), 201


@projects_bp.post("/projects/sample")
def create_sample_project() -> tuple[Response, int]:
    """Make a project from the made-up bills in samples/."""
    if not liteparse.command():
        raise NikkoParseError("LiteParse is not installed. Run ./setup.sh, then start nikkoParse again.")
    project = storage.create_project("Sample electricity bills")
    for pdf in sorted(SAMPLES.glob("*.pdf")):
        with pdf.open("rb") as f:
            documents.add_document(project["id"], pdf.name, f)
    return jsonify(storage.load_project(project["id"])), 201


@projects_bp.get("/projects/<project_id>")
def get_project(project_id: str) -> Response:
    """One project with its files and fields."""
    return jsonify(storage.load_project(project_id))


@projects_bp.patch("/projects/<project_id>")
def change_project(project_id: str) -> Response:
    """Change a project's name, or whether it keeps PDFs. Its id, and so its address, stays.

    Turning ``keep_pdfs`` off deletes the copies and page pictures.
    """
    data = body()
    if "name" not in data and "keep_pdfs" not in data:
        raise NikkoParseError("There is nothing to change.")
    name = storage.clean_name(data["name"]) if "name" in data else None
    keep = data.get("keep_pdfs")
    if "keep_pdfs" in data and not isinstance(keep, bool):
        raise NikkoParseError("keep_pdfs has to be true or false.")
    with storage.editing(project_id) as project:
        if name:
            project["name"] = name
        if keep is not None:
            project["keep_pdfs"] = keep
            if not keep:
                documents.delete_copies(project_id, project)
    return jsonify(project)


@projects_bp.delete("/projects/<project_id>")
def delete_project(project_id: str) -> Response:
    """Delete a project for good."""
    storage.delete_project(project_id)
    return jsonify({})
