"""Several people at once on one workspace (QA of v0.3.0, several users).

Each check-then-write route takes a transaction advisory lock (``db/locks.py``) before its check.
The deterministic tests hold that lock from another session and show the request waits for it,
then finishes once the lock is released. The "at once" tests send requests together from
separate signed-in browsers and check the outcome: one winner, clear 409s, never a 500.
"""

from __future__ import annotations

import threading
import uuid
from collections.abc import Callable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager
from typing import Any

import pytest
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from elucis.core.config import Settings
from elucis.db.locks import Scope, lock
from tests.conftest import ApiClient
from tests.fakes import FakeGateway
from tests.test_prd import _work_all
from tests.test_themes import _rows, _run, _work, analysed  # noqa: F401 - shared fixture

Browser = Callable[[], ApiClient]
WAIT = 0.8  # seconds a blocked request must still be waiting


@pytest.fixture
def team(
    analysed: dict[str, Any],  # noqa: F811
    browser: Browser,
    worker_engine: Engine,
    api_settings: Settings,
) -> dict[str, Any]:
    """An analysed workspace with its Owner and three Editors, each in their own browser."""
    owner, ws = analysed["owner"], analysed["ws"]
    editors = []
    for _ in range(3):
        b = browser()
        email = b.sign_up()
        r = owner.call("POST", f"/workspaces/{ws}/members", json={"email": email, "role": "editor"})
        assert r.status_code == 201, r.text
        editors.append(b)
    _run(owner, ws)
    _work(worker_engine, api_settings, FakeGateway())
    items = owner.call("GET", f"/workspaces/{ws}/priorities").json()["items"]
    return {**analysed, "editors": editors, "items": items}


@contextmanager
def held(engine: Engine, scope: Scope, key: str) -> Iterator[None]:
    """Hold the lock another request would take, until the block ends."""
    with engine.connect() as conn:
        tx = conn.begin()
        with Session(bind=conn) as db:
            lock(db, scope, uuid.UUID(key))
            try:
                yield
            finally:
                tx.rollback()


def waits_then_finishes(engine: Engine, scope: Scope, key: str, call: Callable[[], Any]) -> Any:
    with ThreadPoolExecutor(1) as pool:
        with held(engine, scope, key):
            pending: Future[Any] = pool.submit(call)
            with pytest.raises(TimeoutError):
                pending.result(timeout=WAIT)
        return pending.result(timeout=30)


def at_once(calls: list[Callable[[], Any]]) -> list[int]:
    barrier = threading.Barrier(len(calls))

    def go(call: Callable[[], Any]) -> int:
        barrier.wait()
        return int(call().status_code)

    with ThreadPoolExecutor(len(calls)) as pool:
        return sorted(pool.map(go, calls))


def _effort(b: ApiClient, ws: str, item: dict[str, Any], weeks: float) -> Any:
    path = f"/workspaces/{ws}/priorities/{item['kind']}/{item['id']}/effort"
    return b.call("PUT", path, json={"weeks": weeks})


# ---------------------------------------------------------------- analysis
@pytest.mark.db
def test_an_analysis_start_waits_for_one_already_starting(
    team: dict[str, Any], api_engine: Engine
) -> None:
    ws, editor = team["ws"], team["editors"][0]
    r = waits_then_finishes(
        api_engine, Scope.PIPELINE, ws,
        lambda: editor.call("POST", f"/workspaces/{ws}/analysis-runs", json={}),
    )  # fmt: skip
    assert r.status_code == 202, r.text


@pytest.mark.db
def test_three_analysis_starts_at_once_queue_one_run(
    team: dict[str, Any], owner_engine: Engine
) -> None:
    ws = team["ws"]
    before = _rows(owner_engine, ws, "SELECT count(*) FROM analysis_runs")[0][0]
    start = [
        lambda b=b: b.call("POST", f"/workspaces/{ws}/analysis-runs", json={})
        for b in team["editors"]
    ]
    assert at_once(start) == [202, 409, 409]
    after = _rows(owner_engine, ws, "SELECT count(*) FROM analysis_runs")[0][0]
    assert after == before + 1


@pytest.mark.db
def test_deleting_a_record_waits_for_an_analysis_starting(
    team: dict[str, Any], api_engine: Engine, owner_engine: Engine
) -> None:
    ws, owner = team["ws"], team["owner"]
    record = _rows(owner_engine, ws, "SELECT id FROM feedback_records LIMIT 1")[0][0]
    r = waits_then_finishes(
        api_engine, Scope.PIPELINE, ws,
        lambda: owner.call("DELETE", f"/workspaces/{ws}/feedback/{record}"),
    )  # fmt: skip
    assert r.status_code in (200, 204), r.text


# ---------------------------------------------------------------- effort
@pytest.mark.db
def test_effort_edits_at_once_on_a_new_item_all_succeed_with_one_current_value(
    team: dict[str, Any], owner_engine: Engine
) -> None:
    ws, item = team["ws"], team["items"][0]
    values = [1.0, 3.0, 5.0]
    calls = [
        lambda b=b, v=v: _effort(b, ws, item, v)
        for b, v in zip(team["editors"], values, strict=True)
    ]
    assert at_once(calls) == [200, 200, 200]  # the first edit creates the opportunity row
    rows = _rows(
        owner_engine, ws,
        "SELECT count(*) FILTER (WHERE is_current), count(*), count(DISTINCT opportunity_id)"
        " FROM score_inputs WHERE input_name = 'effort'",
    )  # fmt: skip
    assert tuple(rows[0]) == (1, 3, 1)
    shown = next(
        x
        for x in team["owner"].call("GET", f"/workspaces/{ws}/priorities").json()["items"]
        if x["id"] == item["id"]
    )
    assert shown["effort"]["value"] in values


