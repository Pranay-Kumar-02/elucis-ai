"""The stage timeline of an analysis run (IMP-80): what each stage did and how long it took.

Stored in ``analysis_runs.stages``, one entry per stage, written by the worker::

    {
        "embed": {
            "status": "done",
            "started_at": ...,
            "finished_at": ...,
            "attempt": 1,
            "counts": {"embedded": 1585, "failed": 0},
        }
    }

* ``started_at`` is the first time the stage started; a retried stage keeps it, so the
  stage's time includes the wait before the retry and ``attempt`` says it was retried.
* ``counts`` are read from the database when the stage finishes, never from memory, so they
  are what the stage stored.
* A failed attempt marks the stage ``retrying`` (the job will run again) or ``failed`` (no
  attempt left), with the message a person sees; the exception stays in the worker log.

Each write is its own short transaction, separate from the stage's results: a timeline entry
can never hold back or roll back a result.
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import and_, func, select, update
from sqlalchemy.orm import Session, aliased

from elucis.db.models import (
    AggregatedRequest,
    AnalysisRun,
    FeedbackRecord,
    RecordClassification,
    RecordEmbedding,
    RequestMembership,
    Theme,
    ThemeMembership,
)
from elucis.db.models._common import CURRENT_EMBEDDING_MODEL
from elucis.modules.analysis.classify import reused_count
from elucis.workers.runtime import JobContext

logger = logging.getLogger(__name__)

# The run's stages in order: the spam screen, the orchestrator's STEPS, then activation.
ORDER = ("screen", "embed", "classify", "cluster", "stats", "name", "requests", "activate")


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _write(ctx: JobContext, run_id: uuid.UUID, name: str, changes: dict[str, Any]) -> None:
    """Merge ``changes`` into one stage's entry. Never raises: the timeline is a record of the
    run, and a failure to write it must not stop the run."""
    try:
        with ctx.step() as (db, _queue):
            stages = db.execute(
                select(AnalysisRun.stages)
                .where(AnalysisRun.workspace_id == ctx.job.workspace_id, AnalysisRun.id == run_id)
                .with_for_update()
            ).scalar_one_or_none()
            if stages is None:
                return
            entry = {**stages.get(name, {}), **changes}
            db.execute(
                update(AnalysisRun)
                .where(AnalysisRun.workspace_id == ctx.job.workspace_id, AnalysisRun.id == run_id)
                .values(stages={**stages, name: entry})
            )
    except Exception:
        logger.exception("could not record the stage", extra={"stage": name})


def started(ctx: JobContext, run_id: uuid.UUID, name: str, existing: dict[str, Any]) -> None:
    first = existing.get(name, {}).get("started_at")
    _write(
        ctx,
        run_id,
        name,
        {
            "status": "running",
            "started_at": first or _now(),
            "attempt": ctx.job.attempts,
            "error": None,
        },
    )


def finished(ctx: JobContext, run_id: uuid.UUID, name: str, counts: dict[str, int]) -> None:
    _write(ctx, run_id, name, {"status": "done", "finished_at": _now(), "counts": counts})


def failed(ctx: JobContext, run_id: uuid.UUID, name: str, message: str, *, retrying: bool) -> None:
    _write(
        ctx,
        run_id,
        name,
        {"status": "retrying" if retrying else "failed", "error": message, "failed_at": _now()},
    )


def read(ctx: JobContext, run_id: uuid.UUID) -> dict[str, Any]:
    with ctx.step() as (db, _queue):
        stages = db.execute(
            select(AnalysisRun.stages).where(
                AnalysisRun.workspace_id == ctx.job.workspace_id, AnalysisRun.id == run_id
            )
        ).scalar_one_or_none()
    return dict(stages or {})


def _source(db: Session, ws: uuid.UUID, run_id: uuid.UUID) -> uuid.UUID | None:
    """The run an incremental run reused labels and asks from (IMP-86), if any."""
    config = db.execute(
        select(AnalysisRun.config).where(AnalysisRun.workspace_id == ws, AnalysisRun.id == run_id)
    ).scalar_one_or_none()
    source = (config or {}).get("reuse_from")
    return uuid.UUID(source) if source else None


def counts(db: Session, ws: uuid.UUID, run_id: uuid.UUID, name: str) -> dict[str, int]:
    """What a finished stage stored, measured from the database (the screen's own counts come
    from its result, see the orchestrator)."""
    rc, fr = RecordClassification, FeedbackRecord

    def n(query: Any) -> int:
        return int(db.execute(query).scalar_one())

    if name == "embed":
        embedded = n(
            select(func.count())
            .select_from(fr)
            .join(
                RecordEmbedding,
                and_(
                    RecordEmbedding.workspace_id == fr.workspace_id,
                    RecordEmbedding.record_id == fr.id,
                ),
            )
            .where(
                fr.workspace_id == ws,
                fr.analysable.is_(True),
                RecordEmbedding.model_id == CURRENT_EMBEDDING_MODEL,
            )
        )
        failed_ = n(
            select(func.count()).where(
                rc.workspace_id == ws,
                rc.analysis_run_id == run_id,
                rc.status == "embedding_failed",
            )
        )
        return {"embedded": embedded, "failed": failed_}
    if name == "classify":
        by_status = dict(
            db.execute(
                select(rc.status, func.count())
                .where(rc.workspace_id == ws, rc.analysis_run_id == run_id)
                .group_by(rc.status)
            ).all()
        )
        by_classifier = n(
            select(func.count()).where(
                rc.workspace_id == ws, rc.analysis_run_id == run_id, rc.method == "classifier"
            )
        )
        found = {
            "labelled": int(by_status.get("classified", 0)),
            "by_classifier": by_classifier,
            "unlabelled": int(by_status.get("unclassified", 0)),
        }
        source = _source(db, ws, run_id)
        if source is not None:  # IMP-86: labels copied from the source run
            found["reused"] = reused_count(db, ws, run_id, source)
        return found
    if name in {"cluster", "stats", "name"}:
        themes = n(
            select(func.count()).where(Theme.workspace_id == ws, Theme.first_run_id == run_id)
        )
        grouped = n(
            select(func.count()).where(
                ThemeMembership.workspace_id == ws, ThemeMembership.analysis_run_id == run_id
            )
        )
        return {"themes": themes, "grouped": grouped}
    if name == "requests":
        groups = n(
            select(func.count()).where(
                AggregatedRequest.workspace_id == ws, AggregatedRequest.first_run_id == run_id
            )
        )
        records = n(
            select(func.count()).where(
                RequestMembership.workspace_id == ws, RequestMembership.analysis_run_id == run_id
            )
        )
        found = {"request_groups": groups, "requests": records}
        source = _source(db, ws, run_id)
        if source is not None:
            prior = aliased(RequestMembership)
            rm = RequestMembership
            found["reused"] = n(
                select(func.count())
                .select_from(rm)
                .join(
                    prior,
                    and_(prior.workspace_id == rm.workspace_id, prior.record_id == rm.record_id),
                )
                .where(
                    rm.workspace_id == ws,
                    rm.analysis_run_id == run_id,
                    prior.analysis_run_id == source,
                    prior.low_confidence.is_(False),
                )
            )
        return found
    return {}
