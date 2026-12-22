"""Observability for a workspace's Owners (IMP-85, proposed for D09).

Everything here is read from what the product already records; nothing is estimated:

* runs and their stages from ``analysis_runs`` (IMP-80), through the API-32 code;
* queue depth, finished jobs and errors from ``jobs`` (the worker stores only an error type);
* model latency and tokens from ``llm_call_records`` (Ollama's or Gemini's own timings, IMP-82);
* health from the same probes as ``/health`` (database, model runtime, worker);
* log lines from this API process's in-memory buffer (``core/log_buffer``);
* a record's lineage from API-27 plus the import, the run, and the model and prompt version
  of the run's CP-02 calls (calls are not linked to single records).

All database reads run in the request transaction, bound to the session's workspace under RLS,
and also filter by it.
"""

from __future__ import annotations

import re
import uuid
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from statistics import quantiles
from typing import Any

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from elucis.core.config import Settings
from elucis.core.log_buffer import RecentLogs
from elucis.db.models.analysis import (
    AnalysisRun,
    LlmCallRecord,
    PromptVersion,
    ThemeMembership,
)
from elucis.db.models.feedback import FeedbackRecord
from elucis.db.models.identity import Workspace
from elucis.db.models.ingestion import ImportJob, Job
from elucis.modules.analysis import service as analysis_service
from elucis.modules.feedback import service as feedback_service
from elucis.modules.identity.context import WorkspaceContext
from elucis.modules.observability.schemas import (
    JobErrorOut,
    LineageOut,
    LogLineOut,
    LogsOut,
    ModelLatencyOut,
    ObservabilityOut,
    QueueOut,
    QueueRowOut,
    RouteStatsOut,
    RunModelOut,
    Window,
)
from elucis.services import health as health_service

WINDOWS: dict[str, timedelta] = {
    "24h": timedelta(hours=24),
    "7d": timedelta(days=7),
    "30d": timedelta(days=30),
}
RUNS_SHOWN = 10
ERRORS_SHOWN = 25
WAITING = ("queued", "retry_wait")
FINISHED = ("succeeded", "succeeded_with_errors", "failed", "cancelled")
_ACCESS = re.compile(r"^(?P<method>[A-Z]+) (?P<path>\S+) (?P<status>\d{3})$")
_ID = re.compile(r"/[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")


def _ms(value: Any) -> int | None:
    return round(value) if value is not None else None


def _queue(db: Session, ws: uuid.UUID, now: datetime) -> QueueOut:
    rows = db.execute(
        select(Job.job_type, Job.status, func.count(), func.min(Job.run_after))
        .where(Job.workspace_id == ws, Job.status.in_((*WAITING, "running")))
        .group_by(Job.job_type, Job.status)
    ).all()
    by_type: dict[str, QueueRowOut] = {}
    oldest: datetime | None = None
    for job_type, status, count, due in rows:
        row = by_type.setdefault(job_type, QueueRowOut(job_type=job_type, queued=0, running=0))
        if status == "running":
            row.running += count
        else:
            row.queued += count
            oldest = due if oldest is None or due < oldest else oldest
    waited = max(0, int((now - oldest).total_seconds())) if oldest is not None else None
    items = sorted(by_type.values(), key=lambda r: r.job_type)
    return QueueOut(
        rows=items,
        waiting=sum(r.queued for r in items),
        running=sum(r.running for r in items),
        oldest_wait_seconds=waited,
    )


def _stage_failure(stages: dict[str, Any]) -> tuple[str | None, str | None]:
    for name, entry in (stages or {}).items():
        if isinstance(entry, dict) and entry.get("status") in ("failed", "retrying"):
            return name, entry.get("error")
    return None, None


def _errors(db: Session, ws: uuid.UUID, since: datetime) -> list[JobErrorOut]:
    at = func.coalesce(Job.finished_at, Job.heartbeat_at, Job.started_at, Job.created_at)
    rows = db.execute(
        select(Job, AnalysisRun.id, AnalysisRun.stages, ImportJob.id)
        .outerjoin(AnalysisRun, and_(AnalysisRun.workspace_id == ws, AnalysisRun.job_id == Job.id))
        .outerjoin(ImportJob, and_(ImportJob.workspace_id == ws, ImportJob.job_id == Job.id))
        .where(
            Job.workspace_id == ws,
            Job.status.in_(("failed", "retry_wait")),
            at >= since,
        )
        .order_by(at.desc())
        .limit(ERRORS_SHOWN)
    ).all()
    out = []
    for job, run_id, stages, import_id in rows:
        stage, message = _stage_failure(stages) if run_id else (None, None)
        out.append(
            JobErrorOut(
                job_id=job.id,
                job_type=job.job_type,
                status=job.status,
                error=job.error,
                attempts=job.attempts,
                max_attempts=job.max_attempts,
                at=job.finished_at or job.heartbeat_at or job.started_at or job.created_at,
                run_id=run_id,
                import_id=import_id,
                stage=stage,
                stage_error=message,
            )
        )
    return out


def _models(db: Session, ws: uuid.UUID, since: datetime) -> list[ModelLatencyOut]:
    c = LlmCallRecord
    rows = db.execute(
        select(
            c.call_id,
            c.model_tag,
            c.provider,
            func.count(),
            func.count().filter(c.outcome != "ok"),
            func.percentile_cont(0.5).within_group(c.total_ms),
            func.percentile_cont(0.95).within_group(c.total_ms),
            func.max(c.total_ms),
            func.coalesce(func.sum(c.prompt_tokens), 0),
            func.coalesce(func.sum(c.output_tokens), 0),
        )
        .where(c.workspace_id == ws, c.created_at >= since)
        .group_by(c.call_id, c.model_tag, c.provider)
        .order_by(func.count().desc(), c.call_id)
    ).all()
    return [
        ModelLatencyOut(
            call_id=call_id,
            model_tag=tag,
            provider=provider,
            calls=calls,
            failed=failed,
            p50_ms=_ms(p50),
            p95_ms=_ms(p95),
            max_ms=_ms(top),
            prompt_tokens=int(prompt),
            output_tokens=int(output),
        )
        for call_id, tag, provider, calls, failed, p50, p95, top, prompt, output in rows
    ]


