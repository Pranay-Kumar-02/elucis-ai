"""Review queue (IMP-59, proposed): people check the model's labels, least certain first, and
their labels are kept as versioned ``human_labels``, apart from model output.

Call chain::

    queue(db, ctx, filters)            -> ReviewQueueOut, from the current run
    detail(db, ctx, record_id)         -> ReviewDetailOut, with how the label came about
    save_label(db, ctx, record_id, l)  -> ReviewDetailOut; a new version, audited
    export_jsonl(db, ctx)              -> (filename, JSON Lines), newest version per record

A review never touches ``record_classifications``; no analysis run reads or writes
``human_labels``, so a person's label survives every new run.
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from typing import Any

import numpy as np
from sqlalchemy import and_, case, exists, func, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from elucis.ai.prompts import ISSUE_CATEGORIES
from elucis.core.errors import ConflictError, NotFoundError
from elucis.db.models import (
    AggregatedRequest,
    AnalysisRun,
    FeedbackRecord,
    HumanLabel,
    LlmCallRecord,
    PromptVersion,
    RecordClassification,
    RecordEmbedding,
    RequestMembership,
    Theme,
    ThemeMembership,
    User,
    Workspace,
)
from elucis.db.models._common import CURRENT_EMBEDDING_MODEL
from elucis.modules.analysis.fast_classifier import shipped
from elucis.modules.audit.recorder import record
from elucis.modules.identity.context import WorkspaceContext
from elucis.modules.review.schemas import (
    Alternative,
    Disagreement,
    FlaggedItemOut,
    FlaggedOut,
    HumanLabelOut,
    LabelIn,
    Method,
    ModelLabelOut,
    ReviewDetailOut,
    ReviewItemOut,
    ReviewQueueOut,
    Status,
    WhyOut,
)

PAGE_MAX = 100


def _current_run(db: Session, ws: uuid.UUID) -> uuid.UUID | None:
    return db.execute(
        select(Workspace.current_analysis_run_id).where(Workspace.id == ws)
    ).scalar_one_or_none()


def _newest_labels(ws: uuid.UUID) -> Any:
    """The newest human label of each record, as a subquery."""
    hl = HumanLabel
    return (
        select(hl, User.display_name.label("reviewer"))
        .join(User, User.id == hl.created_by)
        .where(hl.workspace_id == ws)
        .ext(distinct_on(hl.record_id))
        .order_by(hl.record_id, hl.version.desc())
        .subquery()
    )


DISAGREES = 0.5  # above this the classifier and the label disagree on issue or request


def _base(
    ws: uuid.UUID,
    run_id: uuid.UUID,
    category: str | None,
    method: Method | None,
    disagreement: Disagreement | None = None,
) -> Any:
    rc, fr = RecordClassification, FeedbackRecord
    in_request = exists().where(
        RequestMembership.workspace_id == ws,
        RequestMembership.analysis_run_id == run_id,
        RequestMembership.record_id == rc.record_id,
    )
    query = (
        select(rc, fr.processed_text, fr.source_type, fr.occurred_at, in_request.label("in_req"))
        .join(fr, and_(fr.workspace_id == rc.workspace_id, fr.id == rc.record_id))
        .where(rc.workspace_id == ws, rc.analysis_run_id == run_id, rc.status == "classified")
    )
    if category:
        query = query.where(rc.category == category)
    if method:
        query = query.where(rc.method == method)
    if disagreement == "issue_request":
        query = query.where(rc.classifier_disagreement > DISAGREES)
    elif disagreement == "sentiment":  # issue and request agree; only the sentiment differs
        query = query.where(
            rc.classifier_disagreement <= DISAGREES, rc.classifier_sentiment_agreement < 0.5
        )
    return query


def _order(rc: type[RecordClassification]) -> tuple[Any, ...]:
    """Issue or request disagreements first, strongest first; then the rest by the
    classifier's probability for the category, lowest first. Sentiment never orders."""
    strong = case((rc.classifier_disagreement > DISAGREES, rc.classifier_disagreement))
    return (
        strong.desc().nulls_last(),
        rc.classifier_agreement.asc().nulls_last(),
        rc.record_id,
    )


