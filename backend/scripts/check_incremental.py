"""Compare an incremental analysis run with a full run of the same records (IMP-86).

Usage (from ``backend/``, the database configured in ``.env``)::

    uv run python scripts/check_incremental.py --workspace WS --incremental RUN --full RUN \
        [--repeat RUN] [--out ../docs/evaluation/INCREMENTAL.md]

``--repeat`` is a second full run of the same records: full against full shows how much two
runs differ on their own (the model server is not perfectly repeatable under parallel load),
so the incremental difference can be read against it.

Reported per pair: records labelled in both, category and sentiment agreement, theme and
request-group partitions (adjusted Rand index over the records), canonical asks that are the
same, and per run the time and model calls. Reads only; prints Markdown.
"""

from __future__ import annotations

import argparse
import uuid
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sklearn.metrics import adjusted_rand_score
from sqlalchemy import text

from elucis.db.engine import session_scope, workspace_scope


def _rows(ws: str, query: str, **params: Any) -> list[Any]:
    with session_scope("api") as db:
        workspace_scope(db, uuid.UUID(ws))
        return list(db.execute(text(query), {"w": ws, **params}).all())


def labels(ws: str, run: str) -> dict[str, tuple[str, str, str]]:
    return {
        str(r.record_id): (r.category, r.sentiment, r.method)
        for r in _rows(
            ws,
            "SELECT record_id, category, sentiment, method FROM record_classifications"
            " WHERE workspace_id = :w AND analysis_run_id = :r AND status = 'classified'",
            r=run,
        )
    }


def themes(ws: str, run: str) -> dict[str, str]:
    return {
        str(r.record_id): str(r.theme_id)
        for r in _rows(
            ws,
            "SELECT record_id, theme_id FROM theme_memberships"
            " WHERE workspace_id = :w AND analysis_run_id = :r",
            r=run,
        )
    }


def requests(ws: str, run: str) -> dict[str, tuple[str, str]]:
    return {
        str(r.record_id): (str(r.request_id), r.canonical_ask)
        for r in _rows(
            ws,
            "SELECT record_id, request_id, canonical_ask FROM request_memberships"
            " WHERE workspace_id = :w AND analysis_run_id = :r",
            r=run,
        )
    }


def run_facts(ws: str, run: str) -> dict[str, Any]:
    (row,) = _rows(
        ws,
        "SELECT ar.started_at, ar.finished_at, ar.config, ar.stages,"
        " (SELECT count(*) FROM llm_call_records c WHERE c.workspace_id = :w"
        "   AND c.job_id = ar.job_id AND c.call_id <> 'EMBED') AS chat_calls,"
        " (SELECT count(*) FROM llm_call_records c WHERE c.workspace_id = :w"
        "   AND c.job_id = ar.job_id AND c.call_id = 'EMBED') AS embed_calls"
        " FROM analysis_runs ar WHERE ar.workspace_id = :w AND ar.id = :r",
        r=run,
    )
    seconds = (row.finished_at - row.started_at).total_seconds()
    reused = {k: v.get("counts", {}).get("reused") for k, v in (row.stages or {}).items()}
    return {
        "mode": (row.config or {}).get("mode", "full"),
        "seconds": seconds,
        "chat_calls": row.chat_calls,
        "embed_calls": row.embed_calls,
        "reused_labels": reused.get("classify"),
        "reused_asks": reused.get("requests"),
    }


def _partition(members: dict[str, str], records: list[str]) -> list[str]:
    return [members.get(r, "none") for r in records]


def compare(ws: str, a: str, b: str) -> dict[str, Any]:
    la, lb = labels(ws, a), labels(ws, b)
    both = sorted(la.keys() & lb.keys())
    category = sum(la[r][0] == lb[r][0] for r in both)
    full = sum(la[r][:2] == lb[r][:2] for r in both)
    ta, tb = themes(ws, a), themes(ws, b)
    ra, rb = requests(ws, a), requests(ws, b)
    req_records = sorted(ra.keys() | rb.keys())
    same_asks = sum(1 for r in ra.keys() & rb.keys() if ra[r][1] == rb[r][1])
    differ = Counter((la[r][:2], lb[r][:2]) for r in both if la[r][:2] != lb[r][:2])
    return {
        "records": len(both),
        "only_a": len(la.keys() - lb.keys()),
        "only_b": len(lb.keys() - la.keys()),
        "category": category / len(both) if both else 0.0,
        "label": full / len(both) if both else 0.0,
        "themes_a": len(set(ta.values())),
        "themes_b": len(set(tb.values())),
        "theme_ari": adjusted_rand_score(_partition(ta, both), _partition(tb, both)),
        "grouped_a": len(ta),
        "grouped_b": len(tb),
        "groups_a": len({v[0] for v in ra.values()}),
        "groups_b": len({v[0] for v in rb.values()}),
        "request_ari": adjusted_rand_score(
            _partition({k: v[0] for k, v in ra.items()}, req_records),
            _partition({k: v[0] for k, v in rb.items()}, req_records),
        ),
        "candidates_a": len(ra),
        "candidates_b": len(rb),
        "same_asks": same_asks,
        "asks_in_both": len(ra.keys() & rb.keys()),
        "top_differences": differ.most_common(5),
    }


def _pct(x: float) -> str:
    return f"{100 * x:.1f}%"


def report(ws: str, runs: dict[str, str], pairs: list[tuple[str, str, str]]) -> str:
    lines = [
        "| Run | Mode | Time | Chat calls | Embedding calls | Labels reused | Asks reused |",
        "|---|---|---|---|---|---|---|",
    ]
    for name, run in runs.items():
        f = run_facts(ws, run)
        lines.append(
            f"| {name} | {f['mode']} | {f['seconds'] / 60:.1f} min | {f['chat_calls']} |"
            f" {f['embed_calls']} | {f['reused_labels'] if f['reused_labels'] is not None else '-'} |"
            f" {f['reused_asks'] if f['reused_asks'] is not None else '-'} |"
        )
    lines += [
        "",
        "| Pair | Records in both | Category agrees | Category and sentiment agree |"
        " Themes | Theme ARI | Request groups | Request ARI | Same asks |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    details = []
    for label, a, b in pairs:
        c = compare(ws, runs[a], runs[b])
        lines.append(
            f"| {label} | {c['records']:,} | {_pct(c['category'])} | {_pct(c['label'])} |"
            f" {c['themes_a']} / {c['themes_b']} | {c['theme_ari']:.3f} |"
            f" {c['groups_a']} / {c['groups_b']} | {c['request_ari']:.3f} |"
            f" {c['same_asks']:,} of {c['asks_in_both']:,} |"
        )
        if c["top_differences"]:
            details.append(
                f"- {label}: most common label changes "
                + ", ".join(f"{x[0]} -> {x[1]} ({n})" for x, n in c["top_differences"])
            )
    stamp = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    return "\n".join([*lines, "", *details, "", f"_Measured {stamp}._", ""])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--workspace", required=True)
    parser.add_argument("--incremental", required=True)
    parser.add_argument("--full", required=True)
    parser.add_argument("--repeat")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    runs = {"incremental": args.incremental, "full": args.full}
    pairs = [("incremental vs full", "incremental", "full")]
    if args.repeat:
        runs["full again"] = args.repeat
        pairs.append(("full vs full again", "full", "full again"))
        pairs.append(("incremental vs full again", "incremental", "full again"))
    out = report(args.workspace, runs, pairs)
    print(out)
    if args.out:
        args.out.write_text(out, encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
