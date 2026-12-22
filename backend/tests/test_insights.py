"""Insights API (IMP-35, API-33, API-34, API-37, API-38) on the real schema after an
analysis run with the fake gateway. Checks the figures against the known test inputs of
``test_themes.FEEDBACK``: 12 checkout bugs, 12 slow exports, 12 dark-mode requests, 1 praise.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from typing import Any

import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from elucis.core.config import Settings
from elucis.db.engine import workspace_scope
from elucis.db.models import RequestMembership
from elucis.modules.insights import service
from elucis.modules.insights.stats import Filters
from tests.conftest import ApiClient
from tests.fakes import FakeGateway
from tests.test_themes import _run, _work, analysed  # noqa: F401 - shared fixture

pytestmark = pytest.mark.db
Browser = Callable[[], ApiClient]


@pytest.fixture
def run(
    analysed: dict[str, Any],  # noqa: F811
    worker_engine: Engine,
    api_settings: Settings,
) -> dict[str, Any]:
    run_id = _run(analysed["owner"], analysed["ws"])
    _work(worker_engine, api_settings, FakeGateway())
    return {**analysed, "run_id": run_id}


def _get(run: dict[str, Any], path: str, **params: Any) -> Any:
    return run["owner"].call("GET", f"/workspaces/{run['ws']}{path}", params=params)


def test_insights_before_any_run_are_empty_not_an_error(browser: Browser) -> None:
    b = browser()
    b.sign_up()
    ws = b.call("POST", "/workspaces", json={"name": "Nothing yet"}).json()["id"]
    body = b.call("GET", f"/workspaces/{ws}/insights").json()
    assert body["run_id"] is None
    assert (body["themes"], body["requests"], body["records_analysed"]) == ([], [], 0)
    assert b.call("GET", f"/workspaces/{ws}/themes").json()["items"] == []


def test_dashboard_insights_match_the_stored_run(run: dict[str, Any]) -> None:
    body = _get(run, "/insights").json()
    assert body["run_id"] == run["run_id"]
    assert body["records_analysed"] == 37
    assert body["source_types"] == ["review"]
    names = [t["name"] for t in body["themes"]]
    assert sorted(names) == [
        "Problems with checkout",
        "Problems with dark mode",
        "Problems with export",
    ]
    by_name = {t["name"]: t for t in body["themes"]}
    # Pain points: mostly issues or negative (checkout bugs, slow exports), not the requests.
    assert by_name["Problems with checkout"]["pain_point"] is True
    assert by_name["Problems with export"]["pain_point"] is True
    assert by_name["Problems with dark mode"]["pain_point"] is False
    assert body["pain_points"] == 2
    assert body["unassigned"] == 37 - sum(t["record_count"] for t in body["themes"])
    for theme in body["themes"]:
        assert sum(w["n"] for w in theme["weekly"]) + theme["undated"] == theme["record_count"]
        assert theme["trend"] in {"up", "flat", "down"}
        assert theme["known_customers"] == theme["record_count"]  # every test line has a user
        evidence = theme["evidence"]
        assert 1 <= len(evidence) <= 3
        assert [e["cited"] for e in evidence][:2] == [True, True]  # cited quotes come first
        assert all("@" not in e["text"] for e in evidence)  # masked text only
    (request,) = body["requests"]
    assert request["title"] == "Add a dark mode"
    assert request["record_count"] == 12
    assert request["asks"] == [{"ask": "Add a dark mode", "n": 12}]

    only = _get(run, "/insights", pain_points_only="true").json()
    assert sorted(t["name"] for t in only["themes"]) == [
        "Problems with checkout",
        "Problems with export",
    ]


def test_filters_narrow_every_figure(run: dict[str, Any]) -> None:
    none = _get(run, "/insights", source_type="ticket").json()
    assert none["records_analysed"] == 0 and none["themes"] == [] and none["requests"] == []

    early = _get(run, "/insights", **{"from": "2026-10-01", "to": "2026-10-07"}).json()
    full = _get(run, "/insights").json()
    assert 0 < early["records_analysed"] < full["records_analysed"]
    assert (
        sum(t["record_count"] for t in early["themes"]) + early["unassigned"]
        == early["records_analysed"]
    )
    for theme in early["themes"]:
        # Weeks start on Monday: 1 Oct 2026 is a Thursday, in the week of 28 Sep.
        assert all("2026-09-28" <= w["start"] <= "2026-10-07" for w in theme["weekly"])

    bad = _get(run, "/insights", **{"from": "2026-10-09", "to": "2026-10-01"})
    assert bad.status_code == 422


def test_theme_and_request_detail_return_more_evidence(run: dict[str, Any]) -> None:
    themes = _get(run, "/themes").json()["items"]
    checkout = next(t for t in themes if t["name"] == "Problems with checkout")
    detail = _get(run, f"/themes/{checkout['id']}").json()
    assert detail["record_count"] == checkout["record_count"]
    assert 3 < len(detail["evidence"]) <= 10
    assert len({e["record_id"] for e in detail["evidence"]}) == len(detail["evidence"])
    requests = _get(run, "/requests").json()["items"]
    req = _get(run, f"/requests/{requests[0]['id']}").json()
    assert len(req["evidence"]) == 10
    assert _get(run, f"/themes/{requests[0]['id']}").status_code == 404  # not a theme


@pytest.mark.db
@pytest.mark.parametrize("limit", [3, 10])
@pytest.mark.parametrize("filters", [Filters(), Filters(source_type="review")])
def test_request_evidence_in_one_query_matches_one_query_per_group(
    run: dict[str, Any], owner_engine: Engine, limit: int, filters: Filters
) -> None:
    """The batched evidence (one query for every request group) gives the same records in
    the same order as the per-group query it replaced."""
    ws, run_id = uuid.UUID(run["ws"]), uuid.UUID(run["run_id"])
    with Session(owner_engine) as db, db.begin():
        workspace_scope(db, ws)
        batched = service._recent_evidence(db, ws, run_id, filters, limit=limit)
        groups = (
            db.execute(
                select(RequestMembership.request_id)
                .where(RequestMembership.analysis_run_id == run_id)
                .distinct()
            )
            .scalars()
            .all()
        )
        assert groups
        for group in groups:
            one = service._evidence(
                db, ws, run_id, RequestMembership, RequestMembership.request_id, group,
                filters=filters, first=[], by_centroid=False, limit=limit,
            )  # fmt: skip
            assert batched.get(group, []) == one


# ---------------------------------------------------------------- one import's view, IMP-83
SECOND = (
    "\n".join(
        ["review,user,date"]
        + [
            f"Checkout fails at the pay step on device {i},k{i},2026-10-{2 + i:02d}"
            for i in range(6)
        ]
    )
    + "\n"
)


def _import(owner: ApiClient, ws: str, content: str) -> str:
    file_id = owner.call(
        "POST",
        f"/workspaces/{ws}/files",
        files={"file": ("second.csv", content.encode(), "text/csv")},
        data={"source_type": "review"},
    ).json()["id"]
    mapping = {"text": "review", "customer_id": "user", "occurred_at": "date"}
    body = {"source_file_id": file_id, "source_type": "review", "column_mapping": mapping}
    r = owner.call("POST", f"/workspaces/{ws}/imports", json=body)
    assert r.status_code == 202, r.text
    return str(r.json()["resource_id"])


@pytest.fixture
def two_imports(
    analysed: dict[str, Any],  # noqa: F811
    worker_engine: Engine,
    api_settings: Settings,
) -> dict[str, Any]:
    """The 37 records plus a second import of 6 checkout records, analysed together."""
    second = _import(analysed["owner"], analysed["ws"], SECOND)
    _work(worker_engine, api_settings, FakeGateway())
    run_id = _run(analysed["owner"], analysed["ws"])
    _work(worker_engine, api_settings, FakeGateway())
    return {**analysed, "run_id": run_id, "second": second}


def test_each_import_scopes_insights_requests_and_priorities(two_imports: dict[str, Any]) -> None:
    run = two_imports
    scopes = _get(run, "/insights/imports").json()
    assert len(scopes) == 2
    by_id = {s["id"]: s for s in scopes}
    assert scopes[0]["id"] == run["second"]  # newest first
    assert by_id[run["second"]]["original_filename"] == "second.csv"
    full = _get(run, "/insights").json()
    assert sum(s["records"] for s in scopes) == full["records_analysed"] == 43
    first = next(s["id"] for s in scopes if s["id"] != run["second"])

    total_by_theme: dict[str, int] = {}
    for scope in scopes:
        one = _get(run, "/insights", import_id=scope["id"]).json()
        assert one["filters"]["import_id"] == scope["id"]
        assert one["records_analysed"] == scope["records"]
        assert sum(t["record_count"] for t in one["themes"]) + one["unassigned"] == scope["records"]
        for t in one["themes"]:
            total_by_theme[t["id"]] = total_by_theme.get(t["id"], 0) + t["record_count"]
            assert all(e["record_id"] for e in t["evidence"])
    # The two imports' counts add up to the whole run, theme by theme.
    assert total_by_theme == {t["id"]: t["record_count"] for t in full["themes"]}

    # The second file has no dark-mode lines, so no request group in its view.
    assert _get(run, "/requests", import_id=run["second"]).json()["items"] == []
    requests = _get(run, "/requests", import_id=first).json()["items"]
    assert [r["record_count"] for r in requests] == [12]

    ranked = _get(run, "/priorities", import_id=run["second"]).json()
    assert ranked["import_id"] == run["second"]
    assert ranked["items"] and all(i["kind"] == "theme" for i in ranked["items"])
    assert sum(i["record_count"] for i in ranked["items"]) <= 6
    assert [i["rank"] for i in ranked["items"]] == list(range(1, len(ranked["items"]) + 1))
    assert _get(run, "/priorities").json()["import_id"] is None


def test_an_import_filter_must_name_a_finished_feedback_import_here(
    run: dict[str, Any], browser: Browser
) -> None:
    unknown = str(uuid.uuid4())
    for path in ("/insights", "/themes", "/requests", "/priorities"):
        r = _get(run, path, import_id=unknown)
        assert r.status_code == 404, path
        assert r.json()["error"]["code"] == "not_found"
    assert _get(run, "/insights", import_id="not-a-uuid").status_code == 422

    # Another workspace's import is not visible here, and this one's is not visible there.
    other = browser()
    other.sign_up()
    ws = other.call("POST", "/workspaces", json={"name": "Other"}).json()["id"]
    (mine,) = _get(run, "/insights/imports").json()
    r = other.call("GET", f"/workspaces/{ws}/insights", params={"import_id": mine["id"]})
    assert r.status_code == 404
    assert other.call("GET", f"/workspaces/{ws}/insights/imports").json() == []
    r = other.call("GET", f"/workspaces/{run['ws']}/insights/imports")
    assert r.status_code in {403, 404}


def test_an_import_after_the_run_is_listed_with_no_records_yet(
    run: dict[str, Any], worker_engine: Engine, api_settings: Settings
) -> None:
    second = _import(run["owner"], run["ws"], SECOND)
    _work(worker_engine, api_settings, FakeGateway())
    scopes = {s["id"]: s["records"] for s in _get(run, "/insights/imports").json()}
    assert scopes[second] == 0
    empty = _get(run, "/insights", import_id=second).json()
    assert (empty["records_analysed"], empty["themes"], empty["requests"]) == (0, [], [])
    assert _get(run, "/priorities", import_id=second).json()["items"] == []
