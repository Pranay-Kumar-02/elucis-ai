"""API schemas for PRDs (IMP-51, proposed; adapts D09 API-58, API-60 to API-62, API-67)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from elucis.modules.approvals import DecisionOut
from elucis.modules.usage.tokens import TokenUsage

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
    last_decision: DecisionOut | None = Field(
        default=None, description="The decision on the current version, if there is one (IMP-94)"
    )
    created_at: datetime
    updated_at: datetime | None = Field(description="When the current version was saved")


class SectionOut(BaseModel):
    key: str
    title: str
    markdown: str


class IssueOut(BaseModel):
    id: uuid.UUID = Field(description="Acknowledged by this ID when the version is approved")
    section: str
    kind: Literal["unknown_citation", "uncited_statement", "deleted_evidence"]
    detail: str


class EvidenceItemOut(BaseModel):
    code: str = Field(description="The marker used in the text, e.g. E3")
    record_id: uuid.UUID | None = Field(description="None once the record was deleted")
    text: str = Field(description="Masked customer text, as the model saw it")
    source_type: str
    occurred_at: datetime | None
    deleted: bool = Field(default=False, description="The record was deleted (IMP-89); no text")


class Criterion(BaseModel):
    given: str = Field(min_length=1, max_length=300)
    when: str = Field(min_length=1, max_length=300)
    then: str = Field(min_length=1, max_length=300)


class Story(BaseModel):
    """ "As a <as_a>, I want <i_want>, so that <so_that>" (IMP-71, proposed)."""

    as_a: str = Field(min_length=1, max_length=120)
    i_want: str = Field(min_length=1, max_length=300)
    so_that: str = Field(min_length=1, max_length=300)
    evidence: list[str] = Field(max_length=10, description="Evidence markers such as E3")
    criteria: list[Criterion] = Field(min_length=1, max_length=10)


class DocumentDetailOut(DocumentOut):
    sections: list[SectionOut]
    stories: list[Story] = Field(description="User stories with acceptance criteria")
    stories_status: Literal["none", "writing", "failed"] = Field(
        description="The latest request to write user stories: still running, or failed "
        "(nothing was saved); 'none' otherwise"
    )
    issues_list: list[IssueOut]
    evidence: list[EvidenceItemOut]
    facts: list[str] = Field(description="Figures computed by the product, given to the model")
    model: str | None
    prompt_version: str | None
    stories_prompt_version: str | None
    change_note: str | None
    decisions: list[DecisionOut] = Field(description="Decisions on every version, newest first")
    tokens: TokenUsage | None = Field(
        default=None, description="Model tokens of every job that wrote it, by part (IMP-82)"
    )


class SectionIn(BaseModel):
    key: str
    markdown: str = Field(max_length=20_000)


class DocumentEditIn(BaseModel):
    base_version: int = Field(ge=1)
    title: str = Field(min_length=1, max_length=200)
    sections: list[SectionIn]
    stories: list[Story] | None = Field(
        default=None, max_length=12, description="Omit to keep the current stories"
    )
