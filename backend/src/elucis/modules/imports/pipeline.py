"""The ``ingest`` job (SVC-03, D06 §2): read the stored file in batches, preprocess valid
rows (clean, noise, standardise, mask PII, exact duplicates; ``modules.preprocessing``) and
store them as ``feedback_records``, store rejected rows as ``import_row_errors``, then
reconcile. Metric files (IMP-73) store valid rows as ``metric_observations`` instead, with the
overlap choice made when the import started (``modules.analytics.observations``).

Restartable (DR-39): each batch of 500 rows is one transaction that also saves the cursor,
so a crash resumes at the last committed batch; inserts are keyed by (import, row, segment),
so a repeated batch can never store a row twice (FR-ING-07).

Call chain::

    run_ingest(ctx, settings)
      _start(...)            -> import row 'processing', file, adapter + validator, secret
      _ingest_batch(...)     -> one transaction per 500 rows:
                                validate -> prepare_batch -> insert -> checkpoint
      _finish(...)           -> counts, reconciliation (DR-40), report, final status
"""

from __future__ import annotations

import logging
import time
import uuid
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from functools import partial
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from elucis.core.config import Settings
from elucis.db.models import (
    FeedbackRecord,
    ImportJob,
    ImportRowError,
    SourceFile,
    Workspace,
)
from elucis.db.models import (
    MetricObservation as StoredObservation,
)
from elucis.modules.analytics import observations
from elucis.modules.imports.service import load_source
from elucis.modules.ingestion.adapters.base import ColumnMapping, SourceType
from elucis.modules.ingestion.adapters.file_adapter import FileAdapter
from elucis.modules.ingestion.parsing import parse_rating
from elucis.modules.ingestion.service import open_for_rows
from elucis.modules.ingestion.validation import (
    MetricObservation,
    NormalizedRecord,
    RowError,
    RowValidator,
)
from elucis.modules.preprocessing import pii
from elucis.modules.preprocessing.prepare import BatchContext, prepare_batch
from elucis.modules.preprocessing.standardise import detect_scale
from elucis.security import crypto
from elucis.workers.runtime import JobContext

logger = logging.getLogger(__name__)

BATCH_SIZE = 500  # D03 SVC-03
KEPT, REPLACED = "kept_existing", "replaced"  # metric overlap counts, carried in the cursor
FINAL_STATUSES = frozenset({"completed", "completed_with_errors", "failed", "cancelled"})


class ReconciliationError(Exception):
    """received != imported + rejected + duplicates + filtered + failed (DR-40)."""


@dataclass(slots=True)
class IngestState:
    """What the job carries between batches; saved in ``jobs.cursor`` with every batch."""

    position: int = 0
    flags: Counter[str] = field(default_factory=Counter)
    # IMP-80: seconds spent in each stage, and records changed by cleaning and masking
    seconds: dict[str, float] = field(default_factory=dict)
    changed: Counter[str] = field(default_factory=Counter)

    @classmethod
    def from_cursor(cls, cursor: dict[str, Any]) -> IngestState:
        return cls(
            int(cursor.get("position", 0)),
            Counter(cursor.get("flags", {})),
            {str(k): float(v) for k, v in cursor.get("seconds", {}).items()},
            Counter(cursor.get("changed", {})),
        )

    def to_cursor(self) -> dict[str, Any]:
        return {
            "position": self.position,
            "flags": dict(self.flags),
            "seconds": {k: round(v, 3) for k, v in self.seconds.items()},
            "changed": dict(self.changed),
        }


def run_ingest(ctx: JobContext, settings: Settings) -> str:
    """Job handler. Returns the job's final status."""
    import_id = uuid.UUID(str(ctx.job.payload["import_job_id"]))
    try:
        started = _start(ctx, settings, import_id)
        if started is None:  # gone, or already finished: nothing to do
            return "succeeded"
        adapter, validator, batch_ctx = started
        state = IngestState.from_cursor(ctx.job.cursor)
        total = adapter.item_count
        while state.position < total:
            _ingest_batch(ctx, batch_ctx, adapter, validator, state, total=total)
        metrics = validator.source_type is SourceType.METRICS
        return _finish(ctx, import_id, received=total, state=state, metrics=metrics)
    except Exception as exc:
        if ctx.job.attempts >= ctx.job.max_attempts:  # no retry left: say so on the import
            _mark_failed(ctx, import_id, f"Processing stopped: {type(exc).__name__}.")
        raise


