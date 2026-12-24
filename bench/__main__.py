"""``python -m bench``: draw the documents, read them and print how well it went."""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

from bench.documents import SCANS, generate
from bench.score import OUTCOMES, read_sets, score_layouts, score_set


def _share(count: int, cells: int) -> str:
    return f"{100 * count / cells:.1f}%" if cells else "-"


def _field_row(name: str, result: dict[str, Any]) -> str:
    shares = "".join(f"{_share(result[k], result['cells']):>10}" for k in (*OUTCOMES, "needless"))
    return f"{name:<26}{result['cells']:>6}{shares}{result['unpickable']:>10}"


def _report(results: dict[str, Any], grouping: dict[str, Any] | None) -> None:
    print(f"{'':<26}{'':>6}{'':>10}{'':>10}{'wrong,':>10}{'wrong, not':>10}{'needless':>10}{'picks not':>10}")
    print(
        f"{'set':<26}{'cells':>6}{'right':>10}{'missing':>10}{'flagged':>10}{'flagged':>10}"
        f"{'flags':>10}{'possible':>10}"
    )
    totals = dict.fromkeys(("cells", *OUTCOMES, "needless", "unpickable"), 0)
    for name, result in results.items():
        print(_field_row(name, result["one_pick"]))
        for key in totals:
            totals[key] += result["one_pick"][key]
    print(_field_row("all", totals))
    for name, result in results.items():
        if "per_layout" in result:
            print(_field_row(f"{name}, per layout", result["per_layout"]))

    print(f"\n{'suggested fields':<26}{'offered':>8}{'match':>8}{'true fields':>13}{'table rows':>12}")
    for name, result in results.items():
        s = result["suggestions"]
        found = f"{s['true_fields']} of {s['of_fields']}"
        print(f"{name:<26}{s['offered']:>8}{s['matching']:>8}{found:>13}{s['table_rows']:>12}")

    if grouping is None:
        print("\nLayout grouping: not measured, there is no core.layouts.")
    else:
        split = ", ".join(grouping["split_layouts"]) or "none"
        print(
            f"\nLayout grouping of {grouping['documents']} digital documents with "
            f"{grouping['true_layouts']} true layouts: {grouping['groups']} groups, "
            f"{grouping['mixed_groups']} mixed, split layouts: {split}."
        )


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m bench", description=__doc__)
    parser.add_argument("--digital", action="store_true", help="leave out the scans")
    parser.add_argument("--seed", type=int, default=7, help="which made-up values to use (default 7)")
    parser.add_argument("--json", type=Path, metavar="FILE", help="also write the numbers to a file")
    parser.add_argument(
        "--work",
        type=Path,
        default=Path(tempfile.gettempdir()) / "nikkoparse-bench",
        help="where PDFs and parsed text are kept between runs",
    )
    parser.add_argument(
        "--no-per-layout",
        dest="per_layout",
        action="store_false",
        help="leave out the rows with one pick in each layout",
    )
    args = parser.parse_args()

    started = time.monotonic()
    sets = generate(args.work, args.seed, scans=not args.digital)
    docs = read_sets(sets, args.work)
    with ProcessPoolExecutor(min(3, os.cpu_count() or 1)) as pool:
        jobs = {s.name: pool.submit(score_set, s, docs[s.name], args.per_layout) for s in sets}
        results = {name: job.result() for name, job in jobs.items()}
    scans = {s.name for s in SCANS}
    grouping = score_layouts([s for s in sets if s.name not in scans], docs)

    _report(results, grouping)
    if args.json:
        args.json.write_text(
            json.dumps({"seed": args.seed, "sets": results, "layouts": grouping}, indent=2), encoding="utf-8"
        )
    print(f"\n{time.monotonic() - started:.0f} s", file=sys.stderr)


if __name__ == "__main__":
    main()
