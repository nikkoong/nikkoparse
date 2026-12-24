"""The web API."""

from __future__ import annotations

import io
from typing import Any
from urllib.parse import quote

import pytest
from flask.testing import FlaskClient

from core import storage

BILL = "Account: A-{n}\nTotal due: $1,{n}00.50\nPaid on: 0{n}/14/2026\n"


def _upload(client: FlaskClient, project_id: str, name: str, text: str, **form: str) -> dict[str, Any]:
    data = {"files": (io.BytesIO(text.encode()), name), **form}
    response = client.post(f"/api/projects/{project_id}/files", data=data)
    assert response.status_code == 200, response.json
    return response.json[0]


@pytest.fixture
def bills(client: FlaskClient, fake_liteparse: None) -> str:
    """A project with two documents and one field."""
    project_id = client.post("/api/projects", json={"name": "Bills"}).json["id"]
    for n in (1, 2):
        _upload(client, project_id, f"bill-{n}.pdf", BILL.format(n=n))
    client.post(f"/api/projects/{project_id}/fields", json={"file": "bill-1.pdf", "value": "A-1", "label": "Account"})
    return project_id


def _cells(client: FlaskClient, project_id: str, field: str = "account") -> list[str | None]:
    rows = client.get(f"/api/projects/{project_id}/results").json["rows"]
    return [r["cells"][field]["value"] for r in rows]


class TestAccess:
    def test_other_sites_cannot_change_anything(self, client: FlaskClient) -> None:
        response = client.post("/api/projects", json={"name": "x"}, headers={"X-NikkoParse": ""})
        assert response.status_code == 403

    def test_other_host_names_are_refused(self, client: FlaskClient) -> None:
        assert client.get("/api/projects", headers={"Host": "example.com"}).status_code == 403
        assert client.get("/api/projects", headers={"Host": "127.0.0.1:5001"}).status_code == 200

    def test_pages_only_run_their_own_scripts(self, client: FlaskClient) -> None:
        response = client.get("/project/anything")
        assert response.status_code == 200
        assert "script-src 'self';" in response.headers["Content-Security-Policy"]

    def test_unexpected_errors_do_not_leak(self, client: FlaskClient, monkeypatch: pytest.MonkeyPatch) -> None:
        def explode() -> None:
            raise RuntimeError("secret path")

        monkeypatch.setattr("core.storage.list_projects", explode)
        response = client.get("/api/projects")
        assert response.status_code == 500
        assert "secret" not in response.get_data(as_text=True)


class TestFiles:
    def test_a_failure_does_not_hold_up_the_others(self, client: FlaskClient, bills: str) -> None:
        failed = _upload(client, bills, "bad.pdf", "!This file is damaged.")
        assert (failed["parsed"], failed["error"]) == (False, "This file is damaged.")
        assert len(_cells(client, bills)) == 2

    def test_a_failed_file_can_be_tried_again(self, client: FlaskClient, bills: str) -> None:
        _upload(client, bills, "locked.pdf", "!This PDF needs a password.")
        assert _upload(client, bills, "locked.pdf", "!This PDF needs a password.", password="open sesame")["parsed"]
        files = client.get(f"/api/projects/{bills}").json["files"]
        assert [f["filename"] for f in files] == ["bill-1.pdf", "bill-2.pdf", "locked.pdf"]

    def test_uploads_say_how_they_went(self, client: FlaskClient, bills: str) -> None:
        other = _upload(client, bills, "BILL-1.PDF", "different")
        assert (other["outcome"], other["filename"]) == ("renamed", "BILL-1 (2).PDF")
        same = _upload(client, bills, "march.pdf", BILL.format(n=1))
        assert (same["outcome"], same["same_as"]) == ("duplicate", "bill-1.pdf")

    def test_pages(self, client: FlaskClient, bills: str) -> None:
        path = f"/api/projects/{bills}/files"
        picture = client.get(f"{path}/bill-1.pdf/pages/1")
        assert (picture.status_code, picture.mimetype, picture.data) == (200, "image/png", b"picture of page 1")
        for missing in ("bill-1.pdf/pages/2", "bill-1.pdf/pages/0", "nothing.pdf/pages/1"):
            response = client.get(f"{path}/{missing}")
            assert response.status_code == 404
            assert response.json["error"]

    def test_names_with_odd_characters_have_addresses(self, client: FlaskClient, bills: str) -> None:
        name = _upload(client, bills, "Q1 #2 50% (a).pdf", "x")["filename"]
        address = f"/api/projects/{bills}/files/{quote(name)}"
        assert client.get(f"{address}/pages/1").data == b"picture of page 1"
        assert client.get(f"{address}/text").json["text"] == "x"
        assert client.delete(address).status_code == 200

    def test_names_cannot_point_elsewhere(self, client: FlaskClient, bills: str) -> None:
        assert _upload(client, bills, "../../évasion.pdf", "x")["filename"] == "évasion.pdf"

    def test_only_pdfs(self, client: FlaskClient, bills: str) -> None:
        data = {"files": (io.BytesIO(b"x"), "notes.txt")}
        assert client.post(f"/api/projects/{bills}/files", data=data).status_code == 400

    def test_removing_a_document_forgets_its_values(self, client: FlaskClient, bills: str) -> None:
        client.put(f"/api/projects/{bills}/results/account/bill-1.pdf", json={"value": "typed"})
        assert client.delete(f"/api/projects/{bills}/files/bill-1.pdf").status_code == 200
        _upload(client, bills, "bill-1.pdf", BILL.format(n=3))
        assert _cells(client, bills) == ["A-3", "A-2"]


