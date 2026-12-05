"""Review queue and human labels (IMP-59): least certain labels first, a person's label kept as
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

from elucis.core.config import Settings
from elucis.modules.analysis.fast_classifier import shipped
from tests.conftest import BACKEND_ROOT, ApiClient
from tests.fakes import FakeGateway
from tests.schema_seed import INSUFFICIENT_PRIVILEGE, bind, expect_sqlstate
from tests.test_themes import _rows, _run, _work, analysed  # noqa: F401 - shared fixture

Browser = Callable[[], ApiClient]


# ---------------------------------------------------------------- the agreement score
def test_agreement_is_the_classifiers_probability_for_the_given_label() -> None:
    fast = shipped()
    rng = np.random.default_rng(7)
    vectors = rng.normal(size=(5, 1024)).astype(np.float32)
    vectors /= np.linalg.norm(vectors, axis=1, keepdims=True)
    pc, ps = fast.category.proba(vectors), fast.sentiment.proba(vectors)
    best = [
        (fast.category.classes[int(c.argmax())], fast.sentiment.classes[int(s.argmax())])
        for c, s in zip(pc, ps, strict=True)
    ]
    expected = [float(min(c.max(), s.max())) for c, s in zip(pc, ps, strict=True)]
    assert fast.agreement(vectors, best) == pytest.approx(expected)
    # "mixed" is not a class the classifier knows, so it can never vouch for it
    assert fast.agreement(vectors[:1], [(best[0][0], "mixed")]) == [0.0]
    top = fast.top(vectors[0])
    assert top["category"][0][0] == best[0][0] and len(top["category"]) == 3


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
def test_the_queue_lists_the_least_certain_labels_first(
    run: dict[str, Any], owner_engine: Engine
) -> None:
    everything = _queue(run, limit=100)
    classified = _rows(
        owner_engine,
        run["ws"],
        "SELECT count(*) FROM record_classifications WHERE status = 'classified'",
    )[0][0]
    assert (everything["total"], everything["reviewed"]) == (classified, 0)
    scores = [i["model"]["agreement"] for i in everything["items"]]
    assert None not in scores and scores == sorted(scores)  # every label is scored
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
