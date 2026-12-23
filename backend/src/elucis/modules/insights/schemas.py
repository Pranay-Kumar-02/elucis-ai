"""API schemas for insights: themes, pain points, request groups and trends (D09 API-33,
API-34, API-37, API-38; D12 UI-06, UI-11)."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

Trend = Literal["up", "flat", "down", "undated"]  # undated: no record has a date


class WeekOut(BaseModel):
    week: str = Field(description="ISO week, e.g. 2026-W40")
    start: date
    n: int


class GroupStatsOut(BaseModel):
    record_count: int
    known_customers: int
    unknown_identity_records: int
    identity_coverage: float
    share: float = Field(description="Of the classified records in the same filter")
    sentiment: dict[str, int]
    sources: dict[str, int] = Field(
        default_factory=dict, description="Records per source type, in the same filter"
    )
    weekly: list[WeekOut]
    undated: int
    trend: Trend


class EvidenceOut(BaseModel):
    """One record as evidence: masked text only (DR-29), with its ID for traceability."""

    record_id: uuid.UUID
    text: str
    occurred_at: datetime | None
    rating: int | None
    source_type: str
    cited: bool = Field(description="Cited by the model when it named the theme (CP-03)")
    phrase: str | None = Field(
        default=None,
        description="The exact words of this text the model cited (IMP-46); null when none",
    )


class ThemeOut(GroupStatsOut):
    id: uuid.UUID
    name: str
    description: str | None
    pain_point: bool
    pain_share: float = Field(
        default=0.0,
        description="The larger of the issue share and the negative share (the pain-point rule's "
        "measure); sorts themes by severity",
    )
    vocal_flag: bool | None = Field(description="A-11; null when identity coverage < 50%")
    categories: dict[str, int]
    evidence: list[EvidenceOut] = Field(description="Up to 3 quotes: cited first, then central")


class PriorityRefOut(BaseModel):
    rank: int
    of: int = Field(description="Items ranked in the current run")
    score: float


class PrdRefOut(BaseModel):
    id: uuid.UUID
    title: str
    status: str


class RoadmapRefOut(BaseModel):
    id: uuid.UUID
    name: str
    lane: str


class ItemLinksOut(BaseModel):
    """Where a theme or request group stands in the decision flow (IMP-61, proposed)."""

    priority: PriorityRefOut | None = Field(
        description="Its place on Priorities; null when not ranked (a theme that is not a pain "
        "point)"
    )
    prds: list[PrdRefOut] = Field(description="PRDs written from it, newest first")
    roadmap: RoadmapRefOut | None = Field(description="Its lane on the newest roadmap holding it")


class ThemeDetailOut(ThemeOut):
    links: ItemLinksOut | None = None


class AskOut(BaseModel):
    ask: str
    n: int


class RequestOut(GroupStatsOut):
    id: uuid.UUID
    title: str
    asks: list[AskOut] = Field(description="The canonical asks in the group, most common first")
    low_confidence: int = Field(description="Asks that fell back to the record's own text")
    evidence: list[EvidenceOut]


class RequestDetailOut(RequestOut):
    links: ItemLinksOut | None = None


class ImportScopeOut(BaseModel):
    """A feedback import that can scope Insights, Requests and Priorities (IMP-83, proposed)."""

    id: uuid.UUID
    original_filename: str | None
    source_type: str
    created_at: datetime
    records: int = Field(description="Classified records of this import in the run; 0 = not in it")


class InsightsOut(BaseModel):
    """Everything the Insights dashboard shows, for one run and one filter."""

    run_id: uuid.UUID | None = Field(description="Null when no analysis has succeeded yet")
    run_finished_at: datetime | None
    filters: dict[str, str | None]
    records_analysed: int
    themes: list[ThemeOut]
    unassigned: int = Field(description="Classified records in no theme (FR-THM-07)")
    pain_points: int
    requests: list[RequestOut]
    source_types: list[str] = Field(description="Source types present in the run, for the filter")
    date_range: dict[str, date | None]


ChangeStatus = Literal["new", "growing", "shrinking", "steady", "gone"]


class RunRefOut(BaseModel):
    id: uuid.UUID
    finished_at: datetime | None


class ChangeOut(BaseModel):
    """One theme or request group compared between two runs (IMP-87, proposed)."""

    kind: Literal["theme", "request"]
    status: ChangeStatus
    id: uuid.UUID | None = Field(description="The group in the newer run; null when gone")
    previous_id: uuid.UUID | None = Field(description="The group in the older run; null when new")
    name: str | None
    previous_name: str | None
    records: int
    previous_records: int
    share: float
    previous_share: float
    significant: bool = Field(
        description="The difference is at least 5 records and two standard deviations of a "
        "difference of counts; smaller changes are run-to-run variation"
    )
    pain_point: bool
    matched_by: Literal["same", "contained"] | None = Field(
        description="same: the carry-over match (Jaccard >= 0.5); contained: the newer group "
        "holds at least half of the older group's records"
    )


class ChangesOut(BaseModel):
    """What changed between a run and the run it replaced."""

    run: RunRefOut | None = Field(description="Null when no analysis has succeeded yet")
    previous: RunRefOut | None = Field(description="Null when there is nothing to compare with")
    themes: list[ChangeOut]
    requests: list[ChangeOut]