def _model(rc: RecordClassification, in_request: bool) -> ModelLabelOut:
    return ModelLabelOut(
        category=rc.category,
        sentiment=rc.sentiment,
        method=rc.method,
        agreement=rc.classifier_agreement,
        disagreement=rc.classifier_disagreement,
        sentiment_agreement=rc.classifier_sentiment_agreement,
        is_issue=rc.category in ISSUE_CATEGORIES,
        is_request=bool(in_request),
    )


def queue(
    db: Session,
    ctx: WorkspaceContext,
    *,
    category: str | None = None,
    method: Method | None = None,
    disagreement: Disagreement | None = None,
    status: Status = "open",
    limit: int = 25,
    offset: int = 0,
) -> ReviewQueueOut:
    """Classified records of the current run, in review order (``_order``)."""
    ws = ctx.workspace_id
    run_id = _current_run(db, ws)
    if run_id is None:
        return ReviewQueueOut(run_id=None, items=[], total=0, reviewed=0, next_offset=None)
    base = _base(ws, run_id, category, method, disagreement).subquery()
    labels = _newest_labels(ws)
    counts = db.execute(
        select(func.count(), func.count(labels.c.version))
        .select_from(base)
        .outerjoin(labels, labels.c.record_id == base.c.record_id)
    ).one()
    query = _base(ws, run_id, category, method, disagreement).add_columns(
        labels.c.version,
        labels.c.category.label("h_category"),
        labels.c.sentiment.label("h_sentiment"),
        labels.c.is_issue.label("h_is_issue"),
        labels.c.is_request.label("h_is_request"),
        labels.c.decision,
        labels.c.reviewer,
        labels.c.created_at.label("h_created_at"),
    )
    query = query.outerjoin(labels, labels.c.record_id == RecordClassification.record_id)
    if status == "open":
        query = query.where(labels.c.version.is_(None))
    elif status == "reviewed":
        query = query.where(labels.c.version.is_not(None))
    rc = RecordClassification
    rows = db.execute(
        query.order_by(*_order(rc)).limit(min(limit, PAGE_MAX) + 1).offset(offset)
    ).all()
    page = rows[: min(limit, PAGE_MAX)]
    return ReviewQueueOut(
        run_id=run_id,
        items=[_item(r) for r in page],
        total=counts[0],
        reviewed=counts[1],
        next_offset=offset + len(page) if len(rows) > len(page) else None,
    )


def flagged(db: Session, ctx: WorkspaceContext, *, limit: int, offset: int) -> FlaggedOut:
    """Records the spam rules excluded (IMP-67), highest score first."""
    fr, ws = FeedbackRecord, ctx.workspace_id
    where = (fr.workspace_id == ws, fr.exclusion_reason.in_(("spam", "spam_review")))
    total = int(db.execute(select(func.count()).where(*where)).scalar_one())
    rows = db.execute(
        select(fr.id, fr.processed_text, fr.spam_reason, fr.spam_score, fr.source_type,
               fr.occurred_at)
        .where(*where)
        .order_by(fr.spam_score.desc().nulls_last(), fr.created_at, fr.id)
        .limit(limit)
        .offset(offset)
    ).all()  # fmt: skip
    items = [
        FlaggedItemOut(
            record_id=r.id,
            text=r.processed_text,
            reason=r.spam_reason,
            score=r.spam_score,
            source_type=r.source_type,
            occurred_at=r.occurred_at,
        )
        for r in rows
    ]
    return FlaggedOut(items=items, total=total)


def _item(r: Any) -> ReviewItemOut:
    human = None
    if r.version is not None:
        human = HumanLabelOut(
            version=r.version,
            category=r.h_category,
            sentiment=r.h_sentiment,
            is_issue=r.h_is_issue,
            is_request=r.h_is_request,
            decision=r.decision,
            reviewed_by=r.reviewer,
            reviewed_at=r.h_created_at,
        )
    return ReviewItemOut(
        record_id=r.RecordClassification.record_id,
        text=r.processed_text or "",
        source_type=r.source_type,
        occurred_at=r.occurred_at,
        model=_model(r.RecordClassification, r.in_req),
        human=human,
    )


