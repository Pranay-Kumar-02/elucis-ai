"""Feedback API: records of a theme or request group (API-26) and the record behind any figure
or quote (API-27)."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query

from elucis.api.auth import DbDep, ViewerDep
from elucis.api.pagination import Page
from elucis.core.errors import ValidationFailedError
from elucis.modules.feedback import service
from elucis.modules.feedback.schemas import RecordDetailOut, RecordOut

router = APIRouter(prefix="/workspaces/{ws}", tags=["feedback"])


@router.get("/feedback", summary="API-26 Records of a theme or request group, newest first")
def record_list(
    *,
    ctx: ViewerDep,
    db: DbDep,
    theme_id: Annotated[uuid.UUID | None, Query()] = None,
    request_id: Annotated[uuid.UUID | None, Query()] = None,
    run_id: Annotated[uuid.UUID | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=service.PAGE_MAX)] = 25,
    cursor: Annotated[str | None, Query(description="next_cursor of the previous page")] = None,
) -> Page[RecordOut]:
    if cursor is not None and not (cursor.isdigit() and len(cursor) <= 9):
        raise ValidationFailedError("The cursor is not valid.", code="invalid_cursor")
    items, following = service.record_list(
        db,
        ctx,
        theme_id=theme_id,
        request_id=request_id,
        run_id=run_id,
        limit=limit,
        offset=int(cursor or 0),
    )
    return Page(items=items, next_cursor=str(following) if following is not None else None)


@router.get("/feedback/{record_id}", summary="API-27 Record detail")
def record_detail(
    *,
    record_id: uuid.UUID,
    ctx: ViewerDep,
    db: DbDep,
    run_id: Annotated[uuid.UUID | None, Query()] = None,
) -> RecordDetailOut:
    return service.record_detail(db, ctx, record_id, run_id)
