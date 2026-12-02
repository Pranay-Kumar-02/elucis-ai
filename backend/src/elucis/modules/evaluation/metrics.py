"""Accuracy metrics for the evaluation report (AIR-20, NFR-28 to NFR-30; milestone 2 step 8).

Plain functions on plain values, tested on hand-computable cases in ``tests/test_metrics.py``:

* ``binary_scores``: precision, recall and F1 for one yes/no decision (issue detection,
  feature-request detection);
* ``pairwise_scores``: pairwise precision, recall and F1 for a grouping (two records in the
  same predicted group count as a "same" decision);
* ``purity``: share of records whose predicted group's majority label matches theirs;
* ``theme_scores``: coverage (share of labelled records in any predicted theme) and purity
  of the assigned ones;
* ``cohen_kappa``: agreement between two labellers, beyond chance.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Hashable, Mapping, Sequence
from dataclasses import dataclass
from itertools import combinations
from typing import Any


@dataclass(frozen=True, slots=True)
class Scores:
    tp: int
    fp: int
    fn: int
    tn: int

    @property
    def n(self) -> int:
        return self.tp + self.fp + self.fn + self.tn

    @property
    def precision(self) -> float | None:
        return self.tp / (self.tp + self.fp) if self.tp + self.fp else None

    @property
    def recall(self) -> float | None:
        return self.tp / (self.tp + self.fn) if self.tp + self.fn else None

    @property
    def f1(self) -> float | None:
        p, r = self.precision, self.recall
        if p is None or r is None or p + r == 0:
            return None
        return 2 * p * r / (p + r)


def binary_scores(pairs: Sequence[tuple[bool, bool]]) -> Scores:
    """``pairs`` = [(truth, prediction)]."""
    tp = sum(1 for t, p in pairs if t and p)
    fp = sum(1 for t, p in pairs if not t and p)
    fn = sum(1 for t, p in pairs if t and not p)
    tn = sum(1 for t, p in pairs if not t and not p)
    return Scores(tp, fp, fn, tn)


def pairwise_scores(truth: Mapping[Any, Any], predicted: Mapping[Any, Any]) -> Scores:
    """Over records present in both mappings: a pair is positive when both records share a
    group. TP = same truth and same prediction; FP = same prediction only; FN = same truth
    only; TN = different in both."""
    items = sorted((k for k in truth if k in predicted), key=str)
    pairs = [
        (truth[a] == truth[b], predicted[a] == predicted[b]) for a, b in combinations(items, 2)
    ]
    return binary_scores(pairs)


def purity(truth: Mapping[Any, Any], predicted: Mapping[Any, Any]) -> float | None:
    items = [k for k in truth if k in predicted]
    if not items:
        return None
    by_group: dict[Hashable, Counter[Hashable]] = {}
    for k in items:
        by_group.setdefault(predicted[k], Counter())[truth[k]] += 1
    return sum(c.most_common(1)[0][1] for c in by_group.values()) / len(items)


def theme_scores(
    truth: Mapping[Any, Any], predicted: Mapping[Any, Any | None]
) -> tuple[float | None, float | None]:
    """(coverage, purity) over the labelled records: coverage is the share that is in any
    predicted theme (``None`` or missing = unassigned); purity is over the assigned ones."""
    if not truth:
        return None, None
    assigned = {k: predicted[k] for k in truth if predicted.get(k) is not None}
    return len(assigned) / len(truth), purity({k: truth[k] for k in assigned}, assigned)


def cohen_kappa(a: Sequence[Hashable], b: Sequence[Hashable]) -> float | None:
    if len(a) != len(b) or not a:
        return None
    n = len(a)
    observed = sum(1 for x, y in zip(a, b, strict=True) if x == y) / n
    ca, cb = Counter(a), Counter(b)
    expected = sum(ca[k] * cb[k] for k in set(ca) | set(cb)) / (n * n)
    return 1.0 if expected == 1 else (observed - expected) / (1 - expected)


def adjusted_rand(truth: Mapping[Any, Any], predicted: Mapping[Any, Any]) -> float | None:
    """Adjusted Rand index over records present in both mappings (EXP-06). Unassigned
    records are passed in as their own predicted label; 1.0 = identical grouping."""
    from sklearn.metrics import adjusted_rand_score  # noqa: PLC0415 - only the sweep needs it

    items = sorted((k for k in truth if k in predicted), key=str)
    if len(items) < 2:
        return None
    return float(
        adjusted_rand_score([str(truth[k]) for k in items], [str(predicted[k]) for k in items])
    )
