"""API schemas for global search (IMP-88, proposed for D09)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

Match = Literal["exact", "close"]
Where = Literal["name", "details"]


class NameHit(BaseModel):
    """A theme, request group or PRD whose name (or description, asks, source) matches."""

    id: uuid.UUID
    title: str
    match: Match = Field(description="close: at least one word matched only as a near spelling")
    matched_in: Where = Field(
        description="details: a theme's description, a group's asks or a PRD's source"
    )
    records: int | None = Field(default=None, description="Records in the current analysis")
    pain_point: bool | None = None
    status: str | None = Field(default=None, description="A PRD's status")


class ThemeRef(BaseModel):
    id: uuid.UUID
    name: str


class RecordHit(BaseModel):
    """A record whose masked text holds every search word. Never raw text."""

    id: uuid.UUID
    snippet: str = Field(description="Masked text around the first match")
    source_type: str
    occurred_at: datetime | None
    theme: ThemeRef | None = Field(description="Its theme in the current analysis")


class SearchOut(BaseModel):
    query: str
    corrected: str | None = Field(
        description="The record search's words after near spellings were read as words of "
        "this workspace's feedback; null when nothing was changed"
    )
    run_id: uuid.UUID | None = Field(description="The analysis the themes and groups come from")
    themes: list[NameHit]
    requests: list[NameHit]
    prds: list[NameHit]
    records: list[RecordHit]
    records_total: int = Field(description="All matching records; the list holds the newest")
