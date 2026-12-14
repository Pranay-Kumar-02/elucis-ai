"""Configurable prioritisation frameworks (IMP-72, proposed): RICE (default), ICE, Value vs
Effort and Weighted scoring, all from the same evidence inputs. Formulas first, then the
switch on the real schema after a fake-gateway run (12 checkout bugs, 12 slow exports, 12
dark-mode requests; see ``test_prioritisation``)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from pydantic import ValidationError
from sqlalchemy import Engine

from elucis.modules.documents import prd
from elucis.modules.prioritisation import scoring
from elucis.modules.prioritisation.schemas import PriorityOut, ScoreInputOut, ScoringIn
from tests.conftest import ApiClient
from tests.test_prioritisation import _priorities, _set_effort, run  # noqa: F401 - fixture
from tests.test_themes import _rows, analysed  # noqa: F401 - fixture used by run

Browser = Callable[[], ApiClient]
TIMES, DIVIDED_BY = scoring.TIMES, scoring.DIVIDED_BY
W = scoring.DEFAULT_WEIGHTS


def _apply(framework: str, weights: dict[str, float] = W, **kw: Any) -> scoring.Scored:
    inputs = {
        "reach": 12,
        "impact_value": 3.0,
        "impact_label": "massive",
        "confidence_value": 1.0,
        "effort_weeks": 2.0,
        "max_reach": 12,
    }
    return scoring.apply(framework, weights, **{**inputs, **kw})


# ---------------------------------------------------------------- formulas
def test_rice_is_reach_times_impact_times_confidence_over_effort() -> None:
    out = _apply("rice")
    assert out.score == 18.0 == scoring.rice(12, 3.0, 1.0, 2.0)
    assert out.formula == f"12 records {TIMES} 3 (massive) {TIMES} 100% {DIVIDED_BY} 2 weeks = 18"


def test_value_vs_effort_ignores_confidence() -> None:
    out = _apply("value_effort", confidence_value=0.5, effort_weeks=4.0)
    assert out.score == 9.0  # 12 x 3 / 4
    assert out.formula == f"(12 records {TIMES} 3 (massive)) {DIVIDED_BY} 4 weeks = 9"


def test_ice_multiplies_impact_confidence_and_ease_on_ten_point_scales() -> None:
    assert _apply("ice").score == 10 * 10 * 8  # impact 3 -> 10, 100% -> 10, 2 weeks -> 8
    low = _apply("ice", impact_value=0.25, impact_label="minimal", confidence_value=0.5)
    assert low.score == 2 * 5 * 8
    assert low.formula == f"impact 2 {TIMES} confidence 5 {TIMES} ease 8 = 80"
    assert _apply("ice", reach=1).score == _apply("ice", reach=500).score  # ICE has no Reach


def test_ease_falls_as_effort_grows() -> None:
    bands = {0.5: 10, 1: 10, 1.5: 8, 2: 8, 3: 6, 8: 4, 16: 2, 17: 1, 104: 1}
    assert {w: scoring.ease(w).value for w in bands} == bands
    assert scoring.ease(3).reasons == ("Effort 3 weeks, at most 4 weeks: ease 6.",)


def test_weighted_is_a_score_out_of_100_with_adjustable_weights() -> None:
    # Reach 6 of 12 = 0.5, impact 1/3, confidence 0.8, ease 6/10 (4 weeks).
    kw = {"reach": 6, "impact_value": 1.0, "impact_label": "medium", "confidence_value": 0.8}
    out = _apply("weighted", effort_weeks=4.0, **kw)
    assert out.score == 52.99  # 100 x (3 x 0.5 + 3 x 0.333 + 2 x 0.8 + 2 x 0.6) / 10
    assert out.formula == (
        f"100 {TIMES} (3 {TIMES} 0.5 + 3 {TIMES} 0.333 + 2 {TIMES} 0.8 + 2 {TIMES} 0.6) "
        f"{DIVIDED_BY} 10 = 52.99"
    )
    reach_only = {"reach": 1.0, "impact": 0.0, "confidence": 0.0, "ease": 0.0}
    assert _apply("weighted", reach_only, effort_weeks=4.0, **kw).score == 50.0
    assert _apply("weighted", effort_weeks=1.0).score == 100.0  # the best on every input


def test_scoring_input_is_validated() -> None:
    assert ScoringIn(framework="weighted").weights is None  # defaults are applied when saved
    for bad in (
        {"framework": "moscow"},
        {"framework": "ice", "weights": W},
        {"framework": "weighted", "weights": {**W, "reach": 11}},
        {"framework": "weighted", "weights": {**W, "reach": -1}},
        {"framework": "weighted", "weights": dict.fromkeys(W, 0)},
        {"framework": "weighted", "weights": {**W, "workspace_id": 1}},
    ):
        with pytest.raises(ValidationError):
            ScoringIn.model_validate(bad)


def test_prd_facts_name_the_framework() -> None:
    item = PriorityOut.model_construct(
        rank=2, score=40.2, record_count=5, known_customers=0, sources={"review": 5},
        trend="steady", impact=ScoreInputOut(value=1, label="medium", origin="data", reasons=[]),
    )  # fmt: skip
    assert "Priority: rank 2 of 9 by ICE score 40.2" in prd.facts(item, 9, "ICE")
    assert "Priority: rank 2 of 9 by RICE score 40.2" in prd.facts(item, 9)


# ---------------------------------------------------------------- the switch
def _scoring(run: dict[str, Any], body: dict[str, Any], client: ApiClient | None = None) -> Any:  # noqa: F811
    return (client or run["owner"]).call("PUT", f"/workspaces/{run['ws']}/scoring", json=body)


@pytest.mark.db
def test_rice_is_the_default_until_an_owner_chooses(run: dict[str, Any]) -> None:  # noqa: F811
    got = run["owner"].call("GET", f"/workspaces/{run['ws']}/scoring").json()
    assert got == {
        "framework": "rice",
        "name": "RICE",
        "formula": scoring.FRAMEWORK_FORMULAS["rice"],
        "weights": None,
        "usage_reach_metric_id": None,
        "usage_reach_metric_name": None,
        "version": 0,
        "changed_at": None,
    }
    body = _priorities(run)
    assert body["scoring"] == got
    assert all(i["ease"] is None for i in body["items"])
    # Choosing RICE again stores nothing.
    assert _scoring(run, {"framework": "rice"}).json()["version"] == 0


@pytest.mark.db
def test_switching_rescores_from_the_same_inputs_keeps_versions_and_is_audited(
    run: dict[str, Any],  # noqa: F811
    owner_engine: Engine,
) -> None:
    before = {i["id"]: i for i in _priorities(run)["items"]}

    r = _scoring(run, {"framework": "ice"})
    assert r.status_code == 200, r.text
    assert (r.json()["framework"], r.json()["version"]) == ("ice", 1)
    ice = _priorities(run)
    assert ice["scoring"]["name"] == "ICE"
    for item in ice["items"]:
        old = before[item["id"]]
        for key in ("reach", "impact", "confidence", "effort"):
            assert item[key] == old[key], key  # the same evidence inputs
        assert item["ease"]["value"] == 8 and item["ease"]["origin"] == "default"
        impact10 = scoring.IMPACT_TEN[item["impact"]["value"]]
        assert item["score"] == impact10 * round(item["confidence"]["value"] * 10) * 8
        assert item["formula"].startswith("impact ")
    assert [i["rank"] for i in ice["items"]] == [1, 2, 3]
    assert ice["items"][-1]["title"] == "Add a dark mode"  # impact 6 against 10

    # A person's Effort feeds Ease: one week makes the export theme the easiest.
    export = next(i for i in ice["items"] if i["title"] == "Problems with export")
    rescored = _set_effort(run, export, 1).json()
    assert rescored["ease"] == {**rescored["ease"], "value": 10, "origin": "person"}
    assert rescored["score"] == 1000 and rescored["rank"] == 1

    weights = {"reach": 0, "impact": 1, "confidence": 0, "ease": 0}
    weighted = _scoring(run, {"framework": "weighted", "weights": weights}).json()
    assert (weighted["version"], weighted["weights"]) == (2, weights)
    items = _priorities(run)["items"]
    assert {i["title"]: i["score"] for i in items}["Add a dark mode"] == 33.3  # impact 1 of 3

    value = _scoring(run, {"framework": "value_effort"}).json()
    assert (value["version"], value["weights"]) == (3, None)
    by_title = {i["title"]: i for i in _priorities(run)["items"]}
    assert by_title["Problems with checkout"]["score"] == 18.0  # 12 x 3 / 2 weeks
    assert by_title["Problems with checkout"]["ease"] is None

    rows = _rows(
        owner_engine,
        run["ws"],
        "SELECT framework, version, is_active, weights FROM scoring_configs ORDER BY version",
    )
    assert [tuple(r) for r in rows] == [
        ("ice", 1, False, None),
        ("weighted", 2, False, weights),
        ("value_effort", 3, True, None),
    ]
    audit = _rows(
        owner_engine,
        run["ws"],
        "SELECT details FROM audit_logs WHERE action = 'scoring.changed' ORDER BY created_at",
    )
    assert [a[0] for a in audit] == [
        {"framework": "ice", "previous_framework": "rice", "version": 1},
        {"framework": "weighted", "previous_framework": "ice", "version": 2, "weights": weights},
        {"framework": "value_effort", "previous_framework": "weighted", "version": 3},
    ]


@pytest.mark.db
def test_weighted_without_weights_uses_the_defaults(run: dict[str, Any]) -> None:  # noqa: F811
    saved = _scoring(run, {"framework": "weighted"}).json()
    assert saved["weights"] == W and saved["name"] == "Weighted"
    items = _priorities(run)["items"]
    assert all(0 < i["score"] <= 100 and i["ease"] for i in items)
    assert max(i["score"] for i in items) == items[0]["score"]


@pytest.mark.db
def test_only_an_owner_changes_the_framework(
    run: dict[str, Any],  # noqa: F811
    browser: Browser,
) -> None:
    ws = run["ws"]
    clients = {}
    for role in ("editor", "viewer"):
        member = browser()
        email = member.sign_up()
        added = run["owner"].call(
            "POST", f"/workspaces/{ws}/members", json={"email": email, "role": role}
        )
        assert added.status_code == 201, added.text
        clients[role] = member
    for member in clients.values():
        assert member.call("GET", f"/workspaces/{ws}/scoring").status_code == 200
        assert _scoring(run, {"framework": "ice"}, member).status_code == 403
    assert (
        _scoring(run, {"framework": "weighted", "weights": dict.fromkeys(W, 0)}).status_code == 422
    )
    assert _priorities(run)["scoring"]["framework"] == "rice"
