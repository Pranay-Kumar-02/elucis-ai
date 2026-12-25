"""Reports API (IMP-76, proposed): start, list, read, decide on (IMP-94) and export
executive summaries.

Summaries are ``documents`` rows of type ``executive_summary`` (D07), written by the
``generate_document`` job (``reports.job``). The PRD routes never list them.
"""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from elucis.ai.prompts import CP08
from elucis.core.config import Settings
from elucis.core.errors import ConflictError, NotFoundError, ValidationFailedError
from elucis.db.locks import Scope, lock
from elucis.db.models import Document, DocumentVersion
from elucis.modules import approvals
from elucis.modules.analysis import service as analysis
from elucis.modules.audit.recorder import record
from elucis.modules.documents import prd
from elucis.modules.identity.context import WorkspaceContext
from elucis.modules.identity.repository import enqueue_job
from elucis.modules.identity.schemas import JobRef
from elucis.modules.prioritisation import service as prioritisation
from elucis.modules.reports import summary
from elucis.modules.reports.schemas import ReportDetailOut, ReportOut
from elucis.modules.usage import tokens

TYPE = "executive_summary"


def start(db: Session, settings: Settings, ctx: WorkspaceContext) -> JobRef:
    ws = ctx.workspace_id
    lock(db, Scope.DOCUMENTS, ws)  # one report start at a time per workspace
    busy = db.execute(
        select(Document.id).where(
            Document.workspace_id == ws, Document.doc_type == TYPE, Document.status == "generating"
        )
    ).first()
    if busy is not None:
        raise ConflictError("A report is already being written.", code="generation_in_progress")
    if not prioritisation.ranking(db, ws).items:
        raise ValidationFailedError(
            "There is nothing to summarise yet. Run an analysis first.", code="no_priorities"
        )
    analysis.check_models(settings)
    doc_id = uuid.uuid4()
    job_id = enqueue_job(
        db,
        workspace_id=ws,
        job_type="generate_document",
        payload={"document_id": str(doc_id)},
        created_by=ctx.principal.user_id,
        idempotency_key=None,
    )
    db.add(
        Document(
            id=doc_id,
            workspace_id=ws,
            opportunity_id=None,
            doc_type=TYPE,
            title=f"Executive summary, {datetime.now(UTC):%d %b %Y}",
            status="generating",
            job_id=job_id,
            created_by=ctx.principal.user_id,
        )
    )
    db.flush()
    record(
        db,
        action="report.generation_started",
        workspace_id=ws,
        actor_user_id=ctx.principal.user_id,
        target_type="document",
        target_id=doc_id,
        details={"job_id": str(job_id)},
        ip=ctx.principal.ip,
    )
    return JobRef(job_id=job_id, resource_id=doc_id)


def _rows(
    db: Session, ws: uuid.UUID, doc_id: uuid.UUID | None = None
) -> list[tuple[Document, DocumentVersion | None]]:
    d, v = Document, DocumentVersion
    query = (
        select(d, v)
        .outerjoin(
            v,
            and_(
                v.workspace_id == d.workspace_id,
                v.document_id == d.id,
                v.version == d.current_version,
            ),
        )
        .where(d.workspace_id == ws, d.doc_type == TYPE)
        .order_by(d.created_at.desc(), d.id)
    )
    if doc_id is not None:
        query = query.where(d.id == doc_id)
    return [(row[0], row[1]) for row in db.execute(query).all()]


def _issues(version: DocumentVersion | None) -> list[dict[str, Any]]:
    """The stored flags, and the statements citing a record deleted since (IMP-89)."""
    if version is None:
        return []
    content = version.content or {}
    issues = list(content.get("issues", [])) + prd.deleted_evidence(
        [(s["key"], s["markdown"]) for s in content.get("sections", [])],
        (version.evidence_pack or {}).get("items", []),
    )
    return approvals.with_ids(version, issues)


def _out(
    doc: Document, version: DocumentVersion | None, decisions: list[approvals.DecisionOut]
) -> ReportOut:
    return ReportOut(
        id=doc.id,
        title=doc.title,
        status=doc.status,  # type: ignore[arg-type]
        current_version=doc.current_version,
        issues=len(_issues(version)),
        last_decision=approvals.current(doc, decisions),
        created_at=doc.created_at,
    )


def list_reports(db: Session, ctx: WorkspaceContext) -> list[ReportOut]:
    rows = _rows(db, ctx.workspace_id)
    decisions = approvals.history(db, ctx.workspace_id, "document", [d.id for d, _ in rows])
    return [_out(d, v, decisions[d.id]) for d, v in rows]


def _one(db: Session, ws: uuid.UUID, doc_id: uuid.UUID) -> tuple[Document, DocumentVersion | None]:
    rows = _rows(db, ws, doc_id)
    if not rows:
        raise NotFoundError("The report was not found.")
    return rows[0]


def report_detail(db: Session, ctx: WorkspaceContext, doc_id: uuid.UUID) -> ReportDetailOut:
    doc, version = _one(db, ctx.workspace_id, doc_id)
    decisions = approvals.history(db, ctx.workspace_id, "document", [doc_id])[doc_id]
    content = version.content if version else {}
    return ReportDetailOut.model_validate(
        {
            **_out(doc, version, decisions).model_dump(),
            "snapshot": content.get("snapshot", {}),
            "sections": content.get("sections", []),
            "facts": content.get("facts", []),
            "evidence": (version.evidence_pack if version else {}).get("items", []),
            "issues_list": _issues(version),
            "decisions": decisions,
            "model": (version.model_tags or {}).get("chat") if version else None,
            "prompt_version": (version.prompt_versions or {}).get(CP08.call_id)
            if version
            else None,
            "tokens": tokens.for_document(db, ctx.workspace_id, doc_id),
        }
    )


def approve(
    db: Session, ctx: WorkspaceContext, doc_id: uuid.UUID, body: approvals.ApproveIn
) -> ReportDetailOut:
    lock(db, Scope.DOCUMENTS, doc_id)
    doc, version = _one(db, ctx.workspace_id, doc_id)
    approvals.approve_version(db, ctx, doc, version, body, flags=_issues(version))
    return report_detail(db, ctx, doc_id)


def send_back(
    db: Session, ctx: WorkspaceContext, doc_id: uuid.UUID, body: approvals.SendBackIn
) -> ReportDetailOut:
    lock(db, Scope.DOCUMENTS, doc_id)
    doc, version = _one(db, ctx.workspace_id, doc_id)
    approvals.send_back_version(db, ctx, doc, version, body)
    return report_detail(db, ctx, doc_id)


def export_markdown(db: Session, ctx: WorkspaceContext, doc_id: uuid.UUID) -> tuple[str, str]:
    detail = report_detail(db, ctx, doc_id)
    if detail.status not in approvals.FINISHED:
        raise ConflictError("Only a finished report can be exported.", code="not_exportable")
    text = summary.to_markdown(
        detail.title,
        detail.snapshot,
        [s.model_dump() for s in detail.sections],
        [e.model_dump(mode="json") for e in detail.evidence],
        [i.model_dump() for i in detail.issues_list],
        status_line=approvals.status_line(
            detail.status, detail.current_version, detail.last_decision
        ),
    )
    slug = re.sub(r"[^a-z0-9]+", "-", detail.title.lower()).strip("-")[:60] or "report"
    return f"{slug}.md", text
