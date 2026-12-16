"""Metric links, conflicts and usage reach (Module 3 part 2; IMP-74; FR-ANA-04, FR-ANA-05,
FR-PRI-10, AC-ANA-03; D03 SVC-13 and SVC-15).

Metric values come from the team's ``samples/product-analytics-sample.csv``: Login
active_users falls 1,200 -> 1,150 -> 1,080 (about -10%, "down"); Export has two values only.
"""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any

import pytest
from sqlalchemy import Engine, text

from elucis.core.config import Settings
from elucis.modules.analytics import links
from elucis.modules.analytics.schemas import LinkedMetricOut, PointOut
from elucis.modules.prioritisation import scoring
from elucis.modules.prioritisation.schemas import EffortOut, PriorityOut, ScoreInputOut
from tests.fakes import FakeGateway
from tests.schema_seed import bind
from tests.test_analytics import SAMPLE, _import
from tests.test_prioritisation import _priorities, run  # noqa: F401 - fixture
from tests.test_themes import _rows, _run, _work, analysed  # noqa: F401 - fixtures used by run

D = date.fromisoformat


# ---------------------------------------------------------------- pure rules
def test_direction_needs_three_values_and_a_five_percent_change() -> None:
    assert links.direction([(D("2026-11-01"), 820.0), (D("2026-12-01"), 1080.0)]) == (
        "too_few",
        None,
    )
    login = [(D("2026-11-01"), 1200.0), (D("2026-11-15"), 1150.0), (D("2026-12-01"), 1080.0)]
    trend, change = links.direction(login)
    assert trend == "down" and change is not None and -0.11 < change < -0.10
    flat = [(D("2026-11-01"), 100.0), (D("2026-11-15"), 101.0), (D("2026-12-01"), 102.0)]
    assert links.direction(flat)[0] == "flat"
    assert links.direction([(d, -v) for d, v in login])[0] == "up"  # relative to |mean|


def _item(kind: str, trend: str = "flat", records: int = 10) -> PriorityOut:
    i = ScoreInputOut(value=1, label="x", origin="data", reasons=[])
    return PriorityOut(
        kind=kind,  # type: ignore[arg-type]
        id=uuid.uuid4(),
        title="Export to Excel",
        rank=1,
        score=0,
        formula="",
        record_count=records,
        known_customers=0,
        sources={},
        trend=trend,  # type: ignore[arg-type]
        reach=i,
        impact=i,
        confidence=i,
        effort=EffortOut(value=2, label="2 weeks", origin="default", reasons=[], set_at=None),
    )


def _metric(direction: str, relation: str = "positive", share: float | None = None) -> Any:
    return LinkedMetricOut(
        link_id=uuid.uuid4(),
        metric_id=uuid.uuid4(),
        metric_name="active_users",
        dimension="Login",
        expected_relation=relation,  # type: ignore[arg-type]
        points=[
            PointOut(date=D("2026-11-01"), value=1200),
            PointOut(date=D("2026-11-15"), value=None),
            PointOut(date=D("2026-12-01"), value=1080),
        ],
        latest_on=D("2026-12-01"),
        latest_value=1080,
        direction=direction,  # type: ignore[arg-type]
        change=-0.1,
        share=share,
        conflict=None,
    )


def test_conflict_needs_high_demand_and_a_metric_against_the_relation() -> None:
    rising = _item("theme", trend="up")
    text_ = links.conflict_for(rising, _metric("down"), top=False)
    assert text_ == (
        "Feedback is rising while active_users (Login) went from 1,200 on 1 Nov 2026 to "
        "1,080 on 1 Dec 2026 (expected to move with demand)."
    )
    assert links.conflict_for(rising, _metric("up"), top=False) is None  # they agree
    assert links.conflict_for(rising, _metric("up", "negative"), top=False) is not None
    assert links.conflict_for(_item("theme"), _metric("down"), top=False) is None  # low demand
    assert links.conflict_for(_item("theme"), _metric("down"), top=True) is not None
    assert links.conflict_for(rising, _metric("too_few"), top=False) is None


def test_demand_text_counts_one_record_as_one_record() -> None:
    assert links._demand(_item("theme", records=1), top=False, identities=False) == "1 record"
    assert links._demand(_item("theme", "up"), False, False) == "10 records, rising"
    assert links._demand(_item("theme"), False, True) == "0 known customers"


