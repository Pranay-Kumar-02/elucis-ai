"""What changed between two analysis runs (IMP-87, proposed): pairing, the significance rule
and the API. The API tests run on the real schema after fake-gateway runs
(``test_themes.FEEDBACK``)."""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from sqlalchemy import Engine

from elucis.core.config import Settings
from elucis.modules.insights.changes import direction, pairs_between, significant
from tests.fakes import FakeGateway
from tests.test_themes import _run, _work, analysed  # noqa: F401 - shared fixture

R = [uuid.UUID(int=i + 1) for i in range(40)]
A, B, C, X, Y, Z = (uuid.UUID(int=1000 + i) for i in range(6))


# ---------------------------------------------------------------- rules
def test_small_differences_are_run_to_run_variation() -> None:
    # Two full runs of the same records moved small request groups by 2-4 records, and made
    # or lost groups of up to 4.
    for before, after in ((4, 6), (6, 4), (8, 5), (3, 0), (4, 0), (0, 4), (709, 686)):
        assert not significant(before, after), (before, after)
        assert direction(before, after) == "steady"


def test_large_differences_are_growing_or_shrinking() -> None:
    assert significant(0, 6) and significant(5, 20) and significant(30, 10)
    assert direction(5, 20) == "growing"
    assert direction(30, 10) == "shrinking"
    # Significant but within 1.2x of a large group: not reported as growing.
    assert direction(1000, 1150) == "steady"


def test_groups_pair_by_shared_records_then_by_containment() -> None:
    old = {A: set(R[0:10]), B: set(R[10:14]), C: set(R[20:24])}
    # A kept its records (Jaccard 1); B grew past the Jaccard bar but holds all of B's
    # records (containment); C's records went nowhere: gone. Z is new.
    new = {X: set(R[0:10]), Y: set(R[10:14]) | set(R[30:40]), Z: set(R[24:26])}
    pairs = {(p.old, p.new): how for p, how in pairs_between(old, new)}
    assert pairs == {(A, X): "same", (B, Y): "contained"}


def test_a_split_pairs_with_the_larger_half_only() -> None:
    old = {A: set(R[0:10])}
    new = {X: set(R[0:6]), Y: set(R[6:10])}
    assert [(p.old, p.new, how) for p, how in pairs_between(old, new)] == [(A, X, "same")]


# ---------------------------------------------------------------- API
def _changes(b: Any, ws: str, **params: str) -> Any:
    query = "&".join(f"{k}={v}" for k, v in params.items())
    return b.call("GET", f"/workspaces/{ws}/insights/changes" + (f"?{query}" if query else ""))


@pytest.mark.db
def test_nothing_to_compare_before_two_runs(
    analysed: dict[str, Any],  # noqa: F811
    worker_engine: Engine,
    api_settings: Settings,
) -> None:
    owner, ws = analysed["owner"], analysed["ws"]
    empty = _changes(owner, ws)
    assert empty.status_code == 200, empty.text
    assert empty.json() == {"run": None, "previous": None, "themes": [], "requests": []}

    run_id = _run(owner, ws)
    _work(worker_engine, api_settings, FakeGateway())
    one = _changes(owner, ws).json()
    assert one["run"]["id"] == run_id and one["previous"] is None
    assert one["themes"] == [] and one["requests"] == []


@pytest.mark.db
def test_the_same_records_again_change_nothing_and_viewers_can_read_it(
    analysed: dict[str, Any],  # noqa: F811
    worker_engine: Engine,
    api_settings: Settings,
    browser: Any,
) -> None:
    owner, ws = analysed["owner"], analysed["ws"]
    first = _run(owner, ws)
    _work(worker_engine, api_settings, FakeGateway())
    second = _run(owner, ws)
    _work(worker_engine, api_settings, FakeGateway())

    viewer, outsider = browser(), browser()
    email = viewer.sign_up()
    outsider.sign_up()
    assert owner.call("POST", f"/workspaces/{ws}/members", json={"email": email}).status_code == 201

    out = _changes(viewer, ws)
    assert out.status_code == 200, out.text
    data = out.json()
    assert (data["run"]["id"], data["previous"]["id"]) == (second, first)
    assert data["themes"] and data["requests"]
    for item in data["themes"] + data["requests"]:
        assert item["status"] == "steady" and item["significant"] is False
        assert item["matched_by"] == "same"
        assert item["records"] == item["previous_records"] > 0
        assert item["id"] != item["previous_id"]  # each run builds its own groups

    themes = owner.call("GET", f"/workspaces/{ws}/themes").json()["items"]
    shown = {t["id"]: t["record_count"] for t in themes}
    assert {i["id"]: i["records"] for i in data["themes"]} == shown  # the Insights figures

    # Explicit runs give the same answer, the other way round swaps them.
    back = _changes(owner, ws, run_id=first, against=second).json()
    assert (back["run"]["id"], back["previous"]["id"]) == (first, second)

    assert _changes(outsider, ws).status_code in (403, 404)
    assert _changes(owner, ws, against=str(uuid.uuid4())).status_code == 404
    assert _changes(owner, ws, run_id=str(uuid.uuid4())).status_code == 404
