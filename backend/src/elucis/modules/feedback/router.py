"""Feedback API: the record behind any figure or quote (API-27)."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query

from elucis.api.auth import DbDep, ViewerDep
from elucis.modules.feedback import service
from elucis.modules.feedback.schemas import RecordDetailOut

router = APIRouter(prefix="/workspaces/{ws}", tags=["feedback"])


@router.get("/feedback/{record_id}", summary="API-27 Record detail")
def record_detail(
    *,
    record_id: uuid.UUID,
    ctx: ViewerDep,
    db: DbDep,
    run_id: Annotated[uuid.UUID | None, Query()] = None,
) -> RecordDetailOut:
    return service.record_detail(db, ctx, record_id, run_id)
