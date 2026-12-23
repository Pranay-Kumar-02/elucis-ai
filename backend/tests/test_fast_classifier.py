"""The fast classifier (SVC-09 Stage A, IMP-55): the numpy predictor matches scikit-learn, the
threshold decides what is labelled, and the artifact round-trips without pickles."""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from sklearn.calibration import CalibratedClassifierCV
from sklearn.linear_model import LogisticRegression
from sqlalchemy import Engine, text

from elucis.core.config import Settings
from elucis.modules.analysis.fast_classifier import (
    CalibratedLinear,
    FastClassifier,
    load,
    shipped,
)
from tests.fakes import FakeGateway
from tests.schema_seed import bind
from tests.test_themes import _rows, _run, _work, analysed  # noqa: F401 - shared fixture

CATEGORIES = ["bug_report", "feature_request", "praise"]
SENTIMENTS = ["negative", "neutral", "positive"]


def _data(seed: int = 0) -> tuple[np.ndarray, list[str], list[str]]:
    """Three separable clusters on the unit sphere, like normalised embeddings."""
    rng = np.random.default_rng(seed)
    centres = rng.normal(size=(3, 16))
    which = rng.integers(0, 3, size=600)
    x = centres[which] + 0.3 * rng.normal(size=(600, 16))
    x /= np.linalg.norm(x, axis=1, keepdims=True)
    return x.astype(np.float32), [CATEGORIES[i] for i in which], [SENTIMENTS[i] for i in which]


def _model(x: np.ndarray, y: list[str]) -> CalibratedClassifierCV:
    return CalibratedClassifierCV(
        LogisticRegression(C=10.0, max_iter=2000), method="sigmoid", cv=3
    ).fit(x, y)


@pytest.fixture(scope="module")
def trained() -> tuple[FastClassifier, CalibratedClassifierCV, np.ndarray]:
    x, y_cat, y_sent = _data()
    cat = _model(x, y_cat)
    fast = FastClassifier(
        version="test",
        embedding_model="test-embedder",
        threshold=0.9,
        category=CalibratedLinear.from_sklearn(cat),
        sentiment=CalibratedLinear.from_sklearn(_model(x, y_sent)),
    )
    return fast, cat, x


def test_probabilities_match_scikit_learn(
    trained: tuple[FastClassifier, CalibratedClassifierCV, np.ndarray],
) -> None:
    fast, cat, x = trained
    assert fast.category.classes == tuple(cat.classes_)
    assert np.abs(fast.category.proba(x) - cat.predict_proba(x)).max() < 1e-5


def test_only_records_both_models_are_sure_about_are_labelled(
    trained: tuple[FastClassifier, CalibratedClassifierCV, np.ndarray],
) -> None:
    fast, _, x = trained
    labels = fast.label(x)
    pc, ps = fast.category.proba(x), fast.sentiment.proba(x)
    for label, c_row, s_row in zip(labels, pc, ps, strict=True):
        confidence = min(c_row.max(), s_row.max())
        if confidence >= fast.threshold:
            assert label is not None
            assert label.category == fast.category.classes[int(c_row.argmax())]
            assert label.sentiment == fast.sentiment.classes[int(s_row.argmax())]
            assert label.confidence == pytest.approx(confidence)
        else:
            assert label is None
    # an ambiguous point (between all clusters) is left to CP-02
    middle = x.mean(axis=0, keepdims=True)
    middle /= np.linalg.norm(middle)
    strict = FastClassifier("t", "e", 0.99, fast.category, fast.sentiment)
    assert strict.label(middle) == [None]
    assert fast.label(np.zeros((0, x.shape[1]), dtype=np.float32)) == []


def test_the_artifact_round_trips_without_pickles(
    trained: tuple[FastClassifier, CalibratedClassifierCV, np.ndarray], tmp_path: Path
) -> None:
    fast, _, x = trained
    fast.save(tmp_path / "fc.npz", tmp_path / "fc.json", note="test")
    again = load(tmp_path / "fc.npz", tmp_path / "fc.json")
    assert (again.version, again.embedding_model, again.threshold) == ("test", "test-embedder", 0.9)
    before, after = fast.label(x), again.label(x)
    assert [(a and (a.category, a.sentiment)) for a in after] == [
        (b and (b.category, b.sentiment)) for b in before
    ]
    assert [a.confidence for a in after if a] == pytest.approx([b.confidence for b in before if b])
    with np.load(tmp_path / "fc.npz", allow_pickle=False) as data:  # plain arrays only
        assert set(data.files) >= {"category_coef", "sentiment_b"}


