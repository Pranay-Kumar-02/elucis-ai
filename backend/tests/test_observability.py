"""Observability for Owners (IMP-85): figures equal to the database, log lines kept per
workspace, and a record's lineage. The role checks of the routes are covered for every role by
``test_member_access``."""

from __future__ import annotations

import contextvars
import logging
import sys
import uuid
from collections.abc import Callable
from statistics import quantiles
from typing import Any

import pytest
from sqlalchemy import Engine, text

from elucis.core.config import Settings
from elucis.core.log_buffer import RecentLogs
from elucis.core.logging import ContextFilter, bind_workspace, log_scope_var, request_id_var
from elucis.modules.observability.service import _route_stats
from tests.conftest import ApiClient
from tests.fakes import FakeGateway
from tests.schema_seed import bind
from tests.test_themes import _run, _work, analysed  # noqa: F401 - shared fixture

Browser = Callable[[], ApiClient]


def _record(msg: str, level: int = logging.INFO, **extra: object) -> logging.LogRecord:
    record = logging.LogRecord("elucis.test", level, __file__, 1, msg, None, None)
    record.__dict__.update(extra)
    return record


def test_a_workspace_bound_in_a_worker_thread_reaches_the_request_log_line() -> None:
    scope_token = log_scope_var.set({})
    try:
        # FastAPI runs sync dependencies in a copy of the context; the dict is shared.
        contextvars.copy_context().run(bind_workspace, "ws-1")
        record = _record("GET /x 200")
        ContextFilter().filter(record)
    finally:
        log_scope_var.reset(scope_token)
    assert record.workspace_id == "ws-1"
    outside = _record("startup")
    ContextFilter().filter(outside)
    assert outside.workspace_id is None


def test_the_buffer_keeps_only_workspace_lines_and_reads_one_workspace() -> None:
    buffer = RecentLogs(capacity=3)
    buffer.emit(_record("no workspace"))
    token = request_id_var.set("REQ00000001")
    try:
        for i in range(4):
            r = _record(f"line {i}", workspace_id="a", count=i)
            ContextFilter().filter(r)  # sets request_id, and workspace None outside a scope
            r.workspace_id = "a"
            buffer.emit(r)
    finally:
        request_id_var.reset(token)
    buffer.emit(_record("other", workspace_id="b"))
    buffer.emit(_record("careful", logging.WARNING, workspace_id="a"))
    lines = buffer.read("a")
    assert [line["message"] for line in lines] == ["careful", "line 3"]  # capacity 3, newest first
    assert buffer.read("a", min_level="warning")[0]["message"] == "careful"
    assert [line["message"] for line in buffer.read("a", request_id="REQ00000001")] == ["line 3"]
    assert lines[1]["fields"] == {"count": 3}
    assert [line["message"] for line in buffer.read("b")] == ["other"]


def test_an_exception_keeps_only_its_type() -> None:
    buffer = RecentLogs()
    try:
        raise ValueError("customer wrote: my card 4111")
    except ValueError:
        record = logging.LogRecord(
            "elucis.errors", logging.ERROR, __file__, 1, "unhandled", None, sys.exc_info()
        )
    record.workspace_id = "a"
    buffer.emit(record)
    (line,) = buffer.read("a")
    assert line["fields"] == {"exception": "ValueError"}
    assert "4111" not in str(line)


def test_route_statistics_group_ids_and_count_server_errors() -> None:
    def access(path: str, status: int, ms: float) -> dict[str, Any]:
        return {
            "logger": "elucis.access",
            "message": f"GET {path} {status}",
            "fields": {"duration_ms": ms},
        }

    ws = "/api/v1/workspaces/7466fa3f-eaf6-4b56-9e07-45410c287a6a"
    lines = [access(f"{ws}/insights", 200, float(ms)) for ms in range(10, 110, 10)]
    lines.append(access(f"{ws}/feedback/{uuid.uuid4()}", 500, 5.0))
    lines.append({"logger": "elucis.other", "message": "GET /x 200", "fields": {}})
    stats = {s.route: s for s in _route_stats(lines)}
    insights = stats["GET /api/v1/workspaces/{id}/insights"]
    assert (insights.requests, insights.errors, insights.p50_ms) == (10, 0, 55.0)
    assert insights.p95_ms == round(quantiles(range(10, 110, 10), n=100, method="inclusive")[94], 1)
    assert stats["GET /api/v1/workspaces/{id}/feedback/{id}"].errors == 1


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
    r = run["owner"].call("GET", f"/workspaces/{run['ws']}/observability{path}", params=params)
    assert r.status_code == 200, r.text
    return r.json()