# ---------------------------------------------------------------- stages
def _start(
    ctx: JobContext, settings: Settings, import_id: uuid.UUID
) -> tuple[FileAdapter, RowValidator, BatchContext] | None:
    with ctx.step() as (db, _queue):
        imp = _import(db, ctx.job.workspace_id, import_id)
        if imp is None or imp.status in FINAL_STATUSES:
            return None
        db.execute(
            update(ImportJob)
            .where(ImportJob.workspace_id == imp.workspace_id, ImportJob.id == import_id)
            .values(status="processing", started_at=func.coalesce(ImportJob.started_at, func.now()))
        )
        file_row = db.execute(
            select(SourceFile).where(
                SourceFile.workspace_id == imp.workspace_id, SourceFile.id == imp.source_file_id
            )
        ).scalar_one()
        source_type = SourceType(imp.source_type)
        mapping = ColumnMapping.model_validate(imp.column_mapping)
        src = load_source(settings, file_row)
        encrypted, allowed = db.execute(
            select(Workspace.customer_key_secret, Workspace.mask_allowlist).where(
                Workspace.id == imp.workspace_id
            )
        ).one()
    adapter = open_for_rows(src, source_type, mapping)
    batch_ctx = BatchContext(
        workspace_id=ctx.job.workspace_id,
        import_job_id=import_id,
        customer_secret=crypto.decrypt(settings, bytes(encrypted)),
        rating_scale=_rating_scale(adapter),
    )
    if allowed:  # F-14: the workspace's never-masked names, read when the import starts
        batch_ctx.mask = partial(pii.mask, allow=pii.allow_set(allowed))
    return adapter, RowValidator(adapter, source_type), batch_ctx


def _rating_scale(adapter: FileAdapter) -> float | None:
    """The import's rating scale from its highest plain number (SVC-05, A-24); ratings
    written with their own scale ("4/5", "80%", stars) do not need it."""
    column = adapter.mapping.rating if adapter.mapping else None
    if not column:
        return None
    plain = []
    for raw in adapter.column_values(column):
        rating = parse_rating(raw) if raw else None
        if rating is not None and rating.out_of is None:
            plain.append(rating.value)
    return detect_scale(plain)


def _ingest_batch(
    ctx: JobContext,
    batch_ctx: BatchContext,
    adapter: FileAdapter,
    validator: RowValidator,
    state: IngestState,
    *,
    total: int,
) -> None:
    stop = min(state.position + BATCH_SIZE, total)
    ws, import_id = ctx.job.workspace_id, batch_ctx.import_job_id
    valid: list[NormalizedRecord] = []
    metrics: list[MetricObservation] = []
    errors: list[dict[str, Any]] = []
    flags: Counter[str] = Counter()
    began = time.perf_counter()
    for batch, _cursor in adapter.fetch_range(state.position, stop):
        for item in batch:
            result = validator.validate(item)
            if isinstance(result, RowError):
                errors.append(_rejected_row(ws, import_id, result))
            elif isinstance(result, NormalizedRecord):
                flags.update(result.flags)
                valid.append(result)
            elif isinstance(result, MetricObservation):
                metrics.append(result)
    seconds: defaultdict[str, float] = defaultdict(float)
    seconds["validate"] = time.perf_counter() - began
    batch_ctx.seconds, batch_ctx.changed = defaultdict(float), Counter()
    with ctx.step() as (db, queue):
        if metrics:
            overlap = str(ctx.job.payload.get("metric_overlap", "keep"))
            kept, replaced = observations.write(db, ws, import_id, metrics, overlap)
            flags.update({KEPT: kept, REPLACED: replaced})
        records, failures = prepare_batch(db, batch_ctx, valid)
        errors += failures
        storing = time.perf_counter()
        if records:
            db.execute(
                pg_insert(FeedbackRecord)
                .values(records)
                .on_conflict_do_nothing(
                    index_elements=["workspace_id", "import_job_id", "row_number", "segment_index"]
                )
            )
        if errors:
            db.execute(pg_insert(ImportRowError).values(errors))
        for stage, spent in batch_ctx.seconds.items():
            seconds[stage] += spent
        seconds["store"] += time.perf_counter() - storing
        for stage, spent in state.seconds.items():
            seconds[stage] += spent
        next_state = IngestState(
            stop,
            state.flags + flags,
            dict(seconds),
            state.changed + batch_ctx.changed,
        )
        cursor = next_state.to_cursor()
        queue.checkpoint(
            ctx.job,
            cursor,
            {"processed": stop, "total": total, "seconds": cursor["seconds"]},
        )
    state.position, state.flags = next_state.position, next_state.flags
    state.seconds, state.changed = next_state.seconds, next_state.changed


def _finish(
    ctx: JobContext,
    import_id: uuid.UUID,
    *,
    received: int,
    state: IngestState,
    metrics: bool = False,
) -> str:
    with ctx.step() as (db, _queue):
        build = build_metrics_report if metrics else build_report
        report = build(db, ctx.job.workspace_id, import_id, received, state.flags)
        report["stages"] = {  # IMP-80, measured by this job
            "seconds": {k: round(v, 3) for k, v in state.seconds.items()},
            "cleaned": int(state.changed.get("cleaned", 0)),
            "masked_records": int(state.changed.get("masked", 0)),
        }
        if report["reconciled"]:
            with_errors = report["rejected"] > 0 or report["failed"] > 0
            status = "completed_with_errors" if with_errors else "completed"
        else:
            report["error"] = "Reconciliation error: the counts do not add up to the rows received."
            status = "failed"
        db.execute(
            update(ImportJob)
            .where(ImportJob.workspace_id == ctx.job.workspace_id, ImportJob.id == import_id)
            .values(status=status, report=report, finished_at=func.now())
        )
    logger.info("import finished", extra={"import_job_id": str(import_id), "status": status})
    if status == "failed":
        return "failed"
    return "succeeded_with_errors" if status == "completed_with_errors" else "succeeded"


