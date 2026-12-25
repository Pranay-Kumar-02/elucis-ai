"""PRDs for the API (IMP-51, proposed): start generation, list, read, edit and export.

Call chain::

    start_prd(db, settings, ctx, kind, id)   -> JobRef; the worker writes version 1
                                                (and the user stories, with stories=True)
    start_stories(db, settings, ctx, id)     -> JobRef; the worker adds stories as a new version
    list_documents / document_detail         -> the current version with its flags
    save_edit(db, ctx, id, edit)             -> a new version, citations checked again
    approve / send_back(db, ctx, id, body)   -> one decision on the current version (IMP-94)
    export_markdown(db, ctx, id)             -> (filename, Markdown)
"""

from __future__ import annotations

import re
import uuid
from typing import Any, Literal

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from elucis.core.config import Settings
from elucis.core.errors import ConflictError, NotFoundError, ValidationFailedError
from elucis.db.locks import Scope, lock
from elucis.db.models import (
    AggregatedRequest,
    Document,
    DocumentVersion,
    Job,
    Opportunity,
    Theme,
    Workspace,
)
from elucis.modules import approvals
from elucis.modules.analysis import service as analysis
from elucis.modules.audit.recorder import record
from elucis.modules.documents import prd
from elucis.modules.documents.schemas import (
    DocumentDetailOut,
    DocumentEditIn,
    DocumentOut,
    EvidenceItemOut,
    IssueOut,
    SectionOut,
    Story,
)
from elucis.modules.identity.context import WorkspaceContext
from elucis.modules.identity.repository import enqueue_job
from elucis.modules.identity.schemas import JobRef
from elucis.modules.prioritisation import service as prioritisation
from elucis.modules.prioritisation.schemas import Kind
from elucis.modules.usage import tokens

ACTIVE_JOB = ("queued", "running", "retry_wait")


def start_prd(
    db: Session,
    settings: Settings,
    ctx: WorkspaceContext,
    kind: Kind,
    item_id: uuid.UUID,
    *,
    stories: bool = False,
) -> JobRef:
    ws = ctx.workspace_id
    item = prioritisation.find(prioritisation.ranking(db, ws), kind, item_id)
    opportunity = prioritisation.opportunity_for(db, ws, item)
    lock(db, Scope.DOCUMENTS, opportunity.id)  # a second start waits, then sees "generating"
    busy = db.execute(
        select(Document.id).where(
            Document.workspace_id == ws,
            Document.opportunity_id == opportunity.id,
            Document.status == "generating",
        )
    ).first()
    if busy is not None:
        raise ConflictError(
            "A PRD for this item is already being written.", code="generation_in_progress"
        )
    analysis.check_models(settings)
    doc_id = uuid.uuid4()
    job_id = enqueue_job(
        db,
        workspace_id=ws,
        job_type="generate_document",
        payload={"document_id": str(doc_id), **({"stories": True} if stories else {})},
        created_by=ctx.principal.user_id,
        idempotency_key=None,
    )
    db.add(
        Document(
            id=doc_id,
            workspace_id=ws,
            opportunity_id=opportunity.id,
            doc_type="prd",
            title=f"PRD: {item.title}",
            status="generating",
            job_id=job_id,
            created_by=ctx.principal.user_id,
        )
    )
    db.flush()
    record(
        db,
        action="document.generation_started",
        workspace_id=ws,
        actor_user_id=ctx.principal.user_id,
        target_type="document",
        target_id=doc_id,
        details={"job_id": str(job_id)},
        ip=ctx.principal.ip,
    )
    return JobRef(job_id=job_id, resource_id=doc_id)


def _stories_job(db: Session, ws: uuid.UUID, doc_id: uuid.UUID) -> str | None:
    """The status of the latest job asked to write this document's user stories."""
    return db.execute(
        select(Job.status)
        .where(
            Job.workspace_id == ws,
            Job.job_type == "generate_document",
            Job.payload["document_id"].astext == str(doc_id),
            Job.payload["stories"].astext == "true",
        )
        .order_by(Job.created_at.desc(), Job.id.desc())
        .limit(1)
    ).scalar_one_or_none()


def start_stories(
    db: Session, settings: Settings, ctx: WorkspaceContext, doc_id: uuid.UUID
) -> JobRef:
    """Write user stories for a finished draft; they are saved as its next version."""
    ws = ctx.workspace_id
    lock(db, Scope.DOCUMENTS, doc_id)
    doc = _one(db, ws, doc_id)[0]
    if doc.status != "draft":
        raise ConflictError(
            "User stories can be written for a finished draft only.", code="not_editable"
        )
    if _stories_job(db, ws, doc_id) in ACTIVE_JOB:
        raise ConflictError(
            "User stories for this PRD are already being written.",
            code="generation_in_progress",
        )
    analysis.check_models(settings)
    job_id = enqueue_job(
        db,
        workspace_id=ws,
        job_type="generate_document",
        payload={"document_id": str(doc_id), "stories": True},
        created_by=ctx.principal.user_id,
        idempotency_key=None,
    )
    record(
        db,
        action="document.stories_started",
        workspace_id=ws,
        actor_user_id=ctx.principal.user_id,
        target_type="document",
        target_id=doc_id,
        details={"job_id": str(job_id)},
        ip=ctx.principal.ip,
    )
    return JobRef(job_id=job_id, resource_id=doc_id)


