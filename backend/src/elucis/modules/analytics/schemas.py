"""API schemas for product analytics (D09 API-42 to API-44; IMP-73)."""

from __future__ import annotations

import uuid
from datetime import date, datetime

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
