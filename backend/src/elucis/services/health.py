"""Health service: probes the database, the model runtime and the worker.

Overall status follows AIR-22 / NFR-11: the database is required (``unavailable`` -> HTTP 503);
a missing model runtime only degrades the product, because non-AI features keep working.
Version details are returned only when diagnostics are enabled (never by default in production).

The worker check reads job heartbeats through ``worker_health()`` (migration 0005, IMP-41):
counts and ages only, never job rows. A stopped worker is reported when runnable jobs wait or
a running job's heartbeat goes stale with no live worker beside it. With no job at all, the
worker's open database connection shows that it runs (IMP-79). It only degrades the product,
because reading and browsing keep working.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from elucis import __version__
from elucis.ai.ollama import OllamaClient
from elucis.core.config import Settings
from elucis.core.errors import AppError
from elucis.db.engine import get_engine
from elucis.repositories.system import DatabaseInfo, SystemRepository, pgvector_ok
from elucis.schemas.health import (
    CheckOut,
    CheckStatus,
    DatabaseHealthOut,
    HealthOut,
    ModelRuntimeHealthOut,
    OverallStatus,
)
from elucis.workers.queue import STALE_AFTER_S

logger = logging.getLogger(__name__)
MODEL_PROBE_TIMEOUT_S = 2.0
# An idle worker claims a runnable job within one poll (2 s); a minute of waiting means none is.
WORKER_WAIT_AFTER_S = 60.0
WORKER_HEALTH_SQL = text(
    "SELECT running_fresh, running_stale, waiting_overdue FROM worker_health(:stale, :wait)"
)
# The worker keeps its pooled connection open between polls; every role may read this column.
WORKER_CONNECTED_SQL = text(
    "SELECT EXISTS (SELECT 1 FROM pg_stat_activity"
    " WHERE datname = current_database() AND application_name = 'elucis-worker')"
)


@dataclass(frozen=True, slots=True)
class DbProbe:
    ok: bool
    latency_ms: float | None
    info: DatabaseInfo | None
    reason: str | None


def _elapsed(started: float) -> float:
    return round((time.perf_counter() - started) * 1000, 1)


def probe_database(settings: Settings) -> DbProbe:
    started = time.perf_counter()
    try:
        with get_engine("api", settings).connect() as conn:
            info = SystemRepository(conn).info()
    except AppError as exc:  # not configured
        return DbProbe(False, None, None, exc.message)
    except Exception as exc:
        logger.warning("database probe failed", extra={"error": type(exc).__name__})
        return DbProbe(False, _elapsed(started), None, "connection failed")
    if not pgvector_ok(info.pgvector_installed):
        return DbProbe(
            False, _elapsed(started), info, "pgvector extension missing or older than 0.8"
        )
    return DbProbe(True, _elapsed(started), info, None)


def database_health(settings: Settings) -> DatabaseHealthOut:
    probe = probe_database(settings)
    show = settings.diagnostics_enabled
    info = probe.info
    return DatabaseHealthOut(
        status="ok" if probe.ok else "unavailable",
        latency_ms=probe.latency_ms,
        server_version=info.server_version if (show and info) else None,
        pgvector_version=info.pgvector_installed if (show and info) else None,
        database=info.database if (show and info) else None,
        role=info.current_user if (show and info) else None,
        detail=probe.reason,
    )


def model_runtime_health(settings: Settings) -> ModelRuntimeHealthOut:
    started = time.perf_counter()
    try:
        with OllamaClient(settings, timeout_s=MODEL_PROBE_TIMEOUT_S) as client:
            version = client.version()
            names = {m.get("name") for m in client.list_models()}
    except Exception as exc:
        logger.info("model runtime probe failed", extra={"error": type(exc).__name__})
        return ModelRuntimeHealthOut(
            status="unavailable", latency_ms=_elapsed(started), detail="not reachable"
        )
    models = {
        settings.ollama_chat_model: settings.ollama_chat_model in names,
        settings.ollama_embed_model: settings.ollama_embed_model in names,
    }
    missing = [name for name, present in models.items() if not present]
    show = settings.diagnostics_enabled
    return ModelRuntimeHealthOut(
        status="ok" if not missing else "unavailable",
        latency_ms=_elapsed(started),
        ollama_version=version if show else None,
        models=models if show else None,
        detail=f"model not pulled: {', '.join(missing)}" if missing else None,
    )


@dataclass(frozen=True, slots=True)
class WorkerActivity:
    running_fresh: int
    running_stale: int
    waiting_overdue: int
    connected: bool = True


def classify_worker(activity: WorkerActivity, latency_ms: float | None = None) -> CheckOut:
    """A live heartbeat wins; otherwise overdue jobs or a stale heartbeat mean no worker runs."""
    status: CheckStatus
    if activity.running_fresh:
        status, detail = "ok", "processing jobs"
    elif activity.waiting_overdue:
        status, detail = "unavailable", "jobs are waiting and no worker has picked them up"
    elif activity.running_stale:
        status, detail = "unavailable", "a running job stopped sending heartbeats"
    elif not activity.connected:
        status, detail = "unavailable", "no worker is connected"
    else:
        status, detail = "ok", "idle, no jobs waiting"
    return CheckOut(status=status, latency_ms=latency_ms, detail=detail)


def worker_health(settings: Settings) -> CheckOut:
    started = time.perf_counter()
    try:
        with get_engine("api", settings).connect() as conn:
            row = conn.execute(
                WORKER_HEALTH_SQL, {"stale": STALE_AFTER_S, "wait": WORKER_WAIT_AFTER_S}
            ).one()
            connected = bool(conn.scalar(WORKER_CONNECTED_SQL))
    except AppError:  # database not configured
        return CheckOut(status="not_configured", detail="needs the database")
    except Exception as exc:
        orig = exc.orig if isinstance(exc, DBAPIError) else None
        if getattr(orig, "sqlstate", None) == "42883":  # undefined_function: before 0005
            return CheckOut(status="not_configured", detail="database migrations not applied")
        logger.warning("worker probe failed", extra={"error": type(exc).__name__})
        return CheckOut(status="unavailable", detail="database not reachable")
    activity = WorkerActivity(row.running_fresh, row.running_stale, row.waiting_overdue, connected)
    return classify_worker(activity, _elapsed(started))


def overall_health(settings: Settings) -> HealthOut:
    db = database_health(settings)
    model = model_runtime_health(settings)
    worker = worker_health(settings)
    status: OverallStatus = "ok"
    if db.status != "ok":
        status = "unavailable"
    elif model.status != "ok" or worker.status != "ok":
        status = "degraded"
    return HealthOut(
        status=status,
        service="elucis-api",
        version=__version__,
        checks={
            "database": CheckOut(status=db.status, latency_ms=db.latency_ms, detail=db.detail),
            "model_runtime": CheckOut(
                status=model.status, latency_ms=model.latency_ms, detail=model.detail
            ),
            "worker": worker,
        },
    )
