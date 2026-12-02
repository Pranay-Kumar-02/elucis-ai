"""Throughput per pipeline stage, in records per minute (docs/evaluation/PERFORMANCE.md).

Two measurements, both read-only:

``runs``  every succeeded analysis run, split into stages from what the system already
          records: the job's start and finish and ``llm_call_records`` (one row per model
          call with its job, kind and duration). Stage boundaries:

            embed     job start -> last EMBED call before the first CP-02 call
            classify  end of embed -> last CP-02 call
            themes    last CP-02 -> last CP-03 (cluster, statistics, naming)
            requests  last CP-03 -> job finish (CP-04 and request embeddings)

          Call rows are written when a step commits its batch, so each boundary is accurate
          to about one batch. A run that was interrupted and resumed (its wall time far
          above its model time) is flagged and should not be used as a baseline.

``file``  the import stages on a local file, offline, with the production functions:
          read + validate (FileAdapter + RowValidator) and clean + mask (clean_text,
          is_noise, Presidio masking). Nothing is written. The masking model's load time is
          reported separately and not counted.

    uv run python scripts/measure_throughput.py runs
    uv run python scripts/measure_throughput.py file ../data/demo/amazon-software-B00NG7JVSQ.csv \\
        --map text=text --source-type review
"""

from __future__ import annotations

import argparse
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, text

from elucis.core.config import get_settings
from elucis.db.engine import normalise_url
from elucis.modules.ingestion.adapters.base import ColumnMapping, SourceType
from elucis.modules.ingestion.adapters.file_adapter import FileAdapter
from elucis.modules.ingestion.validation import NormalizedRecord, RowValidator
from elucis.modules.preprocessing.clean import clean_text
from elucis.modules.preprocessing.noise import is_noise
from elucis.modules.preprocessing.pii import mask


def _per_min(n: int, seconds: float) -> str:
    return f"{n / (seconds / 60):,.0f}" if seconds > 0 else "-"


def _stage_rows(
    started: datetime, finished: datetime, calls: list[tuple[str, datetime, int | None]]
) -> dict[str, float]:
    first_cp02 = min((t for c, t, _ in calls if c == "CP-02"), default=None)
    embed_end = max(
        (t for c, t, _ in calls if c == "EMBED" and (first_cp02 is None or t < first_cp02)),
        default=started,
    )
    classify_end = max((t for c, t, _ in calls if c == "CP-02"), default=embed_end)
    themes_end = max((t for c, t, _ in calls if c == "CP-03"), default=classify_end)
    return {
        "embed": (embed_end - started).total_seconds(),
        "classify": (classify_end - embed_end).total_seconds(),
        "themes": (themes_end - classify_end).total_seconds(),
        "requests": (finished - themes_end).total_seconds(),
        "total": (finished - started).total_seconds(),
        "model": sum(ms or 0 for _, _, ms in calls) / 1000,
    }


