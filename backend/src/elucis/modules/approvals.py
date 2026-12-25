"""Decisions on PRDs, reports and roadmaps (FR-DOC-08, SEC-13; D09 API-66 and API-72, IMP-94).

One row of ``approvals`` per decision, never changed afterwards: who, when, the reason, the
PRD version and a SHA-256 of the exact content decided on. The caller holds the lock on what is
decided on. PRDs and reports are both ``documents`` rows and share ``approve_version`` and
``send_back_version``; a roadmap calls ``decide`` itself.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import Collection, Sequence
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from elucis.core.errors import ConflictError, ValidationFailedError
from elucis.db.models import Approval, Document, DocumentVersion, User
from elucis.modules.audit.recorder import record
from elucis.modules.identity.context import WorkspaceContext

Decision = Literal["approved", "sent_back"]
Subject = Literal["document", "roadmap"]
FINISHED = ("draft", "approved")
Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


class DecisionOut(BaseModel):
    id: uuid.UUID
    decision: Decision
    version: int | None = Field(description="The version decided on; None for a roadmap")
    content_hash: str = Field(description="SHA-256 of the exact content decided on")
    by: str
    at: datetime
    reason: str | None = Field(description="Why it was sent back")
    acknowledged: int = Field(description="Flagged claims acknowledged with the approval")


class ApproveIn(BaseModel):
    version: int = Field(ge=1, description="The version that was read")
    acknowledged_claim_ids: list[uuid.UUID] = Field(
        default=[], max_length=500, description="IDs of the flagged claims acknowledged (SEC-13)"
    )


class SendBackIn(BaseModel):
    version: int = Field(ge=1, description="The version that was read")
    reason: Reason


def content_hash(content: Any) -> str:
    text = json.dumps(content, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(text.encode()).hexdigest()


def history(
    db: Session, ws: uuid.UUID, subject: Subject, ids: Sequence[uuid.UUID]
) -> dict[uuid.UUID, list[DecisionOut]]:
    """Every decision on these PRDs or roadmaps, newest first."""
    a = Approval
    rows = db.execute(
        select(a, func.coalesce(User.display_name, User.email))
        .join(User, User.id == a.approved_by)
        .where(a.workspace_id == ws, a.subject_kind == subject, a.subject_id.in_(ids))
        .order_by(a.approved_at.desc(), a.id)
    ).all()
    out: dict[uuid.UUID, list[DecisionOut]] = {i: [] for i in ids}
    for row, by in rows:
        out[row.subject_id].append(
            DecisionOut(
                id=row.id,
                decision="approved" if row.decision == "approved" else "sent_back",
                version=row.subject_version,
                content_hash=(row.payload_hash or b"").hex(),
                by=by,
                at=row.approved_at,
                reason=row.note,
                acknowledged=len(row.acknowledged_claim_ids),
            )
        )
    return out


def decide(
    db: Session,
    ctx: WorkspaceContext,
    subject: Subject,
    subject_id: uuid.UUID,
    decision: Decision,
    *,
    content: str,
    version: int | None = None,
    reason: str | None = None,
    acknowledged: Collection[uuid.UUID] = (),
) -> None:
    db.add(
        Approval(
            workspace_id=ctx.workspace_id,
            subject_kind=subject,
            subject_id=subject_id,
            subject_version=version,
            decision="approved" if decision == "approved" else "rejected",
            approved_by=ctx.principal.user_id,
            approved_at=func.clock_timestamp(),
            payload_hash=bytes.fromhex(content),
            acknowledged_claim_ids=sorted(acknowledged),
            note=reason,
        )
    )
    db.flush()
    # The reason stays out of the audit log, which holds no free text (D07) and is never edited.
    record(
        db,
        action=f"{subject}.{decision}",
        workspace_id=ctx.workspace_id,
        actor_user_id=ctx.principal.user_id,
        target_type=subject,
        target_id=subject_id,
        details={"decision": decision, "version": content if version is None else version},
        ip=ctx.principal.ip,
    )


# ---------------------------------------------------------------- PRDs and reports
def with_ids(version: DocumentVersion, issues: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """The flags with an ID that names their place and text in this version, so that an
    acknowledgement (SEC-13) never carries over to another version or to a later flag."""
    return [
        {**i, "id": uuid.uuid5(version.id, f"{n}|{i['section']}|{i['kind']}|{i['detail']}")}
        for n, i in enumerate(issues)
    ]


def current(doc: Document, decisions: Sequence[DecisionOut]) -> DecisionOut | None:
    """The decision on the current version, if there is one."""
    return next((d for d in decisions if d.version == doc.current_version), None)


def _undecided(
    db: Session, doc: Document, version: DocumentVersion | None, read: int
) -> DocumentVersion:
    """The current version, if it is finished, is the one that was read and has no decision."""
    if doc.status not in FINISHED or version is None:
        raise ConflictError("Only a finished document can be decided on.", code="not_finished")
    if read != doc.current_version:
        raise ConflictError(
            "Someone saved a newer version. Reload it before you decide.", code="version_conflict"
        )
    if current(doc, history(db, doc.workspace_id, "document", [doc.id])[doc.id]):
        raise ConflictError(
            "This version was already approved or sent back. Reload to see the decision.",
            code="already_decided",
        )
    return version


def _document_hash(doc: Document, version: DocumentVersion) -> str:
    return content_hash([doc.title, version.content, version.evidence_pack])


def approve_version(
    db: Session,
    ctx: WorkspaceContext,
    doc: Document,
    version: DocumentVersion | None,
    body: ApproveIn,
    *,
    flags: Sequence[dict[str, Any]],
) -> None:
    found = _undecided(db, doc, version, body.version)
    flagged = {f["id"] for f in flags}
    if missing := flagged - set(body.acknowledged_claim_ids):
        raise ValidationFailedError(
            f"Acknowledge every flagged claim before you approve ({len(missing)} left).",
            code="unacknowledged_claims",
        )
    decide(
        db, ctx, "document", doc.id, "approved",
        content=_document_hash(doc, found), version=body.version, acknowledged=flagged,
    )  # fmt: skip
    doc.status, doc.approved_version = "approved", body.version
    db.flush()


def send_back_version(
    db: Session,
    ctx: WorkspaceContext,
    doc: Document,
    version: DocumentVersion | None,
    body: SendBackIn,
) -> None:
    """The version stays a draft."""
    found = _undecided(db, doc, version, body.version)
    decide(
        db, ctx, "document", doc.id, "sent_back",
        content=_document_hash(doc, found), version=body.version, reason=body.reason,
    )  # fmt: skip


def status_line(status: str, version: int, last: DecisionOut | None) -> str:
    """The status, approver and date for an export."""
    line = f"**Status:** {'Approved' if status == 'approved' else 'Draft'}, version {version}"
    if last is None:
        return line
    verb = "by" if last.decision == "approved" else "sent back by"
    return f"{line}, {verb} {' '.join(last.by.split())} on {last.at:%Y-%m-%d}"
