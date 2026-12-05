"""Review queue and human labels (IMP-59): issue or request disagreements first, then the least
certain labels, a person's label kept as
a versioned, audited row apart from model output, surviving new analysis runs, and exported
in the row format the evaluation and fast-classifier scripts read."""

from __future__ import annotations

import importlib.util
import json
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from sqlalchemy import Engine, text

from elucis.ai.prompts import ISSUE_CATEGORIES
from elucis.core.config import Settings
from elucis.modules.analysis.fast_classifier import shipped
from tests.conftest import BACKEND_ROOT, ApiClient
from tests.fakes import FakeGateway
from tests.schema_seed import INSUFFICIENT_PRIVILEGE, bind, expect_sqlstate
from tests.test_themes import _rows, _run, _work, analysed  # noqa: F401 - shared fixture

Browser = Callable[[], ApiClient]


# ---------------------------------------------------------------- the review scores
def test_review_scores_measure_the_label_against_the_classifier() -> None:
    fast = shipped()
    rng = np.random.default_rng(7)
    vectors = rng.normal(size=(5, 1024)).astype(np.float32)
    vectors /= np.linalg.norm(vectors, axis=1, keepdims=True)
    pc, ps = fast.category.proba(vectors), fast.sentiment.proba(vectors)
    classes = fast.category.classes
    issue = [classes.index(c) for c in ISSUE_CATEGORIES if c in classes]
    request = classes.index("feature_request")
    labels = [("bug_report", "negative"), ("feature_request", "positive"), ("praise", "mixed")]
    labels += [("question", "neutral"), ("performance_issue", "negative")]
    scores = fast.review_scores(vectors, labels)
    for got, c, s, (category, sentiment) in zip(scores, pc, ps, labels, strict=True):
        assert got.category == pytest.approx(c[classes.index(category)])  # unrounded
        p_issue, p_request = float(c[issue].sum()), float(c[request])
        assert (got.issue, got.request) == pytest.approx((p_issue, p_request))
        said_issue, said_request = category in ISSUE_CATEGORIES, category == "feature_request"
        assert got.disagreement == pytest.approx(
            max(abs(p_issue - said_issue), abs(p_request - said_request))
        )
        if sentiment == "mixed":  # not a class the classifier knows, so it never vouches
            assert got.sentiment == 0.0
        else:
            assert got.sentiment == pytest.approx(s[fast.sentiment.classes.index(sentiment)])
    top = fast.top(vectors[0])
    assert top["category"][0][0] == classes[int(pc[0].argmax())] and len(top["category"]) == 3


# ---------------------------------------------------------------- API
@pytest.fixture
def run(
    analysed: dict[str, Any],  # noqa: F811
    worker_engine: Engine,
    api_settings: Settings,
) -> dict[str, Any]:
    _run(analysed["owner"], analysed["ws"])
    _work(worker_engine, api_settings, FakeGateway())
    return analysed


def _queue(run: dict[str, Any], **params: Any) -> dict[str, Any]:
    response = run["owner"].call("GET", f"/workspaces/{run['ws']}/review", params=params)
    assert response.status_code == 200, response.text
    return dict(response.json())


def _label(item: dict[str, Any], **over: Any) -> dict[str, Any]:
    model = item["model"]
    body = {
        "base_version": 0,
        "category": model["category"],
        "sentiment": model["sentiment"],
        "is_issue": model["is_issue"],
        "is_request": model["is_request"],
    }
    return {**body, **over}


@pytest.mark.db
def test_the_queue_pages_and_filters_every_scored_label(
    run: dict[str, Any], owner_engine: Engine
) -> None:
    everything = _queue(run, limit=100)
    classified = _rows(
        owner_engine,
        run["ws"],
        "SELECT count(*) FROM record_classifications WHERE status = 'classified'",
    )[0][0]
    assert (everything["total"], everything["reviewed"]) == (classified, 0)
    models = [i["model"] for i in everything["items"]]
    assert all(m["agreement"] is not None and m["disagreement"] is not None for m in models)
    assert all(m["sentiment_agreement"] is not None for m in models)  # every label is scored
    assert len(everything["items"]) == classified and everything["next_offset"] is None

    page = _queue(run, limit=5)
    assert [i["record_id"] for i in page["items"]] == [
        i["record_id"] for i in everything["items"][:5]
    ]
    assert page["next_offset"] == 5
    category = everything["items"][0]["model"]["category"]
    only = _queue(run, category=category, limit=100)
    assert {i["model"]["category"] for i in only["items"]} == {category}
    assert {i["model"]["method"] for i in _queue(run, method="llm", limit=100)["items"]} == {"llm"}
    assert _queue(run, method="classifier")["total"] == 0  # the fast classifier is off
    assert _queue(run, status="reviewed")["items"] == []


