"""Reading PDFs. The last class runs the real LiteParse, if it is installed."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from core import liteparse
from core.errors import NikkoParseError

SAMPLES = Path(__file__).resolve().parent.parent / "samples"


@pytest.fixture
def lit(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """A pretend ``lit``. Set what it answers with and without OCR."""
    answers: dict[str, Any] = {"calls": []}

    def run(args: list[str], **_: Any) -> subprocess.CompletedProcess[str]:
        mode = "text" if "--no-ocr" in args else "ocr"
        answers["calls"].append(mode)
        answer = answers[mode]
        if isinstance(answer, str):
            return subprocess.CompletedProcess(args, 1, "", answer)
        Path(args[args.index("-o") + 1]).write_text(json.dumps({"pages": answer}), encoding="utf-8")
        return subprocess.CompletedProcess(args, 0, "", "")

    monkeypatch.setattr(liteparse, "command", lambda: "lit")
    monkeypatch.setattr(subprocess, "run", run)
    return answers


class TestParsePdf:
    def test_ocr_is_skipped_when_every_page_has_text(self, lit: dict[str, Any], tmp_path: Path) -> None:
        lit["text"] = [{"text": "Hello"}]
        assert liteparse.text_of(liteparse.parse_pdf(tmp_path / "a.pdf")) == "Hello"
        assert lit["calls"] == ["text"]

    def test_scans_go_through_ocr(self, lit: dict[str, Any], tmp_path: Path) -> None:
        lit["text"], lit["ocr"] = [{"text": ""}], [{"text": "Scanned"}]
        assert liteparse.text_of(liteparse.parse_pdf(tmp_path / "a.pdf")) == "Scanned"

    def test_text_is_kept_if_ocr_fails_on_the_other_pages(self, lit: dict[str, Any], tmp_path: Path) -> None:
        lit["text"], lit["ocr"] = [{"text": "Page one"}, {"text": " "}], "Error: no eng.traineddata"
        assert "Page one" in liteparse.text_of(liteparse.parse_pdf(tmp_path / "a.pdf"))

    @pytest.mark.parametrize(
        ("stderr", "expected"),
        [
            ("Error: PDF error: password required", "needs a password"),
            ("Error: PDF error: invalid PDF format", "damaged"),
            ("could not download eng.traineddata", "Connect to the internet"),
            ("something at /home/robin/x.pdf", "could not read"),
        ],
    )
    def test_reasons(self, lit: dict[str, Any], tmp_path: Path, stderr: str, expected: str) -> None:
        lit["text"] = stderr
        with pytest.raises(liteparse.ParseError, match=expected):
            liteparse.parse_pdf(tmp_path / "a.pdf")

    def test_not_installed(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        monkeypatch.setattr(liteparse, "command", lambda: None)
        with pytest.raises(NikkoParseError, match="setup.sh"):
            liteparse.parse_pdf(tmp_path / "a.pdf")


class TestTextOf:
    @pytest.mark.parametrize(
        ("data", "expected"),
        [
            ({"text": "a"}, "a"),
            ({"pages": [{"text": "a"}, {"text": "b"}, {}]}, "a\nb"),
            ({"items": [{"text": "a"}, {"text": "b"}]}, "a b"),
            ("a", "a"),
            ([], ""),
        ],
    )
    def test_shapes_from_every_version(self, data: object, expected: str) -> None:
        assert liteparse.text_of(data) == expected


@pytest.mark.skipif(liteparse.version() is None, reason="LiteParse is not installed")
class TestRealLiteParse:
    def test_samples(self, client: Any) -> None:
        project = client.post("/api/projects/sample")
        assert project.status_code == 201
        project_id = project.json["id"]
        assert all(f["parsed"] for f in project.json["files"])
        found = {s["label"]: s["samples"] for s in client.get(f"/api/projects/{project_id}/suggestions").json}
        assert found["Total Amount Due"] == ["$141.01", "$228.76", "$124.16"]
        assert found["Due Date"] == ["February 6, 2026", "March 8, 2026", "April 5, 2026"]
