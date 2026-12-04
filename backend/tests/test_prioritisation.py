"""Prioritisation (SVC-15, IMP-50 proposed): transparent RICE scores for pain points and
request groups. Pure rules first, then the API on the real schema after a fake-gateway run
(``test_themes.FEEDBACK``: 12 checkout bugs, 12 slow exports, 12 dark-mode requests)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from sqlalchemy import Engine

from elucis.core.config import Settings
from elucis.modules.prioritisation import scoring
from tests.conftest import ApiClient
from tests.fakes import FakeGateway
from tests.test_themes import _rows, _run, _work, analysed  # noqa: F401 - shared fixture

Browser = Callable[[], ApiClient]


# ---------------------------------------------------------------- rules
def test_impact_follows_the_main_category_and_rises_with_negative_sentiment() -> None:
    bugs = scoring.impact({"bug_report": 9, "praise": 1}, {"negative": 8, "positive": 2})
    assert (bugs.value, bugs.label) == (3.0, "massive")
    assert "bug reports" in bugs.reasons[0] and "90%" in bugs.reasons[0]
    assert "raised" in bugs.reasons[1]

    asks = scoring.impact({"feature_request": 12}, {"neutral": 12})
    assert (asks.value, asks.label) == (1.0, "medium")
    assert "not raised" in asks.reasons[1]

    usability = scoring.impact({"usability_issue": 4}, {"negative": 2, "neutral": 2})
    assert usability.value == 2.0  # exactly half negative raises it
    assert scoring.impact({"praise": 3}, {"positive": 3}).value == 0.25
    assert scoring.impact({}, {}).value == 0.25


def test_confidence_starts_high_and_drops_one_level_per_reason_with_a_floor() -> None:
    good = scoring.confidence(
        records=20, small=False, top_label_share=0.9, cited=3, fallback_share=None,
        sources=2, workspace_sources=2,
    )  # fmt: skip
    assert (good.value, good.label) == (1.0, "high")
    assert good.reasons  # says why it was not lowered

    few = scoring.confidence(
        records=3, small=False, top_label_share=0.9, cited=3, fallback_share=None,
        sources=2, workspace_sources=2,
    )  # fmt: skip
    assert (few.value, few.label) == (0.8, "medium")
    assert "3 supporting records" in few.reasons[0]

    weak = scoring.confidence(
        records=3, small=True, top_label_share=0.4, cited=0, fallback_share=None,
        sources=1, workspace_sources=3,
    )  # fmt: skip
    assert (weak.value, weak.label) == (0.5, "low")
    assert len(weak.reasons) == 4  # every reason is shown, even past the floor

    # One source cannot be held against a group when the workspace has only one source.
    single = scoring.confidence(
        records=20, small=False, top_label_share=0.9, cited=None, fallback_share=0.5,
        sources=1, workspace_sources=1,
    )  # fmt: skip
    assert single.value == 0.8
    assert "fell back" in single.reasons[0]


def test_rice_score_and_formula_are_deterministic() -> None:
    assert scoring.rice(12, 3.0, 1.0, 2.0) == 18.0
    assert scoring.rice(5, 0.5, 0.8, 0.5) == 4.0
    assert scoring.rice(7, 1.0, 0.8, 3.0) == scoring.rice(7, 1.0, 0.8, 3.0) == 1.87


# ---------------------------------------------------------------- API
@pytest.fixture
def run(
    analysed: dict[str, Any],  # noqa: F811
    worker_engine: Engine,
    api_settings: Settings,
) -> dict[str, Any]:
    run_id = _run(analysed["owner"], analysed["ws"])
    _work(worker_engine, api_settings, FakeGateway())
    return {**analysed, "run_id": run_id}


def _priorities(run: dict[str, Any], client: ApiClient | None = None) -> Any:
    r = (client or run["owner"]).call("GET", f"/workspaces/{run['ws']}/priorities")
    assert r.status_code == 200, r.text
    return r.json()


def _set_effort(run: dict[str, Any], item: dict[str, Any], weeks: float | None) -> Any:
    path = f"/workspaces/{run['ws']}/priorities/{item['kind']}/{item['id']}/effort"
    return run["owner"].call("PUT", path, json={"weeks": weeks})


@pytest.mark.db
def test_priorities_before_any_run_are_empty(browser: Browser) -> None:
    b = browser()
    b.sign_up()
    ws = b.call("POST", "/workspaces", json={"name": "Nothing yet"}).json()["id"]
    body = b.call("GET", f"/workspaces/{ws}/priorities").json()
    assert body["run_id"] is None and body["items"] == []
    assert body["default_effort_weeks"] == scoring.DEFAULT_EFFORT_WEEKS


@pytest.mark.db
def test_pain_points_and_request_groups_are_ranked_with_a_full_breakdown(
    run: dict[str, Any],
) -> None:
    body = _priorities(run)
    assert body["run_id"] == run["run_id"]
    titles = [i["title"] for i in body["items"]]
    # Pain points and the request group; the dark-mode theme is not a pain point.
    assert sorted(titles) == ["Add a dark mode", "Problems with checkout", "Problems with export"]
    assert [i["rank"] for i in body["items"]] == [1, 2, 3]
    by_title = {i["title"]: i for i in body["items"]}

    checkout = by_title["Problems with checkout"]
    assert checkout["kind"] == "theme"
    assert checkout["record_count"] == 12 and checkout["sources"] == {"review": 12}
    assert checkout["reach"]["value"] == 12 and checkout["reach"]["origin"] == "data"
    assert (checkout["impact"]["value"], checkout["impact"]["label"]) == (3.0, "massive")
    assert checkout["confidence"]["value"] == 1.0  # one source, but so is the workspace
    assert checkout["effort"] == {
        "value": scoring.DEFAULT_EFFORT_WEEKS,
        "label": "2 weeks",
        "origin": "default",
        "reasons": [checkout["effort"]["reasons"][0]],
        "set_at": None,
    }
    assert checkout["score"] == 18.0
    times, divided_by = scoring.TIMES, scoring.DIVIDED_BY
    assert (
        checkout["formula"]
        == f"12 records {times} 3 (massive) {times} 100% {divided_by} 2 weeks = 18"
    )
    for key in ("reach", "impact", "confidence", "effort"):
        assert checkout[key]["reasons"], key

    request = by_title["Add a dark mode"]
    assert request["kind"] == "request"
    assert (request["impact"]["value"], request["score"]) == (1.0, 6.0)
    assert request["rank"] == 3
    # Fixed inputs give identical results (AC-PRI-01).
    assert _priorities(run) == body


@pytest.mark.db
def test_effort_set_by_a_person_rescores_keeps_history_and_can_be_cleared(
    run: dict[str, Any], owner_engine: Engine
) -> None:
    export = next(i for i in _priorities(run)["items"] if i["title"] == "Problems with export")
    n = export["record_count"]  # 12 or 13: clustering may add a stray record
    assert export["impact"]["value"] == 3.0 and export["confidence"]["value"] == 1.0
    r = _set_effort(run, export, 1)
    assert r.status_code == 200, r.text
    assert r.json()["effort"]["origin"] == "person" and r.json()["score"] == n * 3.0

    body = _priorities(run)
    top = body["items"][0]
    assert (top["title"], top["rank"], top["effort"]["value"]) == ("Problems with export", 1, 1)
    assert top["effort"]["set_at"] is not None

    assert _set_effort(run, export, 4).json()["score"] == round(n * 3.0 / 4, 2)
    rows = _rows(
        owner_engine,
        run["ws"],
        "SELECT value, is_current, origin FROM score_inputs WHERE input_name = 'effort'"
        " ORDER BY created_at",
    )
    assert [(float(v), c, o) for v, c, o in rows] == [(1, False, "person"), (4, True, "person")]

    cleared = _set_effort(run, export, None).json()
    assert cleared["effort"]["origin"] == "default" and cleared["score"] == n * 3.0 / 2


@pytest.mark.db
def test_effort_is_validated_and_needs_an_editor(run: dict[str, Any], browser: Browser) -> None:
    export = next(i for i in _priorities(run)["items"] if i["kind"] == "theme")
    assert _set_effort(run, export, 0).status_code == 422
    assert _set_effort(run, export, 500).status_code == 422
    missing = {**export, "id": "00000000-0000-0000-0000-000000000000"}
    assert _set_effort(run, missing, 2).status_code == 404

    viewer = browser()
    email = viewer.sign_up()
    added = run["owner"].call("POST", f"/workspaces/{run['ws']}/members", json={"email": email})
    assert added.status_code == 201
    assert _priorities(run, viewer)["items"]  # Viewers can read the ranking
    path = f"/workspaces/{run['ws']}/priorities/theme/{export['id']}/effort"
    assert viewer.call("PUT", path, json={"weeks": 2}).status_code == 403
