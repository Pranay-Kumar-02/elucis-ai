"""API schemas for PRDs (IMP-51, proposed; adapts D09 API-58, API-60 to API-62, API-67)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

DocStatus = Literal["generating", "draft", "approved", "generation_failed"]


class DocumentOut(BaseModel):
    id: uuid.UUID
    title: str
    status: DocStatus
    source_kind: Literal["theme", "request"]
    source_title: str = Field(description="The pain point or request group it was written from")
    source_in_current_run: bool = Field(
        description="False when that pain point or request group is not in the latest analysis "
        "(the PRD and its evidence are unchanged)"
    )
    current_version: int
    issues: int = Field(description="Citation flags in the current version")
    created_at: datetime
    updated_at: datetime | None = Field(description="When the current version was saved")


class SectionOut(BaseModel):
    key: str
    title: str
    markdown: str


class IssueOut(BaseModel):
    section: str
    kind: Literal["unknown_citation", "uncited_statement"]
    detail: str


class EvidenceItemOut(BaseModel):
    code: str = Field(description="The marker used in the text, e.g. E3")
    record_id: uuid.UUID
    text: str = Field(description="Masked customer text, as the model saw it")
    source_type: str
    occurred_at: datetime | None


class DocumentDetailOut(DocumentOut):
    sections: list[SectionOut]
    issues_list: list[IssueOut]
    evidence: list[EvidenceItemOut]
    facts: list[str] = Field(description="Figures computed by the product, given to the model")
    model: str | None
    prompt_version: str | None
    change_note: str | None


class SectionIn(BaseModel):
    key: str
    markdown: str = Field(max_length=20_000)


class DocumentEditIn(BaseModel):
    base_version: int = Field(ge=1)
    title: str = Field(min_length=1, max_length=200)
    sections: list[SectionIn]