def _set_scores(
    owner_engine: Engine, ws: str, scores: dict[str, tuple[float, float, float]]
) -> None:
    with owner_engine.begin() as conn:
        bind(conn, uuid.UUID(ws))
        conn.execute(
            text(
                "UPDATE record_classifications SET classifier_agreement = 0.9,"
                " classifier_disagreement = 0.1, classifier_sentiment_agreement = 0.9"
            )
        )
        for rid, (agreement, disagreement, sentiment) in scores.items():
            conn.execute(
                text(
                    "UPDATE record_classifications SET classifier_agreement = :a,"
                    " classifier_disagreement = :d, classifier_sentiment_agreement = :s"
                    " WHERE record_id = :r"
                ),
                {"a": agreement, "d": disagreement, "s": sentiment, "r": rid},
            )


@pytest.mark.db
def test_issue_or_request_disagreements_come_first_and_sentiment_never_orders(
    run: dict[str, Any], owner_engine: Engine
) -> None:
    ids = [i["record_id"] for i in _queue(run, limit=100)["items"]]
    assert len(ids) >= 6
    a, b, c, d, e, f = ids[:6]
    _set_scores(
        owner_engine,
        run["ws"],
        {
            a: (0.80, 0.60, 0.90),  # disagrees on issue or request
            b: (0.95, 0.97, 0.90),  # disagrees most strongly, although its category is sure
            c: (0.001, 0.20, 0.90),  # agrees; the least certain category
            d: (0.004, 0.30, 0.01),  # agrees; sentiment disagrees, which must not lift it
            e: (0.30, 0.50, 0.90),  # exactly 0.5 is not a disagreement
            f: (0.20, 0.10, 0.20),  # sentiment-only as well
        },
    )
    order = [i["record_id"] for i in _queue(run, limit=100)["items"]]
    assert order[:6] == [b, a, c, d, f, e]
    assert _queue(run, limit=100)["items"][2]["model"]["agreement"] == pytest.approx(0.001)
    first = _queue(run, disagreement="issue_request", limit=100)
    assert [i["record_id"] for i in first["items"]] == [b, a] and first["total"] == 2
    sentiment = _queue(run, disagreement="sentiment", limit=100)
    assert [i["record_id"] for i in sentiment["items"]] == [d, f]
    bad = run["owner"].call("GET", f"/workspaces/{run['ws']}/review?disagreement=other")
    assert bad.status_code == 422


@pytest.mark.db
def test_a_review_is_versioned_audited_and_leaves_model_output_alone(
    run: dict[str, Any], owner_engine: Engine, api_engine: Engine
) -> None:
    owner, ws = run["owner"], run["ws"]
    item = _queue(run)["items"][0]
    rid = item["record_id"]
    path = f"/workspaces/{ws}/review/{rid}"
    model_sql = (
        "SELECT category, sentiment, method, classifier_agreement FROM record_classifications"
        " WHERE record_id = :r"
    )
    before = _rows(owner_engine, ws, model_sql, r=rid)

    accepted = owner.call("PUT", path, json=_label(item))
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["human"] | {"reviewed_by": None, "reviewed_at": None} == {
        "version": 1,
        "category": item["model"]["category"],
        "sentiment": item["model"]["sentiment"],
        "is_issue": item["model"]["is_issue"],
        "is_request": item["model"]["is_request"],
        "decision": "accepted",
        "source": "review",
        "sheet_id": None,
        "theme_group": None,
        "request_group": None,
        "reviewed_by": None,
        "reviewed_at": None,
    }
    stale = owner.call("PUT", path, json=_label(item, category="question"))
    assert (stale.status_code, stale.json()["error"]["code"]) == (409, "version_conflict")

    corrected = owner.call(
        "PUT",
        path,
        json=_label(item, base_version=1, category="question", sentiment="neutral",
                    is_issue=False, is_request=True),
    )  # fmt: skip
    assert corrected.status_code == 200, corrected.text
    detail = corrected.json()
    assert detail["human"]["version"] == 2 and detail["human"]["decision"] == "corrected"
    assert [h["version"] for h in detail["history"]] == [2, 1]
    assert detail["model"] == item["model"]  # the model's labels are shown unchanged
    assert detail["why"]["method"] == "llm" and detail["why"]["classifier"]["category"]
    assert 0 <= detail["why"]["classifier_issue"] <= 1
    assert 0 <= detail["why"]["classifier_request"] <= 1
    assert _rows(owner_engine, ws, model_sql, r=rid) == before  # and stored unchanged

    queue = _queue(run)
    assert rid not in [i["record_id"] for i in queue["items"]]
    assert queue["reviewed"] == 1
    assert [i["record_id"] for i in _queue(run, status="reviewed")["items"]] == [rid]
    drawer = owner.call("GET", f"/workspaces/{ws}/feedback/{rid}").json()
    assert drawer["human_label"]["category"] == "question"
    assert drawer["category"] == item["model"]["category"]

    audit = _rows(
        owner_engine,
        ws,
        "SELECT details FROM audit_logs WHERE action = 'label.reviewed' ORDER BY id",
    )
    assert [a[0] for a in audit] == [
        {"version": 1, "decision": "accepted"},
        {"version": 2, "decision": "corrected"},
    ]
    # Insert-only: the application roles cannot rewrite or remove a saved label.
    with api_engine.begin() as conn:
        bind(conn, uuid.UUID(ws))
        with expect_sqlstate(INSUFFICIENT_PRIVILEGE), conn.begin_nested():
            conn.execute(text("UPDATE human_labels SET category = 'other'"))
        with expect_sqlstate(INSUFFICIENT_PRIVILEGE), conn.begin_nested():
            conn.execute(text("DELETE FROM human_labels"))


