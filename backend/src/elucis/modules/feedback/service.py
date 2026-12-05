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
)
from elucis.modules.feedback.schemas import RecordDetailOut
from elucis.modules.identity.context import WorkspaceContext
from elucis.modules.insights.service import _run
from elucis.modules.review.service import newest_label


def customer_ref(key: bytes | None) -> str | None:
    """A short, stable reference to a customer: 8 hex digits of the keyed hash (never the ID)."""
    return f"C-{key.hex()[:8]}" if key else None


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
        request_id=request.id if request else None,
        request_title=request.title if request else None,
        analysable=record.analysable,
        exclusion_reason=record.exclusion_reason,
        spam_status=record.spam_status,
        spam_score=record.spam_score,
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
