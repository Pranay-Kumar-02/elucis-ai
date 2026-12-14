"""API schemas for product analytics (D09 API-42 to API-44; IMP-73)."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class MetricOut(BaseModel):
    id: uuid.UUID
    name: str
    unit: str | None
    observations: int
    dimensions: list[str] = Field(description="Dimension values; an empty string means none")
    first_on: date | None
    last_on: date | None


class PointOut(BaseModel):
    date: date
    value: float | None = Field(
        description="Null where this dimension has no value on a date the metric has for "
        "another dimension: a gap, never filled in"
    )


class DimensionSeriesOut(BaseModel):
    dimension: str
    points: list[PointOut]
    missing: int = Field(description="Dates of the metric with no value for this dimension")


class ReleaseOut(BaseModel):
    id: uuid.UUID
    version: str
    released_on: date
    notes: str | None
    created_at: datetime


class SeriesOut(BaseModel):
    metric: MetricOut
    dates: list[date] = Field(description="Every date with a value in any dimension, in range")
    series: list[DimensionSeriesOut]
    releases: list[ReleaseOut] = Field(description="Releases inside the shown date range")
    missing_points: int


class ReleaseIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    version: str = Field(min_length=1, max_length=40)
    released_on: date
    notes: str | None = Field(default=None, max_length=500)


# ---------------------------------------------------------------- links and conflicts, IMP-74
LinkKind = Literal["theme", "request"]
Relation = Literal["positive", "negative"]
Direction = Literal["up", "down", "flat", "too_few"]


class MetricLinkIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    kind: LinkKind
    item_id: uuid.UUID = Field(description="The theme or request group in the current run")
    metric_id: uuid.UUID
    dimension: str = Field(
        default="", max_length=200, description="One of the metric's dimensions; '' = none"
    )
    expected_relation: Relation = Field(
        description="positive: more demand should come with more of the metric (usage); "
        "negative: with less of it (for example a drop-off rate)"
    )


class MetricLinkOut(BaseModel):
    id: uuid.UUID
    kind: LinkKind
    item_id: uuid.UUID
    item_title: str | None = Field(description="Null when the item has left the analysis")
    metric_id: uuid.UUID
    metric_name: str
    dimension: str
    expected_relation: Relation
    origin: Literal["person", "system_suggestion"]
    accepted: bool
    created_at: datetime


class LinkedMetricOut(BaseModel):
    """A linked metric as an item shows it: its recent values, latest value and direction."""

    link_id: uuid.UUID
    metric_id: uuid.UUID
    metric_name: str
    dimension: str
    expected_relation: Relation
    points: list[PointOut] = Field(
        description="The metric's last dates (at most 8), null where this dimension has none"
    )
    latest_on: date | None
    latest_value: float | None
    direction: Direction = Field(
        description="Least-squares change over the stored values shown; too_few under 3 values"
    )
    change: float | None = Field(description="Relative change across the points, when known")
    share: float | None = Field(
        description="This dimension's share of the metric on the latest date (all dimensions)"
    )
    conflict: str | None = Field(
        description="Why feedback and this metric disagree (FR-ANA-05); both values named"
    )


class ConflictOut(BaseModel):
    kind: LinkKind
    item_id: uuid.UUID
    title: str
    rank: int
    demand: str = Field(description="The feedback signal, with its numbers")
    metric: LinkedMetricOut


class ConflictsOut(BaseModel):
    behaviour_data: bool = Field(description="False when the workspace has no metric values")
    message: str | None = Field(description="Shown when there is nothing to compare")
    items: list[ConflictOut]
