"""Projects on disk.

Each project is a folder under ``projects/`` in the data directory:

    project.json          name, layouts, files and fields
    raw/<name>.json       what LiteParse read from each PDF
    pdfs/<name>.pdf       a copy of the PDF, unless the project keeps none
    pages/<name>/<n>.png  pictures of the pages, in place of a PDF with a password
    project.v<n>.json     the file as version n left it, if it was converted
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import tempfile
import threading
import unicodedata
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import IO, Any

from core.errors import NikkoParseError, NotFoundError, UnreadableDataError
from core.migrate import VERSION, migrate_project, version_of

logger = logging.getLogger(__name__)

Project = dict[str, Any]

# Held while a project or its files are changed
lock = threading.RLock()
_PROJECT_ID = re.compile(r"[\w-]{1,120}")


def data_dir() -> Path:
    """Where everything is kept. Set NIKKOPARSE_DATA to move it."""
    override = os.environ.get("NIKKOPARSE_DATA")
    return Path(override).expanduser() if override else Path.home() / "Documents" / "NikkoParse_Data"


def now() -> str:
    """The current time in UTC, as text."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def read_json(path: Path) -> Any:
    """Read a JSON file.

    Raises:
        UnreadableDataError: The file is damaged. Callers must not treat this as
            empty, or the next save would replace whatever could be rescued.
    """
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise UnreadableDataError(f"{path} could not be read. Nothing has been changed.") from e


@contextmanager
def _replacing(path: Path) -> Iterator[IO[bytes]]:
    """Write a file whole or not at all."""
    path.parent.mkdir(parents=True, exist_ok=True)
    # A short prefix, so that a long name stays within what disks allow
    handle, temp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name[:40]}.")
    try:
        with os.fdopen(handle, "wb") as f:
            yield f
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp, path)
    except BaseException:
        Path(temp).unlink(missing_ok=True)
        raise


def write_bytes(path: Path, data: bytes) -> None:
    """Write a file whole or not at all."""
    with _replacing(path) as out:
        out.write(data)


def copy_file(source: Path, path: Path) -> None:
    """Copy a file whole or not at all."""
    with source.open("rb") as f, _replacing(path) as out:
        shutil.copyfileobj(f, out)


def write_json(path: Path, data: Any) -> None:
    """Write a JSON file whole or not at all."""
    write_bytes(path, json.dumps(data, indent=2, ensure_ascii=False).encode("utf-8"))


def project_dir(project_id: str) -> Path:
    """The folder of an existing project.

    Raises:
        NotFoundError: There is no such project, or the id is not a plain name.
    """
    if not _PROJECT_ID.fullmatch(project_id):
        raise NotFoundError("That project does not exist.")
    path = data_dir() / "projects" / project_id
    if not (path / "project.json").is_file():
        raise NotFoundError("That project does not exist.")
    return path


def list_projects() -> list[Project]:
    """Every project, newest first, with its document and field counts."""
    root = data_dir() / "projects"
    projects = []
    for path in root.glob("*/project.json"):
        project_id = path.parent.name
        try:
            project = load_project(project_id)
            summary = {
                "id": project_id,
                "name": project["name"],
                "created_at": project["created_at"],
                "doc_count": sum(1 for f in project["files"] if f["parsed"]),
                "field_count": len(project["schema"]),
            }
        except (NikkoParseError, OSError, KeyError, TypeError) as e:
            logger.exception("Project %s cannot be read", project_id)
            reason = str(e) if isinstance(e, NikkoParseError) else "This project could not be read."
            summary = {"id": project_id, "name": project_id, "created_at": "", "unreadable": True, "reason": reason}
        projects.append(summary)
    return sorted(projects, key=lambda p: p["created_at"], reverse=True)


def create_project(name: str) -> Project:
    """Make an empty project with an id based on its name."""
    name = clean_name(name)
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    base = re.sub(r"[^a-z0-9]+", "-", ascii_name.lower()).strip("-")[:60] or "project"
    with lock:
        root = data_dir() / "projects"
        project_id, n = base, 2
        while (root / project_id).exists():
            project_id, n = f"{base}-{n}", n + 1
        project: Project = {
            "version": VERSION,
            "id": project_id,
            "name": name,
            "created_at": now(),
            "keep_pdfs": True,
            "layouts": [],
            "files": [],
            "schema": [],
        }
        (root / project_id / "raw").mkdir(parents=True)
        write_json(root / project_id / "project.json", project)
    return project


def clean_name(name: object) -> str:
    """Trim a name typed by the user.

    Raises:
        NikkoParseError: Nothing is left.
    """
    text = " ".join(name.split()) if isinstance(name, str) else ""
    if not text:
        raise NikkoParseError("Please give it a name.")
    return text[:120]


def load_project(project_id: str) -> Project:
    """Read a project, bringing one saved by an older version up to date.

    Raises:
        UnreadableDataError: The file is damaged or from a newer version. It is left as it is.
    """
    with lock:
        folder = project_dir(project_id)
        project = read_json(folder / "project.json")
        if not isinstance(project, dict):
            raise UnreadableDataError(f"{folder / 'project.json'} is not a project.")
        version = version_of(project)
        if version < VERSION:
            backup = folder / f"project.v{version}.json"
            if not backup.exists():
                copy_file(folder / "project.json", backup)
            try:
                project = migrate_project(project, folder)
            except (KeyError, TypeError, AttributeError, ValueError) as e:
                raise UnreadableDataError(f"{folder / 'project.json'} could not be converted.") from e
            write_json(folder / "project.json", project)
        return project


@contextmanager
def editing(project_id: str) -> Iterator[Project]:
    """Load a project, let the caller change it, and save it.

    Nothing else can change a project meanwhile. If the block raises, nothing is
    saved.
    """
    with lock:
        project = load_project(project_id)
        yield project
        write_json(project_dir(project_id) / "project.json", project)


def delete_project(project_id: str) -> None:
    """Delete a project and the text of its documents."""
    with lock:
        shutil.rmtree(project_dir(project_id))
