"""EXP-06: tune theme clustering and request grouping on the team's labels (IMP-40).

Reads the current analysis run of one workspace (record vectors, request memberships and
their canonical asks) and a labels CSV in the labelling-sheet format
(docs/evaluation/LABELLING_GUIDE.md: ``theme_group`` and ``request_group``), splits the
labels into a tuning part and a held-out part (``modules/evaluation/split.py``), runs the
sweeps (``modules/evaluation/sweep.py``) and writes ``docs/evaluation/TUNING_REPORT.md``.

Without labels it writes "not measured" plus a label-free coverage table, and recommends
nothing. It never changes a production setting: the report proposes, the owner decides.

Usage (from backend/)::

    uv run python scripts/tune_clustering.py --workspace "Evaluation" --labels ../data/evaluation/labels.csv
"""

from __future__ import annotations

import argparse
import csv
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
from sqlalchemy import Engine, and_, create_engine, select, text

from elucis.ai.ollama import OllamaClient
from elucis.core.config import REPO_ROOT, get_settings
from elucis.db.engine import normalise_url
from elucis.db.models import (
    AnalysisRun,
    FeedbackRecord,
    RecordClassification,
    RecordEmbedding,
    RequestMembership,
    Workspace,
)
from elucis.db.models._common import CURRENT_EMBEDDING_MODEL
from elucis.modules.analysis.embedding import embed_texts
from elucis.modules.analysis.themes import ThemeParams, cluster_with
from elucis.modules.evaluation.split import DEFAULT_SEED, split_records
from elucis.modules.evaluation.sweep import (
    MIN_COVERAGE,
    Score,
    sweep_requests,
    sweep_themes,
    theme_configs,
)

REPORT = REPO_ROOT / "docs" / "evaluation" / "TUNING_REPORT.md"
SPLIT_FILE = REPO_ROOT / "data" / "evaluation" / "split.csv"


def fmt(x: float | None) -> str:
    return "n/a" if x is None else f"{x:.2f}"


def load_labels(path: Path | None) -> tuple[dict[str, str], dict[str, str]]:
    """({record_id: theme_group}, {record_id: request_group})."""
    if path is None or not path.exists():
        return {}, {}
    themes, requests = {}, {}
    with path.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            rid = (row.get("record_id") or "").strip()
            if not rid:
                continue
            if (row.get("theme_group") or "").strip():
                themes[rid] = row["theme_group"].strip().casefold()
            if (row.get("request_group") or "").strip():
                requests[rid] = row["request_group"].strip().casefold()
    return themes, requests


def load_run(engine: Engine, workspace: str) -> tuple[list[str], np.ndarray, list[str], list[str]]:
    """(record ids, their vectors, request record ids, their canonical asks), all keyed by
    the source file's record ID, for the workspace's current run."""
    with engine.begin() as conn:
        try:
            where = Workspace.id == uuid.UUID(workspace)
        except ValueError:
            where = Workspace.name == workspace
        found = conn.execute(
            select(Workspace.id, Workspace.current_analysis_run_id).where(where)
        ).all()
        if len(found) > 1:
            raise SystemExit(
                f"{len(found)} workspaces are named {workspace!r}; pass the workspace ID instead"
            )
        ws = found[0] if found else None
        if ws is None or ws.current_analysis_run_id is None:
            raise SystemExit(f"workspace {workspace!r} not found or has no successful analysis run")
        conn.execute(text("SELECT set_config('app.workspace_id', :ws, true)"), {"ws": str(ws.id)})
        run = conn.execute(
            select(AnalysisRun.id).where(AnalysisRun.id == ws.current_analysis_run_id)
        ).scalar_one()
        fr, rc, emb, rm = FeedbackRecord, RecordClassification, RecordEmbedding, RequestMembership
        rows = conn.execute(
            select(fr.source_record_id, fr.id, emb.embedding)
            .join(
                rc,
                and_(
                    rc.workspace_id == fr.workspace_id,
                    rc.record_id == fr.id,
                    rc.analysis_run_id == run,
                ),
            )
            .join(
                emb,
                and_(
                    emb.workspace_id == fr.workspace_id,
                    emb.record_id == fr.id,
                    emb.model_id == CURRENT_EMBEDDING_MODEL,
                ),
            )
            .where(fr.workspace_id == ws.id, rc.status == "classified")
            .order_by(fr.id)
        ).all()
        asks = conn.execute(
            select(fr.source_record_id, fr.id, rm.canonical_ask)
            .join(rm, and_(rm.workspace_id == fr.workspace_id, rm.record_id == fr.id))
            .where(fr.workspace_id == ws.id, rm.analysis_run_id == run)
            .order_by(fr.id)
        ).all()
    ids = [r.source_record_id or str(r.id) for r in rows]
    vectors = (
        np.array([np.asarray(r.embedding, dtype=float) for r in rows]) if rows else np.zeros((0, 1))
    )
    return (
        ids,
        vectors,
        [a.source_record_id or str(a.id) for a in asks],
        [a.canonical_ask for a in asks],
    )


