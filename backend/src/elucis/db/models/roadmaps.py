"""Roadmaps (D07 §3.8). Dependencies are kept inside one roadmap by a composite FK."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import Boolean, ForeignKeyConstraint, Index, Integer, Numeric, Text, Uuid, text
from sqlalchemy.dialects.postgresql import REAL
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql.elements import conv

from elucis.db.base import Base
from elucis.db.models._common import (
    NOW,
    Json,
    StdColumns,
    Timestamp,
    UuidArray,
    check,
    check_in,
    std_args,
    tenant_fk,
    unique,
    user_fk,
    workspace_fk,
)


class Roadmap(StdColumns, Base):
    __tablename__ = "roadmaps"
    __table_args__ = std_args(
        "roadmaps",
        check_in("roadmaps", "status", "draft", "approved"),
        tenant_fk("roadmaps", "score_snapshot_id", "score_snapshots"),
    )

    name: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default=text("'draft'"))
    capacity_per_lane_weeks: Mapped[float] = mapped_column(REAL, server_default=text("6"))
    score_snapshot_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)


class RoadmapItem(StdColumns, Base):
    __tablename__ = "roadmap_items"
    __table_args__ = std_args(
        "roadmap_items",
        unique("roadmap_items", "roadmap_id_opportunity_id", "roadmap_id", "opportunity_id"),
        unique("roadmap_items", "workspace_roadmap_id", "workspace_id", "roadmap_id", "id"),
        check_in("roadmap_items", "lane", "now", "next", "later", "unscheduled"),
        check("roadmap_items", "effort_weeks", "effort_weeks > 0"),
        check_in("roadmap_items", "effort_origin", "person", "ai"),
        tenant_fk("roadmap_items", "roadmap_id", "roadmaps", ondelete="CASCADE"),
        tenant_fk("roadmap_items", "opportunity_id", "opportunities"),
    )

    roadmap_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    opportunity_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    lane: Mapped[str] = mapped_column(Text)
    position: Mapped[int] = mapped_column(Integer)
    effort_weeks: Mapped[Decimal | None] = mapped_column(Numeric)
    effort_origin: Mapped[str | None] = mapped_column(Text)
    manual_position: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))


def _same_roadmap_item(column: str) -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["workspace_id", "roadmap_id", column],
        ["roadmap_items.workspace_id", "roadmap_items.roadmap_id", "roadmap_items.id"],
        ondelete="CASCADE",
        name=conv(f"fk_roadmap_dependencies_{column}"),
    )


class RoadmapDependency(Base):
    """Cycles are rejected by SVC-18; self links by the CHECK."""

    __tablename__ = "roadmap_dependencies"
    __table_args__ = (
        check("roadmap_dependencies", "not_self", "item_id <> depends_on_item_id"),
        workspace_fk("roadmap_dependencies"),
        tenant_fk("roadmap_dependencies", "roadmap_id", "roadmaps", ondelete="CASCADE"),
        _same_roadmap_item("item_id"),
        _same_roadmap_item("depends_on_item_id"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    roadmap_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    item_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    depends_on_item_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)


class RoadmapMilestone(StdColumns, Base):
    """A suggested release on one roadmap (IMP-75, proposed; migration 0018)."""

    __tablename__ = "roadmap_milestones"
    __table_args__ = std_args(
        "roadmap_milestones",
        check_in("roadmap_milestones", "lane", "now", "next", "later"),
        check_in(
            "roadmap_milestones", "status", "suggested", "accepted", "dismissed", "superseded"
        ),
        check("roadmap_milestones", "item_ids", "cardinality(item_ids) >= 1"),
        tenant_fk("roadmap_milestones", "roadmap_id", "roadmaps", ondelete="CASCADE"),
        tenant_fk("roadmap_milestones", "job_id", "jobs"),
        user_fk("roadmap_milestones", "decided_by"),
        Index("ix_roadmap_milestones_roadmap", "workspace_id", "roadmap_id", "status"),
    )

    roadmap_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    job_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    position: Mapped[int] = mapped_column(Integer)
    lane: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default=text("'suggested'"))
    item_ids: Mapped[list[uuid.UUID]] = mapped_column(UuidArray)
    title: Mapped[str] = mapped_column(Text)
    # goal and rationale (Markdown lines with [E3] markers), reasons, facts, issues, written
    content: Mapped[dict[str, Any]] = mapped_column(Json)
    evidence_pack: Mapped[dict[str, Any]] = mapped_column(Json)  # E-code -> record ID
    prompt_versions: Mapped[dict[str, Any]] = mapped_column(Json)
    model: Mapped[str | None] = mapped_column(Text)
    edited: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    updated_at: Mapped[datetime] = mapped_column(Timestamp, server_default=NOW)
    decided_by: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    decided_at: Mapped[datetime | None] = mapped_column(Timestamp)
