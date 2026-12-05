"""Where a theme or request group stands in the decision flow (IMP-61, proposed for D09): its
rank on Priorities, the PRDs written from it and its roadmap lane.

Read through the item's ``opportunities`` row, as the roadmap does, so carried-over items
(IMP-54) keep their PRDs and lane. The rank comes from ``prioritisation.ranking``, the one
place scores are computed.
"""

from __future__ import annotations

import uuid
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from elucis.db.models import Document, Opportunity, Roadmap, RoadmapItem
from elucis.modules.insights.schemas import ItemLinksOut, PrdRefOut, PriorityRefOut, RoadmapRefOut
from elucis.modules.prioritisation import service as prioritisation


def item_links(
    db: Session, ws: uuid.UUID, kind: Literal["theme", "request"], source_id: uuid.UUID
) -> ItemLinksOut:
    ranked = prioritisation.ranking(db, ws)
    live = next((p for p in ranked.items if p.kind == kind and p.id == source_id), None)
    column = Opportunity.theme_id if kind == "theme" else Opportunity.request_id
    opportunities = select(Opportunity.id).where(
        Opportunity.workspace_id == ws, column == source_id
    )
    prds = db.execute(
        select(Document.id, Document.title, Document.status)
        .where(
            Document.workspace_id == ws,
            Document.doc_type == "prd",
            Document.opportunity_id.in_(opportunities),
        )
        .order_by(Document.created_at.desc())
    ).all()
    lane = db.execute(
        select(Roadmap.id, Roadmap.name, RoadmapItem.lane)
        .join(
            RoadmapItem,
            (RoadmapItem.workspace_id == Roadmap.workspace_id)
            & (RoadmapItem.roadmap_id == Roadmap.id),
        )
        .where(Roadmap.workspace_id == ws, RoadmapItem.opportunity_id.in_(opportunities))
        .order_by(Roadmap.created_at.desc())
        .limit(1)
    ).first()
    return ItemLinksOut(
        priority=(
            PriorityRefOut(rank=live.rank, of=len(ranked.items), score=live.score) if live else None
        ),
        prds=[PrdRefOut(id=r.id, title=r.title, status=r.status) for r in prds],
        roadmap=RoadmapRefOut(id=lane.id, name=lane.name, lane=lane.lane) if lane else None,
    )
