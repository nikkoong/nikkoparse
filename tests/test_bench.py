"""The benchmark's documents: the same every time, and true to their answers."""

from __future__ import annotations

from pathlib import Path

import pytest

from core import liteparse

pytest.importorskip("reportlab")
pytest.importorskip("PIL")

from bench.documents import DocSet, generate
from bench.score import click, read_sets


def contents(sets: list[DocSet]) -> list[tuple[str, bytes, object, object]]:
    return [(d.name, d.path.read_bytes(), d.fields, d.rows) for s in sets for d in s.documents]


class TestGeneration:
    def test_a_seed_always_draws_the_same_files(self, tmp_path: Path) -> None:
        first = generate(tmp_path / "first", seed=3, scans=False)
        again = generate(tmp_path / "again", seed=3, scans=False)
        assert contents(first) == contents(again)

    def test_another_seed_draws_other_values(self, tmp_path: Path) -> None:
        first = generate(tmp_path / "first", seed=3, scans=False)
        other = generate(tmp_path / "other", seed=4, scans=False)
        assert contents(first) != contents(other)


@pytest.mark.skipif(liteparse.command() is None, reason="LiteParse is not installed")
class TestTruth:
    def test_every_value_and_row_is_in_the_text(self, tmp_path: Path) -> None:
        chosen = [s for s in generate(tmp_path, scans=False) if s.name in ("payslips", "invoices", "receipts")]
        docs = read_sets(chosen, tmp_path)
        for docset in chosen:
            for document in docset.documents:
                doc = docs[docset.name][document.name]
                for key, spot in document.fields.items():
                    picked = click(doc, spot)
                    assert picked and picked[0].split() == spot.value.split(), (document.name, key)
                text = "".join(doc.text.split())
                for row in document.rows:
                    assert all("".join(cell.split()) in text for cell in row), (document.name, row)
