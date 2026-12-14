"""Priorities API (IMP-50, proposed): the ranked list (adapts D09 API-50) and a person's
Effort estimate (adapts API-53, which addresses the opportunity by its own ID)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter

from elucis.api.auth import DbDep, EditorDep, OwnerDep, ViewerDep
from elucis.modules.prioritisation import service
from elucis.modules.prioritisation.schemas import (
    EffortIn,
    Kind,
    PrioritiesOut,
    PriorityOut,
    ScoringIn,
    ScoringOut,
)

router = APIRouter(prefix="/workspaces/{ws}", tags=["priorities"])


@router.get(
    "/priorities",
    summary="Pain points and request groups ranked by the workspace's framework (IMP-50, IMP-72)",
)
def list_priorities(*, ctx: ViewerDep, db: DbDep) -> PrioritiesOut:
    return service.priorities(db, ctx)


@router.put(
    "/priorities/{kind}/{item_id}/effort",
    summary="Set or clear a person's Effort estimate (person-weeks)",
)
def set_effort(
    *, kind: Kind, item_id: uuid.UUID, body: EffortIn, ctx: EditorDep, db: DbDep
) -> PriorityOut:
    return service.set_effort(db, ctx, kind, item_id, body.weeks)


@router.get("/scoring", summary="The workspace's prioritisation framework (IMP-72)")
def get_scoring(*, ctx: ViewerDep, db: DbDep) -> ScoringOut:
    return service.scoring_config(db, ctx.workspace_id)


@router.put(
    "/scoring",
    summary="Choose the prioritisation framework (Owner); saved as a new version and audited",
)
def set_scoring(*, body: ScoringIn, ctx: OwnerDep, db: DbDep) -> ScoringOut:
    return service.set_scoring(db, ctx, body)
