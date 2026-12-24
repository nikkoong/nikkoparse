"""The documents in a project: reading PDFs in, and what is kept of them."""

from __future__ import annotations

import hashlib
import logging
import re
import shutil
import tempfile
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from dataclasses import field as attribute
from functools import cached_property, lru_cache, partial
from pathlib import Path
from typing import IO, Any, NamedTuple

from core import columns, geometry, layouts, liteparse
from core.errors import NikkoParseError, NotFoundError
from core.storage import (
    Project,
    copy_file,
    editing,
    load_project,
    lock,
    now,
    project_dir,
    read_json,
    write_bytes,
    write_json,
)

logger = logging.getLogger(__name__)

# The most pages drawn for a PDF that needs a password
PAGE_LIMIT = 50

Entry = dict[str, Any]


@dataclass(frozen=True)
class Doc:
    """A readable document, as the engine sees it."""

    name: str
    text: str
    layout: str | None = None
    load: Callable[[], columns.Page] | None = attribute(default=None, repr=False, compare=False)

    @cached_property
    def page(self) -> columns.Page:
        """Where the text is on the page, read when first needed. Empty if not recorded."""
        return self.load() if self.load else columns.Page([], self.text)


class _Upload(NamedTuple):
    """An uploaded PDF, after reading it."""

    pdf: Path
    sha256: str
    data: dict[str, Any] | None  # None if it could not be read
    error: str | None
    locked: bool  # it needed the password, so the PDF itself is not kept
    pages: dict[int, bytes]  # pictures of a locked PDF


def clean_filename(name: str) -> str:
    """The last part of an uploaded file's name, safe to use on disk.

    Raises:
        NikkoParseError: It is not a PDF.
    """
    base = re.split(r"[/\\]", name)[-1].encode("utf-8", "replace").decode("utf-8")
    base = re.sub(r"[\x00-\x1f\x7f:*?\"<>|]", "_", base).strip()
    base = re.sub(r"^[\s.]+", "", base)
    stem, dot, extension = base.rpartition(".")
    if not dot or not stem.strip() or extension.lower() != "pdf":
        raise NikkoParseError(f"{base or 'That file'} is not a PDF.")
    stem = stem.strip()[:150]
    while len(stem.encode("utf-8")) > 180:  # disks limit the length in bytes
        stem = stem[:-1]
    return f"{stem}.{extension}"


def _stem(filename: str) -> str:
    """The name that a document's files are stored under, which cannot lead elsewhere."""
    stem = filename.rsplit(".", 1)[0]
    if stem in ("", ".", "..") or "/" in stem or "\0" in stem:
        raise NotFoundError(f"{filename} is not a usable file name.")
    return stem


def raw_path(folder: Path, filename: str) -> Path:
    """Where the text of a document is stored."""
    return folder / "raw" / f"{_stem(filename)}.json"


def _pdf_path(folder: Path, filename: str) -> Path:
    return folder / "pdfs" / f"{_stem(filename)}.pdf"


def _pages_dir(folder: Path, filename: str) -> Path:
    return folder / "pages" / _stem(filename)


def _key(name: str) -> str:
    """Equal for names that would share a file on disks that ignore case or accent encoding."""
    return unicodedata.normalize("NFD", unicodedata.normalize("NFD", name).casefold())


def add_document(project_id: str, name: str, stream: IO[bytes], password: str | None = None) -> Entry:
    """Read one PDF into a project.

    Documents are told apart by their contents. A different document with a
    name that is taken is kept under a numbered name.

    Returns:
        The file's entry, with ``outcome``: added, renamed, duplicate,
        completed (an entry gained its hash or its copy of the PDF) or failed.
        A duplicate also has ``same_as``, the file that is already there.
    """
    filename = clean_filename(name)
    folder = project_dir(project_id)
    with tempfile.TemporaryDirectory(prefix="nikkoparse-") as temp:
        pdf = Path(temp) / "document.pdf"
        digest = _save(stream, pdf)

        # Reading can take minutes, so skip it when there is nothing to gain
        project = load_project(project_id)
        there = _parsed_with(project, digest)
        if there and (not project["keep_pdfs"] or _has_copy(folder, there)):
            return _duplicate(there)

        upload = _read(pdf, digest, password, project["keep_pdfs"])
        with editing(project_id) as project:
            result = _file_away(project_id, project, filename, upload)
            _place(project_id, project)
            if result["parsed"]:
                result["layout"] = find_file(project, result["filename"])["layout"]
            return result


