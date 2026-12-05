"""Step ``embed`` (SVC-08, DR-26): a vector for every analysable record that has none for
the current model, in batches of 64, L2-normalised, stored with the model ID.

A failing batch is retried twice (DR-38); then its records are embedded one by one, and a
record that still fails is marked ``embedding_failed`` for this run only (D06 §10.2). Only
masked ``processed_text`` is ever sent to the model (DR-29).
"""

from __future__ import annotations

import logging
import math
import uuid
from typing import Any

from sqlalchemy import and_, exists, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from elucis.ai.ollama import InvalidModelOutputError
from elucis.core.errors import ModelUnavailableError
from elucis.db.models import FeedbackRecord, RecordClassification, RecordEmbedding
from elucis.db.models._common import CURRENT_EMBEDDING_MODEL, EMBEDDING_DIMENSION
from elucis.modules.analysis.config import EMBED_BATCH_SIZE, EMBED_RETRIES
from elucis.modules.analysis.context import RunContext
from elucis.modules.analysis.gateway import ModelGateway, log_call
from elucis.modules.analysis.progress import StepClock, count_rows
from elucis.modules.analysis.tasks import run_concurrently
from elucis.workers.runtime import JobContext

logger = logging.getLogger(__name__)

EmbedErrors = (ModelUnavailableError, InvalidModelOutputError)


def normalise(vector: list[float]) -> list[float]:
    norm = math.sqrt(sum(x * x for x in vector))
    if norm == 0:
        raise InvalidModelOutputError("zero-length embedding")
    return [x / norm for x in vector]


def embed_texts(
    gateway: ModelGateway, texts: list[str], log: Any = None, attempt: int = 1
) -> list[list[float]]:
    """Normalised vectors for texts (also used for request asks in SVC-12)."""
    result = gateway.embed(
        texts, model=CURRENT_EMBEDDING_MODEL, expected_dimension=EMBEDDING_DIMENSION
    )
    if log is not None:
        log(texts, "ok", attempt, result.stats)
    return [normalise(v) for v in result.vectors]


def _pending(ctx: JobContext, run_id: uuid.UUID, limit: int = EMBED_BATCH_SIZE) -> Any:
    fr, emb, rc = FeedbackRecord, RecordEmbedding, RecordClassification
    return (
        select(fr.id, fr.processed_text)
        .where(
            fr.workspace_id == ctx.job.workspace_id,
            fr.analysable.is_(True),
            ~exists().where(
                and_(
                    emb.workspace_id == fr.workspace_id,
                    emb.record_id == fr.id,
                    emb.model_id == CURRENT_EMBEDDING_MODEL,
                )
            ),
            ~exists().where(
                and_(
                    rc.workspace_id == fr.workspace_id,
                    rc.record_id == fr.id,
                    rc.analysis_run_id == run_id,
                )
            ),
        )
        .order_by(fr.created_at, fr.id)
        .limit(limit)
    )


