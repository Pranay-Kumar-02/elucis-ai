"""Review API (IMP-59 and IMP-60, proposed for D09): the queue, one record, a person's label,
labelling-sheet import, agreement between labellers, export."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, File, Form, Query, Response, UploadFile

from elucis.ai.prompts import Category
from elucis.api.auth import DbDep, EditorDep, ViewerDep
from elucis.modules.review import service, sheets
from elucis.modules.review.schemas import (
    AgreementOut,
    Disagreement,
    FlaggedOut,
    LabelIn,
    Method,
    ReviewDetailOut,
    ReviewQueueOut,
    SheetImportOut,
    Status,
)

router = APIRouter(prefix="/workspaces/{ws}", tags=["review"])


@router.get(
    "/review",
    summary="Labels of the latest analysis: issue or request disagreements first, then the "
    "least certain",
)
def review_queue(
    *,
    ctx: ViewerDep,
    db: DbDep,
    category: Category | None = None,
    method: Method | None = None,
    disagreement: Disagreement | None = None,
    status: Status = "open",
    limit: int = Query(default=25, ge=1, le=service.PAGE_MAX),
    offset: int = Query(default=0, ge=0),
) -> ReviewQueueOut:
    return service.queue(
        db,
        ctx,
        category=category,
        method=method,
        disagreement=disagreement,
        status=status,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/review/flagged",
    summary="Records excluded as spam or AI instructions, with the reason (IMP-67)",
)
def flagged(
    *,
    ctx: ViewerDep,
    db: DbDep,
    limit: int = Query(default=25, ge=1, le=service.PAGE_MAX),
    offset: int = Query(default=0, ge=0),
) -> FlaggedOut:
    return service.flagged(db, ctx, limit=limit, offset=offset)


@router.get("/review/export", summary="Reviewed labels as JSON Lines (newest version each)")
def export(*, ctx: ViewerDep, db: DbDep) -> Response:
    filename, body = service.export_jsonl(db, ctx)
    return Response(
        content=body,
        media_type="application/x-ndjson; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post(
    "/review/sheets",
    summary="Import a completed labelling sheet as human labels (rejected rows are reported)",
)
def import_sheet(
    *,
    file: Annotated[UploadFile, File(description="A labelling sheet as CSV UTF-8, up to 2 MB")],
    sheet_id: Annotated[
        str | None,
        Form(description="sheet-<number>; taken from a file name like sheet-3.csv when absent"),
    ] = None,
    ctx: EditorDep,
    db: DbDep,
) -> SheetImportOut:
    content = file.file.read(sheets.MAX_BYTES + 1)
    return service.import_sheet(db, ctx, file.filename or "", content, sheet_id or None)


@router.get("/review/agreement", summary="Cohen's kappa per field between labelling sheets")
def agreement(*, ctx: ViewerDep, db: DbDep) -> AgreementOut:
    return service.agreement(db, ctx)


@router.get("/review/{record_id}", summary="One record: labels, how they came about, history")
def review_detail(*, record_id: uuid.UUID, ctx: ViewerDep, db: DbDep) -> ReviewDetailOut:
    return service.detail(db, ctx, record_id)


@router.put("/review/{record_id}", summary="Save a person's label as the next version")
def save_label(
    *, record_id: uuid.UUID, body: LabelIn, ctx: EditorDep, db: DbDep
) -> ReviewDetailOut:
    return service.save_label(db, ctx, record_id, body)
