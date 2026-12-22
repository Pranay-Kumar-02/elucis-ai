"""Insights API: the dashboard summary (IMP-35, proposed), themes (API-33, API-34) and
request groups (API-37, API-38), all for the current run unless ``run_id`` is given."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query

from elucis.api.auth import DbDep, ViewerDep
from elucis.api.pagination import Page
from elucis.core.errors import ValidationFailedError
from elucis.modules.insights import changes, links, service
from elucis.modules.insights.schemas import (
    ChangesOut,
    ImportScopeOut,
    InsightsOut,
    RequestDetailOut,
    RequestOut,
    ThemeDetailOut,
    ThemeOut,
)
from elucis.modules.insights.stats import Filters

router = APIRouter(prefix="/workspaces/{ws}", tags=["insights"])

FeedbackSource = Literal["review", "ticket", "feature_request", "transcript", "other"]
FromQuery = Annotated[date | None, Query(alias="from")]
ToQuery = Annotated[date | None, Query(alias="to")]
SourceQuery = Annotated[FeedbackSource | None, Query()]
RunQuery = Annotated[uuid.UUID | None, Query()]


ImportQuery = Annotated[uuid.UUID | None, Query(description="Only this import's records")]


def query_filters(
    *,
    ctx: ViewerDep,
    db: DbDep,
    date_from: FromQuery = None,
    date_to: ToQuery = None,
    source_type: SourceQuery = None,
    import_id: ImportQuery = None,
) -> Filters:
    """The period, source and import filters shared by Insights, Requests and Priorities."""
    if date_from and date_to and date_from > date_to:
        raise ValidationFailedError(
            "The start of the period is after its end.",
            details=[{"field": "from", "issue": "after_to"}],
        )
    if import_id is not None:
        service.check_import(db, ctx.workspace_id, import_id)
    return Filters(
        date_from=date_from, date_to=date_to, source_type=source_type, import_job_id=import_id
    )


FiltersDep = Annotated[Filters, Depends(query_filters)]


@router.get("/insights/imports", summary="Feedback imports that can scope the views (IMP-83)")
def import_scopes(*, ctx: ViewerDep, db: DbDep, run_id: RunQuery = None) -> list[ImportScopeOut]:
    run = service._run(db, ctx.workspace_id, run_id)
    return service.import_scopes(db, ctx.workspace_id, run.id if run else None)


@router.get("/insights/changes", summary="What changed since the previous run (IMP-87)")
def run_changes(
    *,
    ctx: ViewerDep,
    db: DbDep,
    run_id: RunQuery = None,
    against: Annotated[
        uuid.UUID | None, Query(description="The older run; default: the run it replaced")
    ] = None,
) -> ChangesOut:
    return changes.run_changes(db, ctx.workspace_id, run_id, against)


@router.get("/insights", summary="Dashboard insights for one run and filter (IMP-35)")
def insights(
    *,
    ctx: ViewerDep,
    db: DbDep,
    filters: FiltersDep,
    pain_points_only: bool = False,
    run_id: RunQuery = None,
) -> InsightsOut:
    return service.insights(
        db,
        ctx,
        filters,
        pain_points_only=pain_points_only,
        run_id=run_id,
    )


@router.get("/themes", summary="API-33 Themes with statistics")
def list_themes(
    *,
    ctx: ViewerDep,
    db: DbDep,
    filters: FiltersDep,
    run_id: RunQuery = None,
) -> Page[ThemeOut]:
    run = service._run(db, ctx.workspace_id, run_id)
    items = service.theme_list(db, ctx.workspace_id, run.id, filters) if run else []
    return Page(items=items, next_cursor=None)


@router.get(
    "/themes/{theme_id}", summary="API-34 Theme detail, evidence, and its priority, PRDs and lane"
)
def theme_detail(
    *,
    theme_id: uuid.UUID,
    ctx: ViewerDep,
    db: DbDep,
    filters: FiltersDep,
    run_id: RunQuery = None,
) -> ThemeDetailOut:
    found = service.theme_detail(db, ctx, theme_id, filters, run_id)
    found.links = links.item_links(db, ctx.workspace_id, "theme", theme_id)
    return found


@router.get("/requests", summary="API-37 Feature-request groups")
def list_requests(
    *,
    ctx: ViewerDep,
    db: DbDep,
    filters: FiltersDep,
    run_id: RunQuery = None,
) -> Page[RequestOut]:
    run = service._run(db, ctx.workspace_id, run_id)
    items = service.request_list(db, ctx.workspace_id, run.id, filters) if run else []
    return Page(items=items, next_cursor=None)


@router.get(
    "/requests/{request_id}",
    summary="API-38 Request group detail, evidence, and its priority, PRDs and lane",
)
def request_detail(
    *,
    request_id: uuid.UUID,
    ctx: ViewerDep,
    db: DbDep,
    filters: FiltersDep,
    run_id: RunQuery = None,
) -> RequestDetailOut:
    found = service.request_detail(db, ctx, request_id, filters, run_id)
    return RequestDetailOut(
        **found.model_dump(), links=links.item_links(db, ctx.workspace_id, "request", request_id)
    )