def _rows(db: Session, ws: uuid.UUID, doc_id: uuid.UUID | None = None) -> list[Any]:
    d, v, o, t, r = Document, DocumentVersion, Opportunity, Theme, AggregatedRequest
    # Themes and request groups belong to the run that made them (IMP-33, IMP-54), so the
    # source is in the latest analysis exactly when its group was made by the current run.
    current = select(Workspace.current_analysis_run_id).where(Workspace.id == ws).scalar_subquery()
    in_current = func.coalesce(or_(t.first_run_id == current, r.first_run_id == current), False)
    query = (
        select(d, o.source_kind, o.title.label("source_title"), in_current.label("live"), v)
        .join(o, and_(o.workspace_id == d.workspace_id, o.id == d.opportunity_id))
        .outerjoin(t, and_(t.workspace_id == o.workspace_id, t.id == o.theme_id))
        .outerjoin(r, and_(r.workspace_id == o.workspace_id, r.id == o.request_id))
        .outerjoin(
            v,
            and_(
                v.workspace_id == d.workspace_id,
                v.document_id == d.id,
                v.version == d.current_version,
            ),
        )
        .where(d.workspace_id == ws, d.doc_type == "prd")
        .order_by(d.created_at.desc(), d.id)
    )
    if doc_id is not None:
        query = query.where(d.id == doc_id)
    return list(db.execute(query).all())


def _issues(version: Any) -> list[dict[str, Any]]:
    """The stored flags, and the statements citing a record deleted since (IMP-89)."""
    if version is None:
        return []
    content = version.content or {}
    sections = content.get("sections", [])
    issues = list(content.get("issues", [])) + prd.deleted_evidence(
        [(s["key"], s["markdown"]) for s in sections],
        (version.evidence_pack or {}).get("items", []),
        content.get("stories", []),
    )
    return approvals.with_ids(version, issues)


def _summary(row: Any, decisions: list[approvals.DecisionOut]) -> DocumentOut:
    doc, kind, source_title, live, version = row
    return DocumentOut(
        id=doc.id,
        title=doc.title,
        status=doc.status,
        source_kind=kind,
        source_title=source_title,
        source_in_current_run=bool(live),
        current_version=doc.current_version,
        issues=len(_issues(version)),
        last_decision=approvals.current(doc, decisions),
        created_at=doc.created_at,
        updated_at=version.created_at if version else None,
    )


def list_documents(db: Session, ctx: WorkspaceContext) -> list[DocumentOut]:
    rows = _rows(db, ctx.workspace_id)
    decisions = approvals.history(db, ctx.workspace_id, "document", [r[0].id for r in rows])
    return [_summary(r, decisions[r[0].id]) for r in rows]


def _one(db: Session, ws: uuid.UUID, doc_id: uuid.UUID) -> Any:
    rows = _rows(db, ws, doc_id)
    if not rows:
        raise NotFoundError("The document was not found.")
    return rows[0]


def _stories_status(job: str | None) -> Literal["none", "writing", "failed"]:
    if job in ACTIVE_JOB:
        return "writing"
    return "failed" if job in {"failed", "succeeded_with_errors"} else "none"


def document_detail(db: Session, ctx: WorkspaceContext, doc_id: uuid.UUID) -> DocumentDetailOut:
    row = _one(db, ctx.workspace_id, doc_id)
    version = row[4]
    content = version.content if version else {}
    job = _stories_job(db, ctx.workspace_id, doc_id)
    prompts = (version.prompt_versions or {}) if version else {}
    decisions = approvals.history(db, ctx.workspace_id, "document", [doc_id])[doc_id]
    return DocumentDetailOut(
        **_summary(row, decisions).model_dump(),
        sections=[SectionOut(**s) for s in content.get("sections", [])],
        stories=[Story(**s) for s in content.get("stories", [])],
        stories_status=_stories_status(job),
        issues_list=[IssueOut.model_validate(i) for i in _issues(version)],
        evidence=[
            EvidenceItemOut(**p)
            for p in (version.evidence_pack if version else {}).get("items", [])
        ],
        facts=content.get("facts", []),
        model=(version.model_tags or {}).get("chat") if version else None,
        prompt_version=prompts.get("CP-06"),
        stories_prompt_version=prompts.get("CP-06/stories"),
        change_note=version.change_note if version else None,
        decisions=decisions,
        tokens=tokens.for_document(db, ctx.workspace_id, doc_id),
    )


