"""Projects on disk, including ones saved by version 1."""

from __future__ import annotations

import io
import json
from pathlib import Path
from typing import ClassVar

import pytest
from flask.testing import FlaskClient

from core import storage
from core.errors import NikkoParseError, NotFoundError, UnreadableDataError
from core.extractor import read_table


class TestProjects:
    def test_ids_are_readable_and_unique(self) -> None:
        assert storage.create_project("Gas & Electric")["id"] == "gas-electric"
        assert storage.create_project("Gas / electric")["id"] == "gas-electric-2"
        assert storage.create_project("Élan")["id"] == "elan"

    def test_a_name_without_letters_still_gets_an_id(self) -> None:
        """Version 1 gave these an empty id, and deleting one deleted every project."""
        keep = storage.create_project("Keep me")
        odd = storage.create_project("!!!")
        assert odd["id"] == "project"
        storage.delete_project(odd["id"])
        assert [p["id"] for p in storage.list_projects()] == [keep["id"]]

    @pytest.mark.parametrize("project_id", ["", ".", "..", "../data", "a/b", "missing"])
    def test_ids_cannot_leave_the_data_directory(self, project_id: str) -> None:
        storage.create_project("Something")
        with pytest.raises(NotFoundError):
            storage.delete_project(project_id)

    def test_blank_names_are_refused(self) -> None:
        with pytest.raises(NikkoParseError):
            storage.create_project("   ")


class TestSafety:
    def test_nothing_is_saved_if_a_change_fails(self) -> None:
        project_id = storage.create_project("Bills")["id"]
        with pytest.raises(RuntimeError), storage.editing(project_id) as project:
            project["name"] = "Changed"
            raise RuntimeError
        assert storage.load_project(project_id)["name"] == "Bills"

    def test_a_damaged_project_is_reported_and_kept(self, data_dir: Path) -> None:
        project_id = storage.create_project("Bills")["id"]
        path = data_dir / "projects" / project_id / "project.json"
        path.write_text('{"name": "Bil', encoding="utf-8")
        with pytest.raises(UnreadableDataError), storage.editing(project_id):
            pass
        assert path.read_text(encoding="utf-8") == '{"name": "Bil'
        assert storage.list_projects()[0]["unreadable"]


class TestVersion1:
    @pytest.fixture
    def old(self, data_dir: Path) -> Path:
        folder = data_dir / "projects" / "bills"
        (folder / "raw").mkdir(parents=True)
        (folder / "extracted").mkdir()
        old = {
            "id": "bills",
            "name": "Bills",
            "created_at": "2025-01-01T00:00:00",
            "files": [
                {"filename": "a.pdf", "parsed": True, "parse_date": "2025-01-02T00:00:00", "original_path": "/x"},
                {"filename": "b.pdf", "parsed": True},
                {"filename": "c.pdf", "parsed": False, "parse_failed": True, "parse_error": "boom"},
            ],
            "schema": [
                {
                    "field_id": "total",
                    "label": "Total",
                    "value_type": "dollar",
                    "regex": r"Total:\s*(\$[\d.]+)",
                    "example_value": "$1.00",
                    "example_file": "a.pdf",
                    "manual_values": {"a.pdf": "$1.00"},
                    "confirmed": True,
                },
                {
                    "field_id": "ref",
                    "label": "Ref",
                    "regex_patterns": [
                        {"type": "value_only", "pattern": r"(\d{4})", "priority": 1},
                        {"type": "label_anchored", "pattern": r"Ref (\d+)", "priority": 2},
                    ],
                },
            ],
        }
        (folder / "project.json").write_text(json.dumps(old), encoding="utf-8")
        (folder / "raw" / "a.json").write_text(json.dumps({"text": "2025\nTotal: $1.00\nRef 7001"}), encoding="utf-8")
        (folder / "raw" / "b.json").write_text(
            json.dumps({"pages": [{"text": "Total: $2.00"}, {"text": "Ref 7002"}]}), encoding="utf-8"
        )
        (folder / "extracted" / "b.extracted.json").write_text(
            json.dumps(
                {
                    "filename": "b.pdf",
                    "extracted": {
                        "total": {"value": "$2.00", "overridden": True, "override_value": "$2.50"},
                        "ref": {"value": "7002", "overridden": False},
                    },
                }
            ),
            encoding="utf-8",
        )
        return folder

    def test_values_and_corrections_carry_over(self, old: Path) -> None:
        project = storage.load_project("bills")
        rows = read_table("bills", project)
        cells = [{k: (c["value"], c["status"]) for k, c in r["cells"].items()} for r in rows]
        assert cells == [
            {"total": ("$1.00", "picked"), "ref": ("7001", "found")},
            {"total": ("$2.50", "typed"), "ref": ("7002", "found")},
        ]
        assert project["schema"][0]["value_type"] == "money"
        assert project["files"][2]["error"] == "boom"

    def test_the_old_file_is_kept(self, old: Path) -> None:
        before = (old / "project.json").read_text(encoding="utf-8")
        storage.load_project("bills")
        storage.load_project("bills")
        assert (old / "project.v1.json").read_text(encoding="utf-8") == before
        assert json.loads((old / "project.json").read_text(encoding="utf-8"))["version"] == 3
        assert not (old / "project.v2.json").exists()


