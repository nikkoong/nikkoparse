"""Adding and removing documents: telling them apart, and keeping copies of the PDFs."""

from __future__ import annotations

import hashlib
import io
import threading
import unicodedata
from pathlib import Path
from typing import Any

import pytest

from core import documents, liteparse, storage
from core.errors import NotFoundError

pytestmark = pytest.mark.usefixtures("fake_liteparse")

LOCKED = "!This PDF needs a password."
PASSWORD = "open sesame"


@pytest.fixture
def project() -> str:
    return storage.create_project("Bills")["id"]


@pytest.fixture
def folder(project: str) -> Path:
    return storage.project_dir(project)


def add(project: str, name: str, text: str, password: str | None = None) -> dict[str, Any]:
    return documents.add_document(project, name, io.BytesIO(text.encode()), password)


def names(project: str) -> list[str]:
    return [f["filename"] for f in storage.load_project(project)["files"]]


def stored(folder: Path) -> list[str]:
    """Every file kept for the documents."""
    return sorted(p.relative_to(folder).as_posix() for p in folder.glob("*/**/*") if p.is_file())


def older(project: str) -> None:
    """Make the files look as if an older version had added them."""
    folder = storage.project_dir(project)
    with storage.editing(project) as data:
        documents.delete_copies(project, data)
        for f in data["files"]:
            f["sha256"] = None
    assert not (folder / "pdfs").exists()


class TestIdentity:
    def test_a_new_document(self, project: str) -> None:
        entry = add(project, "statement.pdf", "January")
        assert entry == {
            "filename": "statement.pdf", "parsed": True, "added_at": entry["added_at"], "error": None,
            "sha256": hashlib.sha256(b"January").hexdigest(), "layout": None, "layout_by_hand": False,
            "has_pdf": True, "outcome": "added",
        }
        assert "outcome" not in storage.load_project(project)["files"][0]

    def test_different_contents_with_the_same_name_are_both_kept(self, project: str) -> None:
        add(project, "statement.pdf", "January")
        second = add(project, "statement.pdf", "February")
        third = add(project, "statement.pdf", "March")
        assert (second["outcome"], second["filename"]) == ("renamed", "statement (2).pdf")
        assert third["filename"] == "statement (3).pdf"
        assert documents.document_text(project, "statement.pdf") == "January"
        assert documents.document_text(project, "statement (2).pdf") == "February"

    @pytest.mark.parametrize("name", ["statement.pdf", "copy of it.pdf"])
    def test_the_same_contents_are_not_added_again(self, project: str, name: str) -> None:
        add(project, "statement.pdf", "January")
        again = add(project, name, "January")
        assert (again["outcome"], again["same_as"], again["filename"]) == ("duplicate", "statement.pdf", "statement.pdf")
        assert names(project) == ["statement.pdf"]

    def test_a_renamed_document_added_again_is_a_duplicate(self, project: str) -> None:
        add(project, "statement.pdf", "January")
        add(project, "statement.pdf", "February")
        assert add(project, "statement.pdf", "February")["same_as"] == "statement (2).pdf"

    @pytest.mark.parametrize(
        ("first", "second"),
        [
            ("Statement.pdf", "statement.PDF"),
            (unicodedata.normalize("NFC", "Élan.pdf"), unicodedata.normalize("NFD", "élan.pdf")),
        ],
    )
    def test_names_that_would_share_a_file_are_numbered(self, project: str, first: str, second: str) -> None:
        add(project, first, "one")
        entry = add(project, second, "two")
        assert entry["outcome"] == "renamed"
        assert documents.document_text(project, first) == "one"
        assert documents.document_text(project, entry["filename"]) == "two"

    def test_a_failed_file_is_replaced_by_its_name(self, project: str) -> None:
        assert add(project, "a.pdf", "!Damaged.")["outcome"] == "failed"
        assert add(project, "A.pdf", "Repaired")["outcome"] == "added"
        assert names(project) == ["A.pdf"]

    def test_a_failure_does_not_replace_a_document(self, project: str) -> None:
        add(project, "a.pdf", "January")
        failed = add(project, "a.pdf", "!Damaged.")
        add(project, "a.pdf", "!Damaged.")
        assert (failed["filename"], failed["outcome"]) == ("a (2).pdf", "failed")
        assert names(project) == ["a (2).pdf", "a.pdf"]
        assert documents.document_text(project, "a.pdf") == "January"

    def test_a_password_retry_finds_its_numbered_entry(self, project: str) -> None:
        add(project, "a.pdf", "January")
        add(project, "a.pdf", LOCKED)
        # The page sends the file again under its own name
        entry = add(project, "a.pdf", LOCKED, PASSWORD)
        assert (entry["filename"], entry["outcome"], entry["parsed"]) == ("a (2).pdf", "renamed", True)
        assert names(project) == ["a (2).pdf", "a.pdf"]

    def test_a_failed_attempt_goes_once_the_file_is_read_under_another_name(self, project: str) -> None:
        add(project, "a.pdf", LOCKED)
        add(project, "b.pdf", LOCKED, PASSWORD)
        assert names(project) == ["b.pdf"]

    def test_odd_names(self, project: str, folder: Path) -> None:
        for n, name in enumerate(["a # ? % & 'b'.pdf", "x\ud800y.pdf", "a1\u00b22.pdf", "\u5b57" * 200 + ".pdf", ". ..pdf.pdf"]):
            entry = add(project, name, f"text {n}")
            assert entry["parsed"]
            assert documents.document_text(project, entry["filename"]) == f"text {n}"
            assert add(project, name, f"other {n}")["outcome"] == "renamed"
        assert not list(folder.glob("*.pdf"))


