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
    """Stand in for LiteParse: a "PDF" is its own text, or !reason to fail."""

    def parse(pdf: Path, password: str | None = None) -> dict[str, Any]:
        text = pdf.read_text(encoding="utf-8")
        if text.startswith("!") and password != "open sesame":
            raise liteparse.ParseError(text[1:])
        return {"pages": [{"page": 1, "text": text}], "text": text}

    monkeypatch.setattr(liteparse, "parse_pdf", parse)
