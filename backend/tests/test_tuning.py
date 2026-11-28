"""EXP-06 tuning tools (IMP-40): split, ARI, clustering parameters, sweeps and the report.

The vectors are synthetic geometry made for these checks (topics as directions plus noise),
not product data. The selection rule is tested to depend on the tuning labels only.
"""

from __future__ import annotations

import importlib.util
import uuid
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from sklearn.cluster import HDBSCAN
from sklearn.decomposition import PCA
from sqlalchemy import Engine

from elucis.core.config import BACKEND_ROOT
from elucis.modules.analysis import themes
from elucis.modules.analysis.themes import (
    ThemeParams,
    cluster_vectors,
    cluster_with,
    min_cluster_size,
)
from elucis.modules.evaluation.metrics import adjusted_rand
from elucis.modules.evaluation.split import split_records
from elucis.modules.evaluation.sweep import sweep_requests, sweep_themes
from tests.fakes import FakeGateway, fake_vector
from tests.test_themes import analysed  # noqa: F401 - shared fixture

rng = np.random.default_rng(7)


def _unit(m: np.ndarray) -> np.ndarray:
    return m / np.linalg.norm(m, axis=1, keepdims=True)


def topics(
    sizes: dict[str, tuple[int, float]], dim: int = 64
) -> tuple[list[str], np.ndarray, dict[str, str]]:
    """Points around one random direction per topic: {topic: (count, noise)}."""
    ids, rows, truth = [], [], {}
    for t, (count, noise) in sizes.items():
        base = rng.normal(0, 1, dim)
        for i in range(count):
            rid = f"{t}-{i}"
            ids.append(rid)
            rows.append(base + rng.normal(0, noise, dim))
            truth[rid] = t
    return ids, _unit(np.array(rows)), truth


# ---------------------------------------------------------------- split and ARI
def test_split_is_deterministic_disjoint_and_covers_every_group() -> None:
    groups = {f"r{i}": f"g{i % 5}" for i in range(50)} | {"lonely": "g-single"}
    a, b = split_records(groups), split_records(groups)
    assert a == b
    assert not (a.tuning & a.held_out)
    assert a.tuning | a.held_out == set(groups)
    for g in {f"g{i}" for i in range(5)}:
        members = {r for r, x in groups.items() if x == g}
        assert members & a.tuning and members & a.held_out
    assert 0.5 < len(a.tuning) / len(groups) < 0.7
    # Adding labels later does not move records already split.
    more = split_records(groups | {f"new{i}": "g9" for i in range(4)})
    assert {r for r in a.tuning if r in more.tuning} == a.tuning - {"lonely"} | (
        a.tuning & {"lonely"}
    )


def test_adjusted_rand() -> None:
    truth = {"a": 1, "b": 1, "c": 2, "d": 2}
    assert adjusted_rand(truth, {"a": "x", "b": "x", "c": "y", "d": "y"}) == pytest.approx(1.0)
    assert adjusted_rand(truth, {"a": "x", "b": "y", "c": "x", "d": "y"}) == pytest.approx(-0.5)
    assert adjusted_rand({"a": 1}, {"a": 1}) is None


# ---------------------------------------------------------------- clustering parameters
def test_defaults_reproduce_the_production_algorithm() -> None:
    ids, vectors, _ = topics({"a": (15, 0.3), "b": (15, 0.3), "c": (15, 0.3)})
    reduced = PCA(n_components=min(50, len(ids) - 1), random_state=42).fit_transform(vectors)
    expected = HDBSCAN(
        min_cluster_size=min_cluster_size(len(ids)), cluster_selection_method="eom", copy=True
    ).fit_predict(reduced)
    labels, _ = cluster_vectors(vectors)
    assert (labels == expected).all()
    assert (cluster_with(vectors, ThemeParams()).labels == expected).all()


