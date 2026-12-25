"""API schemas for roadmaps (IMP-52, proposed; adapts D09 API-68 to API-70, RoadmapOut)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from elucis.modules.approvals import DecisionOut, Reason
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
    version: str = Field(
        description="Changes with every change to the plan and every decision; sent back when "
        "deciding, so nobody decides on a roadmap they have not seen (IMP-94)"
    )
    last_decision: DecisionOut | None = Field(
        description="The decision on the roadmap as it is now, if there is one"
    )
    decisions: list[DecisionOut] = Field(description="Every decision, newest first")


class RoadmapApproveIn(BaseModel):
    version: str = Field(max_length=64, description="The version that was read")


class RoadmapSendBackIn(RoadmapApproveIn):
    reason: Reason


class RoadmapSummaryOut(BaseModel):
    id: uuid.UUID
    name: str
    created_at: datetime
    item_count: int


# ---------------------------------------------------------------- milestones, IMP-75
MilestoneStatus = Literal["suggested", "accepted", "dismissed"]
MilestoneLane = Literal["now", "next", "later"]


class MilestoneReasonOut(BaseModel):
    kind: Literal["shared_records", "dependency", "shared_metric", "priority", "risk"]
    text: str = Field(description="The reason in plain words, computed by the product")


class MilestoneItemOut(BaseModel):
    item_id: uuid.UUID
    title: str
    kind: Kind
    source_id: uuid.UUID
    lane: Lane = Field(description="The item's lane now; it may have moved since the suggestion")
    rank: int | None
    score: float | None
    effort_weeks: float


class MilestoneEvidenceOut(BaseModel):
    code: str
    record_id: uuid.UUID | None = Field(description="None once the record was deleted")
    text: str = Field(description="Masked text, as the model saw it")
    source_type: str
    occurred_at: str | None
    deleted: bool = Field(default=False, description="The record was deleted (IMP-89); no text")


class MilestoneIssueOut(BaseModel):
    section: str
    kind: str
    detail: str


class MilestoneOut(BaseModel):
    id: uuid.UUID
    status: MilestoneStatus
    lane: MilestoneLane
    position: int
    title: str
    goal: str = Field(description="Markdown lines with [E3] markers; empty if not written")
    rationale: str = Field(description="Markdown lines with [E3] markers; empty if not written")
    written: bool = Field(description="The model wrote the title, goal and rationale")
    edited: bool
    reasons: list[MilestoneReasonOut]
    facts: list[str] = Field(description="The figures the model was given, from the database")
    items: list[MilestoneItemOut]
    effort_weeks: float = Field(description="Total effort of the items, read live")
    evidence: list[MilestoneEvidenceOut]
    issues: list[MilestoneIssueOut]
    model: str | None
    prompt_version: str | None
    created_at: datetime
    decided_at: datetime | None


class MilestonesOut(BaseModel):
    roadmap_id: uuid.UUID
    generating: bool = Field(description="A suggestion run is queued or running")
    last_run: Literal["succeeded", "succeeded_with_errors", "failed"] | None = Field(
        description="How the latest finished suggestion run ended"
    )
    milestones: list[MilestoneOut]


class MilestoneIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: MilestoneStatus | None = None
    title: str | None = Field(default=None, min_length=1, max_length=120)
    goal: str | None = Field(default=None, max_length=2000)
    rationale: str | None = Field(default=None, max_length=2000)
    item_ids: list[uuid.UUID] | None = Field(default=None, min_length=1, max_length=50)