class TestProjectSettings:
    def test_turning_off_copies_deletes_them(self, client: FlaskClient, bills: str) -> None:
        _upload(client, bills, "locked.pdf", "!This PDF needs a password.", password="open sesame")
        folder = storage.project_dir(bills)
        assert (folder / "pdfs").is_dir() and (folder / "pages").is_dir()
        changed = client.patch(f"/api/projects/{bills}", json={"keep_pdfs": False}).json
        assert (changed["keep_pdfs"], changed["name"]) == (False, "Bills")
        assert not any(f["has_pdf"] for f in changed["files"])
        assert not (folder / "pdfs").exists() and not (folder / "pages").exists()
        assert client.get(f"/api/projects/{bills}/files/bill-1.pdf/pages/1").status_code == 404
        assert _cells(client, bills) == ["A-1", "A-2", None]

    def test_both_at_once(self, client: FlaskClient, bills: str) -> None:
        changed = client.patch(f"/api/projects/{bills}", json={"name": "Gas", "keep_pdfs": True}).json
        assert (changed["name"], changed["keep_pdfs"]) == ("Gas", True)

    @pytest.mark.parametrize("change", [{}, {"name": " "}, {"keep_pdfs": "no"}, {"name": "x", "keep_pdfs": 0}])
    def test_bad_changes_are_refused(self, client: FlaskClient, bills: str, change: dict[str, Any]) -> None:
        assert client.patch(f"/api/projects/{bills}", json=change).status_code == 400
        assert client.get(f"/api/projects/{bills}").json["name"] == "Bills"


class TestFields:
    def test_picking_a_value_fills_in_the_rest(self, client: FlaskClient, bills: str) -> None:
        assert _cells(client, bills) == ["A-1", "A-2"]

    def test_preview_saves_nothing(self, client: FlaskClient, bills: str) -> None:
        pick = {"file": "bill-1.pdf", "value": "01/14/2026"}
        seen = client.post(f"/api/projects/{bills}/fields/preview", json=pick).json
        assert (seen["label"], seen["value_type"]) == ("Paid on", "date")
        assert [r["value"] for r in seen["rows"]] == ["01/14/2026", "02/14/2026"]
        assert len(client.get(f"/api/projects/{bills}").json["schema"]) == 1

    def test_a_deleted_field_can_be_put_back(self, client: FlaskClient, bills: str) -> None:
        client.put(f"/api/projects/{bills}/results/account/bill-2.pdf", json={"value": "typed"})
        before = client.get(f"/api/projects/{bills}").json["schema"]
        gone = client.delete(f"/api/projects/{bills}/fields/account").json
        client.post(f"/api/projects/{bills}/fields/accept", json={"fields": [gone["field"]], "index": gone["index"]})
        assert client.get(f"/api/projects/{bills}").json["schema"] == before

    def test_suggestions_can_be_accepted(self, client: FlaskClient, bills: str) -> None:
        suggestions = client.get(f"/api/projects/{bills}/suggestions").json
        assert "Account" not in [s["label"] for s in suggestions]
        client.post(f"/api/projects/{bills}/fields/accept", json={"fields": suggestions})
        schema = client.get(f"/api/projects/{bills}").json["schema"]
        assert "samples" not in schema[-1]
        assert "Paid on" in [f["label"] for f in schema]

    def test_moving_and_renaming(self, client: FlaskClient, bills: str) -> None:
        path = f"/api/projects/{bills}/fields"
        client.post(path, json={"file": "bill-1.pdf", "value": "01/14/2026", "label": "Paid"})
        client.patch(f"{path}/paid", json={"index": 0, "label": "Paid on"})
        schema = client.get(f"/api/projects/{bills}").json["schema"]
        assert [(f["field_id"], f["label"]) for f in schema] == [("paid", "Paid on"), ("account", "Account")]

    @pytest.mark.parametrize(
        "change",
        [{"label": " "}, {"value_type": "colour"}, {"regex_patterns": [{"pattern": "("}]}, {"regex_patterns": "x"}],
    )
    def test_bad_changes_are_refused(self, client: FlaskClient, bills: str, change: dict[str, Any]) -> None:
        response = client.patch(f"/api/projects/{bills}/fields/account", json=change)
        assert response.status_code == 400
        assert response.json["error"]

    @pytest.mark.parametrize("field", [5, {}, {"label": "x", "examples": [5]}, {"label": "x", "manual_values": [1]}])
    def test_malformed_fields_are_refused(self, client: FlaskClient, bills: str, field: object) -> None:
        response = client.post(f"/api/projects/{bills}/fields/accept", json={"fields": [field]})
        assert response.status_code == 400


