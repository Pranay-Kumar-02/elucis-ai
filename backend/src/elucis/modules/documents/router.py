"""PRD API (IMP-51, proposed). Generation is started from a priority item (adapts D09 API-58,
which addresses the opportunity by its own ID); the rest follows API-60, 61, 62 and 67."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Query, Response, status

from elucis.api.auth import DbDep, EditorDep, ViewerDep
from elucis.api.deps import SettingsDep
from elucis.api.pagination import Page
from elucis.modules.approvals import ApproveIn, SendBackIn
from elucis.modules.documents import service
from elucis.modules.documents.schemas import (
    DocumentDetailOut,
    DocumentEditIn,
    DocumentOut,
)
from elucis.modules.identity.schemas import JobRef
from elucis.modules.prioritisation.schemas import Kind

router = APIRouter(prefix="/workspaces/{ws}", tags=["documents"])


@router.post(
    "/priorities/{kind}/{item_id}/prd",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Write a PRD draft for a pain point or request group (API-58)",
)
def start_prd(
    *,
    kind: Kind,
    item_id: uuid.UUID,
    ctx: EditorDep,
    db: DbDep,
    settings: SettingsDep,
    stories: bool = Query(False, description="Also write user stories once the PRD is written"),
) -> JobRef:
    return service.start_prd(db, settings, ctx, kind, item_id, stories=stories)


@router.post(
    "/documents/{doc_id}/stories",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Write user stories for a PRD draft (IMP-71, proposed; adapts API-63)",
)
def start_stories(*, doc_id: uuid.UUID, ctx: EditorDep, db: DbDep, settings: SettingsDep) -> JobRef:
    return service.start_stories(db, settings, ctx, doc_id)


@router.get("/documents", summary="API-60 PRDs, newest first")
def list_documents(*, ctx: ViewerDep, db: DbDep) -> Page[DocumentOut]:
    return Page(items=service.list_documents(db, ctx), next_cursor=None)


@router.get("/documents/{doc_id}", summary="API-61 A PRD's current version with its flags")
def document_detail(*, doc_id: uuid.UUID, ctx: ViewerDep, db: DbDep) -> DocumentDetailOut:
    return service.document_detail(db, ctx, doc_id)


@router.patch("/documents/{doc_id}", summary="API-62 Save edits as a new version")
def save_edit(
    *, doc_id: uuid.UUID, body: DocumentEditIn, ctx: EditorDep, db: DbDep
) -> DocumentDetailOut:
    return service.save_edit(db, ctx, doc_id, body)


@router.post(
    "/documents/{doc_id}/approve",
    summary="API-66 Approve the version that was read; every flagged claim must be acknowledged",
)
def approve(*, doc_id: uuid.UUID, body: ApproveIn, ctx: EditorDep, db: DbDep) -> DocumentDetailOut:
    return service.approve(db, ctx, doc_id, body)


@router.post(
    "/documents/{doc_id}/send-back",
    summary="Send the version that was read back with a reason (IMP-94, proposed)",
)
def send_back(
    *, doc_id: uuid.UUID, body: SendBackIn, ctx: EditorDep, db: DbDep
) -> DocumentDetailOut:
    return service.send_back(db, ctx, doc_id, body)


@router.get("/documents/{doc_id}/export", summary="API-67 Markdown export")
def export(*, doc_id: uuid.UUID, ctx: ViewerDep, db: DbDep) -> Response:
    filename, text = service.export_markdown(db, ctx, doc_id)
    return Response(
        content=text,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