@pytest.mark.db
def test_viewers_can_read_the_queue_but_not_label(run: dict[str, Any], browser: Browser) -> None:
    owner, ws = run["owner"], run["ws"]
    item = _queue(run)["items"][0]
    viewer = browser()
    email = viewer.sign_up()
    assert owner.call("POST", f"/workspaces/{ws}/members", json={"email": email}).status_code == 201
    assert viewer.call("GET", f"/workspaces/{ws}/review").status_code == 200
    put = viewer.call("PUT", f"/workspaces/{ws}/review/{item['record_id']}", json=_label(item))
    assert put.status_code == 403
    bad = owner.call(
        "PUT", f"/workspaces/{ws}/review/{item['record_id']}", json=_label(item, category="spam")
    )
    assert bad.status_code == 422
    missing = owner.call("GET", f"/workspaces/{ws}/review/{uuid.uuid4()}")
    assert missing.status_code == 404


@pytest.mark.db
def test_a_human_label_survives_a_new_analysis_run(
    run: dict[str, Any], worker_engine: Engine, api_settings: Settings, owner_engine: Engine
) -> None:
    owner, ws = run["owner"], run["ws"]
    first = _queue(run)
    item = first["items"][0]
    label = _label(item, category="question", sentiment="neutral")
    saved = owner.call("PUT", f"/workspaces/{ws}/review/{item['record_id']}", json=label)
    assert saved.status_code == 200, saved.text

    _run(owner, ws)
    _work(worker_engine, api_settings, FakeGateway())
    again = _queue(run, status="all", limit=100)
    assert again["run_id"] != first["run_id"]  # a new current run with its own labels
    assert again["reviewed"] == 1
    kept = owner.call("GET", f"/workspaces/{ws}/review/{item['record_id']}").json()
    assert kept["human"]["version"] == 1 and kept["human"]["category"] == "question"
    assert kept["why"]["run_id"] == again["run_id"]
    count = _rows(owner_engine, ws, "SELECT count(*) FROM human_labels")[0][0]
    assert count == 1


def _script(name: str) -> Any:
    path = BACKEND_ROOT / "scripts" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.db
def test_reviewed_labels_export_as_json_lines(run: dict[str, Any], tmp_path: Path) -> None:
    owner, ws = run["owner"], run["ws"]
    items = _queue(run)["items"][:2]
    for item in items:
        response = owner.call(
            "PUT", f"/workspaces/{ws}/review/{item['record_id']}", json=_label(item)
        )
        assert response.status_code == 200
    export = owner.call("GET", f"/workspaces/{ws}/review/export")
    assert export.status_code == 200
    assert export.headers["content-type"].startswith("application/x-ndjson")
    assert 'filename="reviewed-labels-' in export.headers["content-disposition"]
    rows = [json.loads(line) for line in export.text.splitlines()]
    assert {r["record_id"] for r in rows} == {i["record_id"] for i in items}
    for row in rows:
        assert {"id", "text", "category", "sentiment", "is_issue", "is_request"} <= set(row)
        assert row["decision"] == "accepted" and row["label_version"] == 1
        assert "@" not in row["text"]  # masked text only

    # The evaluation script reads the file as labels, and the trainer as prepared rows.
    exported = tmp_path / "reviewed.jsonl"
    exported.write_text(export.text, encoding="utf-8")
    labels = _script("evaluate").load_labels(exported)
    assert [(r["record_id"], r["is_issue"], r["is_feature_request"]) for r in labels] == [
        (r["id"], "yes" if r["is_issue"] else "no", "yes" if r["is_request"] else "no")
        for r in rows
    ]
    trainer = _script("train_fast_classifier")
    prepared = [
        row for part in ("train", "val", "test") for row in trainer.reviewed_rows(exported, part)
    ]
    assert sorted(r["id"] for r in prepared) == sorted(r["id"] for r in rows)
    assert {"id", "raw", "category", "sentiment", "is_issue", "is_request"} == set(prepared[0])
