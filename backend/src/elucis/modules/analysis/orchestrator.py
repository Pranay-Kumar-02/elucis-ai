"""The ``analysis`` job: a fixed list of named steps run in order (D03 SVC-10, ADR-06).

Each step is idempotent and commits its own results together with the checkpoint
``{"step": name}``, so a crashed or retried job resumes at the step it was in. Nothing
decides the order at run time: the list below *is* the workflow.

Call chain::

    run_analysis(ctx, settings, gateway_factory)
      _begin(...)                  -> run 'running', started_at
      screen_workspace(...)        -> spam and AI-instruction rules on every record (IMP-67)
      for name, step in STEPS:     -> skip steps finished before a restart
          step(ctx, run)
      activate(...)                -> carry-over, report, 'succeeded', workspace's current run

A failed run never replaces the current one: the workspace keeps showing the last
successful run (AIR-22).
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable
from dataclasses import replace
from typing import Any

from sqlalchemy import and_, func, select, update

from elucis.ai.gemini import GeminiClient
from elucis.ai.ollama import OllamaClient
from elucis.core.config import Settings
from elucis.core.errors import ModelUnavailableError
from elucis.db.models import (
    AggregatedRequest,
    AnalysisRun,
    FeedbackRecord,
    LlmCallRecord,
    RecordClassification,
    RecordEmbedding,
    RequestMembership,
    Theme,
    ThemeMembership,
    Workspace,
)
from elucis.db.models._common import CURRENT_EMBEDDING_MODEL
from elucis.modules.analysis import stages
from elucis.modules.analysis.classify import classify_step
from elucis.modules.analysis.context import RunContext
from elucis.modules.analysis.embedding import embed_step
from elucis.modules.analysis.fast_classifier import FastClassifier, shipped
from elucis.modules.analysis.gateway import ChatGateway, ModelGateway
from elucis.modules.analysis.progress import StepClock
from elucis.modules.analysis.requests import archive_earlier_requests, requests_step
from elucis.modules.analysis.themes import (
    archive_earlier_themes,
    cluster_step,
    name_step,
    stats_step,
)
from elucis.modules.preprocessing.spam import screen_workspace
from elucis.modules.prioritisation.carry import carry_over
from elucis.workers.runtime import JobContext

logger = logging.getLogger(__name__)

Step = Callable[[JobContext, RunContext], None]
STEPS: list[tuple[str, Step]] = [
    ("embed", embed_step),  # SVC-08
    ("classify", classify_step),  # SVC-09, CP-02
    ("cluster", cluster_step),  # SVC-11
    ("stats", stats_step),  # SVC-10 statistics (before naming, so citations have a row)
    ("name", name_step),  # CP-03
    ("requests", requests_step),  # SVC-12, CP-04
]
FINAL = frozenset({"succeeded", "failed", "cancelled"})


def default_gateway(settings: Settings) -> ModelGateway:
    return OllamaClient(settings)


def default_fallback(settings: Settings) -> ChatGateway:
    return GeminiClient(settings)


def run_analysis(
    ctx: JobContext,
    settings: Settings,
    gateway_factory: Callable[[Settings], ModelGateway] = default_gateway,
    fallback_factory: Callable[[Settings], ChatGateway] = default_fallback,
) -> str:
    run_id = uuid.UUID(str(ctx.job.payload["analysis_run_id"]))
    gateway = gateway_factory(settings)
    fallback: ChatGateway | None = None
    stage = "screen"
    try:
        if not _begin(ctx, run_id):
            return "succeeded"  # already finished, or removed with its workspace
        timeline = stages.read(ctx, run_id)
        stages.started(ctx, run_id, stage, timeline)
        stages.finished(ctx, run_id, stage, _screen(ctx, run_id))
        product, wants_backup = _workspace_profile(ctx)
        config = _snapshot(ctx, run_id)
        # The backup exists only if an Owner switched it on AND a key is configured (IMP-38).
        if wants_backup and settings.gemini_configured:
            fallback = fallback_factory(settings)
        run = RunContext(
            run_id,
            gateway,
            settings.ollama_chat_model,
            product,
            fallback=fallback,
            fallback_model=settings.gemini_model if fallback else None,
            segment_themes=bool(config.get("theme_segmentation", False)),
            concurrency=settings.analysis_concurrency,
            fast=_fast(config),
            reuse_from=uuid.UUID(config["reuse_from"]) if config.get("reuse_from") else None,
        )
        names = [name for name, _ in STEPS]
        resume_at = (
            names.index(ctx.job.cursor["step"]) if ctx.job.cursor.get("step") in names else 0
        )
        if ctx.job.cursor.get("step") == "activate":
            resume_at = len(names)
        for index, (name, step) in enumerate(STEPS[resume_at:], start=resume_at):
            stage = name
            logger.info("analysis step", extra={"step": name, "analysis_run_id": str(run_id)})
            stages.started(ctx, run_id, name, timeline)
            step(ctx, run)
            following = names[index + 1] if index + 1 < len(names) else "activate"
            with ctx.step() as (db, queue):  # where a retry resumes
                queue.checkpoint(ctx.job, {"step": following}, StepClock(following).at())
                found = stages.counts(db, ctx.job.workspace_id, run_id, name)
            stages.finished(ctx, run_id, name, found)
        stage = "activate"
        stages.started(ctx, run_id, stage, timeline)
        carried = activate(ctx, run_id)
        stages.finished(ctx, run_id, stage, carried)
        return "succeeded"
    except Exception as exc:
        last = ctx.job.attempts >= ctx.job.max_attempts
        stages.failed(ctx, run_id, stage, _failure_message(exc), retrying=not last)
        if last:
            _fail(ctx, run_id, _failure_message(exc))
        raise
    finally:
        gateway.close()
        if fallback is not None:
            fallback.close()


def _screen(ctx: JobContext, run_id: uuid.UUID) -> dict[str, int]:
    """Re-check every record with the current spam rules before anything reads them, so a
    flagged record is in no step of this run. Idempotent: a retried job repeats it cheaply."""
    with ctx.step() as (db, _queue):
        found = screen_workspace(db, ctx.job.workspace_id)
    logger.info(
        "spam screen",
        extra={
            "analysis_run_id": str(run_id),
            "checked": found.checked,
            "spam": found.spam,
            "uncertain": found.uncertain,
            "flagged": found.flagged,
            "cleared": found.cleared,
        },
    )
    return {
        "checked": found.checked,
        "excluded": found.spam,
        "newly_flagged": found.flagged,
        "cleared": found.cleared,
    }


def _workspace_profile(ctx: JobContext) -> tuple[str, bool]:
    """The product profile (context for CP-03 and CP-04) and the backup switch."""
    with ctx.step() as (db, _queue):
        ws = db.execute(
            select(
                Workspace.product_name,
                Workspace.product_description,
                Workspace.target_users,
                Workspace.gemini_fallback,
            ).where(Workspace.id == ctx.job.workspace_id)
        ).one_or_none()
    if ws is None:
        return "", False
    parts = [
        ws.product_name,
        ws.product_description,
        f"Users: {ws.target_users}" if ws.target_users else None,
    ]
    return " - ".join(p for p in parts if p), bool(ws.gemini_fallback)


def _snapshot(ctx: JobContext, run_id: uuid.UUID) -> dict[str, Any]:
    """The run's config snapshot: switches such as IMP-44 and IMP-55 are read from here, so a
    resumed run behaves as it started."""
    with ctx.step() as (db, _queue):
        config = db.execute(
            select(AnalysisRun.config).where(
                AnalysisRun.workspace_id == ctx.job.workspace_id, AnalysisRun.id == run_id
            )
        ).scalar_one_or_none()
    return dict(config or {})


def _fast(config: dict[str, Any]) -> FastClassifier | None:
    """The shipped fast classifier at the threshold the run started with (IMP-55)."""
    chosen = config.get("fast_classifier")
    if not chosen:
        return None
    return replace(shipped(), threshold=float(chosen["threshold"]))


def _begin(ctx: JobContext, run_id: uuid.UUID) -> bool:
    with ctx.step() as (db, _queue):
        status = db.execute(
            select(AnalysisRun.status).where(
                AnalysisRun.workspace_id == ctx.job.workspace_id, AnalysisRun.id == run_id
            )
        ).scalar_one_or_none()
        if status is None or status in FINAL:
            return False
        db.execute(
            update(AnalysisRun)
            .where(AnalysisRun.workspace_id == ctx.job.workspace_id, AnalysisRun.id == run_id)
            .values(status="running", started_at=func.coalesce(AnalysisRun.started_at, func.now()))
        )
    return True


def run_report(db: Any, ws: uuid.UUID, run_id: uuid.UUID) -> dict[str, Any]:
    """Outcome counts (D06 §10.2), from the database."""
    fr, emb, rc = FeedbackRecord, RecordEmbedding, RecordClassification
    eligible = db.execute(
        select(func.count()).where(fr.workspace_id == ws, fr.analysable.is_(True))
    ).scalar_one()
    embedded = db.execute(
        select(func.count())
        .select_from(fr)
        .join(emb, and_(emb.workspace_id == fr.workspace_id, emb.record_id == fr.id))
        .where(
            fr.workspace_id == ws, fr.analysable.is_(True), emb.model_id == CURRENT_EMBEDDING_MODEL
        )
    ).scalar_one()
    statuses = dict(
        db.execute(
            select(rc.status, func.count())
            .where(rc.workspace_id == ws, rc.analysis_run_id == run_id)
            .group_by(rc.status)
        ).all()
    )
    return {
        "eligible": int(eligible),
        "embedded": int(embedded),
        "embedding_failed": int(statuses.get("embedding_failed", 0)),
        "classified": int(statuses.get("classified", 0)),
        # IMP-55: how many of them the fast classifier labelled (the rest came from CP-02)
        "by_classifier": int(
            db.execute(
                select(func.count()).where(
                    rc.workspace_id == ws,
                    rc.analysis_run_id == run_id,
                    rc.method == "classifier",
                )
            ).scalar_one()
        ),
        "unclassified": int(statuses.get("unclassified", 0)),
        "themes": int(
            db.execute(
                select(func.count()).where(Theme.workspace_id == ws, Theme.first_run_id == run_id)
            ).scalar_one()
        ),
        "assigned": int(
            db.execute(
                select(func.count()).where(
                    ThemeMembership.workspace_id == ws, ThemeMembership.analysis_run_id == run_id
                )
            ).scalar_one()
        ),
        "requests": int(
            db.execute(
                select(func.count()).where(
                    AggregatedRequest.workspace_id == ws, AggregatedRequest.first_run_id == run_id
                )
            ).scalar_one()
        ),
        "request_records": int(
            db.execute(
                select(func.count()).where(
                    RequestMembership.workspace_id == ws,
                    RequestMembership.analysis_run_id == run_id,
                )
            ).scalar_one()
        ),
        "categories": {
            str(c): int(n)
            for c, n in db.execute(
                select(rc.category, func.count())
                .where(
                    rc.workspace_id == ws, rc.analysis_run_id == run_id, rc.status == "classified"
                )
                .group_by(rc.category)
            ).all()
        },
        "calls_by_provider": {
            str(provider): int(n)
            for provider, n in db.execute(
                select(LlmCallRecord.provider, func.count())
                .where(
                    LlmCallRecord.workspace_id == ws,
                    LlmCallRecord.job_id
                    == select(AnalysisRun.job_id).where(AnalysisRun.id == run_id).scalar_subquery(),
                    LlmCallRecord.outcome == "ok",
                )
                .group_by(LlmCallRecord.provider)
            ).all()
        },
        "steps": [name for name, _ in STEPS],
    }


def activate(ctx: JobContext, run_id: uuid.UUID) -> dict[str, int]:
    """One transaction: people's work carried over from the previous run (IMP-54), report,
    status and the workspace's current run (SVC-10 step 12)."""
    ws = ctx.job.workspace_id
    with ctx.step() as (db, _queue):
        previous = db.execute(
            select(Workspace.current_analysis_run_id).where(Workspace.id == ws)
        ).scalar_one_or_none()
        carried = carry_over(db, ws, previous, run_id)
        report = {**run_report(db, ws, run_id), "carried_over": carried}
        db.execute(
            update(AnalysisRun)
            .where(AnalysisRun.workspace_id == ws, AnalysisRun.id == run_id)
            .values(status="succeeded", report=report, finished_at=func.now())
        )
        archive_earlier_themes(db, ws, run_id)
        archive_earlier_requests(db, ws, run_id)
        db.execute(
            update(Workspace).where(Workspace.id == ws).values(current_analysis_run_id=run_id)
        )
    logger.info("analysis run succeeded", extra={"analysis_run_id": str(run_id)})
    return {"carried_over": carried}


def _failure_message(exc: Exception) -> str:
    """What the person sees on the run; the exception itself stays in the worker log."""
    if isinstance(exc, ModelUnavailableError):
        return (
            "The analysis stopped because the local AI runtime (Ollama) was not reachable. "
            "Start it, then run the analysis again."
        )
    return (
        "The analysis stopped because of an unexpected error. Run it again; if it stops "
        "again, the worker log has the details."
    )


def _fail(ctx: JobContext, run_id: uuid.UUID, message: str) -> None:
    try:
        with ctx.step() as (db, _queue):
            db.execute(
                update(AnalysisRun)
                .where(AnalysisRun.workspace_id == ctx.job.workspace_id, AnalysisRun.id == run_id)
                .values(status="failed", report={"error": message}, finished_at=func.now())
            )
    except Exception:
        logger.exception("could not mark the analysis run as failed")