class TestVersion2:
    FILES: ClassVar[list[dict]] = [
        {"filename": "a.pdf", "parsed": True, "added_at": "2026-01-01T00:00:00Z", "error": None},
        {"filename": "b.pdf", "parsed": True, "added_at": "2026-01-01T00:00:00Z", "error": None},
        {"filename": "c.pdf", "parsed": False, "added_at": "2026-01-01T00:00:00Z", "error": "boom"},
    ]
    SCHEMA: ClassVar[list[dict]] = [
        {
            "field_id": "total",
            "label": "Total",
            "value_type": "money",
            "regex_patterns": [{"type": "label", "pattern": r"Total:\s*(\$[\d.]+)"}],
            "examples": [{"file": "a.pdf", "value": "$1.00", "position": 7}],
            "manual_values": {"b.pdf": "$2.50"},
        }
    ]

    @pytest.fixture
    def old(self, data_dir: Path) -> Path:
        folder = data_dir / "projects" / "bills"
        (folder / "raw").mkdir(parents=True)
        old = {
            "version": 2, "id": "bills", "name": "Bills", "created_at": "2026-01-01T00:00:00Z",
            "files": self.FILES, "schema": self.SCHEMA,
        }
        (folder / "project.json").write_text(json.dumps(old, indent=1), encoding="utf-8")
        for name, amount in (("a", "$1.00"), ("b", "$2.00")):
            (folder / "raw" / f"{name}.json").write_text(json.dumps({"text": f"Total: {amount}"}), encoding="utf-8")
        return folder

    def test_new_keys_and_the_same_values(self, old: Path) -> None:
        project = storage.load_project("bills")
        assert (project["version"], project["keep_pdfs"]) == (3, True)
        assert project["layouts"] == [{"id": "l1", "name": "Layout 1"}]
        new_keys = {"sha256": None, "layout_by_hand": False, "has_pdf": False}
        assert project["files"] == [{**f, **new_keys, "layout": "l1" if f["parsed"] else None} for f in self.FILES]
        field = project["schema"][0]
        assert field["checked"] == {}
        assert field["regex_patterns"] == [{**self.SCHEMA[0]["regex_patterns"][0], "layout": None}]
        assert (field["examples"], field["manual_values"]) == (
            self.SCHEMA[0]["examples"], self.SCHEMA[0]["manual_values"]
        )
        cells = [r["cells"]["total"] for r in read_table("bills", project)]
        assert [(c["value"], c["status"]) for c in cells] == [("$1.00", "picked"), ("$2.50", "typed")]

    def test_the_old_file_is_kept_once(self, old: Path) -> None:
        before = (old / "project.json").read_bytes()
        storage.load_project("bills")
        storage.load_project("bills")
        assert (old / "project.v2.json").read_bytes() == before
        assert not (old / "project.v1.json").exists()

    def test_nothing_changes_if_it_cannot_be_converted(self, old: Path) -> None:
        (old / "project.json").write_text('{"version": 2, "name": "x"}', encoding="utf-8")
        assert storage.list_projects()[0]["unreadable"]
        assert (old / "project.json").read_text(encoding="utf-8") == '{"version": 2, "name": "x"}'


class TestOtherVersions:
    @pytest.mark.parametrize(
        ("version", "reason"),
        [(4, "newer version"), (0, "cannot be understood"), ("3", "cannot be understood"),
         (2.5, "cannot be understood"), (True, "cannot be understood"), (None, "cannot be understood")],
    )
    def test_they_are_left_untouched(self, data_dir: Path, client: FlaskClient, version: object, reason: str) -> None:
        folder = data_dir / "projects" / "later"
        folder.mkdir(parents=True)
        text = json.dumps({"version": version, "name": "Later", "files": "something new"})
        (folder / "project.json").write_text(text, encoding="utf-8")
        listed = storage.list_projects()[0]
        assert listed["unreadable"]
        assert reason in listed["reason"]
        for response in (
            client.get("/api/projects/later"),
            client.patch("/api/projects/later", json={"keep_pdfs": False}),
            client.post("/api/projects/later/files", data={"files": (io.BytesIO(b"x"), "a.pdf")}),
        ):
            assert response.status_code == 500
            assert reason in response.json["error"]
        assert (folder / "project.json").read_text(encoding="utf-8") == text
        assert [p.name for p in folder.iterdir()] == ["project.json"]
