"""Review queue (IMP-59, proposed): people check the model's labels, least certain first, and
their labels are kept as versioned ``human_labels``, apart from model output.

Call chain::

    queue(db, ctx, filters)            -> ReviewQueueOut, from the current run
    detail(db, ctx, record_id)         -> ReviewDetailOut, with how the label came about
    save_label(db, ctx, record_id, l)  -> ReviewDetailOut; a new version, audited
    import_sheet(db, ctx, name, bytes) -> SheetImportOut; one version per changed row (IMP-60)
    agreement(db, ctx)                 -> AgreementOut; Cohen's kappa between the sheets
    export_jsonl(db, ctx)              -> (filename, JSON Lines), newest version per record

A **conflict** (IMP-60): two labelling sheets label a record differently in a field both
filled in (``sheets.differs``), and no one has saved a label on the Review page since. Each
sheet counts with its newest version. A save on the Review page settles it.

A review never touches ``record_classifications``; no analysis run reads or writes
``human_labels``, so a person's label survives every new run.
"""

from __future__ import annotations

import contextlib
import json
import uuid
from collections import Counter
from datetime import UTC, datetime
from typing import Any

import numpy as np
from sqlalchemy import and_, case, exists, func, or_, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from elucis.ai.prompts import ISSUE_CATEGORIES
from elucis.core.errors import ConflictError, NotFoundError, ValidationFailedError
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
from elucis.modules.review import sheets
from elucis.modules.review.schemas import (
    AgreementOut,
    Alternative,
    Disagreement,
    FieldAgreementOut,
    FlaggedItemOut,
    FlaggedOut,
    HumanLabelOut,
    LabelIn,
    Method,
    ModelLabelOut,
    RejectedRowOut,
    ReviewDetailOut,
    ReviewItemOut,
    ReviewQueueOut,
    SheetImportOut,
    Status,
    WhyOut,
)

PAGE_MAX = 100


def _current_run(db: Session, ws: uuid.UUID) -> uuid.UUID | None:
    return db.execute(
        select(Workspace.current_analysis_run_id).where(Workspace.id == ws)
    ).scalar_one_or_none()


def _reviewer() -> Any:
    """Who saved a label on the Review page; a sheet row shows its sheet ID, never a name."""
    return case((HumanLabel.source == "review", User.display_name)).label("reviewer")


def _newest_labels(ws: uuid.UUID) -> Any:
    """The newest human label of each record, as a subquery."""
    hl = HumanLabel
    return (
        select(hl, _reviewer())
        .join(User, User.id == hl.created_by)
        .where(hl.workspace_id == ws)
        .ext(distinct_on(hl.record_id))
        .order_by(hl.record_id, hl.version.desc())
        .subquery()
    )


def _group_key(column: Any) -> Any:
    """``sheets.normalise_group`` in SQL: spacing collapsed, lower case."""
    return func.lower(func.regexp_replace(func.btrim(column), r"\s+", " ", "g"))


