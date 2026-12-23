"""Step ``classify`` (SVC-09 Stage B, CP-02): category and sentiment for every embedded,
analysable record, in batches of 20 with stable keys ``r1..r20`` (ADR-07). CP-02 1.1.0
answers one "<category> <sentiment>" value per key, from a schema that lists every key and
every allowed value, so a reply cannot drop a key or invent a label (IMP-56).

By default (cold start, IMP-33) every label comes from CP-02 with ``method='llm'`` and no
confidence. With the fast classifier switched on for the run (Stage A, IMP-55), a
record both of its calibrated models are sure about is labelled from its embedding instead,
with ``method='classifier'``, its confidence and ``calibrated=true``; the rest go to CP-02.
A batch whose reply is invalid after retries is classified record by record; a record that
still fails is ``unclassified``.

Every classified row also gets review scores (IMP-59) from the shipped calibrated classifier,
whatever labelled it: its probability for the row's category (``classifier_agreement``), how
strongly it contradicts the row on issue or request (``classifier_disagreement``) and its
probability for the sentiment (``classifier_sentiment_agreement``). They order the review
queue; they never change a label.
"""

from __future__ import annotations

import uuid
from typing import Any

import numpy as np
from sqlalchemy import and_, exists, func, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from elucis.ai.prompts import CP02, cp02_schema, render_records
from elucis.db.models import FeedbackRecord, RecordClassification, RecordEmbedding
from elucis.db.models._common import CURRENT_EMBEDDING_MODEL
from elucis.modules.analysis.context import RunContext
from elucis.modules.analysis.fast_classifier import FastClassifier, FastLabel, shipped
from elucis.modules.analysis.progress import StepClock, count_rows
from elucis.modules.analysis.tasks import (
    TaskContext,
    flush_calls,
    register_prompts,
    run_concurrently,
    run_task,
)
from elucis.workers.runtime import JobContext

BATCH = 20  # D04 CP-02 says 10; 20 measured with the 1.1.0 output (IMP-56)
# With the fast classifier on, read this many rounds of records at once, so the records left
# for CP-02 still fill its rounds of calls.
WINDOW = 4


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


def _vectors(db: Session, ws: uuid.UUID, ids: list[uuid.UUID]) -> dict[uuid.UUID, np.ndarray]:
    """The records' embeddings from the current embedding model."""
    emb = RecordEmbedding
    found = db.execute(
        select(emb.record_id, emb.embedding).where(
            emb.workspace_id == ws,
            emb.model_id == CURRENT_EMBEDDING_MODEL,
            emb.record_id.in_(ids),
        )
    ).all()
    return {rid: np.asarray(v, dtype=np.float32) for rid, v in found}


def _fast_labels(
    fast: FastClassifier, vectors: dict[uuid.UUID, np.ndarray]
) -> dict[uuid.UUID, FastLabel]:
    """The fast classifier's labels for the records it is sure about (IMP-55)."""
    if not vectors or fast.embedding_model != CURRENT_EMBEDDING_MODEL:
        return {}
    ids = list(vectors)
    labels = fast.label(np.array([vectors[i] for i in ids]))
    return {rid: label for rid, label in zip(ids, labels, strict=True) if label}


def _review_scores(rows: list[dict[str, Any]], vectors: dict[uuid.UUID, np.ndarray]) -> None:
    """The review scores of every classified row (IMP-59), from the shipped calibrated
    classifier: they order the review queue and never change a label."""
    scorer = shipped()
    if scorer.embedding_model != CURRENT_EMBEDDING_MODEL:
        return
    scored = [r for r in rows if r["status"] == "classified" and r["record_id"] in vectors]
    values = scorer.review_scores(
        np.array([vectors[r["record_id"]] for r in scored]),
        [(r["category"], r["sentiment"]) for r in scored],
    )
    for row, value in zip(scored, values, strict=True):
        row.update(
            classifier_agreement=min(max(value.category, 0.0), 1.0),
            classifier_disagreement=min(max(value.disagreement, 0.0), 1.0),
            classifier_sentiment_agreement=min(max(value.sentiment, 0.0), 1.0),
        )


REUSE_LABELS = text(
    """
    WITH source AS (
        SELECT s.*, row_number() OVER (
                   ORDER BY fr.created_at, fr.row_number, fr.segment_index, fr.id) AS pos,
               count(*) OVER () AS total
        FROM record_classifications s
        JOIN feedback_records fr
          ON fr.workspace_id = s.workspace_id AND fr.id = s.record_id AND fr.analysable
        WHERE s.workspace_id = :ws AND s.analysis_run_id = :source AND s.status = 'classified'
          AND EXISTS (SELECT 1 FROM record_embeddings e WHERE e.workspace_id = s.workspace_id
                      AND e.record_id = s.record_id AND e.model_id = :model)
    )
    INSERT INTO record_classifications (workspace_id, analysis_run_id, record_id, status,
        category, sentiment, sarcasm, method, confidence, calibrated, classifier_agreement,
        classifier_disagreement, classifier_sentiment_agreement)
    SELECT workspace_id, :run, record_id, status, category, sentiment, sarcasm, method,
        confidence, calibrated, classifier_agreement, classifier_disagreement,
        classifier_sentiment_agreement
    FROM source
    WHERE pos <= (total / :batch) * :batch
    ON CONFLICT DO NOTHING
    """
)