@pytest.mark.db
def test_the_overview_equals_the_database(run: dict[str, Any], owner_engine: Engine) -> None:
    ws = uuid.UUID(run["ws"])
    timings = list(range(100, 2100, 100))  # 20 calls of a model nobody else uses
    with owner_engine.begin() as conn:
        bind(conn, ws)
        for i, ms in enumerate(timings):
            conn.execute(
                text(
                    "INSERT INTO llm_call_records (workspace_id, call_id, model_tag, input_hash,"
                    " prompt_tokens, output_tokens, total_ms, outcome)"
                    " VALUES (:w, 'CP-02', 'probe-model', '\\x00', 10, 2, :ms, :outcome)"
                ),
                {"w": ws, "ms": ms, "outcome": "timeout" if i < 2 else "ok"},
            )
        failed_job = conn.execute(
            text(
                "INSERT INTO jobs (workspace_id, job_type, status, payload, attempts,"
                " max_attempts, finished_at, error)"
                " VALUES (:w, 'reembed', 'failed', '{}', 3, 3, now(), 'RuntimeError')"
                " RETURNING id"
            ),
            {"w": ws},
        ).scalar_one()
        expected_finished = dict(
            conn.execute(
                text(
                    "SELECT status, count(*) FROM jobs WHERE workspace_id = :w"
                    " AND status IN ('succeeded', 'succeeded_with_errors', 'failed', 'cancelled')"
                    " GROUP BY status"
                ),
                {"w": ws},
            ).all()
        )

    body = _get(run, "", window="24h")
    assert body["window"] == "24h"
    assert set(body["health"]) == {"database", "model_runtime", "worker"}
    assert body["runs"][0]["id"] == run["run_id"]
    assert body["runs"][0]["status"] == "succeeded"
    assert [s["name"] for s in body["runs"][0]["stages"]]  # IMP-80 stages, read through API-32
    assert body["queue"] == {"rows": [], "waiting": 0, "running": 0, "oldest_wait_seconds": None}
    assert body["job_counts"] == expected_finished
    (error,) = [e for e in body["errors"] if e["job_id"] == str(failed_job)]
    assert (error["job_type"], error["error"], error["attempts"]) == ("reembed", "RuntimeError", 3)
    (probe,) = [m for m in body["models"] if m["model_tag"] == "probe-model"]
    inclusive = quantiles(timings, n=100, method="inclusive")  # = percentile_cont
    assert probe["calls"] == 20
    assert probe["failed"] == 2
    assert probe["p50_ms"] == round(inclusive[49])
    assert probe["p95_ms"] == round(inclusive[94])
    assert probe["max_ms"] == 2000
    assert (probe["prompt_tokens"], probe["output_tokens"]) == (200, 40)


@pytest.mark.db
def test_a_waiting_job_shows_in_the_queue(run: dict[str, Any], owner_engine: Engine) -> None:
    with owner_engine.begin() as conn:
        bind(conn, uuid.UUID(run["ws"]))
        conn.execute(
            text(
                "INSERT INTO jobs (workspace_id, job_type, status, payload, run_after)"
                " VALUES (:w, 'reembed', 'queued', '{}', now() - interval '5 minutes')"
            ),
            {"w": run["ws"]},
        )
    queue = _get(run, "")["queue"]
    assert queue["rows"] == [{"job_type": "reembed", "queued": 1, "running": 0}]
    assert queue["waiting"] == 1
    assert queue["oldest_wait_seconds"] >= 299
    with owner_engine.begin() as conn:  # leave nothing for the shared worker to pick up
        bind(conn, uuid.UUID(run["ws"]))
        conn.execute(
            text(
                "UPDATE jobs SET status = 'cancelled' WHERE workspace_id = :w AND status = 'queued'"
            ),
            {"w": run["ws"]},
        )


