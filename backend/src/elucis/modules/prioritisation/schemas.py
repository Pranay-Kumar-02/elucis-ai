"""API schemas for priorities (IMP-50, proposed; adapts D09 API-50 and API-53)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from elucis.modules.insights.schemas import Trend
from elucis.modules.prioritisation.scoring import MAX_EFFORT_WEEKS

Kind = Literal["theme", "request"]


class ScoreInputOut(BaseModel):
    value: float
    label: str
    origin: Literal["data", "person", "default"] = Field(
        description="Computed from data, entered by a person, or the stated default (FR-PRI-04)"
    )
    reasons: list[str] = Field(description="Why the input has this value, in plain words")


class EffortOut(ScoreInputOut):
    set_at: datetime | None = Field(description="When a person last set it; null for default")


class PriorityOut(BaseModel):
    kind: Kind
    id: uuid.UUID = Field(description="The theme or request group ID in the current run")
    title: str
    rank: int
    score: float
    formula: str = Field(description="The score worked out with this item's inputs")
    record_count: int
    known_customers: int
    sources: dict[str, int] = Field(description="Supporting records per source type")
    trend: Trend
    reach: ScoreInputOut
    impact: ScoreInputOut
    confidence: ScoreInputOut
    effort: EffortOut
    carried_over: bool = Field(
        default=False,
        description="Matched to a group of the previous run, whose effort and roadmap place it "
        "took over (IMP-54)",
    )


class PrioritiesOut(BaseModel):
    run_id: uuid.UUID | None = Field(description="Null when no analysis has succeeded yet")
    run_finished_at: datetime | None
    default_effort_weeks: float
    items: list[PriorityOut]


class EffortIn(BaseModel):
    weeks: float | None = Field(
        gt=0, le=MAX_EFFORT_WEEKS, description="Person-weeks; null returns to the default"
    )
