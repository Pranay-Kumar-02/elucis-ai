"""Record detail for the evidence drawer (API-27).

Everything is read inside the caller's workspace (RLS plus explicit filters). Labels, theme
and request come from one analysis run: the current one unless ``run_id`` names another
successful run. A record outside the run simply has no labels.
"""

from __future__ import annotations

import uuid

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from elucis.core.errors import NotFoundError
from elucis.db.models import (
    AggregatedRequest,
    Customer,
    FeedbackRecord,
    ImportJob,
    RecordClassification,
    RequestMembership,
    SourceFile,
    Theme,
    ThemeMembership,
    ThemeRunStats,
)
from elucis.modules.feedback.schemas import RecordDetailOut, RecordOut
from elucis.modules.identity.context import WorkspaceContext
from elucis.modules.insights.service import _run
from elucis.modules.review.service import newest_label


def customer_ref(key: bytes | None) -> str | None:
    """A short, stable reference to a customer: 8 hex digits of the keyed hash (never the ID)."""
    return f"C-{key.hex()[:8]}" if key else None


def cited_phrase(text: str | None, phrase: str | None) -> str | None:
    """The phrase the theme name cited from this record (CP-03, IMP-46), only while it is still
    an exact part of the masked text: a highlight is never invented."""
    return phrase if text and phrase and phrase in text else None


def record_detail(
    db: Session, ctx: WorkspaceContext, record_id: uuid.UUID, run_id: uuid.UUID | None
) -> RecordDetailOut:
    ws = ctx.workspace_id
    fr = FeedbackRecord
    row = db.execute(
        select(fr, Customer.customer_key, SourceFile.original_filename)
        .outerjoin(Customer, and_(Customer.workspace_id == ws, Customer.id == fr.customer_id))
        .outerjoin(ImportJob, and_(ImportJob.workspace_id == ws, ImportJob.id == fr.import_job_id))
        .outerjoin(
            SourceFile,
            and_(SourceFile.workspace_id == ws, SourceFile.id == ImportJob.source_file_id),
        )
        .where(fr.workspace_id == ws, fr.id == record_id)
    ).one_or_none()
    if row is None:
        raise NotFoundError("The feedback record was not found.")
    record, key, filename = row

    run = _run(db, ws, run_id)
    cls = theme = request = None
    phrase: str | None = None
    if run is not None:
        cls = db.execute(
            select(RecordClassification).where(
                RecordClassification.workspace_id == ws,
                RecordClassification.analysis_run_id == run.id,
                RecordClassification.record_id == record_id,
            )
        ).scalar_one_or_none()
        theme = db.execute(
            select(Theme.id, Theme.name)
            .join(
                ThemeMembership,
                and_(ThemeMembership.workspace_id == ws, ThemeMembership.theme_id == Theme.id),
            )
            .where(
                Theme.workspace_id == ws,
                ThemeMembership.analysis_run_id == run.id,
                ThemeMembership.record_id == record_id,
            )
        ).first()
        if theme is not None:
            phrases = db.execute(
                select(ThemeRunStats.cited_phrases).where(
                    ThemeRunStats.workspace_id == ws,
                    ThemeRunStats.analysis_run_id == run.id,
                    ThemeRunStats.theme_id == theme.id,
                )
            ).scalar_one_or_none()
            phrase = cited_phrase(record.processed_text, (phrases or {}).get(str(record.id)))
        request = db.execute(
            select(AggregatedRequest.id, AggregatedRequest.title)
            .join(
                RequestMembership,
                and_(
                    RequestMembership.workspace_id == ws,
                    RequestMembership.request_id == AggregatedRequest.id,
                ),
            )
            .where(
                AggregatedRequest.workspace_id == ws,
                RequestMembership.analysis_run_id == run.id,
                RequestMembership.record_id == record_id,
            )
        ).first()

    return RecordDetailOut(
        id=record.id,
        source_type=record.source_type,
        processed_text=record.processed_text,
        occurred_at=record.occurred_at,
        rating=record.rating,
        product_version=record.product_version,
        customer_ref=customer_ref(key),
        identity_known=record.customer_id is not None,
        run_status=cls.status if cls else None,
        category=cls.category if cls else None,
        sentiment=cls.sentiment if cls else None,
        label_method=cls.method if cls else None,
        sarcasm=cls.sarcasm if cls else None,
        confidence=cls.confidence if cls else None,
        theme_id=theme.id if theme else None,
        theme_name=theme.name if theme else None,
        cited_phrase=phrase,
        request_id=request.id if request else None,
        request_title=request.title if request else None,
        analysable=record.analysable,
        exclusion_reason=record.exclusion_reason,
        spam_status=record.spam_status,
        spam_score=record.spam_score,
        spam_reason=record.spam_reason,
        duplicate_of=record.duplicate_of,
        near_duplicate_of=cls.near_duplicate_of if cls else None,
        pii_counts={k: int(v) for k, v in (record.pii_counts or {}).items()},
        import_job_id=record.import_job_id,
        row_number=record.row_number,
        source_record_id=record.source_record_id,
        source_filename=filename,
        # A-22: the unmasked original is for Owners only.
        raw_text=record.raw_text if ctx.allows("owner") else None,
        human_label=newest_label(db, ws, record.id),
    )


PAGE_MAX = 100


def record_list(
    db: Session,
    ctx: WorkspaceContext,
    *,
    theme_id: uuid.UUID | None,
    request_id: uuid.UUID | None,
    run_id: uuid.UUID | None,
    limit: int,
    offset: int,
) -> tuple[list[RecordOut], int | None]:
    """Records of a theme or request group in the run (API-26, the theme and request filters
    only for now), newest first. Masked text only; a record whose masking failed is left out."""
    ws = ctx.workspace_id
    run = _run(db, ws, run_id)
    if run is None:
        return [], None
    fr, rc = FeedbackRecord, RecordClassification
    query = (
        select(fr.id, fr.processed_text, fr.source_type, fr.occurred_at, fr.rating,
               rc.category, rc.sentiment)
        .outerjoin(
            rc,
            and_(rc.workspace_id == fr.workspace_id, rc.record_id == fr.id,
                 rc.analysis_run_id == run.id),
        )
        .where(fr.workspace_id == ws, fr.processed_text.is_not(None))
    )  # fmt: skip
    for membership, column, value in (
        (ThemeMembership, ThemeMembership.theme_id, theme_id),
        (RequestMembership, RequestMembership.request_id, request_id),
    ):
        if value is not None:
            query = query.where(
                select(membership.record_id)
                .where(
                    membership.workspace_id == ws,
                    membership.analysis_run_id == run.id,
                    column == value,
                    membership.record_id == fr.id,
                )
                .exists()
            )
    rows = db.execute(
        query.order_by(fr.occurred_at.desc().nulls_last(), fr.id)
        .limit(min(limit, PAGE_MAX) + 1)
        .offset(offset)
    ).all()
    page = rows[: min(limit, PAGE_MAX)]
    items = [
        RecordOut(
            id=r.id,
            text=r.processed_text or "",
            source_type=r.source_type,
            occurred_at=r.occurred_at,
            rating=r.rating,
            category=r.category,
            sentiment=r.sentiment,
        )
        for r in page
    ]
    return items, offset + len(page) if len(rows) > len(page) else None