REUSED_COUNT = text(
    """
    WITH source AS (
        SELECT s.*, row_number() OVER (
                   ORDER BY fr.created_at, fr.row_number, fr.segment_index, fr.id) AS pos,
               count(*) OVER () AS total
        FROM record_classifications s
        JOIN feedback_records fr
          ON fr.workspace_id = s.workspace_id AND fr.id = s.record_id AND fr.analysable
        WHERE s.workspace_id = :ws AND s.analysis_run_id = :source AND s.status = 'classified'
          AND EXISTS (SELECT 1 FROM record_embeddings e WHERE e.workspace_id = s.workspace_id
                      AND e.record_id = s.record_id AND e.model_id = :model)
    )
    SELECT count(*) FROM source s
    WHERE s.pos <= (s.total / :batch) * :batch
      AND EXISTS (SELECT 1 FROM record_classifications r WHERE r.workspace_id = :ws
                  AND r.analysis_run_id = :run AND r.record_id = s.record_id)
    """
)


def reuse_labels(db: Session, ws: uuid.UUID, run: RunContext) -> None:
    """IMP-86: a record's text never changes after import, so a label the source run stored
    under the same models and prompts can be kept. CP-02 reads records in batches of
    ``BATCH`` and its labels depend on a record's batch neighbours, so only whole batches are
    kept: the source run's last, partial batch is asked again together with the new records,
    and every batch of new records then holds the same records as in a full run. Copied
    first, so only the rest go to the fast classifier and CP-02. Idempotent."""
    if run.reuse_from is not None:
        db.execute(
            REUSE_LABELS,
            {
                "run": run.run_id,
                "ws": ws,
                "source": run.reuse_from,
                "model": CURRENT_EMBEDDING_MODEL,
                "batch": BATCH,
            },
        )


def reused_count(db: Session, ws: uuid.UUID, run_id: uuid.UUID, source: uuid.UUID) -> int:
    """How many of the run's labels ``reuse_labels`` copied: the same whole batches."""
    params = {"ws": ws, "source": source, "model": CURRENT_EMBEDDING_MODEL, "batch": BATCH}
    return int(db.execute(REUSED_COUNT, {**params, "run": run_id}).scalar_one())


def classify_step(ctx: JobContext, run: RunContext) -> None:
    """Per round of ``run.concurrency`` batches: read (short transaction; the fast classifier,
    if on, labels what it is sure about) -> CP-02 calls for the rest, up to ``run.concurrency``
    at once (no transaction open) -> write the labels, the call records and the checkpoint
    together. With concurrency 1 a round is one batch, as before IMP-49."""
    ws, run_id = ctx.job.workspace_id, run.run_id
    with ctx.step() as (db, queue):
        prompt_ids = register_prompts(db, CP02)
        reuse_labels(db, ws, run)
        rc = RecordClassification
        base = db.execute(
            select(func.count()).where(
                rc.workspace_id == ws,
                rc.analysis_run_id == run_id,
                rc.status != "embedding_failed",
            )
        ).scalar_one()
        clock = StepClock("classify", base + count_rows(db, _pending(ws, run_id)), base)
        queue.checkpoint(ctx.job, {"step": "classify"}, clock.at())
    done = clock.base
    window = BATCH * run.concurrency * (WINDOW if run.fast else 1)
    while True:
        with ctx.step() as (db, _queue):
            batch = db.execute(_pending(ws, run_id, window)).all()
            vectors = _vectors(db, ws, [r.id for r in batch]) if batch else {}
            fast = _fast_labels(run.fast, vectors) if run.fast is not None else {}
        if not batch:
            return
        to_llm = [r for r in batch if r.id not in fast]
        chunks = [to_llm[s : s + BATCH] for s in range(0, len(to_llm), BATCH)]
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
        llm = {
            record.id: label
            for chunk, chunk_labels in zip(chunks, results, strict=True)
            for record, label in zip(chunk, chunk_labels, strict=True)
        }
        rows = []
        for record in batch:
            row: dict[str, Any] = {
                "workspace_id": ws,
                "analysis_run_id": run_id,
                "record_id": record.id,
                "status": "unclassified",
                "category": None,
                "sentiment": None,
                "method": None,
                "confidence": None,
                "calibrated": False,
                "classifier_agreement": None,
                "classifier_disagreement": None,
                "classifier_sentiment_agreement": None,
            }
            sure = fast.get(record.id)
            label = llm.get(record.id)
            if sure is not None:
                row.update(
                    status="classified",
                    category=sure.category,
                    sentiment=sure.sentiment,
                    method="classifier",
                    confidence=round(sure.confidence, 4),
                    calibrated=True,
                )
            elif label is not None:
                row.update(status="classified", category=label[0], sentiment=label[1], method="llm")
            rows.append(row)
        _review_scores(rows, vectors)
        with ctx.step() as (db, queue):
            db.execute(pg_insert(RecordClassification).values(rows).on_conflict_do_nothing())
            for tc in contexts:
                flush_calls(db, tc)
            done += len(batch)
            queue.checkpoint(ctx.job, {"step": "classify"}, clock.at(done))