def _scripted_hdbscan(monkeypatch: pytest.MonkeyPatch, *answers: list[int]) -> None:
    """Replace HDBSCAN with scripted answers (first pass, then second pass): the tests check
    our pass and assignment logic, not the library."""
    queue = [np.array(a) for a in answers]

    def fake(points: np.ndarray, size: int, params: ThemeParams) -> tuple[np.ndarray, np.ndarray]:
        labels = queue.pop(0)
        assert len(labels) == len(points)
        return labels, np.where(labels >= 0, 0.9, 0.0)

    monkeypatch.setattr(themes, "_hdbscan", fake)


def test_second_pass_turns_leftovers_into_small_themes(monkeypatch: pytest.MonkeyPatch) -> None:
    _, vectors, _ = topics({"a": (6, 0.2), "b": (6, 0.2)})  # 12 records
    first = [0] * 6 + [-1] * 6  # topic b left over
    second = [0, 0, 0, -1, -1, -1]  # three of the leftovers form a small group
    _scripted_hdbscan(monkeypatch, first, second)
    result = cluster_with(vectors, ThemeParams(second_pass=True))
    assert result.labels.tolist() == [0] * 6 + [1, 1, 1, -1, -1, -1]
    assert result.small == frozenset({1})


def test_assignment_joins_a_leftover_only_above_the_threshold(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, vectors, _ = topics({"a": (6, 0.1), "b": (6, 0.1)})
    labels = [0] * 6 + [1] * 5 + [-1]  # one record of topic b left over
    centroid_b = _unit(vectors[6:11].mean(axis=0)[None, :])[0]
    sim = float(vectors[11] @ centroid_b)
    _scripted_hdbscan(monkeypatch, labels)
    assert cluster_with(vectors, ThemeParams(assign_threshold=sim - 0.01)).labels[11] == 1
    _scripted_hdbscan(monkeypatch, labels)
    assert cluster_with(vectors, ThemeParams(assign_threshold=sim + 0.01)).labels[11] == -1


# ---------------------------------------------------------------- sweeps
TRUTH = {f"{t}{i}": t for t in "abc" for i in range(10)}  # 30 labelled records, 3 topics
IDS = list(TRUTH)
COVERING = ThemeParams(assign_threshold=0.5)
MERGING = ThemeParams(selection="leaf")


def fake_cluster(vectors: np.ndarray, params: ThemeParams) -> Any:
    """Scripted outcomes: the current setting leaves half of every topic unassigned; one
    setting covers everything correctly; another covers everything by merging two topics."""
    if params == COVERING:
        labels = [ord(TRUTH[r]) - ord("a") for r in IDS]
    elif params == MERGING:
        labels = [0 if TRUTH[r] in "ab" else 1 for r in IDS]
    else:
        labels = [ord(TRUTH[r]) - ord("a") if int(r[1:]) < 5 else -1 for r in IDS]
    return type("C", (), {"labels": np.array(labels)})()


CONFIGS = [ThemeParams(), COVERING, MERGING]


def test_sweep_picks_by_the_rule_and_reports_held_out_once() -> None:
    split = split_records(TRUTH)
    result = sweep_themes(
        IDS, np.zeros((30, 4)), TRUTH, split.tuning, split.held_out, CONFIGS, cluster=fake_cluster
    )
    scores = dict(result.rows)
    assert scores[ThemeParams()].coverage == 0.5
    assert scores[MERGING].coverage == 1.0 and (scores[MERGING].purity or 1) < 1.0
    assert result.chosen == COVERING  # covers everything without losing purity
    assert set(result.held_out) == {"chosen", "current"}
    assert result.stable is True


def test_held_out_labels_never_influence_the_choice() -> None:
    split = split_records(TRUTH)
    first = sweep_themes(
        IDS, np.zeros((30, 4)), TRUTH, split.tuning, split.held_out, CONFIGS, cluster=fake_cluster
    ).chosen
    scrambled = dict(TRUTH)
    for r in split.held_out:  # contradict every held-out label
        scrambled[r] = {"a": "b", "b": "c", "c": "a"}[TRUTH[r]]
    second = sweep_themes(
        IDS,
        np.zeros((30, 4)),
        scrambled,
        split.tuning,
        split.held_out,
        CONFIGS,
        cluster=fake_cluster,
    ).chosen
    assert first == second == COVERING


def test_no_qualifying_setting_recommends_nothing() -> None:
    split = split_records(TRUTH)
    result = sweep_themes(
        IDS,
        np.zeros((30, 4)),
        TRUTH,
        split.tuning,
        split.held_out,
        [ThemeParams(), MERGING],
        cluster=fake_cluster,
    )
    assert result.chosen is None  # MERGING covers 100% but loses purity
    assert "nothing is recommended" in result.reason
    assert "current" in result.held_out


def test_request_sweep_finds_a_threshold_that_groups_near_synonyms() -> None:
    ids, vectors, truth = topics({"dark": (10, 0.35), "export": (10, 0.35), "sso": (8, 0.35)})
    split = split_records(truth)
    result = sweep_requests(ids, vectors, truth, split.tuning, split.held_out)
    assert result.chosen is not None
    best = next(s for k, s in result.rows if k == result.chosen)
    assert (best.pairwise_f1 or 0) >= max(s.pairwise_f1 or 0 for _k, s in result.rows) - 1e-9
    assert {"chosen", "current"} <= set(result.held_out)


# ---------------------------------------------------------------- the script on a real run
def _script() -> Any:
    path = BACKEND_ROOT / "scripts" / "tune_clustering.py"
    spec = importlib.util.spec_from_file_location("tune_clustering", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.db
def test_report_on_a_real_run_with_and_without_labels(
    analysed: dict[str, Any],  # noqa: F811
    worker_engine: Engine,
    api_settings: Any,
    tmp_path: Path,
) -> None:
    from tests.test_themes import _run, _work  # noqa: PLC0415 - shared helpers

    owner, ws = analysed["owner"], analysed["ws"]
    _run(owner, ws)
    _work(worker_engine, api_settings, FakeGateway())
    script = _script()
    name = owner.call("GET", f"/workspaces/{ws}").json()["name"]
    ids, vectors, request_ids, asks = script.load_run(worker_engine, ws)  # by ID: names repeat
    assert len(ids) == 37 and vectors.shape == (37, 1024) and len(asks) == 12

    def embed(texts: list[str]) -> list[list[float]]:
        return [list(v / np.linalg.norm(v)) for v in (np.array(fake_vector(t)) for t in texts)]

    empty = script.build_report(
        name, ids, vectors, request_ids, asks, {}, {}, embed, split_file=None
    )
    assert "**Not measured:** no `theme_group` labels" in empty
    assert "no selection: coverage alone is not quality" in empty
    assert "**Not measured:** no `request_group` labels" in empty

    # Test labels derived from the known test inputs (topic word in the record ID's text).
    with worker_engine.begin() as conn:
        from sqlalchemy import text  # noqa: PLC0415

        conn.execute(text("SELECT set_config('app.workspace_id', :w, true)"), {"w": ws})
        rows = conn.execute(
            text(
                "SELECT coalesce(source_record_id, id::text) AS rid, raw_text FROM feedback_records"
            )
        ).all()
    theme_truth = {
        r.rid: next(t for t in ("checkout", "export", "dark", "love") if t in r.raw_text.lower())
        for r in rows
    }
    request_truth = dict.fromkeys(request_ids, "dark-mode")
    request_truth[request_ids[0]] = "other"  # two groups are needed to score grouping
    report = script.build_report(
        name,
        ids,
        vectors,
        request_ids,
        asks,
        theme_truth,
        request_truth,
        embed,
        split_file=tmp_path / "split.csv",
    )
    assert "Top 10 settings on the **tuning** labels" in report
    assert "**Held-out** (looked at once)" in report
    assert "## Request grouping" in report and "threshold 0.25, average" in report
    assert (
        (tmp_path / "split.csv").read_text(encoding="utf-8").startswith("record_id,kind,group,part")
    )
    assert uuid.UUID(ws)
