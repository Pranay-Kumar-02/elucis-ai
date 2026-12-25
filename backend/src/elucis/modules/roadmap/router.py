"""Roadmap API (IMP-52, proposed): propose, list, read and reorder (D09 API-68 to API-70),
and milestone suggestions (IMP-75, proposed). Dependencies (API-71) and export (API-73)
are not built yet."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, status

from elucis.api.auth import DbDep, EditorDep, ViewerDep
from elucis.api.deps import SettingsDep
from elucis.api.pagination import Page
from elucis.modules.identity.schemas import JobRef
from elucis.modules.roadmap import milestones, service
from elucis.modules.roadmap.schemas import (
    MilestoneIn,
    MilestoneOut,
    MilestonesOut,
    MoveIn,
    ProposeIn,
    RoadmapApproveIn,
    RoadmapOut,
    RoadmapSendBackIn,
    RoadmapSummaryOut,
)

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


@router.post("/roadmaps/{roadmap_id}/approve", summary="API-72 Approve the version that was read")
def approve(
    *, roadmap_id: uuid.UUID, body: RoadmapApproveIn, ctx: EditorDep, db: DbDep
) -> RoadmapOut:
    return service.decide(db, ctx, roadmap_id, body.version)


@router.post(
    "/roadmaps/{roadmap_id}/send-back",
    summary="Send the version that was read back with a reason (IMP-94, proposed)",
)
def send_back(
    *, roadmap_id: uuid.UUID, body: RoadmapSendBackIn, ctx: EditorDep, db: DbDep
) -> RoadmapOut:
    return service.decide(db, ctx, roadmap_id, body.version, reason=body.reason)


@router.post(
    "/roadmaps/{roadmap_id}/milestones",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Suggest milestones for a roadmap (IMP-75, proposed)",
)
def suggest_milestones(
    *, roadmap_id: uuid.UUID, ctx: EditorDep, db: DbDep, settings: SettingsDep
) -> JobRef:
    return milestones.start(db, settings, ctx, roadmap_id)


@router.get(
    "/roadmaps/{roadmap_id}/milestones",
    summary="Milestone suggestions and decisions for a roadmap (IMP-75, proposed)",
)
def list_milestones(*, roadmap_id: uuid.UUID, ctx: ViewerDep, db: DbDep) -> MilestonesOut:
    return milestones.milestones(db, ctx, roadmap_id)


@router.patch(
    "/roadmaps/{roadmap_id}/milestones/{milestone_id}",
    summary="Accept, dismiss or edit a milestone (IMP-75, proposed)",
)
def update_milestone(
    *,
    roadmap_id: uuid.UUID,
    milestone_id: uuid.UUID,
    body: MilestoneIn,
    ctx: EditorDep,
    db: DbDep,
) -> MilestoneOut:
    return milestones.update(db, ctx, roadmap_id, milestone_id, body)
