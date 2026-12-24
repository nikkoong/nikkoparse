"""The documents in a project: reading PDFs in, and their text back out."""

from __future__ import annotations

import logging
import re
import tempfile
from functools import lru_cache
from pathlib import Path
from typing import IO, Any

from core import liteparse
from core.errors import NikkoParseError, NotFoundError
from core.storage import Project, editing, load_project, now, project_dir, read_json, write_json

logger = logging.getLogger(__name__)


def clean_filename(name: str) -> str:
    """The last part of an uploaded file's name, safe to use on disk.

    Raises:
        NikkoParseError: It is not a PDF.
    """
    base = re.split(r"[/\\]", name)[-1]
    base = re.sub(r"[\x00-\x1f\x7f:*?\"<>|]", "_", base).strip().lstrip(".")
    stem, dot, extension = base.rpartition(".")
    if not dot or not stem.strip() or extension.lower() != "pdf":
        raise NikkoParseError(f"{base or 'That file'} is not a PDF.")
    return f"{stem.strip()[:150]}.{extension}"


def raw_path(folder: Path, filename: str) -> Path:
    """Where the text of a document is stored."""
    return folder / "raw" / f"{filename.rsplit('.', 1)[0]}.json"


def _same(a: str, b: str) -> bool:
    """Names that would share a file, on disks that ignore upper and lower case."""
    return a.casefold() == b.casefold()


def add_document(project_id: str, name: str, stream: IO[bytes], password: str | None = None) -> dict[str, Any]:
    """Read one PDF into a project.

    A document that is already there is left alone, unless reading it failed the
    last time.

    Returns:
        The file's entry, with ``skipped`` set if it was already there.
    """
    filename = clean_filename(name)
    folder = project_dir(project_id)
    for f in load_project(project_id)["files"]:
        if _same(f["filename"], filename) and f["parsed"]:
            return {**f, "skipped": True}

    entry: dict[str, Any] = {"filename": filename, "parsed": False, "added_at": now(), "error": None}
    with tempfile.TemporaryDirectory(prefix="nikkoparse-") as temp:
        pdf = Path(temp) / "document.pdf"
        with pdf.open("wb") as out:
            while chunk := stream.read(1 << 20):
                out.write(chunk)
        try:
            data = liteparse.parse_pdf(pdf, password)
            entry["parsed"] = True
        except liteparse.ParseError as e:
            entry["error"] = str(e)

    with editing(project_id) as project:
        if entry["parsed"]:
            write_json(raw_path(folder, filename), data)
        project["files"] = [f for f in project["files"] if not _same(f["filename"], filename)]
        project["files"].append(entry)
        project["files"].sort(key=lambda f: _natural(f["filename"]))
    return entry


def _natural(name: str) -> list[tuple[int, str]]:
    """Sort key that puts page2 before page10."""
    return [(int(p), "") if p.isdigit() else (-1, p.casefold()) for p in re.split(r"(\d+)", name) if p]


def remove_document(project_id: str, filename: str) -> None:
    """Take a document, and everything learned from it, out of a project."""
    with editing(project_id) as project:
        find_file(project, filename)
        project["files"] = [f for f in project["files"] if f["filename"] != filename]
        for field in project["schema"]:
            field["manual_values"].pop(filename, None)
            field["examples"] = [e for e in field["examples"] if e["file"] != filename]
        raw_path(project_dir(project_id), filename).unlink(missing_ok=True)


def find_file(project: Project, filename: str) -> dict[str, Any]:
    """A document's entry in its project."""
    for f in project["files"]:
        if f["filename"] == filename:
            return f
    raise NotFoundError(f"{filename} is not in this project.")


def document_text(project_id: str, filename: str) -> str:
    """The text of a document, laid out as it was on the page."""
    path = raw_path(project_dir(project_id), filename)
    try:
        modified = path.stat().st_mtime_ns
    except FileNotFoundError as e:
        raise NotFoundError(f"The text of {filename} is missing. Remove it and add the PDF again.") from e
    return _read_text(path, modified)


@lru_cache(maxsize=256)
def _read_text(path: Path, _modified: int) -> str:
    return liteparse.text_of(read_json(path))


def all_texts(project_id: str, project: Project) -> dict[str, str]:
    """The text of every document that was read, by filename."""
    texts = {}
    for f in project["files"]:
        if not f["parsed"]:
            continue
        try:
            texts[f["filename"]] = document_text(project_id, f["filename"])
        except NikkoParseError:
            logger.warning("No text for %s", f["filename"])
            texts[f["filename"]] = ""
    return texts