def _place(project_id: str, project: Project) -> None:
    """Give documents without a layout one. Called inside ``editing``."""
    if all(f["layout"] or not f["parsed"] for f in project["files"]):
        return
    texts = {}
    for f in project["files"]:
        if f["parsed"] and (text := _stored_text(project_id, f)) is not None:
            texts[f["filename"]] = text
    layouts.assign(project["files"], project["layouts"], texts)


def drop_empty_layouts(project: Project) -> None:
    """Forget layouts that no document has, and what was learned for them.

    When no document is left at all, what was learned is kept for whatever
    comes next. Called inside ``editing``.
    """
    used = {f["layout"] for f in project["files"] if f["layout"]}
    gone = {one["id"] for one in project["layouts"]} - used
    project["layouts"] = [one for one in project["layouts"] if one["id"] in used]
    for schema_field in project["schema"]:
        kept = []
        for p in schema_field["regex_patterns"]:
            if p.get("layout") not in gone:
                kept.append(p)
            elif not used:
                kept.append({**p, "layout": None})
        schema_field["regex_patterns"] = kept


def _save(stream: IO[bytes], path: Path) -> str:
    """Write an upload to a file, and return the hash of its contents."""
    digest = hashlib.sha256()
    with path.open("wb") as out:
        while chunk := stream.read(1 << 20):
            digest.update(chunk)
            out.write(chunk)
    return digest.hexdigest()


def _read(pdf: Path, digest: str, password: str | None, keep: bool) -> _Upload:
    """Read a PDF, trying without the password first to learn whether it is needed."""
    locked = False
    try:
        try:
            data = liteparse.parse_pdf(pdf)
        except liteparse.ParseError:
            if not password:
                raise
            data = liteparse.parse_pdf(pdf, password)
            locked = True
    except liteparse.ParseError as e:
        return _Upload(pdf, digest, None, str(e), False, {})

    pages: dict[int, bytes] = {}
    if locked and keep:
        numbers = [p.get("page", n) for n, p in enumerate(data.get("pages") or [{}], 1)]
        try:
            pages = liteparse.page_images(pdf, min(max(numbers), PAGE_LIMIT), password)
        except liteparse.ParseError as e:
            logger.warning("The pages of a PDF could not be drawn: %s", e)
    return _Upload(pdf, digest, data, None, locked, pages)


def _parsed_with(project: Project, digest: str) -> Entry | None:
    return next((f for f in project["files"] if f["parsed"] and f["sha256"] == digest), None)


def _duplicate(there: Entry) -> Entry:
    return {**there, "outcome": "duplicate", "same_as": there["filename"]}


