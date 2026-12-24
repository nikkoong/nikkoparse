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


class TestPageImages:
    @pytest.fixture
    def shots(self, monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
        """A pretend ``lit screenshot`` that draws the first and last page asked for."""
        calls: list[list[str]] = []

        def run(args: list[str], **_: Any) -> subprocess.CompletedProcess[str]:
            calls.append(args)
            pages = args[args.index("--target-pages") + 1].split("-")
            for page in {pages[0], pages[-1]}:
                (Path(args[args.index("-o") + 1]) / f"page_{page}.png").write_bytes(page.encode())
            return subprocess.CompletedProcess(args, 0, "", "")

        monkeypatch.setattr(liteparse, "command", lambda: "lit")
        monkeypatch.setattr(subprocess, "run", run)
        return calls

    def test_one_page(self, shots: list[list[str]], tmp_path: Path) -> None:
        assert liteparse.page_image(tmp_path / "a.pdf", 3) == b"3"
        assert shots[0][1] == "screenshot"
        assert shots[0][shots[0].index("--dpi") + 1] == "144"
        assert "--password" not in shots[0]

    def test_several_with_a_password(self, shots: list[list[str]], tmp_path: Path) -> None:
        assert liteparse.page_images(tmp_path / "a.pdf", 12, "pw") == {1: b"1", 12: b"12"}
        assert shots[0][-1] == "pw"

    def test_a_page_that_is_not_there(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        monkeypatch.setattr(liteparse, "command", lambda: "lit")
        monkeypatch.setattr(
            subprocess, "run", lambda args, **_: subprocess.CompletedProcess(args, 1, "", "page 9 out of range")
        )
        with pytest.raises(liteparse.ParseError):
            liteparse.page_image(tmp_path / "a.pdf", 9)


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
        assert all(f["parsed"] and f["has_pdf"] and f["sha256"] for f in project.json["files"])
        first = project.json["files"][0]["filename"]
        picture = client.get(f"/api/projects/{project_id}/files/{first}/pages/1")
        assert picture.data.startswith(b"\x89PNG")
        assert client.get(f"/api/projects/{project_id}/files/{first}/pages/9").status_code == 404
        found = {s["label"]: s["samples"] for s in client.get(f"/api/projects/{project_id}/suggestions").json}
        assert found["Total Amount Due"] == ["$141.01", "$228.76", "$124.16"]
        assert found["Due Date"] == ["February 6, 2026", "March 8, 2026", "April 5, 2026"]
