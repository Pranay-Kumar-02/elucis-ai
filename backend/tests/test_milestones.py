"""Milestone suggestions (IMP-75, proposed): grouped releases on a roadmap with a cited goal.

The grouping rule is tested without a database; the API tests run the ``suggest_milestones``
job with the fake gateway on the real schema (``test_themes.FEEDBACK``)."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from functools import partial
from typing import Any

import pytest
from sqlalchemy import Engine

from elucis.ai.prompts import Cp11Out
from elucis.core.config import Settings
from elucis.modules.analysis.orchestrator import run_analysis
from elucis.modules.analysis.tasks import OutputRuleError
from elucis.modules.imports.pipeline import run_ingest
from elucis.modules.roadmap.milestones import (
    Node,
    check_output,
    check_text,
    group,
    run_suggest_milestones,
    supported,
)
from elucis.workers.runtime import Worker
from tests.conftest import ApiClient
from tests.fakes import FakeGateway
from tests.schema_seed import release_queued
from tests.test_themes import _rows, _run, _work, analysed  # noqa: F401 - shared fixture

Browser = Callable[[], ApiClient]
R = [uuid.uuid4() for _ in range(20)]  # record IDs


def _node(n: int, lane: str, *, records: range = range(0), rank: int | None = None,
          effort: float = 2.0, metrics: frozenset[str] = frozenset()) -> Node:  # fmt: skip
    return Node(
        item_id=uuid.UUID(int=n), lane=lane, position=n, title=f"Item {n}",
        rank=rank or n, effort=effort, records=frozenset(R[i] for i in records), metrics=metrics,
    )  # fmt: skip


def _ids(groups: list[Any]) -> list[tuple[str, list[int]]]:
    return [(g.lane, [i.int for i in g.item_ids]) for g in groups]


# ---------------------------------------------------------------- grouping
def test_items_sharing_records_form_one_milestone_and_the_rest_group_by_priority() -> None:
    nodes = [
        _node(1, "now", records=range(10)),
        _node(2, "now", records=range(20)),
        _node(3, "now", records=range(5, 10)),  # 5 shared with item 1 and with item 2
        _node(4, "next"),
        _node(5, "next"),
    ]
    groups = group(nodes, [], capacity=6)
    assert _ids(groups) == [("now", [1, 2, 3]), ("next", [4, 5])]
    assert {r["kind"] for r in groups[0].reasons} == {"shared_records"}
    assert "share 10 customer records" in groups[0].reasons[0]["text"]
    assert (
        groups[1].reasons[0]["kind"] == "priority" and "ranks 4, 5" in groups[1].reasons[0]["text"]
    )


def test_a_single_shared_record_or_a_tiny_share_does_not_link_items() -> None:
    nodes = [_node(1, "now", records=range(1)), _node(2, "now", records=range(1))]
    assert _ids(group(nodes, [], capacity=2)) == [("now", [1]), ("now", [2])]  # capacity splits
    big = [_node(1, "now", records=range(20)), _node(2, "now", records=range(2))]
    assert _ids(group(big, [], capacity=6))[0] == ("now", [1, 2])  # 2 of 2 is enough
    wide = [_node(1, "later", records=range(0, 20)), _node(2, "later", records=range(18, 20))]
    assert group(wide, [], capacity=6)[0].reasons[0]["kind"] == "shared_records"


def test_dependencies_and_shared_metrics_link_items_and_later_dependencies_are_risks() -> None:
    m = frozenset({"Checkout success (web)"})
    nodes = [
        _node(1, "now"), _node(2, "now"), _node(3, "now", metrics=m), _node(4, "now", metrics=m),
        _node(5, "next"),
    ]  # fmt: skip
    deps = [(uuid.UUID(int=1), uuid.UUID(int=2)), (uuid.UUID(int=1), uuid.UUID(int=5))]
    groups = group(nodes, deps, capacity=6)
    assert _ids(groups) == [("now", [1, 2]), ("now", [3, 4]), ("next", [5])]
    kinds = [[r["kind"] for r in g.reasons] for g in groups]
    assert kinds == [["dependency", "risk"], ["shared_metric"], ["priority"]]
    assert "planned for Next" in groups[0].reasons[1]["text"]


def test_priority_groups_follow_rank_order_and_the_lane_capacity() -> None:
    nodes = [_node(n, "later", effort=e) for n, e in ((1, 4), (2, 3), (3, 2), (4, 9))]
    assert _ids(group(nodes, [], capacity=6)) == [
        ("later", [1]), ("later", [2, 3]), ("later", [4]),
    ]  # fmt: skip


# ---------------------------------------------------------------- text rules
def _out(cite: list[str], text: str = "Customers finish checkout.") -> Cp11Out:
    claim = {"text": text, "evidence": cite}
    return Cp11Out.model_validate(
        {"title": "Reliable checkout", "goal": [claim], "rationale": [claim]}
    )


def test_only_given_citations_and_known_numbers_pass() -> None:
    check_output(_out(["E1"], "About 120 customers report it."), codes=frozenset({"E1"}),
                 allowed=frozenset({"120"}))  # fmt: skip
    for out, problem in (
        (_out(["E9"]), "not given"),
        (_out([]), "cites no record"),
        (_out(["E1"], "Fixes 40% of failures."), "numbers not among the facts"),
    ):
        with pytest.raises(OutputRuleError, match=problem):
            check_output(out, codes=frozenset({"E1"}), allowed=frozenset({"120"}))


def test_a_statement_its_cited_records_do_not_support_is_refused() -> None:
    """#67: a real, cited record can still say nothing about the statement. On Evaluation a
    privacy goal cited only verification-code records; "log in" against "login" must pass."""
    texts = {
        "E1": "cannot access line, tried logging but not receive verification codes",
        "E2": "why cannot login account?! can not logging into account",
    }
    codes = frozenset(texts)

    def check(text: str, cite: str) -> None:
        check_output(_out([cite], text), codes=codes, allowed=frozenset(), texts=texts)

    check("Customers can log in without errors after updates", "E2")
    check("Customers receive verification codes when logging in", "E1")
    with pytest.raises(OutputRuleError, match="Customers can control data sharing") as err:
        check("Customers can control data sharing with third parties", "E1")
    assert "['E1']" in str(err.value)  # the retry names the statement and its records
    with pytest.raises(OutputRuleError, match="not about what its records"):
        check(
            "The data privacy features are requested by the same customers who report login "
            "issues, showing a connection between user frustration and privacy concerns",
            "E1",
        )
    assert supported("Anything at all.", []) is False
    assert supported("It is so.", []) is True  # no content word to compare


def test_stored_text_flags_unknown_markers_and_uncited_statements() -> None:
    issues = check_text(
        "- Customers finish checkout. [E1]\n- Nobody said this.", "- Odd [E7]", ["E1"]
    )
    assert [(i.section, i.kind) for i in issues] == [
        ("goal", "uncited_statement"), ("rationale", "unknown_citation"),
        ("rationale", "uncited_statement"),
    ]  # fmt: skip


# ---------------------------------------------------------------- API and job
def _work_all(engine: Engine, settings: Settings, gateway: FakeGateway) -> None:
    worker = Worker(
        engine,
        {
            "ingest": partial(run_ingest, settings=settings),
            "analysis": partial(
                run_analysis, settings=settings, gateway_factory=lambda _s: gateway
            ),
            "suggest_milestones": partial(
                run_suggest_milestones, settings=settings, gateway_factory=lambda _s: gateway
            ),
        },
        worker_id="w-milestones",
    )
    release_queued(engine)
    while worker.run_once():
        pass


@pytest.fixture
def roadmap(
    analysed: dict[str, Any],  # noqa: F811
    worker_engine: Engine,
    api_settings: Settings,
) -> dict[str, Any]:
    _run(analysed["owner"], analysed["ws"])
    _work(worker_engine, api_settings, FakeGateway())
    made = analysed["owner"].call("POST", f"/workspaces/{analysed['ws']}/roadmaps", json={})
    assert made.status_code == 201, made.text
    path = f"/workspaces/{analysed['ws']}/roadmaps/{made.json()['id']}/milestones"
    return {**analysed, "roadmap": made.json(), "path": path}


@pytest.mark.db
def test_milestones_are_suggested_with_checked_citations_then_accepted_edited_dismissed(
    roadmap: dict[str, Any], worker_engine: Engine, api_settings: Settings, owner_engine: Engine
) -> None:
    owner, path, ws = roadmap["owner"], roadmap["path"], roadmap["ws"]
    assert owner.call("GET", path).json() == {
        "roadmap_id": roadmap["roadmap"]["id"], "generating": False, "last_run": None,
        "milestones": [],
    }  # fmt: skip
    started = owner.call("POST", path)
    assert started.status_code == 202, started.text
    assert owner.call("POST", path).status_code == 409  # one run at a time
    assert owner.call("GET", path).json()["generating"] is True

    _work_all(worker_engine, api_settings, FakeGateway())
    listed = owner.call("GET", path).json()
    assert listed["generating"] is False and listed["last_run"] == "succeeded"
    milestones = listed["milestones"]
    on_roadmap = {i["item_id"] for items in roadmap["roadmap"]["lanes"].values() for i in items}
    grouped = [i["item_id"] for m in milestones for i in m["items"]]
    assert sorted(grouped) == sorted(on_roadmap)  # every item once
    first = milestones[0]
    assert first["status"] == "suggested" and first["written"] is True
    assert first["title"] == "Reliable everyday use" and first["issues"] == []
    assert first["prompt_version"] == "1.3.0" and first["facts"][0].startswith("Lane: ")
    codes = {e["code"] for e in first["evidence"]}
    assert codes and set(__import__("re").findall(r"\[(E\d+)\]", first["goal"])) <= codes
    assert all("@" not in e["text"] for e in first["evidence"])  # masked text only
    assert first["effort_weeks"] == sum(i["effort_weeks"] for i in first["items"])
    assert all(i["lane"] == first["lane"] for i in first["items"])

    mpath = f"{path}/{first['id']}"
    edited = owner.call("PATCH", mpath, json={"title": "Checkout first", "goal": "- Faster. [E42]"})
    assert edited.status_code == 200, edited.text
    assert edited.json()["edited"] is True and edited.json()["title"] == "Checkout first"
    assert [i["kind"] for i in edited.json()["issues"]] == ["unknown_citation", "uncited_statement"]
    accepted = owner.call("PATCH", mpath, json={"status": "accepted"}).json()
    assert accepted["status"] == "accepted" and accepted["decided_at"]
    bad = owner.call("PATCH", mpath, json={"item_ids": [str(uuid.uuid4())]})
    assert (bad.status_code, bad.json()["error"]["code"]) == (422, "unknown_roadmap_item")
    actions = _rows(owner_engine, ws, "SELECT action FROM audit_logs WHERE action LIKE 'milestone%'"
                    " ORDER BY created_at")  # fmt: skip
    assert [a[0] for a in actions] == [
        "milestones.suggestion_started", "milestone.edited", "milestone.accepted",
    ]  # fmt: skip

    # A new run keeps the accepted milestone, leaves its items out and replaces the rest.
    others = [m for m in milestones if m["id"] != first["id"]]
    if not others:
        return
    owner.call("POST", path)
    _work_all(worker_engine, api_settings, FakeGateway())
    again = owner.call("GET", path).json()["milestones"]
    assert [m["id"] for m in again if m["status"] == "accepted"] == [first["id"]]
    assert not {o["id"] for o in others} & {m["id"] for m in again}
    first_items = {i["item_id"] for i in accepted["items"]}
    assert all(not first_items & {i["item_id"] for i in m["items"]} for m in again[1:])
    stale = owner.call("PATCH", f"{path}/{others[0]['id']}", json={"status": "dismissed"})
    assert (stale.status_code, stale.json()["error"]["code"]) == (409, "milestone_superseded")


@pytest.mark.db
@pytest.mark.parametrize("fault", ["bad_cp11", "unsupported_cp11"])
def test_text_that_keeps_breaking_the_rules_is_not_shown_and_the_grouping_stays(
    roadmap: dict[str, Any],
    worker_engine: Engine,
    api_settings: Settings,
    owner_engine: Engine,
    fault: str,
) -> None:
    owner, path = roadmap["owner"], roadmap["path"]
    owner.call("POST", path)
    _work_all(worker_engine, api_settings, FakeGateway(**{fault: True}))
    listed = owner.call("GET", path).json()
    assert listed["last_run"] == "succeeded_with_errors"
    first = listed["milestones"][0]
    assert first["written"] is False and first["goal"] == "" and first["rationale"] == ""
    assert first["title"].startswith(("Now: ", "Next: ", "Later: ")) and first["reasons"]
    calls = _rows(owner_engine, roadmap["ws"],
                  "SELECT outcome FROM llm_call_records WHERE call_id = 'CP-11'")  # fmt: skip
    assert {c[0] for c in calls} == {"invalid_output"}


@pytest.mark.db
def test_milestones_need_an_editor_and_stay_in_their_workspace(
    roadmap: dict[str, Any], browser: Browser, worker_engine: Engine, api_settings: Settings
) -> None:
    owner, path, ws = roadmap["owner"], roadmap["path"], roadmap["ws"]
    owner.call("POST", path)
    _work_all(worker_engine, api_settings, FakeGateway())
    mid = owner.call("GET", path).json()["milestones"][0]["id"]
    viewer = browser()
    email = viewer.sign_up()
    assert owner.call("POST", f"/workspaces/{ws}/members", json={"email": email}).status_code == 201
    assert viewer.call("GET", path).status_code == 200
    assert viewer.call("POST", path).status_code == 403
    assert viewer.call("PATCH", f"{path}/{mid}", json={"status": "accepted"}).status_code == 403

    stranger = browser()
    stranger.sign_up()
    other = stranger.call("POST", "/workspaces", json={"name": "Other"}).json()["id"]
    foreign = path.replace(ws, other)
    assert stranger.call("GET", foreign).status_code == 404
    assert (
        stranger.call("PATCH", f"{foreign}/{mid}", json={"status": "dismissed"}).status_code == 404
    )
