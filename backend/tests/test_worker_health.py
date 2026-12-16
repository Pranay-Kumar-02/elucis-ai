"""Worker health from job heartbeats (API-87, migration 0005, IMP-41).

The rules are unit-tested; the database tests use their own schema, so jobs left behind by
other tests can never change a count.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.pool import NullPool

from elucis.db.engine import build_engine, normalise_url
from elucis.main import create_app
from elucis.services.health import WORKER_CONNECTED_SQL, WorkerActivity, classify_worker
from tests.conftest import (
    TEST_DATABASE_API_URL,
    TEST_DATABASE_WORKER_URL,
    _role_engine,
    make_settings,
    schema_url,
    upgrade_schema,
)
from tests.schema_seed import bind, new_user, new_workspace


# ---------------------------------------------------------------- rules (no database)
@pytest.mark.parametrize(
    ("activity", "status", "detail"),
    [
        (WorkerActivity(0, 0, 0), "ok", "idle, no jobs waiting"),
        (WorkerActivity(0, 0, 0, False), "unavailable", "no worker is connected"),
        (WorkerActivity(1, 0, 0), "ok", "processing jobs"),
        # A busy worker leaves other jobs waiting, and reclaims a crashed one when free.
        (WorkerActivity(1, 1, 3), "ok", "processing jobs"),
        (
            WorkerActivity(0, 0, 2),
            "unavailable",
            "jobs are waiting and no worker has picked them up",
        ),
        (WorkerActivity(0, 1, 0), "unavailable", "a running job stopped sending heartbeats"),
    ],
)
def test_classify_worker(activity: WorkerActivity, status: str, detail: str) -> None:
    check = classify_worker(activity)
    assert (check.status, check.detail) == (status, detail)


# ---------------------------------------------------------------- real database
def _new_schema(database_url: str, revision: str) -> tuple[str, Engine]:
    schema = f"wh_{uuid.uuid4().hex[:12]}"
    admin = create_engine(normalise_url(database_url), poolclass=NullPool)
    with admin.begin() as conn:
        conn.execute(text(f'CREATE SCHEMA "{schema}"'))
        conn.execute(text(f'GRANT USAGE ON SCHEMA "{schema}" TO app_api, app_worker'))
    upgrade_schema(database_url, schema, revision)
    return schema, admin


def _drop(schema: str, admin: Engine) -> None:
    with admin.begin() as conn:
        conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
    admin.dispose()


@pytest.fixture(scope="module")
def health_schema(database_url: str) -> Iterator[str]:
    schema, admin = _new_schema(database_url, "head")
    yield schema
    _drop(schema, admin)


@pytest.fixture
def owner(database_url: str, health_schema: str) -> Iterator[tuple[Engine, uuid.UUID]]:
    """The owner engine and a workspace; jobs are cleared after each test."""
    engine = _role_engine(database_url, health_schema, "TEST_DATABASE_URL")
    with engine.begin() as conn:
        workspace = new_workspace(conn, new_user(conn), "Health")
    yield engine, workspace
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM workspaces WHERE id = :ws"), {"ws": workspace})
    engine.dispose()


def _add_job(owner: tuple[Engine, uuid.UUID], status: str, **times: str) -> None:
    engine, workspace = owner
    columns = ", ".join(times)
    values = ", ".join(f"now() - interval '{v}'" for v in times.values())
    with engine.begin() as conn:
        bind(conn, workspace)
        conn.execute(
            text(
                f"INSERT INTO jobs (workspace_id, job_type, status, payload, {columns})"
                f" VALUES (:ws, 'ingest', :status, '{{}}', {values})"
            ),
            {"ws": workspace, "status": status},
        )


def _health(health_schema: str) -> tuple[int, dict[str, Any]]:
    if not TEST_DATABASE_API_URL:
        pytest.skip("TEST_DATABASE_API_URL is not set (see .env.example)")
    settings = make_settings(database_url=schema_url(TEST_DATABASE_API_URL, health_schema))
    with TestClient(create_app(settings)) as c:
        r = c.get("/api/v1/health")
    return r.status_code, r.json()


def _worker_check(health_schema: str) -> dict[str, Any]:
    check: dict[str, Any] = _health(health_schema)[1]["checks"]["worker"]
    return check


@pytest.mark.db
def test_idle_worker_with_no_jobs_is_ok(
    health_schema: str, owner: tuple[Engine, uuid.UUID]
) -> None:
    _add_job(owner, "succeeded", run_after="1 hour", finished_at="50 minutes")
    if not TEST_DATABASE_WORKER_URL:
        pytest.skip("TEST_DATABASE_WORKER_URL is not set (see .env.example)")
    worker = build_engine(
        TEST_DATABASE_WORKER_URL, make_settings(), application_name="elucis-worker"
    )
    with worker.connect():
        check = _worker_check(health_schema)
    worker.dispose()
    assert check["status"] == "ok"
    assert check["detail"] == "idle, no jobs waiting"


@pytest.mark.db
def test_no_connected_worker_is_reported_before_any_job_waits(
    health_schema: str, owner: tuple[Engine, uuid.UUID], database_url: str
) -> None:
    probe = create_engine(normalise_url(database_url), poolclass=NullPool)
    with probe.connect() as conn:
        if conn.scalar(WORKER_CONNECTED_SQL):
            pytest.skip("a worker is connected to the test database")
    check = _worker_check(health_schema)
    assert (check["status"], check["detail"]) == ("unavailable", "no worker is connected")


@pytest.mark.db
def test_jobs_waiting_without_a_worker_is_unavailable_and_degrades(
    health_schema: str, owner: tuple[Engine, uuid.UUID]
) -> None:
    _add_job(owner, "queued", run_after="5 minutes")
    status_code, body = _health(health_schema)
    assert status_code == 200  # a stopped worker degrades, it does not take the API down
    assert body["status"] == "degraded"
    assert body["checks"]["worker"]["status"] == "unavailable"
    assert body["checks"]["worker"]["detail"] == "jobs are waiting and no worker has picked them up"


@pytest.mark.db
def test_recently_queued_job_is_not_yet_a_problem(
    health_schema: str, owner: tuple[Engine, uuid.UUID]
) -> None:
    _add_job(owner, "queued", run_after="5 seconds")
    # Not overdue yet; here no worker is connected either, and that is what it says.
    assert "jobs are waiting" not in _worker_check(health_schema)["detail"]


@pytest.mark.db
def test_stale_heartbeat_is_unavailable(
    health_schema: str, owner: tuple[Engine, uuid.UUID]
) -> None:
    _add_job(owner, "running", run_after="1 hour", heartbeat_at="10 minutes")
    check = _worker_check(health_schema)
    assert check["status"] == "unavailable"
    assert check["detail"] == "a running job stopped sending heartbeats"


@pytest.mark.db
def test_fresh_heartbeat_is_ok_even_with_a_backlog(
    health_schema: str, owner: tuple[Engine, uuid.UUID]
) -> None:
    _add_job(owner, "running", run_after="1 hour", heartbeat_at="5 seconds")
    _add_job(owner, "queued", run_after="5 minutes")
    check = _worker_check(health_schema)
    assert check["status"] == "ok"
    assert check["detail"] == "processing jobs"


@pytest.mark.db
def test_function_returns_counts_only_and_rls_still_isolates_jobs(
    health_schema: str, owner: tuple[Engine, uuid.UUID]
) -> None:
    """app_api gets three numbers across workspaces, but still reads no job rows."""
    _add_job(owner, "queued", run_after="5 minutes")
    api = _role_engine(TEST_DATABASE_API_URL, health_schema, "TEST_DATABASE_API_URL")
    try:
        with api.connect() as conn:
            row = conn.execute(text("SELECT * FROM worker_health(120, 60)")).one()
            visible = conn.execute(text("SELECT count(*) FROM jobs")).scalar_one()
    finally:
        api.dispose()
    assert row._fields == ("running_fresh", "running_stale", "waiting_overdue")
    assert tuple(row) == (0, 0, 1)
    assert visible == 0


@pytest.mark.db
def test_only_app_api_may_call_the_function(health_schema: str) -> None:
    worker = _role_engine(TEST_DATABASE_WORKER_URL, health_schema, "TEST_DATABASE_WORKER_URL")
    try:
        with worker.connect() as conn, pytest.raises(DBAPIError) as caught:
            conn.execute(text("SELECT * FROM worker_health(120, 60)"))
    finally:
        worker.dispose()
    assert getattr(caught.value.orig, "sqlstate", None) == "42501"  # insufficient_privilege


@pytest.mark.db
def test_before_migration_0005_the_worker_check_is_not_configured(database_url: str) -> None:
    schema, admin = _new_schema(database_url, "0004")
    try:
        check = _worker_check(schema)
    finally:
        _drop(schema, admin)
    assert check["status"] == "not_configured"
    assert check["detail"] == "database migrations not applied"