def test_a_top_request_group_on_a_little_used_area_is_a_conflict() -> None:
    low = _metric("flat", share=0.04)
    assert links.conflict_for(_item("request"), low, top=True) == (
        "Requests are in the top quarter while Login holds 4% of active_users on 1 Dec 2026 "
        "(under 5%)."
    )
    assert links.conflict_for(_item("request"), low, top=False) is None
    assert links.conflict_for(_item("theme"), low, top=True) is None  # usage share: requests
    assert links.conflict_for(_item("request"), _metric("flat", share=0.05), top=True) is None


def test_usage_reach_sums_the_latest_linked_values() -> None:
    item = _item("request")
    m = _metric("down")
    item.metrics = [m]
    assert links.usage_reach(item, m.metric_id) == (
        1080,
        ["active_users (Login): 1,080 on 1 Dec 2026."],
    )
    assert links.usage_reach(item, uuid.uuid4()) is None


def test_the_top_quarter_needs_four_items_and_uses_customers_when_known() -> None:
    small = [_item("request", records=n) for n in (9, 5, 2)]
    assert links._top_quarter(small, "request") == set()
    items = [_item("request", records=n) for n in (40, 30, 30, 10, 5, 1, 1, 1)]
    assert links._top_quarter(items, "request") == {items[0].id, items[1].id, items[2].id}
    items[7].known_customers = 3  # identities known: customers decide
    assert links._top_quarter(items, "request") == {items[7].id}


# ---------------------------------------------------------------- API
def _links_path(run: dict[str, Any]) -> str:  # noqa: F811
    return f"/workspaces/{run['ws']}/metric-links"


def _top(run: dict[str, Any]) -> dict[str, Any]:  # noqa: F811
    """The item with the most records (the fixture's items are few; see the next fixture)."""
    return max(_priorities(run)["items"], key=lambda i: i["record_count"])