def _history(db: Session, ws: uuid.UUID, record_id: uuid.UUID) -> list[HumanLabelOut]:
    hl = HumanLabel
    rows = db.execute(
        select(hl, User.display_name.label("reviewer"))
        .join(User, User.id == hl.created_by)
        .where(hl.workspace_id == ws, hl.record_id == record_id)
        .order_by(hl.version.desc())
    ).all()
    return [
        HumanLabelOut(
            version=r.HumanLabel.version,
            category=r.HumanLabel.category,
            sentiment=r.HumanLabel.sentiment,
            is_issue=r.HumanLabel.is_issue,
            is_request=r.HumanLabel.is_request,
            decision=r.HumanLabel.decision,
            reviewed_by=r.reviewer,
            reviewed_at=r.HumanLabel.created_at,
        )
        for r in rows
    ]


def newest_label(db: Session, ws: uuid.UUID, record_id: uuid.UUID) -> HumanLabelOut | None:
    """The record's newest human label, or None."""
    history = _history(db, ws, record_id)
    return history[0] if history else None


def _one(db: Session, ws: uuid.UUID, record_id: uuid.UUID) -> tuple[uuid.UUID, Any]:
    run_id = _current_run(db, ws)
    row = (
        db.execute(
            _base(ws, run_id, None, None).where(RecordClassification.record_id == record_id)
        ).first()
        if run_id is not None
        else None
    )
    if run_id is None or row is None:
        raise NotFoundError("The record is not among the labelled records of the latest analysis.")
    return run_id, row


def _why(db: Session, ws: uuid.UUID, run_id: uuid.UUID, rc: RecordClassification) -> WhyOut:
    run = db.execute(
        select(AnalysisRun).where(AnalysisRun.workspace_id == ws, AnalysisRun.id == run_id)
    ).scalar_one()
    model = prompt = None
    if rc.method == "llm":
        call = db.execute(
            select(LlmCallRecord.model_tag, PromptVersion.version)
            .outerjoin(PromptVersion, PromptVersion.id == LlmCallRecord.prompt_version_id)
            .where(
                LlmCallRecord.workspace_id == ws,
                LlmCallRecord.job_id == run.job_id,
                LlmCallRecord.call_id == "CP-02",
                LlmCallRecord.outcome == "ok",
            )
            .limit(1)
        ).first()
        model = call.model_tag if call else run.config.get("chat_model")
        prompt = call.version if call else None
    elif rc.method == "classifier":
        chosen = run.config.get("fast_classifier") or {}
        model = f"fast classifier {chosen.get('version', '')}".strip()
    theme = db.execute(
        select(Theme.name)
        .join(
            ThemeMembership,
            and_(ThemeMembership.workspace_id == ws, ThemeMembership.theme_id == Theme.id),
        )
        .where(
            Theme.workspace_id == ws,
            ThemeMembership.analysis_run_id == run_id,
            ThemeMembership.record_id == rc.record_id,
        )
    ).scalar_one_or_none()
    request = db.execute(
        select(AggregatedRequest.title)
        .join(
            RequestMembership,
            and_(
                RequestMembership.workspace_id == ws,
                RequestMembership.request_id == AggregatedRequest.id,
            ),
        )
        .where(
            AggregatedRequest.workspace_id == ws,
            RequestMembership.analysis_run_id == run_id,
            RequestMembership.record_id == rc.record_id,
        )
    ).scalar_one_or_none()
    vector = db.execute(
        select(RecordEmbedding.embedding).where(
            RecordEmbedding.workspace_id == ws,
            RecordEmbedding.record_id == rc.record_id,
            RecordEmbedding.model_id == CURRENT_EMBEDDING_MODEL,
        )
    ).scalar_one_or_none()
    scorer = shipped()
    classifier = None
    p_issue = p_request = None
    if vector is not None and scorer.embedding_model == CURRENT_EMBEDDING_MODEL:
        x = np.asarray(vector, dtype=np.float32)
        top = scorer.top(x)
        classifier = {
            name: [Alternative(value=v, probability=round(p, 4)) for v, p in pairs]
            for name, pairs in top.items()
        }
        scores = scorer.review_scores(
            x[None, :], [(rc.category or "other", rc.sentiment or "neutral")]
        )[0]
        p_issue, p_request = round(scores.issue, 4), round(scores.request, 4)
    return WhyOut(
        method=rc.method,
        model=model,
        prompt_version=prompt,
        run_id=run_id,
        run_finished_at=run.finished_at,
        theme_name=theme,
        request_title=request,
        classifier=classifier,
        classifier_issue=p_issue,
        classifier_request=p_request,
    )