@pytest.mark.db
def test_log_lines_are_kept_per_workspace_with_their_request_id(browser: Browser) -> None:
    first, second = browser(), browser()
    root = logging.getLogger()
    level = root.level
    root.setLevel(logging.INFO)  # the test settings log warnings only
    try:
        _log_lines(first, second)
    finally:
        root.setLevel(level)


def _log_lines(first: ApiClient, second: ApiClient) -> None:
    first.sign_up()
    second.sign_up()
    a = first.call("POST", "/workspaces", json={"name": "Logs A"}).json()["id"]
    b = second.call("POST", "/workspaces", json={"name": "Logs B"}).json()["id"]
    seen = first.call("GET", f"/workspaces/{a}/members")
    assert seen.status_code == 200
    second.call("GET", f"/workspaces/{b}/members")
    request_id = seen.headers["x-request-id"]

    r = first.call("GET", f"/workspaces/{a}/observability/logs", params={"request_id": request_id})
    assert r.status_code == 200, r.text
    (line,) = r.json()["lines"]
    assert line["logger"] == "elucis.access"
    assert line["message"] == f"GET /api/v1/workspaces/{a}/members 200"
    every = first.call("GET", f"/workspaces/{a}/observability/logs").json()
    assert all(b not in line["message"] for line in every["lines"])  # never another workspace
    assert any(s["route"] == "GET /api/v1/workspaces/{id}/members" for s in every["routes"])
    warnings = first.call(
        "GET", f"/workspaces/{a}/observability/logs", params={"level": "warning"}
    ).json()
    assert all(line["level"] in ("warning", "error", "critical") for line in warnings["lines"])
    bad = first.call("GET", f"/workspaces/{a}/observability/logs", params={"request_id": "x y"})
    assert bad.status_code == 422


@pytest.mark.db
def test_lineage_follows_a_record_to_its_labels_and_theme(
    run: dict[str, Any], owner_engine: Engine, browser: Browser
) -> None:
    ws = uuid.UUID(run["ws"])
    with owner_engine.begin() as conn:
        bind(conn, ws)
        row = conn.execute(
            text(
                "SELECT rc.record_id, rc.category, tm.source"
                " FROM record_classifications rc"
                " JOIN theme_memberships tm ON tm.workspace_id = rc.workspace_id"
                "  AND tm.analysis_run_id = rc.analysis_run_id AND tm.record_id = rc.record_id"
                " WHERE rc.workspace_id = :w AND rc.analysis_run_id = :r LIMIT 1"
            ),
            {"w": ws, "r": run["run_id"]},
        ).one()
    body = _get(run, f"/lineage/{row.record_id}")
    assert body["record"]["id"] == str(row.record_id)
    assert body["record"]["raw_text"] is None  # masked text only, even for an Owner
    assert body["record"]["processed_text"]
    assert body["record"]["category"] == row.category
    assert body["record"]["source_filename"] == "f.csv"
    assert body["run_id"] == run["run_id"]
    assert body["theme_source"] == row.source
    assert body["import_status"] in ("completed", "completed_with_errors")
    method = body["record"]["label_method"]
    assert all(m["call_id"] == "CP-02" for m in body["labelled_by"])
    if method != "llm":
        assert body["labelled_by"] == []

    other = browser()
    other.sign_up()
    mine = other.call("POST", "/workspaces", json={"name": "Elsewhere"}).json()["id"]
    r = other.call("GET", f"/workspaces/{mine}/observability/lineage/{row.record_id}")
    assert r.status_code == 404  # another workspace's record is not found
