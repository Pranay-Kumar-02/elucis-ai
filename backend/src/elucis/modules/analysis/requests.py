"""Step ``requests`` (SVC-12, CP-04(a)): feature-request detection and grouping.

1. **Candidates** (D03 SVC-12): records CP-02 labelled ``feature_request``, plus classified
   records with a request cue ("please add", "would be great if", "I wish", "can you add").
2. **Canonical ask**: CP-04 rewrites each candidate as one ask of at most 12 words, in
   batches of 10 with keys ``r1..r10``. When the call fails even record by record, the
   cleaned text cut to 12 words is used and the membership is marked ``low_confidence``.
3. **Grouping**: the asks are embedded (not stored) and grouped by agglomerative
   clustering, cosine distance, average linkage, ``distance_threshold = 0.25``. The group's
   title is the ask closest to the group's centroid.

Deferred (IMP-34): the CP-04(b) same-or-different check for borderline pairs, request
identity across runs, renames. Every run makes new request groups; earlier ones are
archived on activation.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import replace
from typing import Any

import numpy as np
from sklearn.cluster import AgglomerativeClustering
from sqlalchemy import and_, delete, select, update

from elucis.ai.prompts import CP04, Cp04Out, render_records
from elucis.db.models import (
    AggregatedRequest,
    FeedbackRecord,
    RecordClassification,
    RequestMembership,
)
from elucis.db.models._common import CURRENT_EMBEDDING_MODEL
from elucis.modules.analysis.context import RunContext
from elucis.modules.analysis.embedding import embed_with_retries
from elucis.modules.analysis.progress import StepClock
from elucis.modules.analysis.tasks import (
    OutputRuleError,
    TaskContext,
    flush_calls,
    register_prompts,
    run_concurrently,
    run_task,
)
from elucis.workers.runtime import JobContext

BATCH = 10
MAX_ASK_WORDS = 12  # D07 CHECK on request_memberships.canonical_ask
DISTANCE_THRESHOLD = 0.25  # D03 SVC-12, tuned on labelled pairs later (step 8)
REQUEST_CUES = re.compile(
    r"\b(please add|would be (?:great|nice) if|i wish|can you (?:please )?add|could you add|"
    r"it would be (?:great|nice) to|please (?:make|support|let|allow)|would love)\b",
    re.IGNORECASE,
)

_CONTACT = r"(?:\[(?:EMAIL|PHONE)\]|\+?\d[\d\s().-]{5,}\d)"
# "Contact me at [EMAIL] or call [PHONE]", "my number is [PHONE]": how to reach the customer,
# never what they ask for (IMP-78). The clause must hold a masked or written contact detail.
CONTACT_LINE = re.compile(
    r"(?:\b(?:please|you can|feel free to)\s+)?"
    r"\b(?:(?:contact|call|e-?mail|text|phone|ring|reach|message|write(?: to)?)\s+(?:me|us)"
    rf"|my\s+(?:e-?mail|phone|number|mobile|cell)(?:\s+\w+)?\s+is)\b[^.!?\n]*{_CONTACT}[.!?]*",
    re.IGNORECASE,
)


def without_contact_lines(text: str) -> str:
    """The feedback without its contact details; empty when nothing else was said."""
    rest = CONTACT_LINE.sub(" ", text)
    if rest == text:
        return text
    words = re.sub(r"\[[A-Z]+\]", " ", rest)
    return " ".join(rest.split()) if re.search(r"[^\W\d_]{2,}", words) else ""


def is_candidate(category: str | None, text: str) -> bool:
    return category == "feature_request" or bool(REQUEST_CUES.search(text))


def cut_words(text: str, limit: int = MAX_ASK_WORDS) -> str:
    return " ".join(text.split()[:limit])


def ask_rules(keys: list[str]) -> Any:
    def check(out: Cp04Out) -> None:
        got = [i.key for i in out.items]
        if sorted(got) != sorted(keys):
            raise OutputRuleError(f"expected the keys {keys} exactly once, got {got}")
        long = [i.key for i in out.items if len(i.ask.split()) > MAX_ASK_WORDS]
        if long:
            raise OutputRuleError(f"asks for {long} have more than {MAX_ASK_WORDS} words")

    return check


def canonical_asks(tc: TaskContext, texts: list[str]) -> list[str | None]:
    keys = [f"r{i + 1}" for i in range(len(texts))]
    out = run_task(
        tc, CP04, render_records(list(zip(keys, texts, strict=True))), Cp04Out, ask_rules(keys)
    )
    if out is not None:
        by_key = {i.key: i.ask.strip().rstrip(".") for i in out.items}
        return [by_key[k] for k in keys]
    if len(texts) == 1:
        return [None]
    return [canonical_asks(tc, [t])[0] for t in texts]


def group_asks(
    vectors: np.ndarray, threshold: float = DISTANCE_THRESHOLD, linkage: str = "average"
) -> np.ndarray:
    """Cluster labels for L2-normalised ask vectors (every ask gets a group). The defaults
    are the production settings; the EXP-06 sweep varies them on labelled pairs."""
    if len(vectors) == 1:
        return np.zeros(1, dtype=int)
    model = AgglomerativeClustering(
        n_clusters=None, metric="cosine", linkage=linkage, distance_threshold=threshold
    )
    return np.asarray(model.fit_predict(vectors))


def reused_asks(
    db: Any, ws: uuid.UUID, source: uuid.UUID, record_ids: list[uuid.UUID]
) -> dict[uuid.UUID, str]:
    """IMP-86: the asks CP-04 wrote in the source run for these records (not the fallbacks
    cut from the text, which are asked again)."""
    rm = RequestMembership
    rows = db.execute(
        select(rm.record_id, rm.canonical_ask).where(
            rm.workspace_id == ws,
            rm.analysis_run_id == source,
            rm.low_confidence.is_(False),
            rm.record_id.in_(record_ids),
        )
    ).all()
    return {r.record_id: r.canonical_ask for r in rows}


def _reuse(
    ctx: JobContext, run: RunContext, candidates: list[tuple[uuid.UUID, str]]
) -> tuple[list[int], list[str]]:
    """The candidates still to ask CP-04 about, and the asks so far (reused ones filled in)."""
    reused: dict[uuid.UUID, str] = {}
    if run.reuse_from is not None and candidates:
        with ctx.step() as (db, _queue):
            reused = reused_asks(
                db, ctx.job.workspace_id, run.reuse_from, [c[0] for c in candidates]
            )
    todo = [i for i, (record_id, _t) in enumerate(candidates) if record_id not in reused]
    return todo, [reused.get(record_id, "") for record_id, _t in candidates]


def requests_step(ctx: JobContext, run: RunContext) -> None:
    """Read the candidates (short transaction) -> CP-04 asks and their embeddings (no
    transaction open) -> write the groups, memberships and call records together."""
    ws, run_id = ctx.job.workspace_id, run.run_id
    fr, rc = FeedbackRecord, RecordClassification
    with ctx.step() as (db, _queue):
        prompt_ids = register_prompts(db, CP04)
        rows = db.execute(
            select(fr.id, fr.processed_text, rc.category)
            .join(rc, and_(rc.workspace_id == fr.workspace_id, rc.record_id == fr.id))
            .where(rc.workspace_id == ws, rc.analysis_run_id == run_id, rc.status == "classified")
            .order_by(fr.created_at, fr.row_number, fr.segment_index, fr.id)
        ).all()
    candidates = [
        (r.id, said)
        for r in rows
        if (said := without_contact_lines(r.processed_text or ""))
        and is_candidate(r.category, said)
    ]
    tc = TaskContext(
        run.gateway,
        ws,
        ctx.job.id,
        run.chat_model,
        prompt_ids,
        fallback=run.fallback,
        fallback_model=run.fallback_model,
    )
    todo, asks = _reuse(ctx, run, candidates)
    low: list[bool] = [False] * len(candidates)
    groups: list[tuple[str, list[int]]] = []
    clock = StepClock("requests", len(candidates), len(candidates) - len(todo))
    with ctx.step() as (_db, queue):
        queue.checkpoint(ctx.job, {"step": "requests"}, clock.at())
    if candidates:
        slots = [todo[start : start + BATCH] for start in range(0, len(todo), BATCH)]
        chunks = [[candidates[i][1] for i in slot] for slot in slots]
        contexts = [replace(tc, pending=[]) for _ in chunks]
        asked = clock.base

        def report(index: int) -> None:
            """Progress only; the step's results are still written together at the end."""
            nonlocal asked
            asked += len(chunks[index])
            with ctx.step() as (_db, queue):
                queue.checkpoint(ctx.job, {"step": "requests"}, clock.at(asked))

        results = run_concurrently(
            lambda pair: canonical_asks(*pair),
            list(zip(contexts, chunks, strict=True)),
            run.concurrency,
            on_done=report,
        )
        for chunk_tc in contexts:
            tc.pending.extend(chunk_tc.pending)
        for slot, texts, chunk_asks in zip(slots, chunks, results, strict=True):
            for i, text, ask in zip(slot, texts, chunk_asks, strict=True):
                asks[i] = cut_words(ask) if ask else cut_words(text)
                low[i] = ask is None

        def log(inputs: list[str], outcome: str, attempt: int, stats: Any = None) -> None:
            tc.pending.append(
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

        vectors = np.array(
            [
                v
                for start in range(0, len(asks), 64)
                for v in embed_with_retries(run.gateway, asks[start : start + 64], log)
            ]
        )
        labels = group_asks(vectors)
        for label in sorted(set(labels.tolist())):
            members = np.flatnonzero(labels == label)
            centroid = vectors[members].mean(axis=0)
            title = asks[int(members[np.argmax(vectors[members] @ centroid)])]
            groups.append((title, [int(i) for i in members]))
    with ctx.step() as (db, queue):
        # Idempotent: a retried step replaces this run's request groups.
        db.execute(
            delete(RequestMembership).where(
                RequestMembership.workspace_id == ws, RequestMembership.analysis_run_id == run_id
            )
        )
        db.execute(
            delete(AggregatedRequest).where(
                AggregatedRequest.workspace_id == ws, AggregatedRequest.first_run_id == run_id
            )
        )
        for title, indexes in groups:
            request_id = uuid.uuid4()
            db.add(
                AggregatedRequest(
                    id=request_id,
                    workspace_id=ws,
                    title=title,
                    first_run_id=run_id,
                    last_run_id=run_id,
                )
            )
            db.flush()
            db.add_all(
                RequestMembership(
                    workspace_id=ws,
                    analysis_run_id=run_id,
                    request_id=request_id,
                    record_id=candidates[i][0],
                    canonical_ask=asks[i],
                    low_confidence=low[i],
                )
                for i in indexes
            )
        flush_calls(db, tc)
        queue.checkpoint(ctx.job, {"step": "requests"}, clock.at(len(candidates)))


def archive_earlier_requests(db: Any, ws: uuid.UUID, run_id: uuid.UUID) -> None:
    db.execute(
        update(AggregatedRequest)
        .where(
            AggregatedRequest.workspace_id == ws,
            AggregatedRequest.last_run_id != run_id,
            AggregatedRequest.status == "active",
        )
        .values(status="archived")
    )