def _file_away(project_id: str, project: Project, filename: str, upload: _Upload) -> Entry:
    """Decide what an upload is to a project, and store it. Called inside ``editing``."""
    folder = project_dir(project_id)
    there = _parsed_with(project, upload.sha256)
    namesakes = [f for f in project["files"] if _key(f["filename"]) == _key(filename)]
    # A failed attempt at these same contents, perhaps under a numbered name
    attempt = next((f for f in project["files"] if not f["parsed"] and f["sha256"] == upload.sha256), None)
    # A file from an older version, which has no hash, is known by its name and text
    unhashed = None
    if there is None and upload.data is not None:
        text = liteparse.text_of(upload.data)
        unhashed = next(
            (f for f in namesakes if f["parsed"] and f["sha256"] is None and _stored_text(project_id, f) == text),
            None,
        )

    result: Entry
    if there:
        if upload.data is not None and project["keep_pdfs"] and not _has_copy(folder, there):
            there["has_pdf"] = _keep_copy(folder, there["filename"], upload)
            result = {**there, "outcome": "completed"} if there["has_pdf"] else _duplicate(there)
        else:
            result = _duplicate(there)
    elif unhashed:
        write_json(raw_path(folder, unhashed["filename"]), upload.data)
        unhashed["sha256"] = upload.sha256
        if project["keep_pdfs"]:
            unhashed["has_pdf"] = _keep_copy(folder, unhashed["filename"], upload)
        result = {**unhashed, "outcome": "completed"}
    else:
        name = filename
        if any(f["parsed"] for f in namesakes):
            name = attempt["filename"] if attempt else _free_name(project, filename)
        entry: Entry = {
            "filename": name,
            "parsed": upload.data is not None,
            "added_at": now(),
            "error": upload.error,
            "sha256": upload.sha256,
            "layout": None,
            "layout_by_hand": False,
            "has_pdf": False,
        }
        _delete_files(folder, name)  # anything left behind by an interrupted change
        if upload.data is not None:
            write_json(raw_path(folder, name), upload.data)
            if project["keep_pdfs"]:
                entry["has_pdf"] = _keep_copy(folder, name, upload)
        # A failed entry gives way to a new attempt under its name
        project["files"] = [f for f in project["files"] if f["parsed"] or _key(f["filename"]) != _key(name)]
        project["files"].append(entry)
        outcome = "failed" if upload.data is None else "added" if name == filename else "renamed"
        result = {**entry, "outcome": outcome}

    # Failed attempts at contents that are now accounted for
    project["files"] = [
        f for f in project["files"]
        if f["parsed"] or f["sha256"] != upload.sha256 or f["filename"] == result["filename"]
    ]
    project["files"].sort(key=lambda f: _natural(f["filename"]))
    return result


def _free_name(project: Project, filename: str) -> str:
    """``statement (2).pdf``, or the next number that no file has."""
    stem, _, extension = filename.rpartition(".")
    taken = {_key(f["filename"]) for f in project["files"]}
    n = 2
    while _key(name := f"{stem} ({n}).{extension}") in taken:
        n += 1
    return name


def _stored_text(project_id: str, entry: Entry) -> str | None:
    try:
        return document_text(project_id, entry["filename"])
    except NikkoParseError:
        return None


def _has_copy(folder: Path, entry: Entry) -> bool:
    """Whether the page pictures of a document can still be made."""
    name = entry["filename"]
    return entry["has_pdf"] and (_pdf_path(folder, name).is_file() or _pages_dir(folder, name).is_dir())


def _keep_copy(folder: Path, filename: str, upload: _Upload) -> bool:
    """Store the PDF, or for a locked one the pictures of its pages. True if anything was."""
    if not upload.locked:
        copy_file(upload.pdf, _pdf_path(folder, filename))
        return True
    for number, png in upload.pages.items():
        write_bytes(_pages_dir(folder, filename) / f"{number}.png", png)
    return bool(upload.pages)


def _delete_files(folder: Path, filename: str) -> None:
    """Delete everything stored for a document."""
    raw_path(folder, filename).unlink(missing_ok=True)
    _pdf_path(folder, filename).unlink(missing_ok=True)
    pages = _pages_dir(folder, filename)
    if pages.is_dir():
        shutil.rmtree(pages)


def _natural(name: str) -> list[tuple[int, str]]:
    """Sort key that puts page2 before page10."""
    return [(int(p), "") if p.isdecimal() else (-1, p.casefold()) for p in re.split(r"(\d+)", name) if p]


