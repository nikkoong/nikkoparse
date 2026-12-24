"""Projects on disk, including ones saved by version 1."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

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
        assert json.loads((old / "project.json").read_text(encoding="utf-8"))["version"] == 2