def _score_row(name: str, s: Score) -> str:
    return (
        f"| {name} | {s.coverage:.0%} | {s.groups} | {fmt(s.ari)} | {fmt(s.purity)} | "
        f"{fmt(s.pairwise_precision)} | {fmt(s.pairwise_recall)} | {fmt(s.pairwise_f1)} |"
    )


HEADER = "| Setting | Coverage | Groups | ARI | Purity | Pairwise precision | Pairwise recall | Pairwise F1 |\n|---|---|---|---|---|---|---|---|"


def build_report(
    workspace: str,
    ids: list[str],
    vectors: np.ndarray,
    request_ids: list[str],
    asks: list[str],
    theme_truth: dict[str, str],
    request_truth: dict[str, str],
    embed: Callable[[list[str]], list[list[float]]],
    split_file: Path | None = SPLIT_FILE,
) -> str:
    lines = [
        "# Clustering tuning report (EXP-06, IMP-40)",
        "",
        f"Generated {datetime.now(UTC).strftime('%d %b %Y %H:%M UTC')} by `scripts/tune_clustering.py` for workspace "
        f'"{workspace}" ({len(ids)} classified records with vectors, {len(asks)} request records).',
        "",
        "Method: every configuration clusters all records; labels only score. Selection uses the "
        "tuning part; the held-out part is evaluated once, for the chosen and the current setting. "
        f"Themes: coverage ≥ {MIN_COVERAGE:.0%} and purity ≥ the current setting's, then the highest "
        "ARI. Requests: the highest pairwise F1. Nothing here changes a production setting.",
        "",
    ]
    # ---------------------------------------------------------------- themes
    lines += ["## Themes", ""]
    labelled = {r: g for r, g in theme_truth.items() if r in set(ids)}
    if len(labelled) < 2 or len(set(labelled.values())) < 2:
        lines += [
            "**Not measured:** no `theme_group` labels for records of this run (at least two "
            "groups are needed). Label a theme sample with LABELLING_GUIDE.md.",
            "",
            "Label-free coverage of a few settings (**no selection: coverage alone is not quality**; "
            "a setting can cover everything by merging unrelated records):",
            "",
            "| Setting | Coverage | Themes |",
            "|---|---|---|",
        ]
        for params in (
            ThemeParams(),
            ThemeParams(selection="leaf"),
            ThemeParams(second_pass=True),
            ThemeParams(assign_threshold=0.70),
        ):
            labels = cluster_with(vectors, params).labels
            lines.append(
                f"| `{params.label()}` | {float((labels >= 0).mean()) if len(labels) else 0:.0%} | {len({int(x) for x in labels if x >= 0})} |"
            )
    else:
        split = split_records(labelled)
        if split_file is not None:
            split_file.parent.mkdir(parents=True, exist_ok=True)
            with split_file.open("w", encoding="utf-8", newline="") as handle:
                writer = csv.writer(handle)
                writer.writerow(["record_id", "kind", "group", "part"])
                for rid, group in sorted(labelled.items()):
                    writer.writerow(
                        [rid, "theme", group, "tuning" if rid in split.tuning else "held_out"]
                    )
        result = sweep_themes(ids, vectors, labelled, split.tuning, split.held_out, theme_configs())
        lines += [
            f"Labelled records: {len(labelled)} in {len(set(labelled.values()))} groups; tuning {len(split.tuning)}, "
            f"held-out {len(split.held_out)} (seed `{DEFAULT_SEED}`).",
            "",
            "Top 10 settings on the **tuning** labels (by ARI):",
            "",
            HEADER,
        ]
        top = sorted(
            result.rows, key=lambda r: r[1].ari if r[1].ari is not None else -1, reverse=True
        )[:10]
        lines += [_score_row(f"`{p.label()}`", s) for p, s in top]
        base = next(s for p, s in result.rows if p == result.baseline)
        lines += [
            "",
            "Current setting on the tuning labels:",
            "",
            HEADER,
            _score_row(f"`{result.baseline.label()}`", base),
            "",
        ]
        lines += [f"**Selection:** {result.reason}", ""]
        lines += ["**Held-out** (looked at once):", "", HEADER]
        if result.chosen is not None:
            lines.append(_score_row(f"chosen `{result.chosen.label()}`", result.held_out["chosen"]))
        lines.append(_score_row(f"current `{result.baseline.label()}`", result.held_out["current"]))
        if result.chosen is not None:
            uses_assignment = result.chosen.assign_threshold is not None
            lines += [
                "",
                f"Stable across two runs: {'yes' if result.stable else 'no'}.",
                "",
                f"**Proposed decision:** use `{result.chosen.label()}` for themes"
                + (
                    " (includes nearest-theme assignment, which is not in D03: a proposed design change)"
                    if uses_assignment
                    else ""
                )
                + ", if the held-out row is at least as good as the current one. Owner approval needed before the job uses it.",
            ]
    # ---------------------------------------------------------------- requests
    lines += ["", "## Request grouping", ""]
    rlabelled = {r: g for r, g in request_truth.items() if r in set(request_ids)}
    if len(rlabelled) < 2 or len(set(rlabelled.values())) < 2:
        lines.append(
            "**Not measured:** no `request_group` labels for request records of this run. "
            "Label request groups with LABELLING_GUIDE.md."
        )
    else:
        keep = [i for i, rid in enumerate(request_ids) if rid in rlabelled]
        rids = [request_ids[i] for i in keep]
        rvectors = np.array(embed([asks[i] for i in keep]))
        rsplit = split_records(rlabelled)
        rresult = sweep_requests(rids, rvectors, rlabelled, rsplit.tuning, rsplit.held_out)
        lines += [
            f"Labelled request records: {len(rlabelled)} in {len(set(rlabelled.values()))} groups; tuning "
            f"{len(rsplit.tuning)}, held-out {len(rsplit.held_out)}.",
            "",
            "On the **tuning** labels:",
            "",
            HEADER,
        ]
        lines += [_score_row(f"threshold {t:.2f}, {link}", s) for (t, link), s in rresult.rows]
        lines += ["", "**Held-out** (looked at once):", "", HEADER]
        if rresult.chosen is not None:
            lines.append(
                _score_row(
                    f"chosen {rresult.chosen[0]:.2f}, {rresult.chosen[1]}",
                    rresult.held_out["chosen"],
                )
            )
        lines.append(_score_row("current 0.25, average", rresult.held_out["current"]))
        if rresult.chosen is not None:
            lines += [
                "",
                f"**Proposed decision:** request threshold {rresult.chosen[0]:.2f} with {rresult.chosen[1]} linkage, "
                "if the held-out row is at least as good as the current one. Owner approval needed.",
            ]
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--workspace", required=True, help="workspace name or ID")
    parser.add_argument("--labels", type=Path)
    parser.add_argument("--out", type=Path, default=REPORT)
    args = parser.parse_args()
    settings = get_settings()
    engine = create_engine(normalise_url(settings.database_url.get_secret_value()))  # type: ignore[union-attr]
    ids, vectors, request_ids, asks = load_run(engine, args.workspace)
    theme_truth, request_truth = load_labels(args.labels)
    with OllamaClient(settings) as client:
        report = build_report(
            args.workspace, ids, vectors, request_ids, asks, theme_truth, request_truth,
            embed=lambda texts: [v for i in range(0, len(texts), 64) for v in embed_texts(client, texts[i : i + 64])],
        )  # fmt: skip
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(report, encoding="utf-8")
    print(f"report: {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