def _mark_failed(ctx: JobContext, import_id: uuid.UUID, message: str) -> None:
    try:
        with ctx.step() as (db, _queue):
            db.execute(
                update(ImportJob)
                .where(ImportJob.workspace_id == ctx.job.workspace_id, ImportJob.id == import_id)
                .values(status="failed", report={"error": message}, finished_at=func.now())
            )
    except Exception:
        logger.exception("could not mark the import as failed")


# ---------------------------------------------------------------- rows
def _rejected_row(ws: uuid.UUID, import_id: uuid.UUID, error: RowError) -> dict[str, Any]:
    return {
        "workspace_id": ws,
        "import_job_id": import_id,
        "row_number": error.row_number,
        "kind": "rejected",
        "stage": "validation",
        "field": error.field,
        "code": error.code,
        "message": error.message,
    }


def _import(db: Session, ws: uuid.UUID, import_id: uuid.UUID) -> ImportJob | None:
    return db.execute(
        select(ImportJob).where(ImportJob.workspace_id == ws, ImportJob.id == import_id)
    ).scalar_one_or_none()


# ---------------------------------------------------------------- report (D06 §10.1)
def build_report(
    db: Session, ws: uuid.UUID, import_id: uuid.UUID, received: int, flags: Counter[str]
) -> dict[str, Any]:
    """Counts from the database, never from memory, so the identity proves what was stored."""
    fr = FeedbackRecord
    scope = (fr.workspace_id == ws, fr.import_job_id == import_id)
    failed = _count(db, select(func.count()).where(*scope, fr.stage == "failed"))
    reasons: dict[str | None, int] = {
        reason: int(n)
        for reason, n in db.execute(
            select(fr.exclusion_reason, func.count())
            .where(*scope, fr.stage != "failed")
            .group_by(fr.exclusion_reason)
        ).all()
    }
    rejected = _count(
        db,
        select(func.count()).where(
            ImportRowError.workspace_id == ws,
            ImportRowError.import_job_id == import_id,
            ImportRowError.kind == "rejected",
        ),
    )
    imported = reasons.pop(None, 0)
    duplicates = reasons.pop("duplicate", 0)
    filtered = {"noise": reasons.pop("noise", 0), "pii_failed": reasons.pop("pii_failed", 0)}
    filtered.update({str(k): v for k, v in reasons.items()})  # other reasons still counted
    pii: Counter[str] = Counter()
    for (counts,) in db.execute(select(fr.pii_counts).where(*scope)).all():
        pii.update({k: int(v) for k, v in (counts or {}).items()})
    first, last = db.execute(
        select(func.min(fr.occurred_at), func.max(fr.occurred_at)).where(*scope)
    ).one()
    accounted = imported + rejected + duplicates + sum(filtered.values()) + failed
    return {
        "received": received,
        "imported": imported,
        "rejected": rejected,
        "duplicates": duplicates,
        "filtered": filtered,
        "failed": failed,
        "reconciled": accounted == received,
        "flags": dict(flags),
        "pii_masked": dict(pii),
        "date_range": {"from": _iso(first), "to": _iso(last)},
        "not_checked": ["language"],  # a deferred stage, stated rather than implied
    }


def build_metrics_report(
    db: Session, ws: uuid.UUID, import_id: uuid.UUID, received: int, flags: Counter[str]
) -> dict[str, Any]:
    """The report of a metric import (IMP-73), in the same shape as a feedback import.

    ``imported`` counts the observations this import holds (rows it replaced included);
    ``kept_existing`` the rows skipped because the workspace kept its stored value.
    """
    mo = StoredObservation
    scope = (mo.workspace_id == ws, mo.import_job_id == import_id)
    imported = _count(db, select(func.count()).where(*scope))
    metrics = _count(db, select(func.count(func.distinct(mo.metric_id))).where(*scope))
    rejected = _count(
        db,
        select(func.count()).where(
            ImportRowError.workspace_id == ws,
            ImportRowError.import_job_id == import_id,
            ImportRowError.kind == "rejected",
        ),
    )
    first, last = db.execute(
        select(func.min(mo.observed_on), func.max(mo.observed_on)).where(*scope)
    ).one()
    kept = int(flags.get(KEPT, 0))
    return {
        "received": received,
        "imported": imported,
        "rejected": rejected,
        "duplicates": 0,
        "filtered": {},
        "failed": 0,
        "kept_existing": kept,
        "replaced": int(flags.get(REPLACED, 0)),
        "metrics": metrics,
        "reconciled": imported + rejected + kept == received,
        "flags": {},
        "pii_masked": {},
        "date_range": {
            "from": first.isoformat() if first else None,
            "to": last.isoformat() if last else None,
        },
        "not_checked": [],
    }


def _count(db: Session, query: Any) -> int:
    return int(db.execute(query).scalar_one())


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None