def overview(
    db: Session, settings: Settings, ctx: WorkspaceContext, window: Window
) -> ObservabilityOut:
    ws = ctx.workspace_id
    now = datetime.now(UTC)
    since = now - WINDOWS[window]
    finished_at = func.coalesce(Job.finished_at, Job.created_at)
    counts = db.execute(
        select(Job.status, func.count())
        .where(Job.workspace_id == ws, Job.status.in_(FINISHED), finished_at >= since)
        .group_by(Job.status)
    ).all()
    health = health_service.overall_health(settings)
    return ObservabilityOut(
        window=window,
        since=since,
        checked_at=now,
        health=health.checks,
        queue=_queue(db, ws, now),
        runs=analysis_service.list_runs(db, ctx, limit=RUNS_SHOWN),
        job_counts=dict(counts),
        errors=_errors(db, ws, since),
        models=_models(db, ws, since),
    )


def _percentile(values: list[float], q: int) -> float | None:
    if not values:
        return None
    if len(values) == 1:
        return values[0]
    return round(quantiles(values, n=100, method="inclusive")[q - 1], 1)


def _route_stats(lines: list[dict[str, Any]]) -> list[RouteStatsOut]:
    timings: dict[str, list[float]] = defaultdict(list)
    errors: dict[str, int] = defaultdict(int)
    for line in lines:
        if line["logger"] != "elucis.access":
            continue
        match = _ACCESS.match(line["message"])
        duration = line["fields"].get("duration_ms")
        if match is None or not isinstance(duration, int | float):
            continue
        route = f"{match['method']} {_ID.sub('/{id}', match['path'])}"
        timings[route].append(float(duration))
        if int(match["status"]) >= 500:
            errors[route] += 1
    stats = [
        RouteStatsOut(
            route=route,
            requests=len(values),
            errors=errors[route],
            p50_ms=_percentile(values, 50),
            p95_ms=_percentile(values, 95),
        )
        for route, values in timings.items()
    ]
    return sorted(stats, key=lambda s: (-s.requests, s.route))


def logs(
    buffer: RecentLogs,
    ctx: WorkspaceContext,
    *,
    min_level: str,
    request_id: str | None,
    limit: int,
) -> LogsOut:
    ws = str(ctx.workspace_id)
    lines = buffer.read(ws, min_level=min_level, request_id=request_id, limit=limit)
    every = buffer.read(ws, min_level="info", limit=buffer.capacity)
    return LogsOut(
        since=buffer.started_at,
        capacity=buffer.capacity,
        lines=[LogLineOut(**{k: v for k, v in line.items() if k != "levelno"}) for line in lines],
        routes=_route_stats(every),
    )


def lineage(db: Session, ctx: WorkspaceContext, record_id: uuid.UUID) -> LineageOut:
    ws = ctx.workspace_id
    detail = feedback_service.record_detail(db, ctx, record_id, None)  # 404 when not here
    detail = detail.model_copy(update={"raw_text": None})  # lineage shows masked text only
    stage, import_status, import_created = db.execute(
        select(FeedbackRecord.stage, ImportJob.status, ImportJob.created_at)
        .outerjoin(
            ImportJob,
            and_(ImportJob.workspace_id == ws, ImportJob.id == FeedbackRecord.import_job_id),
        )
        .where(FeedbackRecord.workspace_id == ws, FeedbackRecord.id == record_id)
    ).one()
    run = db.execute(
        select(AnalysisRun.id, AnalysisRun.finished_at, AnalysisRun.job_id)
        .join(Workspace, Workspace.current_analysis_run_id == AnalysisRun.id)
        .where(Workspace.id == ws, AnalysisRun.workspace_id == ws)
    ).first()
    models: list[RunModelOut] = []
    membership = None
    if run is not None:
        if detail.label_method == "llm" and run.job_id is not None:
            c = LlmCallRecord
            models = [
                RunModelOut(
                    call_id=call_id,
                    prompt_version=version,
                    model_tag=tag,
                    provider=provider,
                    calls=calls,
                )
                for call_id, version, tag, provider, calls in db.execute(
                    select(c.call_id, PromptVersion.version, c.model_tag, c.provider, func.count())
                    .outerjoin(PromptVersion, PromptVersion.id == c.prompt_version_id)
                    .where(c.workspace_id == ws, c.job_id == run.job_id, c.call_id == "CP-02")
                    .group_by(c.call_id, PromptVersion.version, c.model_tag, c.provider)
                    .order_by(func.count().desc())
                ).all()
            ]
        membership = db.execute(
            select(ThemeMembership.source, ThemeMembership.probability).where(
                ThemeMembership.workspace_id == ws,
                ThemeMembership.analysis_run_id == run.id,
                ThemeMembership.record_id == record_id,
            )
        ).first()
    return LineageOut(
        record=detail,
        stage=stage,
        import_status=import_status,
        import_created_at=import_created,
        run_id=run.id if run else None,
        run_finished_at=run.finished_at if run else None,
        labelled_by=models,
        theme_source=membership.source if membership else None,
        theme_probability=membership.probability if membership else None,
    )