def runs() -> None:
    url = get_settings().database_migration_url or get_settings().database_url
    assert url is not None, "DATABASE_MIGRATION_URL is not set"  # noqa: S101 - script guard
    engine = create_engine(normalise_url(url.get_secret_value()))
    with engine.connect() as conn:
        workspaces = conn.execute(text("SELECT id, name FROM workspaces ORDER BY name")).all()
        print(
            "| Workspace | Run | Records | Embed /min | Classify /min | Themes /min |"
            " Requests /min | Total min | Model min | Note |"
        )
        print("|---|---|---|---|---|---|---|---|---|---|")
        for ws in workspaces:
            conn.execute(
                text("SELECT set_config('app.workspace_id', :w, false)"), {"w": str(ws.id)}
            )
            rows = conn.execute(
                text(
                    "SELECT r.id, r.report, j.id AS job, j.started_at, j.finished_at"
                    " FROM analysis_runs r JOIN jobs j ON j.id = r.job_id"
                    " WHERE r.workspace_id = :w AND r.status = 'succeeded'"
                    " ORDER BY j.started_at"
                ),
                {"w": ws.id},
            ).all()
            for r in rows:
                calls = [
                    (c.call_id, c.created_at, c.total_ms)
                    for c in conn.execute(
                        text(
                            "SELECT call_id, created_at, total_ms FROM llm_call_records"
                            " WHERE workspace_id = :w AND job_id = :j ORDER BY created_at"
                        ),
                        {"w": ws.id, "j": r.job},
                    )
                ]
                if not calls:
                    continue
                s = _stage_rows(r.started_at, r.finished_at, calls)
                report: dict[str, Any] = r.report or {}
                n = int(report.get("eligible") or report.get("embedded") or 0)
                asks = int(report.get("request_records") or 0)
                resumed = s["total"] > 3 * s["model"] + 600
                print(
                    f"| {ws.name} | {str(r.id)[:8]} | {n:,} | {_per_min(n, s['embed'])} |"
                    f" {_per_min(n, s['classify'])} | {_per_min(n, s['themes'])} |"
                    f" {_per_min(asks, s['requests'])} ({asks:,} asks) |"
                    f" {s['total'] / 60:.1f} | {s['model'] / 60:.1f} |"
                    f" {'resumed after a stop; not a baseline' if resumed else ''} |"
                )
        print("\n| Workspace | Import | Rows received | Ingest min | Rows /min |")
        print("|---|---|---|---|---|")
        for ws in workspaces:
            conn.execute(
                text("SELECT set_config('app.workspace_id', :w, false)"), {"w": str(ws.id)}
            )
            for imp in conn.execute(
                text(
                    "SELECT f.original_filename, i.report, i.started_at, i.finished_at"
                    " FROM import_jobs i JOIN source_files f ON f.id = i.source_file_id"
                    " WHERE i.workspace_id = :w AND i.status LIKE 'completed%'"
                    " ORDER BY i.started_at"
                ),
                {"w": ws.id},
            ):
                seconds = (imp.finished_at - imp.started_at).total_seconds()
                received = int((imp.report or {}).get("received") or 0)
                print(
                    f"| {ws.name} | {imp.original_filename} | {received:,} |"
                    f" {seconds / 60:.1f} | {_per_min(received, seconds)} |"
                )


def file(path: Path, mapping: ColumnMapping, source_type: SourceType) -> None:
    data = path.read_bytes()
    t0 = time.perf_counter()
    adapter = FileAdapter(data, path.name, mapping)
    validator = RowValidator(adapter, source_type)
    valid: list[NormalizedRecord] = []
    for batch, _ in adapter.fetch():
        for item in batch:
            result = validator.validate(item)
            if isinstance(result, NormalizedRecord):
                valid.append(result)
    read_s = time.perf_counter() - t0

    t1 = time.perf_counter()
    mask("Warm-up for Jo Bloggs at jo@example.com.")
    load_s = time.perf_counter() - t1
    t2 = time.perf_counter()
    for rec in valid:
        cleaned = clean_text(rec.raw_text)
        is_noise(cleaned)
        mask(cleaned)
    clean_s = time.perf_counter() - t2
    print(f"{path.name}: {adapter.item_count:,} rows, {len(valid):,} valid")
    print(f"read + validate: {read_s:.2f} s -> {_per_min(adapter.item_count, read_s)} rows/min")
    print(f"clean + mask:    {clean_s:.2f} s -> {_per_min(len(valid), clean_s)} records/min")
    print(f"(masking model load, not counted: {load_s:.1f} s)")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("runs", help="per-stage throughput of every succeeded analysis run")
    f = sub.add_parser("file", help="read/validate and clean/mask throughput on a local file")
    f.add_argument("path", type=Path)
    f.add_argument("--map", action="append", default=[], help="field=column, e.g. text=review")
    f.add_argument("--source-type", default="review", choices=[s.value for s in SourceType])
    args = parser.parse_args()
    if args.command == "runs":
        runs()
    else:
        fields = dict(m.split("=", 1) for m in args.map)
        file(args.path, ColumnMapping.model_validate(fields), SourceType(args.source_type))


if __name__ == "__main__":
    main()
