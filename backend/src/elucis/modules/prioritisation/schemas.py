"""API schemas for priorities (IMP-50, proposed; adapts D09 API-50 and API-53)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from elucis.modules.analytics.schemas import LinkedMetricOut
from elucis.modules.insights.schemas import Trend
from elucis.modules.prioritisation.scoring import MAX_EFFORT_WEEKS, MAX_WEIGHT, Framework

Kind = Literal["theme", "request"]


class ScoreInputOut(BaseModel):
    value: float
    label: str
    origin: Literal["data", "person", "default", "usage"] = Field(
        description="Computed from data, entered by a person, the stated default (FR-PRI-04), "
        "or read from a linked usage metric (Reach only, IMP-74)"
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
    ease: ScoreInputOut | None = Field(
        default=None, description="Effort as Ease, 1 to 10; ICE and Weighted scoring only"
    )
    carried_over: bool = Field(
        default=False,
        description="Matched to a group of the previous run, whose effort and roadmap place it "
        "took over (IMP-54)",
    )
    metrics: list[LinkedMetricOut] = Field(
        default_factory=list, description="Linked product metrics (IMP-74, FR-ANA-04)"
    )


class Weights(BaseModel):
    """Weighted scoring weights, 0 to 10 each; at least one above 0 (IMP-72)."""

    model_config = ConfigDict(extra="forbid")

    reach: float = Field(ge=0, le=MAX_WEIGHT)
    impact: float = Field(ge=0, le=MAX_WEIGHT)
    confidence: float = Field(ge=0, le=MAX_WEIGHT)
    ease: float = Field(ge=0, le=MAX_WEIGHT)

    @model_validator(mode="after")
    def _some_weight(self) -> Weights:
        if not (self.reach or self.impact or self.confidence or self.ease):
            raise ValueError("at least one weight must be above 0")
        return self


class ScoringOut(BaseModel):
    framework: Framework
    name: str = Field(description="The framework's display name")
    formula: str = Field(description="The framework's formula in words")
    weights: Weights | None = Field(description="Weighted scoring only")
    usage_reach_metric_id: uuid.UUID | None = Field(
        default=None,
        description="The metric whose linked values count users for Reach; null = records "
        "(the default, IMP-74)",
    )
    usage_reach_metric_name: str | None = None
    version: int = Field(description="0 while the workspace uses the default (RICE)")
    changed_at: datetime | None


class ScoringIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    framework: Framework
    weights: Weights | None = Field(
        default=None, description="Weighted scoring only; the default weights when omitted"
    )
    usage_reach_metric_id: uuid.UUID | None = Field(
        default=None, description="Optional usage reach: a metric; null keeps record counts"
    )

    @model_validator(mode="after")
    def _weights_for_weighted_only(self) -> ScoringIn:
        if self.weights is not None and self.framework != "weighted":
            raise ValueError("weights apply to Weighted scoring only")
        return self


class PrioritiesOut(BaseModel):
    run_id: uuid.UUID | None = Field(description="Null when no analysis has succeeded yet")
    run_finished_at: datetime | None
    import_id: uuid.UUID | None = Field(
        default=None, description="Set when the ranking uses one import's records only (IMP-83)"
    )
    default_effort_weeks: float
    scoring: ScoringOut = Field(description="The framework that ranked these items (IMP-72)")
    items: list[PriorityOut]


class EffortIn(BaseModel):
    weeks: float | None = Field(
        gt=0, le=MAX_EFFORT_WEEKS, description="Person-weeks; null returns to the default"
    )
