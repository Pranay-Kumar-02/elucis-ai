"""Review queue shapes (IMP-59, proposed for D09)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from elucis.ai.prompts import Category, Sentiment

Method = Literal["llm", "classifier"]
Status = Literal["open", "reviewed", "all"]


class ModelLabelOut(BaseModel):
    """What the analysis said; never changed by a review."""

    category: str | None
    sentiment: str | None
    method: str | None = Field(description="llm (CP-02) or classifier (fast classifier)")
    agreement: float | None = Field(
        description="The calibrated classifier's probability for this label (0-1), the "
        "smaller of category and sentiment; null when not measured (older runs)."
    )
    is_issue: bool
    is_request: bool = Field(description="The record is in one of the run's request groups.")


class HumanLabelOut(BaseModel):
    version: int
    category: str
    sentiment: str
    is_issue: bool
    is_request: bool
    decision: Literal["accepted", "corrected"]
    reviewed_by: str | None
    reviewed_at: datetime


class ReviewItemOut(BaseModel):
    record_id: uuid.UUID
    text: str
    source_type: str
    occurred_at: datetime | None
    model: ModelLabelOut
    human: HumanLabelOut | None = Field(description="The newest person's label, if any.")


class ReviewQueueOut(BaseModel):
    run_id: uuid.UUID | None
    items: list[ReviewItemOut]
    total: int = Field(description="Records matching the category and method filters.")
    reviewed: int = Field(description="Of those, records with a person's label.")
    next_offset: int | None


class Alternative(BaseModel):
    value: str
    probability: float


class WhyOut(BaseModel):
    """How the model label came about, from stored facts only (no generated explanation)."""

    method: str | None
    model: str | None = Field(description="The chat model (CP-02) or the classifier version.")
    prompt_version: str | None
    run_id: uuid.UUID
    run_finished_at: datetime | None
    theme_name: str | None
    request_title: str | None
    classifier: dict[str, list[Alternative]] | None = Field(
        description="The calibrated classifier's most likely categories and sentiments."
    )


class ReviewDetailOut(ReviewItemOut):
    why: WhyOut
    history: list[HumanLabelOut] = Field(description="Every saved version, newest first.")


class LabelIn(BaseModel):
    """A reviewer's label. It counts as 'accepted' when it equals the model's, else
    'corrected'."""

    model_config = ConfigDict(extra="forbid")

    base_version: int = Field(
        ge=0, description="The newest version the reviewer saw; 0 when there was none."
    )
    category: Category
    sentiment: Sentiment
    is_issue: bool
    is_request: bool