def _conflicted(ws: uuid.UUID) -> Any:
    """Records in conflict (see the module docstring), as a subquery of ``record_id``."""
    hl = HumanLabel
    reviewed = (
        select(hl.record_id, func.max(hl.version).label("v"))
        .where(hl.workspace_id == ws, hl.source == "review")
        .group_by(hl.record_id)
        .subquery()
    )
    newest = (
        select(hl)
        .where(hl.workspace_id == ws, hl.source == "labelling_sheet")
        .ext(distinct_on(hl.record_id, hl.sheet_id))
        .order_by(hl.record_id, hl.sheet_id, hl.version.desc())
        .subquery()
    )
    live = (
        select(newest)
        .outerjoin(reviewed, reviewed.c.record_id == newest.c.record_id)
        .where(newest.c.version > func.coalesce(reviewed.c.v, 0))
        .subquery()
    )
    a, b = live.alias("a"), live.alias("b")
    # "<>" is NULL when either side is empty, so only fields both sheets filled in count.
    differ = or_(
        a.c.category != b.c.category,
        a.c.is_issue != b.c.is_issue,
        a.c.is_request != b.c.is_request,
        _group_key(a.c.theme_group) != _group_key(b.c.theme_group),
        _group_key(a.c.request_group) != _group_key(b.c.request_group),
    )
    return (
        select(a.c.record_id)
        .join(b, and_(a.c.record_id == b.c.record_id, a.c.sheet_id < b.c.sheet_id))
        .where(differ)
        .distinct()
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
    conflicted = _conflicted(ws)
    in_conflict = conflicted.c.record_id.is_not(None)
    counts = db.execute(
        select(
            func.count(),
            func.count(labels.c.version).filter(~in_conflict),
            func.count().filter(in_conflict),
        )
        .select_from(base)
        .outerjoin(labels, labels.c.record_id == base.c.record_id)
        .outerjoin(conflicted, conflicted.c.record_id == base.c.record_id)
    ).one()
    query = _base(ws, run_id, category, method, disagreement).add_columns(
        labels.c.version,
        labels.c.category.label("h_category"),
        labels.c.sentiment.label("h_sentiment"),
        labels.c.is_issue.label("h_is_issue"),
        labels.c.is_request.label("h_is_request"),
        labels.c.decision,
        labels.c.source.label("h_source"),
        labels.c.sheet_id.label("h_sheet_id"),
        labels.c.theme_group.label("h_theme_group"),
        labels.c.request_group.label("h_request_group"),
        labels.c.reviewer,
        labels.c.created_at.label("h_created_at"),
        in_conflict.label("conflict"),
    )
    query = query.outerjoin(labels, labels.c.record_id == RecordClassification.record_id).outerjoin(
        conflicted, conflicted.c.record_id == RecordClassification.record_id
    )
    if status == "open":  # a conflict needs a person again
        query = query.where(or_(labels.c.version.is_(None), in_conflict))
    elif status == "reviewed":
        query = query.where(labels.c.version.is_not(None), ~in_conflict)
    elif status == "conflict":
        query = query.where(in_conflict)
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
        conflicts=counts[2],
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
            source=r.h_source,
            sheet_id=r.h_sheet_id,
            theme_group=r.h_theme_group,
            request_group=r.h_request_group,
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
        conflict=bool(r.conflict),
    )


def _label_out(label: HumanLabel, reviewer: str | None) -> HumanLabelOut:
    return HumanLabelOut(
        version=label.version,
        category=label.category,
        sentiment=label.sentiment,
        is_issue=label.is_issue,
        is_request=label.is_request,
        decision=label.decision,  # type: ignore[arg-type]
        source=label.source,  # type: ignore[arg-type]
        sheet_id=label.sheet_id,
        theme_group=label.theme_group,
        request_group=label.request_group,
        reviewed_by=reviewer,
        reviewed_at=label.created_at,
    )


def _history(db: Session, ws: uuid.UUID, record_id: uuid.UUID) -> list[HumanLabelOut]:
    hl = HumanLabel
    rows = db.execute(
        select(hl, _reviewer())
        .join(User, User.id == hl.created_by)
        .where(hl.workspace_id == ws, hl.record_id == record_id)
        .order_by(hl.version.desc())
    ).all()
    return [_label_out(r.HumanLabel, r.reviewer) for r in rows]


def _live_sheets(history: list[HumanLabelOut]) -> list[HumanLabelOut]:
    """Each sheet's newest label saved after the newest Review-page label (newest first)."""
    reviewed = max((h.version for h in history if h.source == "review"), default=0)
    out: dict[str, HumanLabelOut] = {}
    for h in history:  # newest first, so the first per sheet is its newest
        if h.source == "labelling_sheet" and h.sheet_id and h.version > reviewed:
            out.setdefault(h.sheet_id, h)
    return sorted(out.values(), key=lambda h: h.sheet_id or "")


