"""Roadmaps (SVC-18; IMP-52, proposed): the top priorities placed in Now, Next and Later lanes,
then reordered by an Editor.

Proposal follows SVC-18's lane rule as amended by the owner on 5 Dec 2026: items in rank order
(score, then effort; the priorities already sort that way) fill Now until the next item would
take it over the capacity (an empty lane still takes an item larger than the capacity), then
Next, then Later. Every item has an effort (a person's estimate or the stated default,
IMP-50), so none is unscheduled at proposal; the lane exists for an Editor's moves. Scores,
ranks and efforts are read live from the current priorities, the same way Insights figures are
(IMP-35); an item replaced by a later analysis keeps its place and title but shows no score.

Call chain::

    propose(db, ctx, body)             -> RoadmapOut; new roadmaps and roadmap_items rows
      prioritisation.ranking(...)      -> the ranked items
      sequence(efforts, capacity)      -> one lane per item
    roadmap_detail(db, ctx, id)        -> RoadmapOut
    move_item(db, ctx, id, item, move) -> RoadmapOut; positions renumbered, item marked manual
    decide(db, ctx, id, version)       -> RoadmapOut; approved, or sent back with a reason

A move, an effort (``prioritisation.set_effort``) or an accepted milestone that changes puts
an approved roadmap back to draft (IMP-94). Scores and ranks are read live and are not part of
the plan, so a new analysis alone does not.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from elucis.core.errors import ConflictError, NotFoundError, ValidationFailedError
from elucis.db.models import Document, Opportunity, Roadmap, RoadmapItem, RoadmapMilestone
from elucis.modules import approvals
from elucis.modules.audit.recorder import record
from elucis.modules.identity.context import WorkspaceContext
from elucis.modules.prioritisation import scoring
from elucis.modules.prioritisation import service as prioritisation
from elucis.modules.prioritisation.schemas import PriorityOut
from elucis.modules.roadmap.schemas import (
    LANES,
    Lane,
    MoveIn,
    PrdLinkOut,
    ProposeIn,
    RoadmapItemOut,
    RoadmapOut,
    RoadmapSummaryOut,
)


def sequence(efforts: list[float], *, capacity: float) -> list[Lane]:
    """SVC-18 as amended by the owner (5 Dec 2026): items in rank order fill Now, then Next,
    then Later. A lane closes before the item that would take it over capacity, unless the
    lane is empty (a larger item then sits alone). Later has no limit."""
    bounded: list[Lane] = ["now", "next"]
    lanes: list[Lane] = []
    current, total, count = 0, 0.0, 0
    for effort in efforts:
        while current < len(bounded) and count and total + effort > capacity:
            current, total, count = current + 1, 0.0, 0
        if current < len(bounded):
            lanes.append(bounded[current])
            total, count = total + effort, count + 1
        else:
            lanes.append("later")
    return lanes


def propose(db: Session, ctx: WorkspaceContext, body: ProposeIn) -> RoadmapOut:
    ws = ctx.workspace_id
    items = prioritisation.ranking(db, ws).items[: body.limit]
    if not items:
        raise ValidationFailedError(
            "There are no priorities to place yet. Run an analysis first.", code="no_priorities"
        )
    roadmap = Roadmap(
        workspace_id=ws,
        name=body.name.strip(),
        capacity_per_lane_weeks=body.capacity_per_lane_weeks,
    )
    db.add(roadmap)
    db.flush()
    lanes = sequence([i.effort.value for i in items], capacity=body.capacity_per_lane_weeks)
    positions = dict.fromkeys(LANES, 0)
    for item, lane in zip(items, lanes, strict=True):
        opportunity = prioritisation.opportunity_for(db, ws, item)
        db.add(
            RoadmapItem(
                workspace_id=ws,
                roadmap_id=roadmap.id,
                opportunity_id=opportunity.id,
                lane=lane,
                position=positions[lane],
            )
        )
        positions[lane] += 1
    db.flush()
    record(
        db,
        action="roadmap.proposed",
        workspace_id=ws,
        actor_user_id=ctx.principal.user_id,
        target_type="roadmap",
        target_id=roadmap.id,
        ip=ctx.principal.ip,
    )
    return _out(db, ws, roadmap)


def list_roadmaps(db: Session, ctx: WorkspaceContext) -> list[RoadmapSummaryOut]:
    r, ri = Roadmap, RoadmapItem
    rows = db.execute(
        select(r, func.count(ri.id))
        .outerjoin(ri, (ri.workspace_id == r.workspace_id) & (ri.roadmap_id == r.id))
        .where(r.workspace_id == ctx.workspace_id)
        .group_by(r.id)
        .order_by(r.created_at.desc(), r.id)
    ).all()
    return [
        RoadmapSummaryOut(id=m.id, name=m.name, created_at=m.created_at, item_count=int(n))
        for m, n in rows
    ]


def _roadmap(db: Session, ws: uuid.UUID, roadmap_id: uuid.UUID, *, lock: bool = False) -> Roadmap:
    query = select(Roadmap).where(Roadmap.workspace_id == ws, Roadmap.id == roadmap_id)
    roadmap = db.execute(query.with_for_update() if lock else query).scalar_one_or_none()
    if roadmap is None:
        raise NotFoundError("The roadmap was not found.")
    return roadmap


def roadmap_detail(db: Session, ctx: WorkspaceContext, roadmap_id: uuid.UUID) -> RoadmapOut:
    return _out(db, ctx.workspace_id, _roadmap(db, ctx.workspace_id, roadmap_id))


def _items(db: Session, ws: uuid.UUID, roadmap_id: uuid.UUID) -> list[RoadmapItem]:
    ri = RoadmapItem
    return list(
        db.execute(
            select(ri)
            .where(ri.workspace_id == ws, ri.roadmap_id == roadmap_id)
            .order_by(ri.position, ri.created_at, ri.id)
        ).scalars()
    )


def move_item(
    db: Session, ctx: WorkspaceContext, roadmap_id: uuid.UUID, item_id: uuid.UUID, move: MoveIn
) -> RoadmapOut:
    """Place one item at a lane position; the lanes it left and joined are renumbered."""
    ws = ctx.workspace_id
    roadmap = _roadmap(db, ws, roadmap_id, lock=True)  # one move at a time per roadmap
    items = _items(db, ws, roadmap_id)
    moved = next((i for i in items if i.id == item_id), None)
    if moved is None:
        raise NotFoundError("The roadmap item was not found.")
    lanes: dict[str, list[RoadmapItem]] = {lane: [] for lane in LANES}
    for item in items:
        if item is not moved:
            lanes[item.lane].append(item)
    target = lanes[move.lane]
    target.insert(min(move.position, len(target)), moved)
    moved.lane = move.lane
    moved.manual_position = True
    for lane_items in lanes.values():
        for position, item in enumerate(lane_items):
            item.position = position
    roadmap.status = "draft"
    db.flush()
    record(
        db,
        action="roadmap.item_moved",
        workspace_id=ws,
        actor_user_id=ctx.principal.user_id,
        target_type="roadmap_item",
        target_id=item_id,
        ip=ctx.principal.ip,
    )
    return _out(db, ws, roadmap)


def decide(
    db: Session,
    ctx: WorkspaceContext,
    roadmap_id: uuid.UUID,
    version: str,
    *,
    reason: str | None = None,
) -> RoadmapOut:
    """Approve the roadmap that was read, or send it back when a reason is given."""
    ws = ctx.workspace_id
    # Moves, efforts and milestones write this row too, so a change goes first or after.
    roadmap = _roadmap(db, ws, roadmap_id, lock=True)
    current = _out(db, ws, roadmap)
    if version != current.version:
        raise ConflictError(
            "The roadmap changed or was decided on since you opened it. Reload it first.",
            code="version_conflict",
        )
    if roadmap.status == "approved":
        raise ConflictError("This roadmap is already approved.", code="already_decided")
    decision: approvals.Decision = "approved" if reason is None else "sent_back"
    approvals.decide(
        db, ctx, "roadmap", roadmap_id, decision,
        content=_plan_hash(db, ws, roadmap, current.lanes), reason=reason,
    )  # fmt: skip
    if decision == "approved":
        roadmap.status = "approved"
        db.flush()
    return _out(db, ws, roadmap)


def _prds(db: Session, ws: uuid.UUID, opportunity_ids: list[uuid.UUID]) -> dict[uuid.UUID, Any]:
    """The newest PRD per opportunity, preferring one that was written over a failed one."""
    d = Document
    rows = db.execute(
        select(d.opportunity_id, d.id, d.status)
        .where(d.workspace_id == ws, d.doc_type == "prd", d.opportunity_id.in_(opportunity_ids))
        .order_by((d.status == "generation_failed").asc(), d.created_at.desc())
    ).all()
    out: dict[uuid.UUID, Any] = {}
    for opportunity_id, doc_id, status in rows:
        if opportunity_id is not None:
            out.setdefault(opportunity_id, PrdLinkOut(id=doc_id, status=status))
    return out


def _plan_hash(
    db: Session, ws: uuid.UUID, roadmap: Roadmap, lanes: dict[Lane, list[RoadmapItemOut]]
) -> str:
    """What an approval covers: name, capacity, items in order with their efforts, and the
    accepted milestones."""
    m = RoadmapMilestone
    milestones = db.execute(
        select(m)
        .where(m.workspace_id == ws, m.roadmap_id == roadmap.id, m.status == "accepted")
        .order_by(m.id)
    ).scalars()
    return approvals.content_hash(
        [
            roadmap.name,
            roadmap.capacity_per_lane_weeks,
            {lane: [[i.opportunity_id, i.effort_weeks] for i in lanes[lane]] for lane in LANES},
            [
                [x.title, x.content.get("goal"), x.content.get("rationale"), x.item_ids]
                for x in milestones
            ],
        ]
    )


def _out(db: Session, ws: uuid.UUID, roadmap: Roadmap) -> RoadmapOut:
    items = _items(db, ws, roadmap.id)
    o = Opportunity
    opportunities = {
        row.id: row
        for row in db.execute(
            select(o).where(o.workspace_id == ws, o.id.in_([i.opportunity_id for i in items]))
        ).scalars()
    }
    ranked = prioritisation.ranking(db, ws)
    current: dict[tuple[str, uuid.UUID], PriorityOut] = {(p.kind, p.id): p for p in ranked.items}
    efforts = prioritisation._efforts(db, ws)
    prds = _prds(db, ws, list(opportunities))
    lanes: dict[Lane, list[RoadmapItemOut]] = {lane: [] for lane in LANES}
    for item in items:
        opp = opportunities[item.opportunity_id]
        # The one_source check guarantees exactly one of the two.
        source_id = opp.theme_id or opp.request_id or opp.id
        live = current.get((opp.source_kind, source_id))
        if live is not None:
            effort, origin = live.effort.value, live.effort.origin
        elif source_id in efforts:
            effort, origin = efforts[source_id][0], "person"
        else:
            effort, origin = scoring.DEFAULT_EFFORT_WEEKS, "default"
        lanes[item.lane].append(  # type: ignore[index]
            RoadmapItemOut(
                item_id=item.id,
                opportunity_id=opp.id,
                kind=opp.source_kind,  # type: ignore[arg-type]
                source_id=source_id,
                title=live.title if live else opp.title,
                position=item.position,
                in_current_run=live is not None,
                score=live.score if live else None,
                rank=live.rank if live else None,
                record_count=live.record_count if live else None,
                effort_weeks=effort,
                effort_origin=origin,  # type: ignore[arg-type]
                carried_over=ranked.run_id is not None and opp.carried_into_run_id == ranked.run_id,
                manual_position=item.manual_position,
                prd=prds.get(opp.id),
            )
        )
    plan = _plan_hash(db, ws, roadmap, lanes)
    decisions = approvals.history(db, ws, "roadmap", [roadmap.id])[roadmap.id]
    last = decisions[0] if decisions else None
    if last and last.decision == "approved":
        stands = roadmap.status == "approved"
    else:
        stands = last is not None and last.content_hash == plan
    return RoadmapOut(
        id=roadmap.id,
        name=roadmap.name,
        status=roadmap.status,
        capacity_per_lane_weeks=roadmap.capacity_per_lane_weeks,
        created_at=roadmap.created_at,
        lanes=lanes,
        lane_weeks={lane: sum(i.effort_weeks for i in lanes[lane]) for lane in LANES},
        version=approvals.content_hash([plan, last.id if last else None]),
        last_decision=last if stands else None,
        decisions=decisions,
    )
