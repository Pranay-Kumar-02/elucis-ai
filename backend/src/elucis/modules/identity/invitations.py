"""Invitations for people without an account yet (IMP-84, proposed).

An Owner invites an email with a role. The response carries the link's token once; only its
SHA-256 is stored, so neither the database nor the audit log can recreate the link. The link
is single-use, expires after ``LIFETIME``, and can be revoked. Opening it needs a signed-in
account with the invited email (email checked case-insensitively); accepting it adds that
account with the invited role. A newer invitation for the same email replaces an open one.
"""

from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from elucis.core.errors import AppError, ConflictError, NotFoundError
from elucis.db.engine import workspace_scope
from elucis.db.models import User, Workspace, WorkspaceInvitation, WorkspaceMembership
from elucis.modules.audit.recorder import record
from elucis.modules.identity import repository as repo
from elucis.modules.identity.context import Principal, WorkspaceContext
from elucis.modules.identity.schemas import (
    InvitationCreatedOut,
    InvitationIn,
    InvitationOut,
    InvitationPreviewOut,
    MembershipOut,
)

LIFETIME = timedelta(days=14)
INVALID = "This invitation link is not valid. It may have expired, been used or been revoked."


class InvitationForAnotherEmailError(AppError):
    status_code = 403
    code = "invitation_email_mismatch"
    message = "This invitation is for another email address. Sign in with that account."


def _hash(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


def _now() -> datetime:
    return datetime.now(UTC)


def _out(row: WorkspaceInvitation) -> InvitationOut:
    return InvitationOut(
        id=row.id,
        email=row.email_lower,
        role=row.role,  # type: ignore[arg-type]
        created_at=row.created_at,
        expires_at=row.expires_at,
        expired=row.expires_at <= _now(),
    )


def _open(ws: uuid.UUID) -> object:
    inv = WorkspaceInvitation
    return (inv.workspace_id == ws) & inv.accepted_at.is_(None) & inv.revoked_at.is_(None)


def create(db: Session, ctx: WorkspaceContext, data: InvitationIn) -> InvitationCreatedOut:
    email = data.email.strip().lower()
    user = repo.user_by_email(db, email)
    if user is not None and repo.member(db, ctx.workspace_id, user.id) is not None:
        raise ConflictError("This person is already a member of the workspace.")
    inv = WorkspaceInvitation
    replaced = (
        db.execute(
            update(inv)
            .where(_open(ctx.workspace_id), inv.email_lower == email)  # type: ignore[arg-type]
            .values(revoked_at=_now())
            .returning(inv.id)
        )
        .scalars()
        .all()
    )
    for old in replaced:
        record(
            db,
            action="invitation.revoked",
            workspace_id=ctx.workspace_id,
            actor_user_id=ctx.principal.user_id,
            target_type="invitation",
            target_id=old,
            details={"reason": "replaced"},
            ip=ctx.principal.ip,
        )
    token = secrets.token_urlsafe(32)
    row = WorkspaceInvitation(
        workspace_id=ctx.workspace_id,
        email_lower=email,
        role=data.role,
        token_hash=_hash(token),
        created_by=ctx.principal.user_id,
        expires_at=_now() + LIFETIME,
    )
    db.add(row)
    db.flush()
    db.refresh(row)
    # The email stays out of the audit details: the invitation ID identifies it.
    record(
        db,
        action="invitation.created",
        workspace_id=ctx.workspace_id,
        actor_user_id=ctx.principal.user_id,
        target_type="invitation",
        target_id=row.id,
        details={"role": data.role},
        ip=ctx.principal.ip,
    )
    return InvitationCreatedOut(invitation=_out(row), token=token)


def pending(db: Session, ctx: WorkspaceContext) -> list[InvitationOut]:
    """Invitations neither accepted nor revoked, newest first (expired ones say so)."""
    inv = WorkspaceInvitation
    rows = db.execute(
        select(inv).where(_open(ctx.workspace_id)).order_by(inv.created_at.desc())  # type: ignore[arg-type]
    ).scalars()
    return [_out(r) for r in rows]


def revoke(db: Session, ctx: WorkspaceContext, invitation_id: uuid.UUID) -> None:
    inv = WorkspaceInvitation
    found = db.execute(
        update(inv)
        .where(_open(ctx.workspace_id), inv.id == invitation_id)  # type: ignore[arg-type]
        .values(revoked_at=_now())
        .returning(inv.id)
    ).scalar_one_or_none()
    if found is None:
        raise NotFoundError("The invitation was not found or is no longer open.")
    record(
        db,
        action="invitation.revoked",
        workspace_id=ctx.workspace_id,
        actor_user_id=ctx.principal.user_id,
        target_type="invitation",
        target_id=invitation_id,
        ip=ctx.principal.ip,
    )


def _usable(db: Session, token: str, *, lock: bool) -> WorkspaceInvitation:
    inv = WorkspaceInvitation
    query = select(inv).where(
        inv.token_hash == _hash(token), inv.accepted_at.is_(None), inv.revoked_at.is_(None)
    )
    row = db.execute(query.with_for_update() if lock else query).scalar_one_or_none()
    if row is None or row.expires_at <= _now():
        raise NotFoundError(INVALID)
    return row


def preview(db: Session, principal: Principal, token: str) -> InvitationPreviewOut:
    row = _usable(db, token, lock=False)
    workspace = db.get(Workspace, row.workspace_id)
    inviter = db.get(User, row.created_by) if row.created_by else None
    user = db.get(User, principal.user_id)
    if workspace is None or user is None:
        raise NotFoundError(INVALID)
    return InvitationPreviewOut(
        workspace_name=workspace.name,
        role=row.role,  # type: ignore[arg-type]
        email=row.email_lower,
        invited_by=(inviter.display_name or inviter.email) if inviter else None,
        expires_at=row.expires_at,
        email_matches=user.email.strip().lower() == row.email_lower,
    )


def accept(db: Session, principal: Principal, token: str) -> MembershipOut:
    row = _usable(db, token, lock=True)
    user = db.get(User, principal.user_id)
    workspace = db.get(Workspace, row.workspace_id)
    if user is None or workspace is None:
        raise NotFoundError(INVALID)
    if user.email.strip().lower() != row.email_lower:
        raise InvitationForAnotherEmailError()
    existing = db.get(WorkspaceMembership, (row.workspace_id, user.id))
    if existing is not None and existing.deactivated_at is not None:
        raise ConflictError("Your access to this workspace is deactivated. Ask an Owner.")
    workspace_scope(db, row.workspace_id)  # the audit entries belong to this workspace
    if existing is None:
        repo.insert_membership(
            db,
            workspace_id=row.workspace_id,
            user_id=user.id,
            role=row.role,
            added_by=row.created_by or user.id,
        )
        record(
            db,
            action="member.added",
            workspace_id=row.workspace_id,
            actor_user_id=user.id,
            target_type="user",
            target_id=user.id,
            details={"role": row.role, "invitation_id": str(row.id)},
            ip=principal.ip,
        )
    row.accepted_at = _now()
    row.accepted_by = user.id
    record(
        db,
        action="invitation.accepted",
        workspace_id=row.workspace_id,
        actor_user_id=user.id,
        target_type="invitation",
        target_id=row.id,
        ip=principal.ip,
    )
    role = existing.role if existing is not None else row.role
    return MembershipOut(workspace_id=workspace.id, workspace_name=workspace.name, role=role)  # type: ignore[arg-type]