class TestOlderFiles:
    """Files added by an earlier version have no hash and no copy of the PDF."""

    def test_the_same_document_gets_its_hash_and_copy(self, project: str, folder: Path) -> None:
        add(project, "a.pdf", "January")
        older(project)
        entry = add(project, "a.pdf", "January")
        assert (entry["outcome"], entry["has_pdf"]) == ("completed", True)
        assert entry["sha256"] == hashlib.sha256(b"January").hexdigest()
        assert stored(folder) == ["pdfs/a.pdf", "raw/a.json"]
        assert add(project, "b.pdf", "January")["outcome"] == "duplicate"

    def test_a_different_document_is_kept_beside_it(self, project: str) -> None:
        add(project, "a.pdf", "January")
        older(project)
        assert add(project, "a.pdf", "February")["filename"] == "a (2).pdf"
        assert documents.document_text(project, "a.pdf") == "January"
        assert storage.load_project(project)["files"][1]["sha256"] is None

    def test_they_are_only_matched_by_name(self, project: str) -> None:
        add(project, "a.pdf", "January")
        older(project)
        assert add(project, "b.pdf", "January")["outcome"] == "added"

    def test_missing_text_is_not_a_match(self, project: str, folder: Path) -> None:
        add(project, "a.pdf", "January")
        older(project)
        (folder / "raw" / "a.json").unlink()
        assert add(project, "a.pdf", "January")["filename"] == "a (2).pdf"


