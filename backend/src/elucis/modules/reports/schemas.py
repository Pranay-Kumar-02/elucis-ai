"""API schemas for reports (IMP-76, proposed; adapts D09 API-59 to API-61 for summaries)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from elucis.modules.approvals import DecisionOut
from elucis.modules.usage.tokens import TokenUsage

ReportStatus = Literal["generating", "draft", "approved", "generation_failed"]


class ReportOut(BaseModel):
    id: uuid.UUID
    title: str
    status: ReportStatus
    current_version: int
    issues: int
    last_decision: DecisionOut | None = Field(
        default=None, description="The decision on this report, if there is one (IMP-94)"
    )
    created_at: datetime


class ReportSectionOut(BaseModel):
    key: str
    title: str
    markdown: str = Field(description="Statements with [E3] markers (open questions uncited)")


class ReportEvidenceOut(BaseModel):
    code: str
    record_id: uuid.UUID | None = Field(description="None once the record was deleted")
    text: str = Field(description="Masked text, as the model saw it")
    source_type: str
    occurred_at: str | None
    deleted: bool = Field(default=False, description="The record was deleted (IMP-89); no text")


class ReportIssueOut(BaseModel):
    id: uuid.UUID = Field(description="Acknowledged by this ID when the report is approved")
    section: str
    kind: str
    detail: str


class ReportDetailOut(ReportOut):
    snapshot: dict[str, Any] = Field(
        description="The figures read from the database when the report was generated"
    )
    sections: list[ReportSectionOut]
    facts: list[str] = Field(description="The figures as the model was given them")
    evidence: list[ReportEvidenceOut]
    issues_list: list[ReportIssueOut]
    decisions: list[DecisionOut]
    model: str | None
    prompt_version: str | None
    tokens: TokenUsage | None = Field(
        default=None, description="Model tokens of every job that wrote it (IMP-82)"
    )