def remove_document(project_id: str, filename: str) -> None:
    """Take a document, and everything learned from it, out of a project."""
    with lock:
        with editing(project_id) as project:
            find_file(project, filename)
            project["files"] = [f for f in project["files"] if f["filename"] != filename]
            for field in project["schema"]:
                field["manual_values"].pop(filename, None)
                field["checked"].pop(filename, None)
                field["examples"] = [e for e in field["examples"] if e["file"] != filename]
            drop_empty_layouts(project)
        # Only once the project no longer lists it. Version 1 could give two files one name on disk.
        if not any(_key(f["filename"]) == _key(filename) for f in project["files"]):
            try:
                _delete_files(project_dir(project_id), filename)
            except NotFoundError:
                logger.warning("A document had a name that no files can be stored under")


def delete_copies(project_id: str, project: Project) -> None:
    """Delete every kept PDF and page picture. Called inside ``editing``."""
    folder = project_dir(project_id)
    for name in ("pdfs", "pages"):
        if (folder / name).exists():
            shutil.rmtree(folder / name)
    for f in project["files"]:
        f["has_pdf"] = False


def page_picture(project_id: str, filename: str, page: int) -> bytes:
    """One page of a document as PNG.

    Raises:
        NotFoundError: There is no copy of the PDF, or no such page.
    """
    entry = find_file(load_project(project_id), filename)
    if entry["has_pdf"] and page >= 1:
        folder = project_dir(project_id)
        stored = _pages_dir(folder, filename) / f"{page}.png"
        if stored.is_file():
            return stored.read_bytes()
        pdf = _pdf_path(folder, filename)
        if pdf.is_file():
            try:
                return _draw_page(pdf, pdf.stat().st_mtime_ns, page)
            except liteparse.ParseError as e:
                raise NotFoundError("That page cannot be shown.") from e
    raise NotFoundError("There is no picture of that page.")


@lru_cache(maxsize=32)
def _draw_page(pdf: Path, _modified: int, page: int) -> bytes:
    return liteparse.page_image(pdf, page)


def find_file(project: Project, filename: str) -> Entry:
    """A document's entry in its project."""
    for f in project["files"]:
        if f["filename"] == filename:
            return f
    raise NotFoundError(f"{filename} is not in this project.")


def document_text(project_id: str, filename: str) -> str:
    """The text of a document, laid out as it was on the page."""
    path, modified = _stored(project_id, filename)
    return _read_text(path, modified)


def document_raw(project_id: str, filename: str) -> dict[str, Any]:
    """What LiteParse read from a document, with the positions if it recorded them."""
    path, _ = _stored(project_id, filename)
    data = read_json(path)
    return data if isinstance(data, dict) else {"text": liteparse.text_of(data)}


def _stored(project_id: str, filename: str) -> tuple[Path, int]:
    """Where a document's text is, and when it was last written."""
    path = raw_path(project_dir(project_id), filename)
    try:
        return path, path.stat().st_mtime_ns
    except FileNotFoundError as e:
        raise NotFoundError(f"The text of {filename} is missing. Remove it and add the PDF again.") from e


@lru_cache(maxsize=2000)
def _read_text(path: Path, _modified: int) -> str:
    return liteparse.text_of(read_json(path))


def all_docs(project_id: str, project: Project) -> dict[str, Doc]:
    """Every document that was read, by filename."""
    docs = {}
    for f in project["files"]:
        if not f["parsed"]:
            continue
        name = f["filename"]
        try:
            path, modified = _stored(project_id, name)
            docs[name] = Doc(name, _read_text(path, modified), f["layout"], partial(_read_page, path, modified))
        except NikkoParseError:
            logger.warning("No text for %s", name)
            docs[name] = Doc(name, "", f["layout"])
    return docs


@lru_cache(maxsize=2000)
def _read_page(path: Path, _modified: int) -> columns.Page:
    data = read_json(path)
    words = geometry.read_words(data) if isinstance(data, dict) else []
    return columns.Page(words, liteparse.text_of(data))
