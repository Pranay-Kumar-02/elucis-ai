"""EXP-06 parameter sweeps for themes and request grouping (IMP-40).

Method (fixed before any labels exist, so the result cannot be steered):

1. Cluster **all** records once per configuration. Clustering is unsupervised; labels are
   only used to score.
2. Score every configuration on the **tuning** part of the labels.
3. Choose with the rule below. Look at the **held-out** part only once: for the chosen
   configuration and for the current production setting, side by side.

Themes: a configuration qualifies when coverage (share of all records in a theme) is at least
70% (D03 EXP-06) and its purity on the tuning labels is not below the current setting's; among
those, the highest adjusted Rand index wins. If none qualifies, nothing is recommended.

Requests: the threshold and linkage with the highest pairwise F1 on the tuning labels.

Unassigned records count as singletons (each its own predicted group), so leaving records
out is never rewarded by ARI or pairwise precision.
"""

from __future__ import annotations

import itertools
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from elucis.modules.analysis.requests import DISTANCE_THRESHOLD, group_asks
from elucis.modules.analysis.themes import ThemeParams, cluster_with
from elucis.modules.evaluation.metrics import adjusted_rand, pairwise_scores, purity

MIN_COVERAGE = 0.70  # D03 EXP-06 (design proposal)

THEME_GRID: dict[str, Sequence[Any]] = {
    "pca_components": (20, 50, None),
    "min_cluster_size": (5, 10, 15, None),  # None = max(5, n/200)
    "selection": ("eom", "leaf"),
    "min_samples": (None, 1),
    "second_pass": (False, True),
    "assign_threshold": (None, 0.60, 0.70, 0.80),
}
REQUEST_THRESHOLDS = (0.15, 0.20, 0.25, 0.30, 0.35, 0.40, 0.45)
REQUEST_LINKAGES = ("average", "complete")


def theme_configs(grid: Mapping[str, Sequence[Any]] = THEME_GRID) -> list[ThemeParams]:
    keys = list(grid)
    return [
        ThemeParams(**dict(zip(keys, values, strict=True)))
        for values in itertools.product(*grid.values())
    ]


@dataclass(frozen=True, slots=True)
class Score:
    coverage: float
    ari: float | None
    purity: float | None
    pairwise_precision: float | None
    pairwise_recall: float | None
    pairwise_f1: float | None
    groups: int


def _predicted(ids: Sequence[str], labels: np.ndarray) -> dict[str, str]:
    """Record -> predicted group, unassigned records as singletons."""
    return {
        rid: (f"g{int(lab)}" if lab >= 0 else f"single:{rid}")
        for rid, lab in zip(ids, labels, strict=True)
    }


def score(
    ids: Sequence[str], labels: np.ndarray, truth: Mapping[str, str], subset: Iterable[str]
) -> Score:
    keep = set(subset)
    predicted = _predicted(ids, labels)
    t = {r: g for r, g in truth.items() if r in keep and r in predicted}
    p = {r: predicted[r] for r in t}
    assigned = {r: g for r, g in p.items() if not g.startswith("single:")}
    pw = pairwise_scores(t, p)
    return Score(
        coverage=float((labels >= 0).mean()) if len(labels) else 0.0,
        ari=adjusted_rand(t, p),
        purity=purity({r: t[r] for r in assigned}, assigned),
        pairwise_precision=pw.precision,
        pairwise_recall=pw.recall,
        pairwise_f1=pw.f1,
        groups=len({int(x) for x in labels if x >= 0}),
    )


@dataclass
class ThemeSweep:
    rows: list[tuple[ThemeParams, Score]] = field(default_factory=list)
    chosen: ThemeParams | None = None
    baseline: ThemeParams = field(default_factory=ThemeParams)
    held_out: dict[str, Score] = field(default_factory=dict)  # "chosen" / "current"
    stable: bool | None = None
    reason: str = ""


def sweep_themes(  # noqa: PLR0917 - one experiment's inputs
    ids: Sequence[str],
    vectors: np.ndarray,
    truth: Mapping[str, str],
    tuning: Iterable[str],
    held_out: Iterable[str],
    configs: Sequence[ThemeParams] | None = None,
    cluster: Callable[[np.ndarray, ThemeParams], Any] = cluster_with,
) -> ThemeSweep:
    tuning, held_out = set(tuning), set(held_out)
    configs = list(configs if configs is not None else theme_configs())
    baseline = ThemeParams()
    if baseline not in configs:
        configs.insert(0, baseline)
    labels_of: dict[ThemeParams, np.ndarray] = {}
    result = ThemeSweep(baseline=baseline)
    for params in configs:
        labels = cluster(vectors, params).labels
        labels_of[params] = labels
        result.rows.append((params, score(ids, labels, truth, tuning)))
    base_score = next(s for p, s in result.rows if p == baseline)
    floor = base_score.purity if base_score.purity is not None else 0.0
    qualifying = [
        (p, s) for p, s in result.rows
        if s.coverage >= MIN_COVERAGE and s.ari is not None and (s.purity or 0.0) >= floor
    ]  # fmt: skip
    if not qualifying:
        result.reason = (
            f"No configuration reached {MIN_COVERAGE:.0%} coverage with purity at least the "
            f"current setting's ({floor:.2f}) on the tuning labels; nothing is recommended."
        )
        result.held_out["current"] = score(ids, labels_of[baseline], truth, held_out)
        return result
    chosen, _ = max(qualifying, key=lambda ps: (ps[1].ari or -1.0, ps[1].coverage))
    result.chosen = chosen
    result.held_out = {
        "chosen": score(ids, labels_of[chosen], truth, held_out),
        "current": score(ids, labels_of[baseline], truth, held_out),
    }
    again = cluster(vectors, chosen).labels  # EXP-06: stability across 2 runs
    result.stable = bool(np.array_equal(again, labels_of[chosen]))
    result.reason = "Highest ARI among configurations with coverage ≥ 70% and purity ≥ current."
    return result


@dataclass
class RequestSweep:
    rows: list[tuple[tuple[float, str], Score]] = field(default_factory=list)
    chosen: tuple[float, str] | None = None
    held_out: dict[str, Score] = field(default_factory=dict)


def sweep_requests(
    ids: Sequence[str],
    vectors: np.ndarray,
    truth: Mapping[str, str],
    tuning: Iterable[str],
    held_out: Iterable[str],
) -> RequestSweep:
    tuning, held_out = set(tuning), set(held_out)
    result = RequestSweep()
    labels_of: dict[tuple[float, str], np.ndarray] = {}
    for setting in itertools.product(REQUEST_THRESHOLDS, REQUEST_LINKAGES):
        labels = group_asks(vectors, threshold=setting[0], linkage=setting[1])
        labels_of[setting] = labels
        result.rows.append((setting, score(ids, labels, truth, tuning)))
    scored = [(s, sc) for s, sc in result.rows if sc.pairwise_f1 is not None]
    current = (DISTANCE_THRESHOLD, "average")
    result.held_out["current"] = score(ids, labels_of[current], truth, held_out)
    if scored:
        result.chosen = max(
            scored, key=lambda r: (r[1].pairwise_f1 or 0.0, -abs(r[0][0] - DISTANCE_THRESHOLD))
        )[0]
        result.held_out["chosen"] = score(ids, labels_of[result.chosen], truth, held_out)
    return result
