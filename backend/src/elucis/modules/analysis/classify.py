"""Step ``classify`` (SVC-09 Stage B, CP-02): category and sentiment for every embedded,
analysable record, in batches of 20 with stable keys ``r1..r20`` (ADR-07). CP-02 1.1.0
answers one "<category> <sentiment>" value per key, from a schema that lists every key and
every allowed value, so a reply cannot drop a key or invent a label (IMP-56).

Cold start (D03 SVC-09): there is no labelled training split yet, so the calibrated
classifier (Stage A) and confidence calibration are not used; every label comes from CP-02
with ``method='llm'`` and no confidence (IMP-33). A batch whose reply is invalid after
retries is classified record by record; a record that still fails is ``unclassified``.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import and_, exists, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from elucis.ai.prompts import CP02, cp02_schema, render_records
from elucis.db.models import FeedbackRecord, RecordClassification, RecordEmbedding
from elucis.db.models._common import CURRENT_EMBEDDING_MODEL
from elucis.modules.analysis.context import RunContext
from elucis.modules.analysis.tasks import (
    TaskContext,
    flush_calls,
    register_prompts,
    run_concurrently,
    run_task,
)
from elucis.workers.runtime import JobContext

BATCH = 20  # D04 CP-02 says 10; 20 measured with the 1.1.0 output (IMP-56)


def _pending(ws: uuid.UUID, run_id: uuid.UUID, limit: int = BATCH) -> Any:
    fr, emb, rc = FeedbackRecord, RecordEmbedding, RecordClassification
    return (
        select(fr.id, fr.processed_text)
        .join(
            emb,
            and_(
                emb.workspace_id == fr.workspace_id,
                emb.record_id == fr.id,
                emb.model_id == CURRENT_EMBEDDING_MODEL,
            ),
        )
        .where(
            fr.workspace_id == ws,
            fr.analysable.is_(True),
            ~exists().where(
                and_(
                    rc.workspace_id == fr.workspace_id,
                    rc.record_id == fr.id,
                    rc.analysis_run_id == run_id,
                )
            ),
        )
        .order_by(fr.created_at, fr.row_number, fr.segment_index, fr.id)
        .limit(limit)
    )


def split_label(value: str) -> tuple[str, str]:
    """``"bug_report negative"`` -> ``("bug_report", "negative")``."""
    category, sentiment = value.split(" ", 1)
    return category, sentiment


def classify_batch(tc: TaskContext, texts: list[str]) -> list[tuple[str, str] | None]:
    """[(category, sentiment)] per text, ``None`` where the model gave no valid label."""
    keys = [f"r{i + 1}" for i in range(len(texts))]
    out = run_task(
        tc, CP02, render_records(list(zip(keys, texts, strict=True))), cp02_schema(len(texts))
    )
    if out is not None:  # every key and value is guaranteed by the schema (AIR-01)
        got = out.model_dump()
        return [split_label(got[k]) for k in keys]
    if len(texts) == 1:
        return [None]
    return [classify_batch(tc, [t])[0] for t in texts]  # one by one (D04 CP-02 fallback)


def classify_step(ctx: JobContext, run: RunContext) -> None:
    """Per round of ``run.concurrency`` batches: read (short transaction) -> CP-02 calls, up to
    ``run.concurrency`` at once (no transaction open) -> write the labels, the call records and
    the checkpoint together. With concurrency 1 a round is one batch, as before IMP-49."""
    ws, run_id = ctx.job.workspace_id, run.run_id
    with ctx.step() as (db, _queue):
        prompt_ids = register_prompts(db, CP02)
    done = 0
    while True:
        with ctx.step() as (db, _queue):
            batch = db.execute(_pending(ws, run_id, BATCH * run.concurrency)).all()
        if not batch:
            return
        chunks = [batch[s : s + BATCH] for s in range(0, len(batch), BATCH)]
        contexts = [
            TaskContext(
                run.gateway,
                ws,
                ctx.job.id,
                run.chat_model,
                prompt_ids,
                fallback=run.fallback,
                fallback_model=run.fallback_model,
            )
            for _ in chunks
        ]
        results = run_concurrently(
            lambda pair: classify_batch(pair[0], [r.processed_text or "" for r in pair[1]]),
            list(zip(contexts, chunks, strict=True)),
            run.concurrency,
        )
        labels = [label for chunk_labels in results for label in chunk_labels]
        rows = []
        for record, label in zip(batch, labels, strict=True):
            row: dict[str, Any] = {
                "workspace_id": ws,
                "analysis_run_id": run_id,
                "record_id": record.id,
                "status": "unclassified",
                "category": None,
                "sentiment": None,
                "method": None,
            }
            if label is not None:
                row.update(status="classified", category=label[0], sentiment=label[1], method="llm")
            rows.append(row)
        with ctx.step() as (db, queue):
            db.execute(pg_insert(RecordClassification).values(rows).on_conflict_do_nothing())
            for tc in contexts:
                flush_calls(db, tc)
            done += len(batch)
            queue.checkpoint(
                ctx.job, {"step": "classify"}, {"step": "classify", "classified": done}
            )
