"""Roadmap (SVC-18, IMP-52 proposed): Now, Next and Later lanes proposed from the priorities,
then reordered by an Editor and kept (FR-RMP-01, 03, 05, 06, 07; AC-RMP-01, AC-RMP-03).
The API tests run on the real schema after a fake-gateway run (``test_themes.FEEDBACK``)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from sqlalchemy import Engine

from elucis.core.config import Settings
from elucis.modules.roadmap.service import sequence
from tests.conftest import ApiClient
from tests.fakes import FakeGateway
from tests.test_themes import _rows, _run, _work, analysed  # noqa: F401 - shared fixture

Browser = Callable[[], ApiClient]


# ---------------------------------------------------------------- rule
def test_lanes_fill_in_rank_order_up_to_their_capacity() -> None:
    lanes = sequence([2.0] * 7, capacity=6)
    assert lanes == ["now"] * 3 + ["next"] * 3 + ["later"]  # exactly full is allowed
    assert sequence([], capacity=6) == []


def test_a_lane_closes_before_the_item_that_would_take_it_over_capacity() -> None:
    # 2 + 3 = 5; the next 2 would make 7, so Now closes and the item opens Next.
    assert sequence([2.0, 3.0, 2.0, 2.0, 2.0, 2.0], capacity=6) == [
        "now", "now", "next", "next", "next", "later",
    ]  # fmt: skip
    # Rank order is kept: a smaller later item does not skip back into a closed lane.
    assert sequence([3.0, 4.0, 1.0], capacity=6) == ["now", "next", "next"]


def test_an_item_larger_than_the_capacity_sits_alone_in_an_empty_lane() -> None:
    assert sequence([10.0, 1.0, 1.0], capacity=6) == ["now", "next", "next"]
    assert sequence([1.0, 10.0, 8.0, 1.0], capacity=6) == ["now", "next", "later", "later"]


# ---------------------------------------------------------------- API
@pytest.fixture
def run(
    analysed: dict[str, Any],  # noqa: F811
    worker_engine: Engine,
    api_settings: Settings,
) -> dict[str, Any]:
    _run(analysed["owner"], analysed["ws"])
    _work(worker_engine, api_settings, FakeGateway())
    items = analysed["owner"].call("GET", f"/workspaces/{analysed['ws']}/priorities").json()
    return {**analysed, "items": items["items"]}


def _propose(run: dict[str, Any], **body: Any) -> Any:
    return run["owner"].call("POST", f"/workspaces/{run['ws']}/roadmaps", json=body)


def _titles(roadmap: dict[str, Any]) -> dict[str, list[str]]:
    return {lane: [i["title"] for i in items] for lane, items in roadmap["lanes"].items()}


@pytest.mark.db
def test_no_roadmap_and_no_run_give_plain_answers(browser: Browser) -> None:
    b = browser()
    b.sign_up()
    ws = b.call("POST", "/workspaces", json={"name": "Nothing yet"}).json()["id"]
    assert b.call("GET", f"/workspaces/{ws}/roadmaps").json() == {"items": [], "next_cursor": None}
    r = b.call("POST", f"/workspaces/{ws}/roadmaps", json={})
    assert r.status_code == 422 and r.json()["error"]["code"] == "no_priorities"


@pytest.mark.db
def test_a_roadmap_is_proposed_in_rank_order_by_capacity_and_links_evidence(
    run: dict[str, Any], owner_engine: Engine
) -> None:
    ranked = [i["title"] for i in run["items"]]  # three items, 2 weeks each by default
    r = _propose(run, name="Q1 plan", capacity_per_lane_weeks=2)
    assert r.status_code == 201, r.text
    roadmap = r.json()
    assert (roadmap["name"], roadmap["capacity_per_lane_weeks"]) == ("Q1 plan", 2)
    assert _titles(roadmap) == {
        "now": ranked[:1],
        "next": ranked[1:2],
        "later": ranked[2:],
        "unscheduled": [],
    }
    first = roadmap["lanes"]["now"][0]
    top = run["items"][0]
    assert (first["kind"], first["source_id"], first["score"], first["rank"]) == (
        top["kind"],
        top["id"],
        top["score"],
        1,
    )
    assert (first["effort_weeks"], first["effort_origin"]) == (2, "default")
    assert first["record_count"] == top["record_count"] and first["in_current_run"]
    assert first["manual_position"] is False and first["prd"] is None
    assert roadmap["lane_weeks"] == {"now": 2, "next": 2, "later": 2, "unscheduled": 0}

    listed = run["owner"].call("GET", f"/workspaces/{run['ws']}/roadmaps").json()["items"]
    assert [(x["id"], x["item_count"]) for x in listed] == [(roadmap["id"], 3)]
    audit = _rows(owner_engine, run["ws"], "SELECT action FROM audit_logs ORDER BY created_at")
    assert ("roadmap.proposed",) in audit


@pytest.mark.db
def test_moves_are_kept_after_reload_and_marked_manual(run: dict[str, Any]) -> None:
    owner, ws = run["owner"], run["ws"]
    roadmap = _propose(run, capacity_per_lane_weeks=2).json()
    last = roadmap["lanes"]["later"][0]
    path = f"/workspaces/{ws}/roadmaps/{roadmap['id']}/items/{last['item_id']}"

    moved = owner.call("PATCH", path, json={"lane": "now", "position": 0})
    assert moved.status_code == 200, moved.text
    now = moved.json()["lanes"]["now"]
    assert now[0]["item_id"] == last["item_id"] and len(now) == 2
    assert now[0]["manual_position"] is True and now[1]["manual_position"] is False
    assert moved.json()["lanes"]["later"] == []

    reloaded = owner.call("GET", f"/workspaces/{ws}/roadmaps/{roadmap['id']}").json()
    assert _titles(reloaded) == _titles(moved.json())  # AC-RMP-03

    # A position past the end puts the item last; within a lane it reorders.
    to_end = owner.call("PATCH", path, json={"lane": "now", "position": 99}).json()
    assert to_end["lanes"]["now"][-1]["item_id"] == last["item_id"]
    assert [i["position"] for i in to_end["lanes"]["now"]] == [0, 1]


@pytest.mark.db
def test_roadmap_items_link_their_prd(run: dict[str, Any]) -> None:
    owner, ws = run["owner"], run["ws"]
    top = run["items"][0]
    started = owner.call("POST", f"/workspaces/{ws}/priorities/{top['kind']}/{top['id']}/prd")
    assert started.status_code == 202, started.text
    roadmap = _propose(run).json()
    first = roadmap["lanes"]["now"][0]
    assert first["prd"] == {"id": started.json()["resource_id"], "status": "generating"}


@pytest.mark.db
def test_moves_are_validated_and_need_an_editor(run: dict[str, Any], browser: Browser) -> None:
    owner, ws = run["owner"], run["ws"]
    roadmap = _propose(run).json()
    item = roadmap["lanes"]["now"][0]
    path = f"/workspaces/{ws}/roadmaps/{roadmap['id']}/items/{item['item_id']}"
    assert owner.call("PATCH", path, json={"lane": "soon", "position": 0}).status_code == 422
    assert owner.call("PATCH", path, json={"lane": "now", "position": -1}).status_code == 422
    missing = (
        f"/workspaces/{ws}/roadmaps/{roadmap['id']}/items/00000000-0000-0000-0000-000000000000"
    )
    assert owner.call("PATCH", missing, json={"lane": "now", "position": 0}).status_code == 404
    assert _propose(run, capacity_per_lane_weeks=0).status_code == 422

    viewer = browser()
    email = viewer.sign_up()
    added = owner.call("POST", f"/workspaces/{ws}/members", json={"email": email})
    assert added.status_code == 201
    assert viewer.call("GET", f"/workspaces/{ws}/roadmaps/{roadmap['id']}").status_code == 200
    assert viewer.call("PATCH", path, json={"lane": "next", "position": 0}).status_code == 403
    assert viewer.call("POST", f"/workspaces/{ws}/roadmaps", json={}).status_code == 403
