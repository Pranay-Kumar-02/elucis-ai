"""Reports API (IMP-76, proposed): the executive summary and product strategy report."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Response, status

from elucis.api.auth import DbDep, EditorDep, ViewerDep
from elucis.api.deps import SettingsDep
from elucis.api.pagination import Page
from elucis.modules.identity.schemas import JobRef
from elucis.modules.reports import service
from elucis.modules.reports.schemas import ReportDetailOut, ReportOut

router = APIRouter(prefix="/workspaces/{ws}", tags=["reports"])


@router.post(
    "/reports",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Write an executive summary of the workspace (API-59 for summaries)",
)
def start(*, ctx: EditorDep, db: DbDep, settings: SettingsDep) -> JobRef:
    return service.start(db, settings, ctx)


@router.get("/reports", summary="Executive summaries, newest first")
def list_reports(*, ctx: ViewerDep, db: DbDep) -> Page[ReportOut]:
    return Page(items=service.list_reports(db, ctx), next_cursor=None)


@router.get("/reports/{doc_id}", summary="An executive summary: figures, narrative, evidence")
def report_detail(*, doc_id: uuid.UUID, ctx: ViewerDep, db: DbDep) -> ReportDetailOut:
    return service.report_detail(db, ctx, doc_id)


@router.get("/reports/{doc_id}/export", summary="Markdown export of an executive summary")
def export(*, doc_id: uuid.UUID, ctx: ViewerDep, db: DbDep) -> Response:
    filename, text = service.export_markdown(db, ctx, doc_id)
    return Response(
        content=text,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