@pytest.fixture
def linked(
    run: dict[str, Any],  # noqa: F811
    worker_engine: Engine,
    api_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> dict[str, Any]:
    """The sample metrics imported. The fixture has under four items of a kind, so no top
    quarter exists; the chosen item is treated as top so the API path is exercised (the
    quarter rule itself is tested above)."""
    conflicts = run["owner"].call("GET", f"/workspaces/{run['ws']}/insights/conflicts").json()
    assert conflicts == {
        "behaviour_data": False,
        "message": links.NO_BEHAVIOUR_DATA,
        "items": [],
    }
    report = _import(run, worker_engine, api_settings, SAMPLE.read_bytes())["report"]
    assert report["imported"] == 20
    metrics = run["owner"].call("GET", f"/workspaces/{run['ws']}/metrics").json()["items"]
    top = _top(run)
    monkeypatch.setattr(links, "_top_quarter", lambda _items, _kind: {uuid.UUID(top["id"])})
    return {**run, "metrics": {m["name"]: m["id"] for m in metrics}, "top": top}


@pytest.mark.db
def test_a_link_shows_the_metric_on_the_item_lowers_confidence_and_is_audited(
    linked: dict[str, Any], browser: Any, owner_engine: Engine
) -> None:
    owner, top = linked["owner"], linked["top"]
    body = {
        "kind": top["kind"],
        "item_id": top["id"],
        "metric_id": linked["metrics"]["active_users"],
        "dimension": "Login",
        "expected_relation": "positive",
    }
    made = owner.call("POST", _links_path(linked), json=body)
    assert made.status_code == 201, made.text
    link = made.json()
    assert (link["item_title"], link["origin"], link["accepted"]) == (top["title"], "person", True)
    assert owner.call("POST", _links_path(linked), json=body).json()["error"]["code"] == (
        "link_exists"
    )
    bad = owner.call("POST", _links_path(linked), json={**body, "dimension": "Billing"})
    assert bad.status_code == 422
    gone = owner.call("POST", _links_path(linked), json={**body, "item_id": str(uuid.uuid4())})
    assert gone.status_code == 404

    item = next(i for i in _priorities(linked)["items"] if i["id"] == top["id"])
    [m] = item["metrics"]
    assert [p["value"] for p in m["points"]] == [1200, 1150, 1080]
    assert (m["latest_on"], m["latest_value"], m["direction"]) == ("2026-12-01", 1080, "down")
    assert (
        "active_users (Login) went from 1,200 on 1 Nov 2026 to 1,080 on 1 Dec 2026"
        in (m["conflict"])
    )
    levels = [label for _v, label in scoring.CONFIDENCE_LEVELS]
    before = levels.index(top["confidence"]["label"])
    assert item["confidence"]["label"] == levels[min(before + 1, len(levels) - 1)]
    assert item["confidence"]["reasons"][-1].endswith(
        ": feedback and a linked metric disagree (see Usage metrics)."
    )

    conflicts = owner.call("GET", f"/workspaces/{linked['ws']}/insights/conflicts").json()
    assert conflicts["behaviour_data"] is True
    [c] = conflicts["items"]
    assert (c["item_id"], c["metric"]["conflict"]) == (top["id"], m["conflict"])
    assert "in the top quarter" in c["demand"]

    viewer = browser()
    viewer.sign_up()
    assert viewer.call("POST", _links_path(linked), json=body).status_code in (403, 404)

    assert owner.call("DELETE", f"{_links_path(linked)}/{link['id']}").status_code == 204
    after = next(i for i in _priorities(linked)["items"] if i["id"] == top["id"])
    assert after["metrics"] == [] and after["confidence"] == top["confidence"]
    with owner_engine.begin() as conn:
        bind(conn, uuid.UUID(linked["ws"]))
        actions = (
            conn.execute(
                text(
                    "SELECT action FROM audit_logs WHERE action LIKE 'metric_link.%'"
                    " ORDER BY created_at"
                )
            )
            .scalars()
            .all()
        )
    assert actions == ["metric_link.created", "metric_link.removed"]


@pytest.mark.db
def test_usage_reach_is_off_by_default_and_counts_linked_users_when_chosen(
    linked: dict[str, Any],
) -> None:
    owner, ws, top = linked["owner"], linked["ws"], linked["top"]
    scoring_out = owner.call("GET", f"/workspaces/{ws}/scoring").json()
    assert scoring_out["usage_reach_metric_id"] is None
    users = linked["metrics"]["active_users"]
    link = {
        "kind": top["kind"],
        "item_id": top["id"],
        "metric_id": users,
        "dimension": "Search",  # 1,500 -> 1,560 -> 1,610: no conflict
        "expected_relation": "positive",
    }
    assert owner.call("POST", _links_path(linked), json=link).status_code == 201
    unchanged = next(i for i in _priorities(linked)["items"] if i["id"] == top["id"])
    assert unchanged["reach"] == top["reach"]  # linking alone does not change Reach

    missing = {"framework": "rice", "usage_reach_metric_id": str(uuid.uuid4())}
    assert owner.call("PUT", f"/workspaces/{ws}/scoring", json=missing).status_code == 404
    on = owner.call(
        "PUT",
        f"/workspaces/{ws}/scoring",
        json={"framework": "rice", "usage_reach_metric_id": users},
    )
    assert on.status_code == 200, on.text
    assert (on.json()["usage_reach_metric_name"], on.json()["version"]) == ("active_users", 1)

    items = _priorities(linked)["items"]
    item = next(i for i in items if i["id"] == top["id"])
    assert item["reach"]["origin"] == "usage" and item["reach"]["value"] == 1610
    assert item["reach"]["label"] == "1,610 (active_users)"
    assert "active_users (Search): 1,610 on 1 Dec 2026." in item["reach"]["reasons"]
    assert item["formula"].startswith("1,610 (active_users) ")
    other = next(i for i in items if i["id"] != top["id"])
    assert other["reach"]["origin"] == "data"
    assert "Usage reach is on" in other["reach"]["reasons"][-1]

    off = owner.call("PUT", f"/workspaces/{ws}/scoring", json={"framework": "rice"})
    assert off.json()["usage_reach_metric_id"] is None and off.json()["version"] == 2


@pytest.mark.db
def test_links_follow_their_item_into_the_next_analysis(
    linked: dict[str, Any], worker_engine: Engine, api_settings: Settings
) -> None:
    owner, ws, top = linked["owner"], linked["ws"], linked["top"]
    link = {
        "kind": top["kind"],
        "item_id": top["id"],
        "metric_id": linked["metrics"]["active_users"],
        "dimension": "Login",
        "expected_relation": "positive",
    }
    assert owner.call("POST", _links_path(linked), json=link).status_code == 201
    _run(owner, ws)  # same records and answers: the same groups again, with new IDs
    _work(worker_engine, api_settings, FakeGateway())
    same = next(i for i in _priorities(linked)["items"] if i["title"] == top["title"])
    assert same["id"] != top["id"]
    assert [m["dimension"] for m in same["metrics"]] == ["Login"]
    [stored] = owner.call("GET", _links_path(linked)).json()["items"]
    assert (stored["item_id"], stored["item_title"]) == (same["id"], top["title"])
