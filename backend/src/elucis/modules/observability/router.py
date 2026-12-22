"""Observability routes for Owners (IMP-85, proposed for D09): health, runs, errors, queue,
model latency, recent log lines and a record's lineage."""

from __future__ import annotations

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Query

from elucis.api.auth import DbDep, OwnerDep
from elucis.api.deps import SettingsDep
from elucis.core.log_buffer import recent_logs
from elucis.modules.observability import service
from elucis.modules.observability.schemas import LineageOut, LogsOut, ObservabilityOut, Window

router = APIRouter(prefix="/workspaces/{ws}/observability", tags=["observability"])


@router.get("", summary="Health, queue, runs, errors and model latency")
def overview(
    ctx: OwnerDep, db: DbDep, settings: SettingsDep, window: Window = "7d"
) -> ObservabilityOut:
    return service.overview(db, settings, ctx, window)


@router.get("/logs", summary="Recent log lines of this workspace, newest first")
def logs(
    *,
    ctx: OwnerDep,
    level: Literal["info", "warning"] = "info",
    request_id: Annotated[str | None, Query(pattern=r"^[A-Za-z0-9._-]{8,64}$")] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 200,
) -> LogsOut:
    return service.logs(recent_logs, ctx, min_level=level, request_id=request_id, limit=limit)


@router.get("/lineage/{record_id}", summary="Where a record came from and what was made of it")
def lineage(record_id: uuid.UUID, ctx: OwnerDep, db: DbDep) -> LineageOut:
    return service.lineage(db, ctx, record_id)
