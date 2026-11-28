"""Make the team's EXP-06 labelling sheets (docs/evaluation/LABELLING_GUIDE.md, IMP-40).

Samples records from one workspace's current analysis run: ``--themes`` records at random
from every analysed record (for ``theme_group``) and ``--requests`` from the records the
model grouped as feature requests (for ``request_group``), the only ones request grouping
can be scored on. Records are split into one batch per person; person *i* labels batches
*i* and *i + 1*, so every record gets two independent labellers (``modules/evaluation/
labelling.py``).

The text comes from the source file the workspace imported (``--source``, ``record_id`` and
``review`` columns). No model output is put in a sheet, so labellers are not anchored by it.
Sheets go to the git-ignored ``data/evaluation/labelling/``, one CSV per person (UTF-8 with
a byte-order mark, so Excel opens it correctly).

Usage (from backend/)::

    uv run python scripts/make_labelling_sheets.py --workspace "Evaluation" \
        --source ../data/evaluation/zenodo-15852840/test-import.csv \
        --people "Name 1,Name 2,Name 3,Name 4,Name 5"
"""

from __future__ import annotations

import argparse
import csv
import re
from pathlib import Path

from sqlalchemy import create_engine
from tune_clustering import load_run  # same directory: the same records the tuning scores

from elucis.core.config import REPO_ROOT, get_settings
from elucis.db.engine import normalise_url
from elucis.modules.evaluation.labelling import (
    DEFAULT_SEED,
    SHEET_COLUMNS,
    assignments,
    batch_name,
    batches,
    items,
    sample,
)

OUT_DIR = REPO_ROOT / "data" / "evaluation" / "labelling"


def read_texts(path: Path) -> dict[str, str]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return {row["record_id"]: row["review"] for row in csv.DictReader(handle)}


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.casefold()).strip("-")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--workspace", required=True, help="workspace name or ID")
    parser.add_argument("--source", type=Path, required=True, help="the imported CSV")
    parser.add_argument("--people", required=True, help="comma-separated labeller names")
    parser.add_argument("--themes", type=int, default=300)
    parser.add_argument("--requests", type=int, default=200)
    parser.add_argument("--seed", default=DEFAULT_SEED)
    parser.add_argument("--out", type=Path, default=OUT_DIR)
    args = parser.parse_args()

    people = [p.strip() for p in args.people.split(",") if p.strip()]
    plan = assignments(people)
    settings = get_settings()
    if settings.database_url is None:
        raise SystemExit("DATABASE_URL is not set")
    engine = create_engine(normalise_url(settings.database_url.get_secret_value()))
    ids, _, request_ids, _ = load_run(engine, args.workspace)
    texts = read_texts(args.source)
    missing = [rid for rid in ids if rid not in texts]
    if missing:
        raise SystemExit(f"{len(missing)} analysed records are not in {args.source}")

    work = items(
        sample(ids, args.themes, args.seed), sample(request_ids, args.requests, args.seed + ":r")
    )
    split = batches(work, len(people), args.seed)
    args.out.mkdir(parents=True, exist_ok=True)
    for number, (person, pair) in enumerate(plan.items(), start=1):
        path = args.out / f"sheet-{number}-{slug(person)}.csv"
        with path.open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(SHEET_COLUMNS)
            for index in pair:
                for it in split[index]:
                    writer.writerow(
                        [batch_name(index), it.record_id, it.task, texts[it.record_id]] + [""] * 4
                    )
        rows = sum(len(split[i]) for i in pair)
        names = " + ".join(batch_name(i) for i in pair)
        print(f"{path.name}: batches {names}, {rows} records")
    themes = sum("theme" in it.tasks for it in work)
    asks = sum("request" in it.tasks for it in work)
    print(f"{len(work)} records ({themes} for themes, {asks} for requests), each labelled twice")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
