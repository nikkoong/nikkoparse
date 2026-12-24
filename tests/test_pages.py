"""What the page view asks for: page sizes and where the words are."""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any

import pytest
from flask.testing import FlaskClient

from core import liteparse

TEXT = "Total due: $48.10\fPaid: 03/14/2026"


def _item(text: str, x: float, y: float) -> dict[str, Any]:
    return {"text": text, "x": x, "y": y, "width": 6.0 * len(text), "height": 10.0, "font_name": "Courier"}


@pytest.fixture
def positions(monkeypatch: pytest.MonkeyPatch, fake_liteparse: None) -> None:
    """Make the stand-in LiteParse record where each line of a page is."""
    plain = liteparse.parse_pdf

    def parse(pdf: Path, password: str | None = None) -> dict[str, Any]:
        data = plain(pdf, password)
        for page in data["pages"]:
            page.update(width=612, height=792, text_items=[_item(page["text"], 72, 100)])
        return data

    monkeypatch.setattr(liteparse, "parse_pdf", parse)


def _add(client: FlaskClient, name: str, **project: Any) -> str:
    project_id = client.post("/api/projects", json={"name": "Bills"}).json["id"]
    if project:
        client.patch(f"/api/projects/{project_id}", json=project)
    client.post(f"/api/projects/{project_id}/files", data={"files": (io.BytesIO(TEXT.encode()), name)})
    return project_id


def test_words_are_placed_on_their_pages(client: FlaskClient, positions: None) -> None:
    project_id = _add(client, "a.pdf")
    got = client.get(f"/api/projects/{project_id}/files/a.pdf/pages").json
    assert got["has_images"]
    assert got["pages"] == [{"number": n, "width": 612, "height": 792} for n in (1, 2)]
    text = client.get(f"/api/projects/{project_id}/files/a.pdf/text").json["text"]
    words = {text[w[0] : w[1]]: w for w in got["words"]}
    assert words["$48.10"][2:7] == [1, 138.0, 100.0, 174.0, 110.0]
    assert words["03/14/2026"][2] == 2
    # A label's words are taken together, apart from the value
    assert words["Total"][7] == words["due:"][7] != words["$48.10"][7]


def test_no_pictures_without_a_copy_of_the_pdf(client: FlaskClient, positions: None) -> None:
    project_id = _add(client, "a.pdf", keep_pdfs=False)
    got = client.get(f"/api/projects/{project_id}/files/a.pdf/pages").json
    assert not got["has_images"]
    assert got["words"]


def test_no_pictures_when_nothing_has_a_position(client: FlaskClient, fake_liteparse: None) -> None:
    project_id = _add(client, "a.pdf")
    got = client.get(f"/api/projects/{project_id}/files/a.pdf/pages").json
    assert (got["has_images"], got["words"]) == (False, [])


def test_a_file_that_is_not_there(client: FlaskClient) -> None:
    project_id = client.post("/api/projects", json={"name": "Bills"}).json["id"]
    assert client.get(f"/api/projects/{project_id}/files/a.pdf/pages").status_code == 404
