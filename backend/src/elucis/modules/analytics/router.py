"""Product analytics API (D09 API-42 to API-44; IMP-73). Metric files are imported with
API-15 (``source_type: "metrics"``)."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Query, status

from elucis.api.auth import DbDep, EditorDep, ViewerDep
from elucis.api.pagination import Page
from elucis.modules.analytics import service
from elucis.modules.analytics.schemas import MetricOut, ReleaseIn, ReleaseOut, SeriesOut

router = APIRouter(prefix="/workspaces/{ws}", tags=["analytics"])


@router.get("/metrics", summary="API-42 Metric definitions with their dimensions and dates")
def list_metrics(*, ctx: ViewerDep, db: DbDep) -> Page[MetricOut]:
    return Page(items=service.metrics(db, ctx.workspace_id), next_cursor=None)


@router.get(
    "/metrics/{metric_id}/series",
    summary="API-43 A metric's values per dimension, gaps as null, with release markers",
)
def metric_series(
    *,
    metric_id: uuid.UUID,
    ctx: ViewerDep,
    db: DbDep,
    start: Annotated[date | None, Query(alias="from")] = None,
    end: Annotated[date | None, Query(alias="to")] = None,
    dimension: Annotated[str | None, Query(max_length=200)] = None,
) -> SeriesOut:
    return service.series(
        db, ctx.workspace_id, metric_id, start=start, end=end, dimension=dimension
    )


@router.get("/releases", summary="API-44 Registered releases, newest first")
def list_releases(*, ctx: ViewerDep, db: DbDep) -> Page[ReleaseOut]:
    return Page(items=service.releases(db, ctx.workspace_id), next_cursor=None)


@router.post("/releases", status_code=status.HTTP_201_CREATED, summary="API-44 Register a release")
def register_release(*, body: ReleaseIn, ctx: EditorDep, db: DbDep) -> ReleaseOut:
    return service.register_release(db, ctx, body)
