"""Approval of PRDs, reports and roadmaps (FR-DOC-08, SEC-13, AC-DOC-05): who may decide, on
which exact version, with every flagged claim acknowledged, and what a later change does to an
approval."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from sqlalchemy import Engine

from elucis.core.config import Settings
from elucis.db.locks import Scope
from tests.conftest import ApiClient
from tests.fakes import FakeGateway
from tests.test_multi_user import _effort, at_once, team, waits_then_finishes  # noqa: F401
from tests.test_prd import _work_all
from tests.test_themes import _rows, analysed  # noqa: F401 - shared fixture

Browser = Callable[[], ApiClient]
pytestmark = pytest.mark.db


@pytest.fixture
def prd(
    team: dict[str, Any],  # noqa: F811
    worker_engine: Engine,
    api_settings: Settings,
) -> dict[str, Any]:
    """A finished PRD with user stories, without flags."""
    item = team["items"][0]
    path = f"/workspaces/{team['ws']}/priorities/{item['kind']}/{item['id']}/prd?stories=true"
    started = team["owner"].call("POST", path)
    assert started.status_code == 202, started.text
    _work_all(worker_engine, api_settings, FakeGateway())
    return {**team, "path": f"/workspaces/{team['ws']}/documents/{started.json()['resource_id']}"}


@pytest.fixture
def report(
    team: dict[str, Any],  # noqa: F811
    worker_engine: Engine,
    api_settings: Settings,
) -> dict[str, Any]:
    """A finished executive summary, without flags."""
    started = team["owner"].call("POST", f"/workspaces/{team['ws']}/reports")
    assert started.status_code == 202, started.text
    _work_all(worker_engine, api_settings, FakeGateway())
    return {**team, "path": f"/workspaces/{team['ws']}/reports/{started.json()['resource_id']}"}


@pytest.fixture
def plan(team: dict[str, Any]) -> dict[str, Any]:  # noqa: F811
    roadmap = team["owner"].call("POST", f"/workspaces/{team['ws']}/roadmaps", json={}).json()
    return {**team, "path": f"/workspaces/{team['ws']}/roadmaps/{roadmap['id']}"}


def _get(run: dict[str, Any]) -> dict[str, Any]:
    r = run["owner"].call("GET", run["path"])
    assert r.status_code == 200, r.text
    return dict(r.json())


def _approve(
    run: dict[str, Any], who: ApiClient | None = None, ack: list[str] | None = None
) -> Any:
    seen = _get(run)
    body: dict[str, Any] = {"version": seen.get("current_version", seen.get("version"))}
    if ack is not None:
        body["acknowledged_claim_ids"] = ack
    return (who or run["owner"]).call("POST", f"{run['path']}/approve", json=body)


def _send_back(run: dict[str, Any], reason: str, who: ApiClient | None = None) -> Any:
    seen = _get(run)
    body = {"version": seen.get("current_version", seen.get("version")), "reason": reason}
    return (who or run["owner"]).call("POST", f"{run['path']}/send-back", json=body)


def _edit(run: dict[str, Any], extra: str = "") -> dict[str, Any]:
    doc = _get(run)
    sections = [{"key": s["key"], "markdown": s["markdown"]} for s in doc["sections"]]
    sections[1]["markdown"] += extra
    body = {"base_version": doc["current_version"], "title": doc["title"], "sections": sections}
    r = run["owner"].call("PATCH", run["path"], json=body)
    assert r.status_code == 200, r.text
    return dict(r.json())


def _code(r: Any) -> tuple[int, str]:
    return r.status_code, r.json()["error"]["code"]


def _viewer(run: dict[str, Any], browser: Browser) -> ApiClient:
    b = browser()
    email = b.sign_up()
    r = run["owner"].call("POST", f"/workspaces/{run['ws']}/members", json={"email": email})
    assert r.status_code == 201, r.text
    return b


# ---------------------------------------------------------------- PRDs
def test_an_editor_approves_a_prd_with_its_stories_and_the_decision_is_kept(
    prd: dict[str, Any], owner_engine: Engine
) -> None:
    before = _get(prd)
    assert before["status"] == "draft" and before["decisions"] == [] and before["stories"]
    r = _approve(prd, prd["editors"][0])
    assert r.status_code == 200, r.text
    doc = r.json()
    assert doc["status"] == "approved" and doc["stories"] == before["stories"]
    (decision,) = doc["decisions"]
    assert (decision["decision"], decision["version"]) == ("approved", before["current_version"])
    assert decision["by"] and decision["at"] and decision["reason"] is None
    assert doc["last_decision"] == decision
    listed = prd["owner"].call("GET", f"/workspaces/{prd['ws']}/documents").json()["items"]
    assert (listed[0]["status"], listed[0]["last_decision"]) == ("approved", decision)

    rows = _rows(
        owner_engine,
        prd["ws"],
        "SELECT subject_kind, subject_version, decision, octet_length(payload_hash) FROM approvals",
    )
    assert [tuple(x) for x in rows] == [("document", before["current_version"], "approved", 32)]
    audit = _rows(
        owner_engine,
        prd["ws"],
        "SELECT details, actor_user_id IS NOT NULL FROM audit_logs"
        " WHERE action = 'document.approved'",
    )
    assert [tuple(x) for x in audit] == [
        ({"version": before["current_version"], "decision": "approved"}, True)
    ]


def test_sending_a_prd_back_needs_a_reason_and_a_new_version_before_the_next_decision(
    prd: dict[str, Any], owner_engine: Engine
) -> None:
    assert _send_back(prd, "   ").status_code == 422
    assert _get(prd)["decisions"] == []
    r = _send_back(prd, " The goals need a target. ")
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "draft"
    last = r.json()["last_decision"]
    assert (last["decision"], last["reason"]) == ("sent_back", "The goals need a target.")
    assert _code(_approve(prd)) == (409, "already_decided")
    audit = _rows(
        owner_engine, prd["ws"], "SELECT details FROM audit_logs WHERE action LIKE '%sent_back'"
    )
    assert [set(a[0]) for a in audit] == [{"version", "decision"}]  # the reason is not copied

    assert _edit(prd)["last_decision"] is None  # the new version has no decision yet
    assert _approve(prd).status_code == 200
    assert [d["decision"] for d in _get(prd)["decisions"]] == ["approved", "sent_back"]


def test_each_flagged_claim_must_be_acknowledged(prd: dict[str, Any], owner_engine: Engine) -> None:
    # Two identical lines give two flags, each with its own ID.
    doc = _edit(prd, "\n- Nobody said this.\n- Nobody said this.")
    ids = [i["id"] for i in doc["issues_list"]]
    assert len(set(ids)) == 2
    assert _code(_approve(prd)) == (422, "unacknowledged_claims")
    assert _code(_approve(prd, ack=ids[:1])) == (422, "unacknowledged_claims")
    assert _code(_approve(prd, ack=[ids[0], ids[0]])) == (422, "unacknowledged_claims")
    assert _get(prd)["status"] == "draft"

    r = _approve(prd, ack=ids)
    assert r.status_code == 200, r.text
    assert r.json()["last_decision"]["acknowledged"] == 2
    assert len(r.json()["issues_list"]) == 2  # the markings stay visible (SEC-13)
    stored = _rows(owner_engine, prd["ws"], "SELECT acknowledged_claim_ids FROM approvals")
    assert {str(i) for i in stored[0][0]} == set(ids)


def test_editing_an_approved_prd_makes_a_new_draft_and_keeps_the_approval(
    prd: dict[str, Any],
) -> None:
    approved = _approve(prd).json()
    edited = _edit(prd)
    assert edited["status"] == "draft"
    assert edited["current_version"] == approved["current_version"] + 1
    assert edited["last_decision"] is None
    assert edited["decisions"] == approved["decisions"]


def test_a_prd_is_not_approved_while_its_stories_are_being_written(prd: dict[str, Any]) -> None:
    assert prd["owner"].call("POST", f"{prd['path']}/stories").status_code == 202
    assert _code(_approve(prd)) == (409, "generation_in_progress")


def test_the_prd_export_shows_the_status_approver_and_date(prd: dict[str, Any]) -> None:
    def export() -> str:
        r = prd["owner"].call("GET", f"{prd['path']}/export")
        assert r.status_code == 200, r.text
        return str(r.text)

    assert "**Status:** Draft, version" in export()
    decision = _approve(prd).json()["last_decision"]
    approved = export()
    assert (
        f"**Status:** Approved, version {decision['version']}, "
        f"by {decision['by']} on {decision['at'][:10]}" in approved
    )
    assert "> Draft" not in approved


# ---------------------------------------------------------------- reports
def test_a_report_is_approved_and_its_export_says_by_whom(report: dict[str, Any]) -> None:
    owner = report["owner"]
    export = f"{report['path']}/export"
    assert "**Status:** Draft, version 1" in owner.call("GET", export).text
    r = _approve(report, report["editors"][0])
    assert r.status_code == 200, r.text
    decision = r.json()["last_decision"]
    assert (r.json()["status"], decision["decision"]) == ("approved", "approved")
    assert r.json()["decisions"] == [decision]
    listed = owner.call("GET", f"/workspaces/{report['ws']}/reports").json()["items"]
    assert (listed[0]["status"], listed[0]["last_decision"]) == ("approved", decision)
    text = owner.call("GET", export).text
    assert f"**Status:** Approved, version 1, by {decision['by']} on {decision['at'][:10]}" in text
    assert _code(_approve(report)) == (409, "already_decided")


def test_a_report_is_sent_back_with_a_reason(report: dict[str, Any]) -> None:
    assert _send_back(report, " ").status_code == 422
    r = _send_back(report, "Name the risks.")
    assert r.status_code == 200, r.text
    assert (r.json()["status"], r.json()["last_decision"]["reason"]) == ("draft", "Name the risks.")
    # A report has one version: the next decision is about a newly written report.
    assert _code(_approve(report)) == (409, "already_decided")


def test_flagged_claims_in_a_report_must_be_acknowledged(
    report: dict[str, Any], owner_engine: Engine
) -> None:
    flag = '[{"section": "summary", "kind": "uncited_statement", "detail": "Nobody said this."}]'
    with owner_engine.begin() as conn:
        conn.exec_driver_sql("SELECT set_config('app.workspace_id', %s, true)", (report["ws"],))
        conn.exec_driver_sql(
            "UPDATE document_versions SET content = jsonb_set(content, '{issues}', %s::jsonb)",
            (flag,),
        )
    ids = [i["id"] for i in _get(report)["issues_list"]]
    assert _code(_approve(report)) == (422, "unacknowledged_claims")
    r = _approve(report, ack=ids)
    assert r.status_code == 200, r.text
    assert r.json()["last_decision"]["acknowledged"] == 1


def test_an_unfinished_report_cannot_be_decided_on(team: dict[str, Any]) -> None:  # noqa: F811
    started = team["owner"].call("POST", f"/workspaces/{team['ws']}/reports").json()
    path = f"/workspaces/{team['ws']}/reports/{started['resource_id']}"
    r = team["owner"].call("POST", f"{path}/approve", json={"version": 1})
    assert _code(r) == (409, "not_finished")


# ---------------------------------------------------------------- roadmaps
def test_a_roadmap_is_approved_and_any_later_change_returns_it_to_draft(
    plan: dict[str, Any], owner_engine: Engine
) -> None:
    owner, ws = plan["owner"], plan["ws"]
    r = _approve(plan, plan["editors"][0])
    assert r.status_code == 200, r.text
    assert (r.json()["status"], r.json()["last_decision"]["decision"]) == ("approved", "approved")
    assert _code(_approve(plan)) == (409, "already_decided")

    item = r.json()["lanes"]["now"][0]
    move = f"{plan['path']}/items/{item['item_id']}"
    moved = owner.call("PATCH", move, json={"lane": "later", "position": 0}).json()
    assert (moved["status"], moved["last_decision"]) == ("draft", None)
    assert [d["decision"] for d in moved["decisions"]] == ["approved"]
    # Moving it back is a change too: the old approval does not come back by itself.
    back = owner.call("PATCH", move, json={"lane": "now", "position": 0}).json()
    assert back["status"] == "draft"

    assert _approve(plan).status_code == 200
    source = next(i for i in plan["items"] if i["id"] == item["source_id"])
    assert _effort(owner, ws, source, 5).status_code == 200
    assert _get(plan)["status"] == "draft"

    hashes = _rows(owner_engine, ws, "SELECT payload_hash FROM approvals")
    assert len(hashes) == 2 and all(len(h[0]) == 32 for h in hashes)
    audit = _rows(
        owner_engine, ws, "SELECT details FROM audit_logs WHERE action = 'roadmap.approved'"
    )
    assert len(audit) == 2 and all(len(a[0]["version"]) == 64 for a in audit)


def test_a_changed_accepted_milestone_returns_the_roadmap_to_draft(
    plan: dict[str, Any], owner_engine: Engine
) -> None:
    roadmap = _get(plan)
    item = roadmap["lanes"]["now"][0]["item_id"]
    with owner_engine.begin() as conn:
        conn.exec_driver_sql("SELECT set_config('app.workspace_id', %s, true)", (plan["ws"],))
        milestone = conn.exec_driver_sql(
            "INSERT INTO roadmap_milestones (workspace_id, roadmap_id, position, lane, item_ids,"
            " title, content, evidence_pack, prompt_versions)"
            " VALUES (%s, %s, 0, 'now', ARRAY[%s]::uuid[], 'First release', '{}', '{}', '{}')"
            " RETURNING id",
            (plan["ws"], roadmap["id"], item),
        ).scalar_one()
    path = f"{plan['path']}/milestones/{milestone}"

    assert _approve(plan).status_code == 200
    # A suggestion is not part of the plan until someone accepts it.
    assert plan["owner"].call("PATCH", path, json={"title": "Release A"}).status_code == 200
    assert _get(plan)["status"] == "approved"
    assert plan["owner"].call("PATCH", path, json={"status": "accepted"}).status_code == 200
    assert _get(plan)["status"] == "draft"
    assert _approve(plan).status_code == 200
    assert plan["owner"].call("PATCH", path, json={"title": "Release B"}).status_code == 200
    assert _get(plan)["status"] == "draft"


def test_sending_a_roadmap_back_needs_a_reason(plan: dict[str, Any]) -> None:
    assert _send_back(plan, "").status_code == 422
    r = _send_back(plan, "Now is too full.")
    assert r.status_code == 200, r.text
    last = r.json()["last_decision"]
    assert (r.json()["status"], last["decision"], last["reason"]) == (
        "draft",
        "sent_back",
        "Now is too full.",
    )


# ---------------------------------------------------------------- all three
@pytest.mark.parametrize("subject", ["prd", "report", "plan"])
def test_viewers_see_the_decision_but_cannot_decide_and_other_workspaces_see_nothing(
    subject: str, request: pytest.FixtureRequest, browser: Browser
) -> None:
    run = request.getfixturevalue(subject)
    viewer = _viewer(run, browser)
    assert _approve(run, viewer).status_code == 403
    assert _send_back(run, "No.", viewer).status_code == 403
    assert _get(run)["decisions"] == []
    assert _approve(run).status_code == 200
    seen = viewer.call("GET", run["path"]).json()
    assert (seen["status"], seen["last_decision"]["decision"]) == ("approved", "approved")

    other = browser()
    other.sign_up()
    own = other.call("POST", "/workspaces", json={"name": "Elsewhere"}).json()["id"]
    version = seen.get("current_version", seen.get("version"))
    for path in (run["path"], run["path"].replace(run["ws"], own)):
        assert other.call("GET", path).status_code == 404
        for action, body in (("approve", {}), ("send-back", {"reason": "No."})):
            r = other.call("POST", f"{path}/{action}", json={"version": version, **body})
            assert r.status_code == 404, r.text
    assert len(_get(run)["decisions"]) == 1


@pytest.mark.parametrize("subject", ["prd", "report", "plan"])
def test_two_people_deciding_at_once_leave_one_decision(
    subject: str, request: pytest.FixtureRequest
) -> None:
    run = request.getfixturevalue(subject)
    seen = _get(run)
    version = seen.get("current_version", seen.get("version"))
    first, second, third = run["editors"]
    post = f"{run['path']}/"
    assert at_once(
        [
            lambda: first.call("POST", f"{post}approve", json={"version": version}),
            lambda: second.call("POST", f"{post}approve", json={"version": version}),
            lambda: third.call(
                "POST", f"{post}send-back", json={"version": version, "reason": "Not yet."}
            ),
        ]
    ) == [200, 409, 409]
    assert len(_get(run)["decisions"]) == 1


def test_a_stale_version_is_refused(prd: dict[str, Any]) -> None:
    old = _get(prd)["current_version"]
    _edit(prd)
    r = prd["owner"].call("POST", f"{prd['path']}/approve", json={"version": old})
    assert _code(r) == (409, "version_conflict")


def test_a_roadmap_changed_since_it_was_opened_is_not_approved(plan: dict[str, Any]) -> None:
    seen = _get(plan)
    source = next(i for i in plan["items"] if i["id"] == seen["lanes"]["now"][0]["source_id"])
    assert _effort(plan["editors"][0], plan["ws"], source, 7).status_code == 200
    r = plan["owner"].call("POST", f"{plan['path']}/approve", json={"version": seen["version"]})
    assert _code(r) == (409, "version_conflict")


def test_a_decision_waits_for_an_edit_being_saved(prd: dict[str, Any], api_engine: Engine) -> None:
    doc = _get(prd)
    r = waits_then_finishes(
        api_engine, Scope.DOCUMENTS, doc["id"],
        lambda: prd["editors"][0].call(
            "POST", f"{prd['path']}/approve", json={"version": doc["current_version"]}
        ),
    )  # fmt: skip
    assert r.status_code == 200, r.text
