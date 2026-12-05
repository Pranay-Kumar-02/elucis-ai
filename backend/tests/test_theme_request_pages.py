"""Themes and Requests pages (IMP-61, IMP-62): source counts and pain share in the shared group
statistics, each item's priority, PRDs and roadmap lane, and its linked records (API-26)."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from typing import Any

import pytest

from elucis.modules.insights.stats import PAIN_POINT_SHARE
from tests.conftest import ApiClient
from tests.test_roadmap import _propose, run  # noqa: F401 - shared fixture
from tests.test_themes import _rows, analysed  # noqa: F401 - shared fixture

Browser = Callable[[], ApiClient]


def _get(run: dict[str, Any], path: str, **params: Any) -> Any:  # noqa: F811
    response = run["owner"].call("GET", f"/workspaces/{run['ws']}{path}", params=params)
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.db
def test_groups_carry_their_sources_and_themes_their_pain_share(
    run: dict[str, Any],  # noqa: F811
) -> None:
    themes = _get(run, "/themes")["items"]
    assert themes
    for theme in themes:
        assert sum(theme["sources"].values()) == theme["record_count"]
        assert theme["sources"] == {"review": theme["record_count"]}  # one review import
        assert theme["pain_point"] == (theme["pain_share"] >= PAIN_POINT_SHARE)
        issues = (
            theme["categories"].get("bug_report", 0)
            + theme["categories"].get("usability_issue", 0)
            + theme["categories"].get("performance_issue", 0)
        )
        negative = theme["sentiment"].get("negative", 0)
        expected = max(issues, negative) / theme["record_count"]
        assert theme["pain_share"] == pytest.approx(expected, abs=1e-4)
    requests = _get(run, "/requests")["items"]
    assert requests and all(sum(r["sources"].values()) == r["record_count"] for r in requests)


@pytest.mark.db
def test_detail_links_the_priority_prd_and_roadmap_lane(
    run: dict[str, Any],  # noqa: F811
) -> None:
    owner, ws = run["owner"], run["ws"]
    top = run["items"][0]
    path = "/themes" if top["kind"] == "theme" else "/requests"
    before = _get(run, f"{path}/{top['id']}")["links"]
    assert before == {
        "priority": {"rank": 1, "of": len(run["items"]), "score": top["score"]},
        "prds": [],
        "roadmap": None,
    }
    started = owner.call("POST", f"/workspaces/{ws}/priorities/{top['kind']}/{top['id']}/prd")
    assert started.status_code == 202, started.text
    roadmap = _propose(run).json()
    after = _get(run, f"{path}/{top['id']}")["links"]
    assert [(p["id"], p["status"]) for p in after["prds"]] == [
        (started.json()["resource_id"], "generating")
    ]
    assert after["roadmap"] == {"id": roadmap["id"], "name": roadmap["name"], "lane": "now"}

    ranked = {(i["kind"], i["id"]) for i in run["items"]}
    unranked = [t for t in _get(run, "/themes")["items"] if ("theme", t["id"]) not in ranked]
    for theme in unranked:  # a theme that is not a pain point has no place on Priorities
        assert _get(run, f"/themes/{theme['id']}")["links"]["priority"] is None


@pytest.mark.db
def test_a_group_lists_its_records_page_by_page(
    run: dict[str, Any],  # noqa: F811
    owner_engine: Any,
) -> None:
    theme = _get(run, "/themes")["items"][0]
    first = _get(run, "/feedback", theme_id=theme["id"], limit=2)
    assert len(first["items"]) == 2 and first["next_cursor"] == "2"
    everything = _get(run, "/feedback", theme_id=theme["id"], limit=100)
    assert len(everything["items"]) == theme["record_count"]
    assert everything["next_cursor"] is None
    assert [r["id"] for r in everything["items"][:2]] == [r["id"] for r in first["items"]]
    members = {
        str(r[0])
        for r in _rows(
            owner_engine,
            run["ws"],
            "SELECT record_id FROM theme_memberships WHERE theme_id = :t",
            t=theme["id"],
        )
    }
    assert {r["id"] for r in everything["items"]} == members
    dates = [r["occurred_at"] for r in everything["items"] if r["occurred_at"]]
    assert dates == sorted(dates, reverse=True)  # newest first
    assert all(r["category"] and "@" not in r["text"] for r in everything["items"])

    request = _get(run, "/requests")["items"][0]
    asks = _get(run, "/feedback", request_id=request["id"], limit=100)["items"]
    assert len(asks) == request["record_count"]
    assert _get(run, "/feedback", theme_id=str(uuid.uuid4()))["items"] == []
    bad = run["owner"].call("GET", f"/workspaces/{run['ws']}/feedback?cursor=x")
    assert bad.status_code == 422


@pytest.mark.db
def test_viewers_read_themes_requests_and_records(
    run: dict[str, Any],  # noqa: F811
    browser: Browser,
) -> None:
    owner, ws = run["owner"], run["ws"]
    viewer = browser()
    email = viewer.sign_up()
    assert owner.call("POST", f"/workspaces/{ws}/members", json={"email": email}).status_code == 201
    theme = _get(run, "/themes")["items"][0]
    for path in ("/themes", f"/themes/{theme['id']}", "/requests", "/feedback"):
        assert viewer.call("GET", f"/workspaces/{ws}{path}").status_code == 200
    outsider = browser()
    outsider.sign_up()
    assert outsider.call("GET", f"/workspaces/{ws}/feedback").status_code in (403, 404)