def test_the_shipped_artifact_fits_the_current_embeddings() -> None:
    from elucis.db.models._common import CURRENT_EMBEDDING_MODEL, EMBEDDING_DIMENSION  # noqa: PLC0415

    fast = shipped()
    assert fast.embedding_model == CURRENT_EMBEDDING_MODEL
    assert fast.category.coef.shape[2] == EMBEDDING_DIMENSION
    assert set(fast.category.classes) <= {
        "bug_report",
        "feature_request",
        "usability_issue",
        "performance_issue",
        "praise",
        "question",
        "other",
    }
    assert set(fast.sentiment.classes) <= {"positive", "neutral", "negative", "mixed"}
    assert 0.5 <= fast.threshold < 1.0


# ---------------------------------------------------------------- in an analysis run (DB)


def _with_threshold(owner_engine: Engine, ws: str, run_id: str, threshold: float) -> None:
    """Switch the fast classifier on in the run's config snapshot, as FAST_CLASSIFIER=true
    would when the run is created, at a chosen threshold."""
    fast = {"version": shipped().version, "threshold": threshold}
    with owner_engine.begin() as conn:
        bind(conn, uuid.UUID(ws))
        conn.execute(
            text(
                "UPDATE analysis_runs SET config = config || jsonb_build_object("
                "'fast_classifier', CAST(:fast AS jsonb)) WHERE id = :r"
            ),
            {"fast": json.dumps(fast), "r": run_id},
        )


@pytest.mark.db
def test_confident_records_skip_cp02_and_say_so(
    analysed: dict[str, Any],  # noqa: F811
    worker_engine: Engine,
    owner_engine: Engine,
    api_settings: Settings,
) -> None:
    """Threshold 0: every record is labelled by the classifier, with method, confidence and
    calibrated stored, and no CP-02 call is made. At the median confidence the records split
    by confidence, and only the others cost CP-02 calls."""
    owner, ws = analysed["owner"], analysed["ws"]
    sql = (
        "SELECT record_id, method, confidence, calibrated, status FROM record_classifications"
        " WHERE analysis_run_id = :r"
    )
    first = _run(owner, ws)
    _with_threshold(owner_engine, ws, first, 0.0)
    gateway = FakeGateway()
    _work(worker_engine, api_settings, gateway)
    run = owner.call("GET", f"/workspaces/{ws}/analysis-runs/{first}").json()
    assert run["status"] == "succeeded"
    rows = _rows(owner_engine, ws, sql, r=uuid.UUID(first))
    assert rows and all(r.method == "classifier" and r.calibrated for r in rows)
    assert all(0 <= r.confidence <= 1 for r in rows)
    assert not any(name.startswith("Cp02Out") for name in gateway.chat_calls)
    assert run["report"]["by_classifier"] == run["report"]["classified"] == len(rows)
    record = owner.call("GET", f"/workspaces/{ws}/feedback/{rows[0].record_id}").json()
    assert record["label_method"] == "classifier"

    confidence = {r.record_id: r.confidence for r in rows}
    middle = float(np.median(list(confidence.values())))
    # A full run: its threshold is changed after it was created, which the reuse check of an
    # incremental run (IMP-86) cannot see.
    r = owner.call("POST", f"/workspaces/{ws}/analysis-runs", json={"mode": "full"})
    second = str(r.json()["resource_id"])
    _with_threshold(owner_engine, ws, second, middle)
    gateway = FakeGateway()
    _work(worker_engine, api_settings, gateway)
    rows = _rows(owner_engine, ws, sql, r=uuid.UUID(second))
    by_method = {r.record_id: r.method for r in rows}
    for record_id, c in confidence.items():
        assert by_method[record_id] == ("classifier" if c >= middle - 1e-4 else "llm")
    to_llm = sum(m == "llm" for m in by_method.values())
    assert 0 < to_llm < len(rows)
    cp02_calls = sum(name.startswith("Cp02Out") for name in gateway.chat_calls)
    assert cp02_calls == -(-to_llm // 20)  # ceil: batches of 20
    assert all(r.confidence is None and not r.calibrated for r in rows if r.method == "llm")
