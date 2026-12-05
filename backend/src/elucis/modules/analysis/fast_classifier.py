"""The fast classifier: SVC-09 Stage A in front of CP-02 (IMP-55).

Two calibrated multinomial logistic regressions on the record embeddings, one for the category
and one for the sentiment (D03 SVC-09: "separate models for category and sentiment"). A record
is labelled here only when both calibrated probabilities reach the threshold chosen on
validation data; every other record goes to CP-02 as before. Such labels are stored with
``method='classifier'``, the smaller of the two probabilities as ``confidence`` and
``calibrated=true``, so nothing presents them as model (LLM) output.

The artifact is plain arrays (``fast_classifier.npz``) plus a JSON card with its training data
and validation results, written by ``scripts/train_fast_classifier.py``. Prediction is a few
matrix products in numpy, the same arithmetic as scikit-learn's ``CalibratedClassifierCV``
with sigmoid calibration (checked in ``tests/test_fast_classifier.py``); nothing is unpickled.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

import numpy as np

from elucis.ai.prompts import ISSUE_CATEGORIES

ARTIFACT = Path(__file__).with_name("fast_classifier.npz")
CARD = Path(__file__).with_name("fast_classifier.json")


@dataclass(frozen=True, slots=True)
class CalibratedLinear:
    """A ``CalibratedClassifierCV`` of logistic regressions with sigmoid calibration, as
    arrays: one linear model and one sigmoid per class for each cross-validation fold."""

    classes: tuple[str, ...]
    coef: np.ndarray  # (folds, classes, dimension)
    intercept: np.ndarray  # (folds, classes)
    a: np.ndarray  # (folds, classes) sigmoid slope
    b: np.ndarray  # (folds, classes) sigmoid offset

    def proba(self, x: np.ndarray) -> np.ndarray:
        """(records, classes) calibrated probabilities, averaged over the folds."""
        scores = np.einsum("nd,fkd->fnk", x, self.coef) + self.intercept[:, None, :]
        p = 1.0 / (1.0 + np.exp(self.a[:, None, :] * scores + self.b[:, None, :]))
        total = p.sum(axis=2, keepdims=True)
        p = np.divide(p, total, out=np.full_like(p, 1.0 / len(self.classes)), where=total != 0)
        return np.asarray(p.mean(axis=0))

    @classmethod
    def from_sklearn(cls, model: Any) -> CalibratedLinear:
        folds = model.calibrated_classifiers_
        return cls(
            classes=tuple(str(c) for c in model.classes_),
            coef=np.stack([f.estimator.coef_ for f in folds]).astype(np.float32),
            intercept=np.stack([f.estimator.intercept_ for f in folds]).astype(np.float32),
            a=np.array([[c.a_ for c in f.calibrators] for f in folds], dtype=np.float32),
            b=np.array([[c.b_ for c in f.calibrators] for f in folds], dtype=np.float32),
        )

    def arrays(self, prefix: str) -> dict[str, np.ndarray]:
        return {
            f"{prefix}_classes": np.array(self.classes),
            f"{prefix}_coef": self.coef,
            f"{prefix}_intercept": self.intercept,
            f"{prefix}_a": self.a,
            f"{prefix}_b": self.b,
        }

    @classmethod
    def from_arrays(cls, data: Any, prefix: str) -> CalibratedLinear:
        return cls(
            classes=tuple(str(c) for c in data[f"{prefix}_classes"]),
            coef=data[f"{prefix}_coef"],
            intercept=data[f"{prefix}_intercept"],
            a=data[f"{prefix}_a"],
            b=data[f"{prefix}_b"],
        )


@dataclass(frozen=True, slots=True)
class FastLabel:
    category: str
    sentiment: str
    confidence: float  # the smaller of the two calibrated probabilities


@dataclass(frozen=True, slots=True)
class ReviewScores:
    category: float  # probability for the label's category
    sentiment: float  # probability for the label's sentiment
    issue: float  # probability that the record is an issue (bug, usability, performance)
    request: float  # probability that it is a feature request
    disagreement: float  # the larger gap between those two and what the label says


@dataclass(frozen=True, slots=True)
class FastClassifier:
    version: str
    embedding_model: str
    threshold: float
    category: CalibratedLinear
    sentiment: CalibratedLinear

    def label(self, vectors: np.ndarray) -> list[FastLabel | None]:
        """A label for each record both models are sure about, ``None`` for the rest."""
        if len(vectors) == 0:
            return []
        pc = self.category.proba(vectors)
        ps = self.sentiment.proba(vectors)
        out: list[FastLabel | None] = []
        for c_row, s_row in zip(pc, ps, strict=True):
            ci, si = int(c_row.argmax()), int(s_row.argmax())
            confidence = float(min(c_row[ci], s_row[si]))
            accepted = confidence >= self.threshold
            out.append(
                FastLabel(self.category.classes[ci], self.sentiment.classes[si], confidence)
                if accepted
                else None
            )
        return out

    def review_scores(
        self, vectors: np.ndarray, labels: list[tuple[str, str]]
    ) -> list[ReviewScores]:
        """How the classifier sees each given (category, sentiment) (IMP-59): its probability
        for that category, how strongly it contradicts the label on issue or request, and
        its probability for that sentiment (0 for a value it has no class for)."""
        if len(vectors) == 0:
            return []
        pc = self.category.proba(vectors)
        ps = self.sentiment.proba(vectors)
        classes = self.category.classes
        issue = [i for i, c in enumerate(classes) if c in ISSUE_CATEGORIES]
        request = classes.index("feature_request") if "feature_request" in classes else None
        out = []
        for c_row, s_row, (category, sentiment) in zip(pc, ps, labels, strict=True):
            p_issue = float(c_row[issue].sum())
            p_request = float(c_row[request]) if request is not None else 0.0
            out.append(
                ReviewScores(
                    category=float(c_row[classes.index(category)]) if category in classes else 0.0,
                    sentiment=(
                        float(s_row[self.sentiment.classes.index(sentiment)])
                        if sentiment in self.sentiment.classes
                        else 0.0
                    ),
                    issue=p_issue,
                    request=p_request,
                    disagreement=max(
                        abs(p_issue - float(category in ISSUE_CATEGORIES)),
                        abs(p_request - float(category == "feature_request")),
                    ),
                )
            )
        return out

    def top(self, vector: np.ndarray, n: int = 3) -> dict[str, list[tuple[str, float]]]:
        """The classifier's most likely categories and sentiments for one record."""
        x = vector[None, :]
        return {
            name: sorted(
                zip(model.classes, (float(p) for p in model.proba(x)[0]), strict=True),
                key=lambda pair: -pair[1],
            )[:n]
            for name, model in (("category", self.category), ("sentiment", self.sentiment))
        }

    def save(self, artifact: Path = ARTIFACT, card: Path = CARD, **details: Any) -> None:
        arrays = {**self.category.arrays("category"), **self.sentiment.arrays("sentiment")}
        np.savez_compressed(artifact, allow_pickle=False, **arrays)
        meta = {
            "version": self.version,
            "embedding_model": self.embedding_model,
            "threshold": self.threshold,
            **details,
        }
        card.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8", newline="\n")


def load(artifact: Path = ARTIFACT, card: Path = CARD) -> FastClassifier:
    meta = json.loads(card.read_text(encoding="utf-8"))
    with np.load(artifact, allow_pickle=False) as data:
        return FastClassifier(
            version=str(meta["version"]),
            embedding_model=str(meta["embedding_model"]),
            threshold=float(meta["threshold"]),
            category=CalibratedLinear.from_arrays(data, "category"),
            sentiment=CalibratedLinear.from_arrays(data, "sentiment"),
        )


@cache
def shipped() -> FastClassifier:
    """The classifier committed with the code (loaded once per process)."""
    return load()