def save_edit(
    db: Session, ctx: WorkspaceContext, doc_id: uuid.UUID, edit: DocumentEditIn
) -> DocumentDetailOut:
    """Save an Editor's text as the next version (FR-DOC-10); the citations are checked
    again against the same evidence pack."""
    ws = ctx.workspace_id
    # Two saves from the same version: the second waits, then gets version_conflict.
    lock(db, Scope.DOCUMENTS, doc_id)
    doc, _kind, _title, _live, version = _one(db, ws, doc_id)
    if doc.status not in approvals.FINISHED or version is None:
        raise ConflictError("Only a finished PRD can be edited.", code="not_editable")
    if edit.base_version != doc.current_version:
        raise ConflictError(
            "Someone saved a newer version. Reload it before saving your changes.",
            code="version_conflict",
        )
    keys = [s.key for s in edit.sections]
    if keys != list(prd.SECTION_KEYS):
        raise ValidationFailedError(
            "Send every section once, in template order.",
            details=[{"field": "sections", "issue": "must match the template"}],
        )
    titles = dict(prd.SECTIONS)
    sections = [
        {"key": s.key, "title": titles[s.key], "markdown": s.markdown} for s in edit.sections
    ]
    stories = (
        version.content.get("stories", [])
        if edit.stories is None
        else [s.model_dump() for s in edit.stories]
    )
    codes = [p["code"] for p in version.evidence_pack.get("items", [])]
    issues = prd.check_sections(sections, codes) + prd.check_stories(stories, codes)
    db.add(
        DocumentVersion(
            workspace_id=ws,
            document_id=doc.id,
            version=doc.current_version + 1,
            content={
                "sections": sections,
                "stories": stories,
                "issues": prd.issues_json(issues),
                "facts": version.content.get("facts", []),
            },
            evidence_pack=version.evidence_pack,
            model_tags=version.model_tags,
            prompt_versions=version.prompt_versions,
            created_by=ctx.principal.user_id,
            change_note="Edited",
        )
    )
    doc.current_version += 1
    doc.status = "draft"  # an approval covers one version; the older one stays in the history
    doc.title = edit.title.strip()
    db.flush()
    record(
        db,
        action="document.edited",
        workspace_id=ws,
        actor_user_id=ctx.principal.user_id,
        target_type="document",
        target_id=doc.id,
        ip=ctx.principal.ip,
    )
    return document_detail(db, ctx, doc.id)


def _to_decide(db: Session, ws: uuid.UUID, doc_id: uuid.UUID) -> tuple[Any, Any]:
    """The PRD and its current version, locked, once no stories are being written for it."""
    lock(db, Scope.DOCUMENTS, doc_id)  # an edit or another decision goes first or after
    doc, _kind, _title, _live, version = _one(db, ws, doc_id)
    if _stories_job(db, ws, doc_id) in ACTIVE_JOB:
        raise ConflictError(
            "User stories are still being written. Decide once they are saved.",
            code="generation_in_progress",
        )
    return doc, version


def approve(
    db: Session, ctx: WorkspaceContext, doc_id: uuid.UUID, body: approvals.ApproveIn
) -> DocumentDetailOut:
    """Approve the version that was read, with its stories (FR-DOC-08)."""
    doc, version = _to_decide(db, ctx.workspace_id, doc_id)
    approvals.approve_version(db, ctx, doc, version, body, flags=_issues(version))
    return document_detail(db, ctx, doc_id)


def send_back(
    db: Session, ctx: WorkspaceContext, doc_id: uuid.UUID, body: approvals.SendBackIn
) -> DocumentDetailOut:
    """Send the version that was read back with a reason; it stays a draft."""
    doc, version = _to_decide(db, ctx.workspace_id, doc_id)
    approvals.send_back_version(db, ctx, doc, version, body)
    return document_detail(db, ctx, doc_id)


def export_markdown(db: Session, ctx: WorkspaceContext, doc_id: uuid.UUID) -> tuple[str, str]:
    detail = document_detail(db, ctx, doc_id)
    if detail.status not in approvals.FINISHED:
        raise ConflictError("Only a finished PRD can be exported.", code="not_exportable")
    text = prd.to_markdown(
        detail.title,
        [s.model_dump() for s in detail.sections],
        [e.model_dump(mode="json") for e in detail.evidence],
        [i.model_dump() for i in detail.issues_list],
        [s.model_dump() for s in detail.stories],
        status_line=approvals.status_line(
            detail.status, detail.current_version, detail.last_decision
        ),
        approved=detail.status == "approved",
    )
    slug = re.sub(r"[^a-z0-9]+", "-", detail.title.lower()).strip("-")[:60] or "prd"
    return f"{slug}.md", text