class TestCopies:
    def test_a_locked_pdf_is_kept_as_pictures(self, project: str, folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(documents, "PAGE_LIMIT", 2)
        entry = add(project, "a.pdf", LOCKED + "\ftwo\fthree", PASSWORD)
        assert entry["has_pdf"]
        assert stored(folder) == ["pages/a/1.png", "pages/a/2.png", "raw/a.json"]
        assert documents.page_picture(project, "a.pdf", 2) == b"picture of page 2"
        with pytest.raises(NotFoundError):
            documents.page_picture(project, "a.pdf", 3)
        everything = b"".join(p.read_bytes() for p in folder.glob("**/*") if p.is_file())
        assert PASSWORD.encode() not in everything

    def test_a_password_that_was_not_needed(self, project: str, folder: Path) -> None:
        add(project, "a.pdf", "open", PASSWORD)
        assert stored(folder) == ["pdfs/a.pdf", "raw/a.json"]

    def test_pictures_that_cannot_be_drawn(self, project: str, monkeypatch: pytest.MonkeyPatch) -> None:
        def fail(*_: object) -> dict[int, bytes]:
            raise liteparse.ParseError("no")

        monkeypatch.setattr(liteparse, "page_images", fail)
        entry = add(project, "a.pdf", LOCKED, PASSWORD)
        assert (entry["parsed"], entry["has_pdf"]) == (True, False)

    def test_pages_of_a_stored_pdf(self, project: str) -> None:
        add(project, "a.pdf", "one\ftwo")
        assert documents.page_picture(project, "a.pdf", 2) == b"picture of page 2"
        for page in (0, 3):
            with pytest.raises(NotFoundError):
                documents.page_picture(project, "a.pdf", page)

    def test_nothing_is_kept_when_the_project_says_so(self, project: str, folder: Path) -> None:
        with storage.editing(project) as data:
            data["keep_pdfs"] = False
        add(project, "a.pdf", "January")
        add(project, "b.pdf", LOCKED, PASSWORD)
        assert stored(folder) == ["raw/a.json", "raw/b.json"]
        assert add(project, "a.pdf", "January")["outcome"] == "duplicate"

    @pytest.mark.parametrize(("text", "password"), [("January", None), (LOCKED, PASSWORD)])
    def test_adding_again_brings_the_copy_back(self, project: str, text: str, password: str | None) -> None:
        add(project, "a.pdf", text, password)
        with storage.editing(project) as data:
            documents.delete_copies(project, data)
        entry = add(project, "other name.pdf", text, password)
        assert (entry["outcome"], entry["filename"], entry["has_pdf"]) == ("completed", "a.pdf", True)
        assert documents.page_picture(project, "a.pdf", 1) == b"picture of page 1"
        assert add(project, "a.pdf", text, password)["outcome"] == "duplicate"

    def test_without_the_password_it_stays_as_it_was(self, project: str) -> None:
        add(project, "a.pdf", LOCKED, PASSWORD)
        with storage.editing(project) as data:
            documents.delete_copies(project, data)
        assert add(project, "a.pdf", LOCKED)["outcome"] == "duplicate"
        assert names(project) == ["a.pdf"]

    def test_removing_a_document_deletes_its_files(self, project: str, folder: Path) -> None:
        add(project, "a.pdf", "January")
        add(project, "b.pdf", LOCKED, PASSWORD)
        for name in ("a.pdf", "b.pdf"):
            documents.remove_document(project, name)
        assert stored(folder) == []
        assert not (folder / "pages" / "b").exists()


class TestInterrupted:
    def test_nothing_is_listed_if_storing_fails(self, project: str, monkeypatch: pytest.MonkeyPatch) -> None:
        def full(*_: object) -> None:
            raise OSError("No space left")

        with monkeypatch.context() as patch:
            patch.setattr(documents, "copy_file", full)
            with pytest.raises(OSError):
                add(project, "a.pdf", "January")
        assert names(project) == []
        assert add(project, "a.pdf", "February")["outcome"] == "added"

    def test_files_left_behind_are_cleared(self, project: str, folder: Path) -> None:
        """As after a crash between writing a document and listing it."""
        (folder / "pdfs").mkdir()
        (folder / "pdfs" / "a.pdf").write_text("left behind")
        (folder / "pages" / "a").mkdir(parents=True)
        (folder / "pages" / "a" / "9.png").write_text("left behind")
        add(project, "a.pdf", "January")
        assert stored(folder) == ["pdfs/a.pdf", "raw/a.json"]
        assert (folder / "pdfs" / "a.pdf").read_text() == "January"

    def test_a_copy_that_went_missing_can_be_restored(self, project: str, folder: Path) -> None:
        add(project, "a.pdf", "January")
        (folder / "pdfs" / "a.pdf").unlink()
        with pytest.raises(NotFoundError):
            documents.page_picture(project, "a.pdf", 1)
        assert add(project, "a.pdf", "January")["outcome"] == "completed"


class TestPaths:
    @pytest.mark.parametrize("name", ["...pdf", "..pdf", ".pdf", "a/../../b.pdf", "a\0.pdf"])
    def test_stored_names_cannot_leave_the_project(self, project: str, folder: Path, name: str) -> None:
        """Only a project.json changed by hand could hold these."""
        with storage.editing(project) as data:
            data["files"].append({"filename": name, "parsed": True, "sha256": None, "has_pdf": True})
        with pytest.raises(NotFoundError):
            documents.page_picture(project, name, 1)
        with pytest.raises(NotFoundError):
            documents.document_text(project, name)
        documents.remove_document(project, name)
        assert (folder / "project.json").is_file()
        assert names(project) == []

    def test_the_whole_result_can_be_read(self, project: str) -> None:
        add(project, "a.pdf", "one\ftwo")
        assert [p["text"] for p in documents.document_raw(project, "a.pdf")["pages"]] == ["one", "two"]
        with pytest.raises(NotFoundError):
            documents.document_raw(project, "b.pdf")


class TestAtOnce:
    @pytest.mark.parametrize(
        ("texts", "outcomes", "expected"),
        [
            (["January", "February"], ["added", "renamed"], ["a (2).pdf", "a.pdf"]),
            (["January", "January"], ["added", "duplicate"], ["a.pdf"]),
        ],
    )
    def test_two_uploads_of_one_name(
        self, project: str, monkeypatch: pytest.MonkeyPatch, texts: list[str], outcomes: list[str], expected: list[str]
    ) -> None:
        together = threading.Barrier(2, timeout=10)
        parse = liteparse.parse_pdf

        def wait(pdf: Path, password: str | None = None) -> dict[str, Any]:
            together.wait()  # both have looked at the project before either saves
            return parse(pdf, password)

        monkeypatch.setattr(liteparse, "parse_pdf", wait)
        results: list[dict[str, Any]] = []
        threads = [threading.Thread(target=lambda t=text: results.append(add(project, "a.pdf", t))) for text in texts]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        assert sorted(r["outcome"] for r in results) == outcomes
        assert names(project) == expected
        kept = {documents.document_text(project, name) for name in expected}
        assert kept == set(texts)
        for name in expected:
            pdf = storage.project_dir(project) / "pdfs" / name
            assert pdf.read_text() == documents.document_text(project, name)
