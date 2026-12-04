"""Carry-over between analysis runs (IMP-54, proposed): a theme or request group of the new run
takes over the previous one's opportunity (effort and its history, roadmap placement, PRDs)
when they share at least half their records (Jaccard >= 0.5), best match first, one-to-one.
The API tests run on the real schema after fake-gateway runs (``test_themes.FEEDBACK``)."""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from sqlalchemy import Engine, text

from elucis.core.config import Settings
from elucis.modules.prioritisation.carry import Pair, match
from tests.fakes import FakeGateway
from tests.schema_seed import bind
from tests.test_themes import _run, _work, analysed  # noqa: F401 - shared fixture


def _ids(n: int) -> list[uuid.UUID]:
    return [uuid.UUID(int=i + 1) for i in range(n)]


A, B, C, X, Y = _ids(5)
R = _ids(20)  # records


# ---------------------------------------------------------------- rule
def test_a_group_that_kept_most_of_its_records_is_matched() -> None:
    old = {A: set(R[:10])}
    new = {X: set(R[1:11]), Y: set(R[11:15])}  # 9 shared of 11: 0.82
    assert match(old, new) == [Pair(A, X, pytest.approx(9 / 11))]


def test_no_match_below_half_the_records() -> None:
    old = {A: set(R[:10])}
    new = {X: set(R[6:12]), Y: set(R[12:20])}  # 4 shared of 12: 0.33
    assert match(old, new) == []
    assert match(old, {}) == []
    assert match({}, new) == []


def test_a_split_carries_to_the_best_half_only() -> None:
    old = {A: set(R[:10])}
    new = {X: set(R[:6]), Y: set(R[6:10])}  # 0.6 and 0.4
    assert match(old, new) == [Pair(A, X, pytest.approx(0.6))]
    # An even split is a tie at exactly 0.5: one side wins, chosen by ID, never both.
    even = match(old, {X: set(R[:5]), Y: set(R[5:10])})
    assert [(p.old, p.new) for p in even] == [(A, X)]


def test_matching_is_one_to_one_with_the_best_pair_first() -> None:
    # Two old groups merged into one new group: the closer one takes it, the other is unmatched.
    old = {A: set(R[:8]), B: set(R[8:10])}
    new = {X: set(R[:10])}
    assert match(old, new) == [Pair(A, X, pytest.approx(0.8))]
    # Each side used once even when several pairs pass the threshold.
    old = {A: set(R[:4]), B: set(R[4:8]), C: set(R[8:12])}
    new = {X: set(R[:4]), Y: set(R[4:8])}
    assert {(p.old, p.new) for p in match(old, new)} == {(A, X), (B, Y)}


# ---------------------------------------------------------------- runs
def _opportunities(owner_engine: Engine, ws: str) -> list[Any]:
    with owner_engine.begin() as conn:
        bind(conn, uuid.UUID(ws))
        return list(
            conn.execute(
                text(
                    "SELECT id, theme_id, request_id, carried_from_id, carried_into_run_id,"
                    " carry_overlap FROM opportunities ORDER BY created_at"
                )
            ).all()
        )


def _efforts(owner_engine: Engine, ws: str, opportunity_id: uuid.UUID) -> list[tuple[Any, bool]]:
    with owner_engine.begin() as conn:
        bind(conn, uuid.UUID(ws))
        return [
            (float(v), current)
            for v, current in conn.execute(
                text(
                    "SELECT value, is_current FROM score_inputs WHERE opportunity_id = :o"
                    " ORDER BY created_at"
                ),
                {"o": opportunity_id},
            ).all()
        ]


@pytest.fixture
def first(
    analysed: dict[str, Any],  # noqa: F811
    worker_engine: Engine,
    api_settings: Settings,
) -> dict[str, Any]:
    """One finished run; the top priority has an effort set twice and sits on a roadmap."""
    owner, ws = analysed["owner"], analysed["ws"]
    run_id = _run(owner, ws)
    _work(worker_engine, api_settings, FakeGateway())
    top = owner.call("GET", f"/workspaces/{ws}/priorities").json()["items"][0]
    for weeks in (3, 5):
        put = owner.call(
            "PUT",
            f"/workspaces/{ws}/priorities/{top['kind']}/{top['id']}/effort",
            json={"weeks": weeks},
        )
        assert put.status_code == 200, put.text
    roadmap = owner.call("POST", f"/workspaces/{ws}/roadmaps", json={}).json()
    return {**analysed, "run_id": run_id, "top": top, "roadmap": roadmap}