def _conflict(history: list[HumanLabelOut]) -> tuple[list[HumanLabelOut], list[str]]:
    """The disagreeing sheet labels and the fields they differ in (same rule as SQL)."""
    live = _live_sheets(history)
    fields: list[str] = []
    for i, a in enumerate(live):
        for b in live[i + 1 :]:
            for name in sheets.differs(a.model_dump(), b.model_dump()):
                if name not in fields:
                    fields.append(name)
    return (live, fields) if fields else ([], [])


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
    conflicting, fields = _conflict(history)
    return ReviewDetailOut(
        record_id=record_id,
        text=row.processed_text or "",
        source_type=row.source_type,
        occurred_at=row.occurred_at,
        model=_model(row.RecordClassification, row.in_req),
        human=history[0] if history else None,
        conflict=bool(fields),
        why=_why(db, ws, run_id, row.RecordClassification),
        history=history,
        conflicting=conflicting,
        conflict_fields=fields,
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


def _records_by_ref(db: Session, ws: uuid.UUID, refs: set[str]) -> dict[str, list[uuid.UUID]]:
    """The workspace's records a sheet's ``record_id`` can name: the source's own ID (as the
    guide asks) or the record's UUID."""
    ids = set()
    for ref in refs:
        with contextlib.suppress(ValueError):  # most are the source's own IDs
            ids.add(uuid.UUID(ref))
    fr = FeedbackRecord
    rows = db.execute(
        select(fr.id, fr.source_record_id).where(
            fr.workspace_id == ws, or_(fr.source_record_id.in_(refs), fr.id.in_(ids))
        )
    ).all()
    out: dict[str, set[uuid.UUID]] = {}
    for rid, source_id in rows:
        if source_id in refs:
            out.setdefault(source_id, set()).add(rid)
        if str(rid) in refs:
            out.setdefault(str(rid), set()).add(rid)
    return {ref: sorted(found) for ref, found in out.items()}


def _sheet_decision(label: sheets.SheetLabel, model: ModelLabelOut | None) -> str | None:
    """``accepted`` when every field the sheet shares with the model agrees, else
    ``corrected``; None when there is nothing to compare."""
    if model is None:
        return None
    pairs = [
        (label.category, model.category),
        (label.is_issue, model.is_issue),
        (label.is_request, model.is_request),
    ]
    given = [(mine, theirs) for mine, theirs in pairs if mine is not None]
    if not given:
        return None
    return "accepted" if all(mine == theirs for mine, theirs in given) else "corrected"


def import_sheet(
    db: Session,
    ctx: WorkspaceContext,
    filename: str,
    content: bytes,
    sheet_id: str | None = None,
) -> SheetImportOut:
    """Save a labelling sheet's rows as human labels, as if entered on the Review page: one new
    version per row that differs from this sheet's label already saved, audited. Bad rows are
    reported with their reasons and nothing is saved for them."""
    ws = ctx.workspace_id
    try:
        sheet = sheets.parse(filename, content, sheet_id)
    except sheets.SheetError as exc:
        raise ValidationFailedError(str(exc), code="invalid_sheet") from exc
    rejected = [
        RejectedRowOut(row=r.row, record_id=r.record_id, reason=r.reason) for r in sheet.rejected
    ]
    found = _records_by_ref(db, ws, {label.record_ref for label in sheet.labels})
    resolved: list[tuple[sheets.SheetLabel, uuid.UUID]] = []
    for label in sheet.labels:
        ids = found.get(label.record_ref, [])
        if len(ids) == 1:
            resolved.append((label, ids[0]))
            continue
        reason = (
            "no record with this ID in the workspace"
            if not ids
            else f"{len(ids)} records have this ID; use the record's own ID (a UUID) instead"
        )
        rejected.append(RejectedRowOut(row=label.row, record_id=label.record_ref, reason=reason))
    twice = Counter(rid for _, rid in resolved)  # two references to one record
    for label, _rid in [x for x in resolved if twice[x[1]] > 1]:
        rejected.append(
            RejectedRowOut(
                row=label.row,
                record_id=label.record_ref,
                reason="another row of this sheet names the same record",
            )
        )
    resolved = [x for x in resolved if twice[x[1]] == 1]
    record_ids = [rid for _, rid in resolved]

    hl = HumanLabel
    newest = dict(
        db.execute(
            select(hl.record_id, func.max(hl.version))
            .where(hl.workspace_id == ws, hl.record_id.in_(record_ids))
            .group_by(hl.record_id)
        ).all()
    )
    previous = {
        label.record_id: label
        for label in db.execute(
            select(hl)
            .where(
                hl.workspace_id == ws,
                hl.source == "labelling_sheet",
                hl.sheet_id == sheet.sheet_id,
                hl.record_id.in_(record_ids),
            )
            .ext(distinct_on(hl.record_id))
            .order_by(hl.record_id, hl.version.desc())
        ).scalars()
    }
    run_id = _current_run(db, ws)
    models: dict[uuid.UUID, ModelLabelOut] = {}
    if run_id is not None and record_ids:
        for row in db.execute(
            _base(ws, run_id, None, None).where(RecordClassification.record_id.in_(record_ids))
        ).all():
            models[row.RecordClassification.record_id] = _model(
                row.RecordClassification, row.in_req
            )

    imported = unchanged = 0
    saved: list[tuple[uuid.UUID, int, str | None]] = []
    try:
        with db.begin_nested():
            for label, rid in sorted(resolved, key=lambda x: x[0].row):
                before = previous.get(rid)
                if before is not None and all(
                    getattr(before, name) == value for name, value in label.values().items()
                ):
                    unchanged += 1
                    continue
                model = models.get(rid)
                version = (newest.get(rid) or 0) + 1
                decision = _sheet_decision(label, model)
                db.add(
                    HumanLabel(
                        workspace_id=ws,
                        record_id=rid,
                        version=version,
                        source="labelling_sheet",
                        sheet_id=sheet.sheet_id,
                        category=label.category,
                        sentiment=None,
                        is_issue=label.is_issue,
                        is_request=label.is_request,
                        theme_group=label.theme_group,
                        request_group=label.request_group,
                        decision=decision,
                        model_label=(
                            {"analysis_run_id": str(run_id), **model.model_dump()}
                            if model
                            else None
                        ),
                        created_by=ctx.principal.user_id,
                    )
                )
                saved.append((rid, version, decision))
                imported += 1
            db.flush()
    except IntegrityError as exc:  # someone saved a label for one of these records meanwhile
        raise ConflictError(
            "Labels were saved for some of these records while the sheet was read. Import it"
            " again; rows already saved are skipped.",
            code="version_conflict",
        ) from exc
    for rid, version, decision in saved:
        record(
            db,
            action="label.imported",
            workspace_id=ws,
            actor_user_id=ctx.principal.user_id,
            target_type="feedback_record",
            target_id=rid,
            details={"version": version, "decision": decision, "sheet_id": sheet.sheet_id},
            ip=ctx.principal.ip,
        )
    return SheetImportOut(
        sheet_id=sheet.sheet_id,
        rows=sheet.rows,
        imported=imported,
        unchanged=unchanged,
        empty=sheet.empty,
        rejected=sorted(rejected, key=lambda r: r.row),
    )


def agreement(db: Session, ctx: WorkspaceContext) -> AgreementOut:
    """Cohen's kappa per field between labellers: each sheet's newest label of every record
    that two or more sheets labelled, compared pairwise (sheets in ID order)."""
    hl = HumanLabel
    labels = db.execute(
        select(hl)
        .where(hl.workspace_id == ctx.workspace_id, hl.source == "labelling_sheet")
        .ext(distinct_on(hl.record_id, hl.sheet_id))
        .order_by(hl.record_id, hl.sheet_id, hl.version.desc())
    ).scalars()
    by_record: dict[uuid.UUID, list[dict[str, Any]]] = {}
    sheet_ids: set[str] = set()
    for label in labels:
        sheet_ids.add(label.sheet_id or "")
        by_record.setdefault(label.record_id, []).append(
            {name: getattr(label, name) for name in sheets.FIELDS}
        )
    pairs = [
        (group[i], group[j])
        for group in by_record.values()
        for i in range(len(group))
        for j in range(i + 1, len(group))
    ]
    return AgreementOut(
        sheets=sorted(sheet_ids),
        records=sum(1 for group in by_record.values() if len(group) > 1),
        fields=[
            FieldAgreementOut(field=f.field, pairs=f.pairs, agreed=f.agreed, kappa=f.kappa)
            for f in sheets.agreement(pairs)
        ],
    )


def export_jsonl(db: Session, ctx: WorkspaceContext) -> tuple[str, str]:
    """The newest human label of every reviewed record, one JSON object per line, in the row
    format of ``scripts/train_fast_classifier.py`` (``id``, ``text``, ``category``,
    ``sentiment``, ``is_issue``, ``is_request``) plus provenance; ``scripts/evaluate.py``
    reads it as labels. ``id`` is the source's own ID when the import had one. A sheet label
    can leave fields null (IMP-60); records in conflict are left out until settled."""
    ws = ctx.workspace_id
    labels = _newest_labels(ws)
    conflicted = _conflicted(ws)
    fr = FeedbackRecord
    rows = db.execute(
        select(labels, fr.source_record_id, fr.processed_text, fr.source_type)
        .join(fr, and_(fr.workspace_id == ws, fr.id == labels.c.record_id))
        .outerjoin(conflicted, conflicted.c.record_id == labels.c.record_id)
        .where(conflicted.c.record_id.is_(None))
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
                "theme_group": r.theme_group,
                "request_group": r.request_group,
                "decision": r.decision,
                "label_source": r.source,
                "sheet_id": r.sheet_id,
                "label_version": r.version,
                "reviewed_at": r.created_at.isoformat(),
            },
            ensure_ascii=False,
        )
        for r in rows
    ]
    stamp = datetime.now(UTC).strftime("%Y-%m-%d")
    return f"reviewed-labels-{stamp}.jsonl", "".join(f"{line}\n" for line in lines)
