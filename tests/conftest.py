"""Shared fixtures. Every test gets its own empty data directory."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest
from flask.testing import FlaskClient

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app import create_app  # noqa: E402
from core import liteparse  # noqa: E402
from core.documents import Doc  # noqa: E402


def as_docs(texts: dict[str, str], layout: str | None = None) -> dict[str, Doc]:
    """Documents without positions, all of one layout."""
    return {name: Doc(name, text, layout) for name, text in texts.items()}


@pytest.fixture(autouse=True)
def data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Keep tests away from the real data."""
    monkeypatch.setenv("NIKKOPARSE_DATA", str(tmp_path / "data"))
    return tmp_path / "data"


@pytest.fixture
def client() -> FlaskClient:
    """A browser tab with nikkoParse open."""
    client = create_app().test_client()
    client.environ_base["HTTP_X_NIKKOPARSE"] = "1"
    return client


@pytest.fixture
def fake_liteparse(monkeypatch: pytest.MonkeyPatch) -> None:
    """Stand in for LiteParse: a "PDF" is its own text, or !reason to fail.

    A form feed starts a new page. The password "open sesame" opens a failing file.
    """

    def parse(pdf: Path, password: str | None = None) -> dict[str, Any]:
        text = pdf.read_text(encoding="utf-8")
        if text.startswith("!") and password != "open sesame":
            raise liteparse.ParseError(text[1:])
        pages = [{"page": n, "text": page} for n, page in enumerate(text.split("\f"), 1)]
        return {"pages": pages, "text": "\n".join(p["text"] for p in pages)}

    def images(pdf: Path, last: int, password: str | None = None) -> dict[int, bytes]:
        parse(pdf, password)
        return {n: f"picture of page {n}".encode() for n in range(1, last + 1)}

    def image(pdf: Path, page: int) -> bytes:
        if page > len(parse(pdf)["pages"]):
            raise liteparse.ParseError("That page does not exist.")
        return f"picture of page {page}".encode()

    monkeypatch.setattr(liteparse, "parse_pdf", parse)
    monkeypatch.setattr(liteparse, "page_images", images)
    monkeypatch.setattr(liteparse, "page_image", image)