def _card(roadmap: dict[str, Any], source_id: str | None = None) -> tuple[str, dict[str, Any]]:
    for lane, items in roadmap["lanes"].items():
        for item in items:
            if source_id is None or item["source_id"] == source_id:
                return lane, item
    raise AssertionError("card not found")


@pytest.mark.db
def test_a_rebuilt_theme_takes_over_effort_history_and_roadmap_place(
    first: dict[str, Any], worker_engine: Engine, owner_engine: Engine, api_settings: Settings
) -> None:
    owner, ws, top = first["owner"], first["ws"], first["top"]
    lane, card = _card(first["roadmap"], top["id"])
    assert card["carried_over"] is False

    second = _run(owner, ws)  # same records, same fake answers: the same groups again
    _work(worker_engine, api_settings, FakeGateway())

    now = owner.call("GET", f"/workspaces/{ws}/priorities").json()
    same = next(i for i in now["items"] if i["title"] == top["title"])
    assert same["id"] != top["id"]  # a new group of the new run ...
    assert same["effort"]["value"] == 5 and same["effort"]["origin"] == "person"  # ... kept
    # Every item on the roadmap has an opportunity row, and each found its match.
    assert all(i["carried_over"] for i in now["items"])

    opp = next(o for o in _opportunities(owner_engine, ws) if str(o.id) == card["opportunity_id"])
    key = "theme_id" if top["kind"] == "theme" else "request_id"
    assert (str(getattr(opp, key)), str(opp.carried_from_id)) == (same["id"], top["id"])
    assert (str(opp.carried_into_run_id), opp.carry_overlap) == (second, 1.0)
    assert _efforts(owner_engine, ws, opp.id) == [(3.0, False), (5.0, True)]  # history kept

    roadmap = owner.call("GET", f"/workspaces/{ws}/roadmaps/{first['roadmap']['id']}").json()
    new_lane, new_card = _card(roadmap, same["id"])
    assert (new_lane, new_card["item_id"], new_card["position"]) == (
        lane,
        card["item_id"],
        card["position"],
    )
    assert new_card["in_current_run"] is True and new_card["carried_over"] is True
    assert new_card["score"] == same["score"] and new_card["effort_weeks"] == 5


@pytest.mark.db
def test_an_unmatched_item_keeps_its_history_and_shows_as_no_longer_present(
    first: dict[str, Any], worker_engine: Engine, owner_engine: Engine, api_settings: Settings
) -> None:
    owner, ws, top = first["owner"], first["ws"], first["top"]
    table, column = (
        ("theme_memberships", "theme_id")
        if top["kind"] == "theme"
        else ("request_memberships", "request_id")
    )
    with owner_engine.begin() as conn:  # the group's records are no longer shared with any
        bind(conn, uuid.UUID(ws))
        conn.execute(text(f"DELETE FROM {table} WHERE {column} = :g"), {"g": top["id"]})

    _run(owner, ws)
    _work(worker_engine, api_settings, FakeGateway())

    now = owner.call("GET", f"/workspaces/{ws}/priorities").json()["items"]
    again = next(i for i in now if i["title"] == top["title"])  # rebuilt, but shares nothing
    assert again["carried_over"] is False and again["effort"]["origin"] == "default"
    assert all(i["carried_over"] for i in now if i["title"] != top["title"])
    _, card = _card(first["roadmap"], top["id"])
    opp = next(o for o in _opportunities(owner_engine, ws) if str(o.id) == card["opportunity_id"])
    assert str(opp.theme_id or opp.request_id) == top["id"]  # still on the old group
    assert opp.carried_from_id is None
    assert _efforts(owner_engine, ws, opp.id) == [(3.0, False), (5.0, True)]

    roadmap = owner.call("GET", f"/workspaces/{ws}/roadmaps/{first['roadmap']['id']}").json()
    _, card = _card(roadmap, top["id"])
    assert card["in_current_run"] is False and card["carried_over"] is False
    assert card["effort_weeks"] == 5 and card["score"] is None