class TestResults:
    def test_correcting_and_going_back(self, client: FlaskClient, bills: str) -> None:
        path = f"/api/projects/{bills}/results/account/bill-2.pdf"
        client.put(path, json={"value": " A-99 "})
        assert _cells(client, bills) == ["A-1", "A-99"]
        client.delete(path)
        assert _cells(client, bills) == ["A-1", "A-2"]

    def test_csv(self, client: FlaskClient, bills: str) -> None:
        path = f"/api/projects/{bills}"
        client.post(f"{path}/fields", json={"file": "bill-1.pdf", "value": "01/14/2026", "label": "Paid, on"})
        client.put(f"{path}/results/account/bill-2.pdf", json={"value": "=HYPERLINK(1)"})
        response = client.get(f"{path}/export?format=csv&tidy=1")
        assert response.get_data(as_text=True) == (
            '\ufeffDocument,Account,"Paid, on"\r\nbill-1.pdf,A-1,2026-01-14\r\nbill-2.pdf,\'=HYPERLINK(1),2026-02-14\r\n'
        )
        assert "Bills.csv" in response.headers["Content-Disposition"]

    def test_json_keeps_fields_with_the_same_name(self, client: FlaskClient, bills: str) -> None:
        path = f"/api/projects/{bills}"
        client.post(f"{path}/fields", json={"file": "bill-1.pdf", "value": "01/14/2026", "label": "Account"})
        first = client.get(f"{path}/export?format=json").json[0]
        assert first == {"Document": "bill-1.pdf", "Account": "A-1", "Account 2": "01/14/2026"}

    def test_negative_amounts_stay_numbers(self) -> None:
        from core.table_export import to_delimited

        rows = [["-118.40", "-$118.40", "-1+cmd|x", "+1 555", "@x"]]
        assert to_delimited(rows, "\t") == "-118.40\t-$118.40\t'-1+cmd|x\t+1 555\t'@x\n"


POWER = "Juniper Valley Power\nElectricity account statement\nAccount: A-{n}\nTotal due: $1{n}.00\nThank you for your custom\n"
WATER = "Larkspur Water Company\nQuarterly metering notice\nReference {n}{n}{n}\nPlease remit: $2{n}.00\nQuestions? Telephone us\n"


@pytest.fixture
def mixed(client: FlaskClient, fake_liteparse: None) -> str:
    """Two power bills and two water bills, with the total picked in one power bill."""
    project_id = client.post("/api/projects", json={"name": "Mixed"}).json["id"]
    for n in (1, 2):
        _upload(client, project_id, f"power-{n}.pdf", POWER.format(n=n))
        _upload(client, project_id, f"water-{n}.pdf", WATER.format(n=n))
    pick = {"file": "power-1.pdf", "value": "$11.00", "label": "Total"}
    assert client.post(f"/api/projects/{project_id}/fields", json=pick).status_code == 200
    return project_id


def _results(client: FlaskClient, project_id: str) -> dict[str, Any]:
    return client.get(f"/api/projects/{project_id}/results").json


