"""API schemas for roadmaps (IMP-52, proposed; adapts D09 API-68 to API-70, RoadmapOut)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from elucis.modules.prioritisation.schemas import Kind
from elucis.modules.prioritisation.scoring import MAX_EFFORT_WEEKS

Lane = Literal["now", "next", "later", "unscheduled"]
LANES: tuple[Lane, ...] = ("now", "next", "later", "unscheduled")
DEFAULT_CAPACITY_WEEKS = 6.0  # FR-RMP-07, SVC-18
DEFAULT_ITEM_LIMIT = 12


class ProposeIn(BaseModel):
    name: str = Field(default="Roadmap", min_length=1, max_length=120)
    capacity_per_lane_weeks: float = Field(
        default=DEFAULT_CAPACITY_WEEKS,
        gt=0,
        le=MAX_EFFORT_WEEKS,
        description="Person-weeks a lane holds before the next lane starts (FR-RMP-07)",
    )
    limit: int = Field(
        default=DEFAULT_ITEM_LIMIT, ge=1, le=50, description="How many top priorities to place"
    )


class MoveIn(BaseModel):
    lane: Lane
    position: int = Field(ge=0, description="0 = top of the lane; past the end = last")


class PrdLinkOut(BaseModel):
    id: uuid.UUID
    status: str


class RoadmapItemOut(BaseModel):
    item_id: uuid.UUID
    opportunity_id: uuid.UUID
    kind: Kind
    source_id: uuid.UUID = Field(description="The theme or request group ID")
    title: str
    position: int
    in_current_run: bool = Field(
        description="False when a later analysis replaced this item; score and rank are then null"
    )
    score: float | None
    rank: int | None
    record_count: int | None
    effort_weeks: float
    effort_origin: Literal["person", "default"] = Field(
        description="Estimated by a person, or the stated default (FR-RMP-02)"
    )
    carried_over: bool = Field(
        description="Carried over from the previous run's matching group (IMP-54)"
    )
    manual_position: bool = Field(description="An Editor placed it (FR-RMP-05)")
    prd: PrdLinkOut | None = Field(description="The newest PRD written for this item")


class RoadmapOut(BaseModel):
    id: uuid.UUID
    name: str
    status: str
    capacity_per_lane_weeks: float
    created_at: datetime
    lanes: dict[Lane, list[RoadmapItemOut]]
    lane_weeks: dict[Lane, float] = Field(description="Total effort per lane")


class RoadmapSummaryOut(BaseModel):
    id: uuid.UUID
    name: str
    created_at: datetime
    item_count: int
