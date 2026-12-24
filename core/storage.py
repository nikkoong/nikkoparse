"""Projects on disk.

Each project is a folder under ``projects/`` in the data directory:

    project.json     name, files and fields
    raw/<name>.json  what LiteParse read from each PDF

The PDFs themselves are not kept.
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
from typing import Any

from core.errors import NikkoParseError, NotFoundError, UnreadableDataError
from core.migrate import migrate_project

logger = logging.getLogger(__name__)

Project = dict[str, Any]

_lock = threading.RLock()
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


def write_json(path: Path, data: Any) -> None:
    """Write a JSON file whole or not at all."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp, path)
    except BaseException:
        Path(temp).unlink(missing_ok=True)
        raise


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
        except NikkoParseError:
            logger.exception("Project %s cannot be read", project_id)
            projects.append({"id": project_id, "name": project_id, "created_at": "", "unreadable": True})
            continue
        projects.append(
            {
                "id": project_id,
                "name": project["name"],
                "created_at": project["created_at"],
                "doc_count": sum(1 for f in project["files"] if f["parsed"]),
                "field_count": len(project["schema"]),
            }
        )
    return sorted(projects, key=lambda p: p["created_at"], reverse=True)


def create_project(name: str) -> Project:
    """Make an empty project with an id based on its name."""
    name = clean_name(name)
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    base = re.sub(r"[^a-z0-9]+", "-", ascii_name.lower()).strip("-")[:60] or "project"
    with _lock:
        root = data_dir() / "projects"
        project_id, n = base, 2
        while (root / project_id).exists():
            project_id, n = f"{base}-{n}", n + 1
        project: Project = {
            "version": 2,
            "id": project_id,
            "name": name,
            "created_at": now(),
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
    """Read a project, bringing one saved by an older version up to date."""
    with _lock:
        folder = project_dir(project_id)
        project = read_json(folder / "project.json")
        if not isinstance(project, dict):
            raise UnreadableDataError(f"{folder / 'project.json'} is not a project.")
        if project.get("version") != 2:
            backup = folder / "project.v1.json"
            if not backup.exists():
                shutil.copy2(folder / "project.json", backup)
            project = migrate_project(project, folder)
            write_json(folder / "project.json", project)
        return project


@contextmanager
def editing(project_id: str) -> Iterator[Project]:
    """Load a project, let the caller change it, and save it.

    Nothing else can change a project meanwhile. If the block raises, nothing is
    saved.
    """
    with _lock:
        project = load_project(project_id)
        yield project
        write_json(project_dir(project_id) / "project.json", project)


def delete_project(project_id: str) -> None:
    """Delete a project and the text of its documents."""
    with _lock:
        shutil.rmtree(project_dir(project_id))