def embed_step(ctx: JobContext, run: RunContext) -> None:
    """Per round of ``run.concurrency`` batches: read (short transaction) -> embed, up to
    ``run.concurrency`` batches at once (no transaction open) -> write the vectors, failures,
    call records and checkpoint together. Concurrency 1 is one batch per round (IMP-49)."""
    run_id, gateway, ws = run.run_id, run.gateway, ctx.job.workspace_id
    with ctx.step() as (db, queue):
        analysable = db.execute(
            select(func.count()).where(
                FeedbackRecord.workspace_id == ws, FeedbackRecord.analysable.is_(True)
            )
        ).scalar_one()
        clock = StepClock("embed", analysable, analysable - count_rows(db, _pending(ctx, run_id)))
        queue.checkpoint(ctx.job, {"step": "embed"}, clock.at())
    done = clock.base
    while True:
        with ctx.step() as (db, _queue):
            batch = db.execute(_pending(ctx, run_id, EMBED_BATCH_SIZE * run.concurrency)).all()
        if not batch:
            return
        ids = [r.id for r in batch]
        texts = [r.processed_text or "" for r in batch]
        calls: list[dict[str, Any]] = []

        def embed_chunk(chunk: list[str]) -> tuple[list[list[float] | None], list[dict[str, Any]]]:
            chunk_calls: list[dict[str, Any]] = []

            def log(inputs: list[str], outcome: str, attempt: int, stats: Any = None) -> None:
                chunk_calls.append(
                    {
                        "workspace_id": ws,
                        "job_id": ctx.job.id,
                        "call_id": "EMBED",
                        "model": CURRENT_EMBEDDING_MODEL,
                        "inputs": inputs,
                        "outcome": outcome,
                        "attempt": attempt,
                        "stats": stats,
                    }
                )

            return _embed_with_fallback(gateway, chunk, log), chunk_calls

        chunks = [texts[s : s + EMBED_BATCH_SIZE] for s in range(0, len(texts), EMBED_BATCH_SIZE)]
        vectors: list[list[float] | None] = []
        for chunk_vectors, chunk_calls in run_concurrently(embed_chunk, chunks, run.concurrency):
            vectors.extend(chunk_vectors)
            calls.extend(chunk_calls)
        stored = [
            {
                "workspace_id": ws,
                "record_id": rid,
                "model_id": CURRENT_EMBEDDING_MODEL,
                "embedding": vec,
            }
            for rid, vec in zip(ids, vectors, strict=True)
            if vec is not None
        ]
        failed = [rid for rid, vec in zip(ids, vectors, strict=True) if vec is None]
        with ctx.step() as (db, queue):
            if stored:
                db.execute(pg_insert(RecordEmbedding).values(stored).on_conflict_do_nothing())
            if failed:
                db.execute(
                    pg_insert(RecordClassification)
                    .values(
                        [
                            {
                                "workspace_id": ws,
                                "analysis_run_id": run_id,
                                "record_id": rid,
                                "status": "embedding_failed",
                            }
                            for rid in failed
                        ]
                    )
                    .on_conflict_do_nothing()
                )
            for entry in calls:
                log_call(db, **entry)
            done += len(batch)
            queue.checkpoint(ctx.job, {"step": "embed"}, clock.at(done))


def embed_with_retries(gateway: ModelGateway, texts: list[str], log: Any) -> list[list[float]]:
    """``embed_texts`` with the first try plus two retries (DR-38); every attempt is logged.
    The last error is raised if all fail. Used for record batches and for request asks, where
    the local runner can drop a call (an "unexpected EOF" seen on a 10,000-record run)."""
    for attempt in range(1, EMBED_RETRIES + 2):
        try:
            return embed_texts(gateway, texts, log, attempt)
        except EmbedErrors as exc:
            log(texts, _outcome(exc), attempt)
            logger.warning("embedding batch failed", extra={"attempt": attempt})
            if attempt == EMBED_RETRIES + 1:
                raise
    raise AssertionError("unreachable")


def _embed_with_fallback(
    gateway: ModelGateway, texts: list[str], log: Any
) -> list[list[float] | None]:
    try:
        return list(embed_with_retries(gateway, texts, log))
    except EmbedErrors:
        pass
    out: list[list[float] | None] = []
    unavailable = 0
    for text in texts:  # one by one, so one bad record cannot sink the batch
        try:
            out.append(embed_texts(gateway, [text], log)[0])
        except EmbedErrors as exc:
            log([text], _outcome(exc), 1)
            unavailable += isinstance(exc, ModelUnavailableError)
            out.append(None)
    if unavailable == len(texts):
        # The runtime itself is down: fail the step (the job retries later) instead of
        # marking every record as failed.
        raise ModelUnavailableError("The embedding model did not answer.")
    return out


def _outcome(exc: Exception) -> str:
    if isinstance(exc, InvalidModelOutputError):
        return "invalid_output"
    return "timeout" if "timed out" in str(exc) else "error"