def detail(db: Session, ctx: WorkspaceContext, record_id: uuid.UUID) -> ReviewDetailOut:
    ws = ctx.workspace_id
    run_id, row = _one(db, ws, record_id)
    history = _history(db, ws, record_id)
    return ReviewDetailOut(
        record_id=record_id,
        text=row.processed_text or "",
        source_type=row.source_type,
        occurred_at=row.occurred_at,
        model=_model(row.RecordClassification, row.in_req),
        human=history[0] if history else None,
        why=_why(db, ws, run_id, row.RecordClassification),
        history=history,
    )


def save_label(
    db: Session, ctx: WorkspaceContext, record_id: uuid.UUID, label: LabelIn
) -> ReviewDetailOut:
    """Add the next version of a record's human label (never edits model output)."""
    ws = ctx.workspace_id
    run_id, row = _one(db, ws, record_id)
    newest = db.execute(
        select(func.max(HumanLabel.version)).where(
            HumanLabel.workspace_id == ws, HumanLabel.record_id == record_id
        )
    ).scalar_one()
    if (newest or 0) != label.base_version:
        raise ConflictError(
            "Someone reviewed this record after you opened it. Reload it before saving.",
            code="version_conflict",
        )
    model = _model(row.RecordClassification, row.in_req)
    values = (label.category, label.sentiment, label.is_issue, label.is_request)
    same = values == (model.category, model.sentiment, model.is_issue, model.is_request)
    version = label.base_version + 1
    try:
        with db.begin_nested():
            db.add(
                HumanLabel(
                    workspace_id=ws,
                    record_id=record_id,
                    version=version,
                    category=label.category,
                    sentiment=label.sentiment,
                    is_issue=label.is_issue,
                    is_request=label.is_request,
                    decision="accepted" if same else "corrected",
                    model_label={"analysis_run_id": str(run_id), **model.model_dump()},
                    created_by=ctx.principal.user_id,
                )
            )
            db.flush()
    except IntegrityError as exc:  # a save at the same moment took this version
        raise ConflictError(
            "Someone reviewed this record after you opened it. Reload it before saving.",
            code="version_conflict",
        ) from exc
    record(
        db,
        action="label.reviewed",
        workspace_id=ws,
        actor_user_id=ctx.principal.user_id,
        target_type="feedback_record",
        target_id=record_id,
        details={"version": version, "decision": "accepted" if same else "corrected"},
        ip=ctx.principal.ip,
    )
    return detail(db, ctx, record_id)


def export_jsonl(db: Session, ctx: WorkspaceContext) -> tuple[str, str]:
    """The newest human label of every reviewed record, one JSON object per line, in the row
    format of ``scripts/train_fast_classifier.py`` (``id``, ``text``, ``category``,
    ``sentiment``, ``is_issue``, ``is_request``) plus provenance; ``scripts/evaluate.py``
    reads it as labels. ``id`` is the source's own ID when the import had one."""
    ws = ctx.workspace_id
    labels = _newest_labels(ws)
    fr = FeedbackRecord
    rows = db.execute(
        select(labels, fr.source_record_id, fr.processed_text, fr.source_type)
        .join(fr, and_(fr.workspace_id == ws, fr.id == labels.c.record_id))
        .order_by(labels.c.created_at, labels.c.record_id)
    ).all()
    lines = [
        json.dumps(
            {
                "id": r.source_record_id or str(r.record_id),
                "record_id": str(r.record_id),
                "source_record_id": r.source_record_id,
                "source_type": r.source_type,
                "text": r.processed_text or "",
                "category": r.category,
                "sentiment": r.sentiment,
                "is_issue": r.is_issue,
                "is_request": r.is_request,
                "decision": r.decision,
                "label_version": r.version,
                "reviewed_at": r.created_at.isoformat(),
            },
            ensure_ascii=False,
        )
        for r in rows
    ]
    stamp = datetime.now(UTC).strftime("%Y-%m-%d")
    return f"reviewed-labels-{stamp}.jsonl", "".join(f"{line}\n" for line in lines)