def _by_name(client: FlaskClient, project_id: str, field: str = "total") -> dict[str, dict[str, Any]]:
    return {r["filename"]: r["cells"][field] for r in _results(client, project_id)["rows"]}


class TestLayouts:
    def test_documents_are_grouped_as_they_are_added(self, client: FlaskClient, mixed: str) -> None:
        results = _results(client, mixed)
        assert results["layouts"] == [
            {"id": "l1", "name": "Juniper Valley Power", "count": 2},
            {"id": "l2", "name": "Larkspur Water Company", "count": 2},
        ]
        assert [r["layout"] for r in results["rows"]] == ["l1", "l1", "l2", "l2"]

    def test_patterns_stay_with_their_layout_and_are_offered_elsewhere(self, client: FlaskClient, mixed: str) -> None:
        cells = _by_name(client, mixed)
        assert cells["power-2.pdf"]["value"] == "$12.00"
        assert cells["water-1.pdf"]["value"] is None
        assert cells["water-1.pdf"]["attention"]
        assert _results(client, mixed)["gaps"] == [
            {"field_id": "total", "filename": "water-1.pdf", "reason": "layout", "count": 2}
        ]

    def test_guesses_are_never_values(self, client: FlaskClient, mixed: str) -> None:
        path = f"/api/projects/{mixed}"
        client.patch(f"{path}/fields/total", json={"regex_patterns": [{"pattern": r"(\$\d+\.00)", "layout": "l1"}]})
        cell = _by_name(client, mixed)["water-2.pdf"]
        assert (cell["value"], [g["value"] for g in cell["guesses"]]) == (None, ["$22.00"])

    def test_a_pick_teaches_only_its_layout(self, client: FlaskClient, mixed: str) -> None:
        path = f"/api/projects/{mixed}"
        before = client.get(path).json["schema"][0]["regex_patterns"]
        pick = {"file": "water-1.pdf", "value": "$21.00", "field_id": "total"}
        after = client.post(f"{path}/fields", json=pick).json["regex_patterns"]
        assert [p for p in after if p["layout"] == "l1"] == before
        assert {p["layout"] for p in after} == {"l1", "l2"}
        assert _by_name(client, mixed)["water-2.pdf"]["value"] == "$22.00"
        assert _results(client, mixed)["gaps"] == []

    def test_rename(self, client: FlaskClient, mixed: str) -> None:
        path = f"/api/projects/{mixed}/layouts"
        assert client.patch(f"{path}/l2", json={"name": "Water"}).json == {"id": "l2", "name": "Water"}
        assert client.patch(f"{path}/l9", json={"name": "x"}).status_code == 404
        assert client.patch(f"{path}/l2", json={"name": " "}).status_code == 400

    def test_merging_keeps_what_each_taught(self, client: FlaskClient, mixed: str) -> None:
        path = f"/api/projects/{mixed}"
        client.post(f"{path}/fields", json={"file": "water-1.pdf", "value": "$21.00", "field_id": "total"})
        assert client.post(f"{path}/layouts/l2/merge", json={"into": "l2"}).status_code == 400
        layouts = client.post(f"{path}/layouts/l2/merge", json={"into": "l1"}).json
        assert [one["id"] for one in layouts] == ["l1"]
        schema = client.get(path).json["schema"]
        assert {p["layout"] for p in schema[0]["regex_patterns"]} == {"l1"}
        assert [c["value"] for c in _by_name(client, mixed).values()] == ["$11.00", "$12.00", "$21.00", "$22.00"]

    def test_merging_moves_suggested_patterns_to_a_layout_without_any(self, client: FlaskClient, mixed: str) -> None:
        path = f"/api/projects/{mixed}"
        field = {"label": "Ref", "regex_patterns": [{"type": "label", "pattern": r"Reference (\d+)", "layout": "l2"}]}
        client.post(f"{path}/fields/accept", json={"fields": [field]})
        client.post(f"{path}/layouts/l2/merge", json={"into": "l1"})
        assert _by_name(client, mixed, "ref")["water-2.pdf"]["value"] == "222"

    def test_moving_a_document(self, client: FlaskClient, mixed: str) -> None:
        path = f"/api/projects/{mixed}"
        entry = client.patch(f"{path}/files/power-1.pdf/layout", json={"layout": "new"}).json
        assert (entry["layout"], entry["layout_by_hand"]) == ("l3", True)
        # The only example went with it, so the layout it left has nothing to go on
        schema = client.get(path).json["schema"]
        assert {p["layout"] for p in schema[0]["regex_patterns"]} == {"l3"}
        assert schema[0]["examples"][0]["file"] == "power-1.pdf"
        assert _by_name(client, mixed)["power-2.pdf"]["value"] is None
        client.patch(f"{path}/files/power-1.pdf/layout", json={"layout": "l1"})
        results = _results(client, mixed)
        assert [one["id"] for one in results["layouts"]] == ["l1", "l2"]
        assert _by_name(client, mixed)["power-2.pdf"]["value"] == "$12.00"

    def test_moving_to_nowhere(self, client: FlaskClient, mixed: str) -> None:
        response = client.patch(f"/api/projects/{mixed}/files/power-1.pdf/layout", json={"layout": "l9"})
        assert response.status_code == 404

    def test_removing_the_last_document_of_a_layout(self, client: FlaskClient, mixed: str) -> None:
        path = f"/api/projects/{mixed}"
        for n in (1, 2):
            client.delete(f"{path}/files/power-{n}.pdf")
        project = client.get(path).json
        assert [one["id"] for one in project["layouts"]] == ["l2"]
        assert project["schema"][0]["regex_patterns"] == []

    def test_what_was_learned_outlives_the_last_document(self, client: FlaskClient, mixed: str) -> None:
        path = f"/api/projects/{mixed}"
        for name in ("water-1", "water-2", "power-1", "power-2"):
            client.delete(f"{path}/files/{name}.pdf")
        _upload(client, mixed, "power-3.pdf", POWER.format(n=3))
        assert _by_name(client, mixed)["power-3.pdf"]["value"] == "$13.00"


