"""Roadmap API (IMP-52, proposed): propose, list, read and reorder (D09 API-68 to API-70).
Dependencies (API-71), approval (API-72) and export (API-73) are not built yet."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, status

from elucis.api.auth import DbDep, EditorDep, ViewerDep
from elucis.api.pagination import Page
from elucis.modules.roadmap import service
from elucis.modules.roadmap.schemas import MoveIn, ProposeIn, RoadmapOut, RoadmapSummaryOut

router = APIRouter(prefix="/workspaces/{ws}", tags=["roadmaps"])


@router.post(
    "/roadmaps",
    status_code=status.HTTP_201_CREATED,
    summary="API-68 Propose a roadmap from the top priorities and a lane capacity",
)
def propose(*, body: ProposeIn, ctx: EditorDep, db: DbDep) -> RoadmapOut:
    return service.propose(db, ctx, body)


@router.get("/roadmaps", summary="API-69 Roadmaps, newest first")
def list_roadmaps(*, ctx: ViewerDep, db: DbDep) -> Page[RoadmapSummaryOut]:
    return Page(items=service.list_roadmaps(db, ctx), next_cursor=None)


@router.get("/roadmaps/{roadmap_id}", summary="API-69 Lanes, items, efforts and evidence links")
def roadmap_detail(*, roadmap_id: uuid.UUID, ctx: ViewerDep, db: DbDep) -> RoadmapOut:
    return service.roadmap_detail(db, ctx, roadmap_id)


@router.patch(
    "/roadmaps/{roadmap_id}/items/{item_id}",
    summary="API-70 Move an item to a lane and position (kept as a manual placement)",
)
def move_item(
    *, roadmap_id: uuid.UUID, item_id: uuid.UUID, body: MoveIn, ctx: EditorDep, db: DbDep
) -> RoadmapOut:
    return service.move_item(db, ctx, roadmap_id, item_id, body)