@pytest.mark.db
def test_an_effort_edit_waits_for_one_being_saved(
    team: dict[str, Any], api_engine: Engine, owner_engine: Engine
) -> None:
    ws, item, editor = team["ws"], team["items"][0], team["editors"][0]
    assert _effort(editor, ws, item, 2).status_code == 200
    opportunity = _rows(owner_engine, ws, "SELECT id FROM opportunities LIMIT 1")[0][0]
    r = waits_then_finishes(
        api_engine, Scope.SCORE_INPUTS, str(opportunity),
        lambda: _effort(editor, ws, item, 4),
    )  # fmt: skip
    assert r.status_code == 200, r.text


# ---------------------------------------------------------------- PRDs and reports
def _prd(b: ApiClient, ws: str, item: dict[str, Any]) -> Any:
    return b.call("POST", f"/workspaces/{ws}/priorities/{item['kind']}/{item['id']}/prd")


@pytest.mark.db
def test_prd_starts_at_once_for_one_item_write_one_draft(
    team: dict[str, Any], owner_engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    from elucis.modules.analysis import service as analysis  # noqa: PLC0415

    monkeypatch.setattr(analysis, "check_models", lambda _settings: None)
    ws, item = team["ws"], team["items"][0]
    assert at_once([lambda b=b: _prd(b, ws, item) for b in team["editors"]]) == [202, 409, 409]
    assert (
        _rows(owner_engine, ws, "SELECT count(*) FROM documents WHERE doc_type = 'prd'")[0][0] == 1
    )


@pytest.mark.db
def test_prd_saves_at_once_from_one_version_keep_one_and_refuse_the_rest(
    team: dict[str, Any],
    worker_engine: Engine,
    api_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from elucis.modules.analysis import service as analysis  # noqa: PLC0415

    monkeypatch.setattr(analysis, "check_models", lambda _settings: None)
    ws, owner, item = team["ws"], team["owner"], team["items"][0]
    started = _prd(owner, ws, item)
    assert started.status_code == 202, started.text
    doc_id = started.json()["resource_id"]
    _work_all(worker_engine, api_settings, FakeGateway())
    doc = owner.call("GET", f"/workspaces/{ws}/documents/{doc_id}").json()
    sections = [{"key": s["key"], "markdown": s["markdown"]} for s in doc["sections"]]

    def save(b: ApiClient, n: int) -> Any:
        body = {"base_version": doc["current_version"], "title": f"Edit {n}", "sections": sections}
        return b.call("PATCH", f"/workspaces/{ws}/documents/{doc_id}", json=body)

    calls = [lambda b=b, n=n: save(b, n) for n, b in enumerate(team["editors"])]
    assert at_once(calls) == [200, 409, 409]
    after = owner.call("GET", f"/workspaces/{ws}/documents/{doc_id}").json()
    assert after["current_version"] == doc["current_version"] + 1


@pytest.mark.db
def test_report_starts_at_once_write_one_report(
    team: dict[str, Any], owner_engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    from elucis.modules.analysis import service as analysis  # noqa: PLC0415

    monkeypatch.setattr(analysis, "check_models", lambda _settings: None)
    ws = team["ws"]
    calls = [lambda b=b: b.call("POST", f"/workspaces/{ws}/reports") for b in team["editors"][:2]]
    assert at_once(calls) == [202, 409]
    sql = "SELECT count(*) FROM documents WHERE doc_type = 'executive_summary'"
    assert _rows(owner_engine, ws, sql)[0][0] == 1


@pytest.mark.db
def test_a_prd_start_a_prd_save_and_a_report_start_wait_for_one_in_progress(
    *,
    team: dict[str, Any],
    api_engine: Engine,
    owner_engine: Engine,
    worker_engine: Engine,
    api_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from elucis.modules.analysis import service as analysis  # noqa: PLC0415

    monkeypatch.setattr(analysis, "check_models", lambda _settings: None)
    ws, owner, editor, item = team["ws"], team["owner"], team["editors"][0], team["items"][0]
    assert _effort(owner, ws, item, 2).status_code == 200  # creates the item's opportunity
    opportunity = _rows(owner_engine, ws, "SELECT id FROM opportunities LIMIT 1")[0][0]
    started = waits_then_finishes(
        api_engine, Scope.DOCUMENTS, str(opportunity), lambda: _prd(editor, ws, item)
    )
    assert started.status_code == 202, started.text
    doc_id = started.json()["resource_id"]
    _work_all(worker_engine, api_settings, FakeGateway())
    doc = owner.call("GET", f"/workspaces/{ws}/documents/{doc_id}").json()
    body = {
        "base_version": doc["current_version"],
        "title": "Edited",
        "sections": [{"key": s["key"], "markdown": s["markdown"]} for s in doc["sections"]],
    }
    saved = waits_then_finishes(
        api_engine, Scope.DOCUMENTS, doc_id,
        lambda: editor.call("PATCH", f"/workspaces/{ws}/documents/{doc_id}", json=body),
    )  # fmt: skip
    assert saved.status_code == 200, saved.text
    report = waits_then_finishes(
        api_engine, Scope.DOCUMENTS, ws, lambda: editor.call("POST", f"/workspaces/{ws}/reports")
    )
    assert report.status_code == 202, report.text