class TestChecked:
    def test_confirming_and_taking_back(self, client: FlaskClient, mixed: str) -> None:
        path = f"/api/projects/{mixed}"
        names = ["water-1.pdf", "water-2.pdf"]
        change = {"field_id": "total", "filenames": names, "checked": True}
        assert client.put(f"{path}/checked", json=change).status_code == 200
        cell = _by_name(client, mixed)["water-1.pdf"]
        assert (cell["checked"], cell["attention"]) == (True, False)
        assert client.get(path).json["schema"][0]["checked"] == dict.fromkeys(names, "")
        assert _results(client, mixed)["gaps"] == []
        client.put(f"{path}/checked", json={**change, "checked": False})
        assert _by_name(client, mixed)["water-1.pdf"]["attention"]

    def test_a_changed_value_is_no_longer_checked(self, client: FlaskClient, mixed: str) -> None:
        path = f"/api/projects/{mixed}"
        client.put(f"{path}/checked", json={"field_id": "total", "filenames": ["water-1.pdf"], "checked": True})
        client.post(f"{path}/fields", json={"file": "water-2.pdf", "value": "$22.00", "field_id": "total"})
        cell = _by_name(client, mixed)["water-1.pdf"]
        assert (cell["value"], cell["checked"]) == ("$21.00", False)

    def test_undoing_a_deletion_brings_back_what_was_checked(self, client: FlaskClient, mixed: str) -> None:
        path = f"/api/projects/{mixed}"
        client.put(f"{path}/checked", json={"field_id": "total", "filenames": ["power-2.pdf"], "checked": True})
        before = client.get(path).json["schema"]
        gone = client.delete(f"{path}/fields/total").json
        client.post(f"{path}/fields/accept", json={"fields": [gone["field"]], "index": 0})
        assert client.get(path).json["schema"] == before

    @pytest.mark.parametrize("change", [{"filenames": "x"}, {"checked": 1}, {"field_id": "no"}, {"filenames": ["no"]}])
    def test_bad_requests(self, client: FlaskClient, mixed: str, change: dict[str, Any]) -> None:
        body = {"field_id": "total", "filenames": ["power-1.pdf"], "checked": True, **change}
        assert client.put(f"/api/projects/{mixed}/checked", json=body).status_code in (400, 404)

    @pytest.mark.parametrize(
        "rule",
        [{"edge": "top"}, {"edge": "left", "at": "1"}, {"edge": "left", "at": 1}, {"edge": "left", "at": 1e9, "from": 0}],
    )
    def test_bad_column_rules(self, client: FlaskClient, mixed: str, rule: dict[str, Any]) -> None:
        patterns = [{"type": "column", "pattern": "Total", **rule}]
        response = client.patch(f"/api/projects/{mixed}/fields/total", json={"regex_patterns": patterns})
        assert response.status_code == 400
