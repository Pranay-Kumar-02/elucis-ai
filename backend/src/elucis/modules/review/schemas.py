"""Review queue shapes (IMP-59, proposed for D09)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from elucis.ai.prompts import Category, Sentiment

Method = Literal["llm", "classifier"]
Status = Literal["open", "reviewed", "conflict", "all"]
Source = Literal["review", "labelling_sheet"]
Disagreement = Literal["issue_request", "sentiment"]


class FlaggedItemOut(BaseModel):
    """A record the spam rules excluded (IMP-67): stored, shown here, analysed nowhere."""

    record_id: uuid.UUID
    text: str | None = Field(description="Masked text")
    reason: str | None = Field(description="What the rules found")
    score: float | None
    source_type: str
    occurred_at: datetime | None


class FlaggedOut(BaseModel):
    items: list[FlaggedItemOut]
    total: int


class ModelLabelOut(BaseModel):
    """What the analysis said; never changed by a review."""

    category: str | None
    sentiment: str | None
    method: str | None = Field(description="llm (CP-02) or classifier (fast classifier)")
    agreement: float | None = Field(
        description="The calibrated classifier's probability for this category (0-1); null "
        "when not measured (runs before migration 0010)."
    )
    disagreement: float | None = Field(
        default=None,
        description="How strongly the classifier contradicts this label on issue or feature "
        "request (0-1); above 0.5 they disagree. Null when not measured.",
    )
    sentiment_agreement: float | None = Field(
        default=None,
        description="The classifier's probability for this sentiment; that model has only "
        "seen generated text, so it filters but never orders.",
    )
    is_issue: bool
    is_request: bool = Field(description="The record is in one of the run's request groups.")


class HumanLabelOut(BaseModel):
    """A person's label. Saved on the Review page it has every field; read from a labelling
    sheet (IMP-60) it has only what the sheet asked, and no sentiment."""

    version: int
    category: str | None
    sentiment: str | None
    is_issue: bool | None
    is_request: bool | None
    decision: Literal["accepted", "corrected"] | None = Field(
        description="Null when a sheet row has nothing to compare with the model's labels."
    )
    source: Source = "review"
    sheet_id: str | None = Field(default=None, description="The labelling sheet, e.g. sheet-2.")
    theme_group: str | None = None
    request_group: str | None = None
    reviewed_by: str | None = Field(
        description="Who saved it on the Review page; null for a sheet row, which carries the"
        " sheet ID and never a name."
    )
    reviewed_at: datetime


class ReviewItemOut(BaseModel):
    record_id: uuid.UUID
    text: str
    source_type: str
    occurred_at: datetime | None
    model: ModelLabelOut
    human: HumanLabelOut | None = Field(description="The newest person's label, if any.")
    conflict: bool = Field(
        default=False,
        description="Two labelling sheets disagree and no one has settled it on the Review page.",
    )


class ReviewQueueOut(BaseModel):
    run_id: uuid.UUID | None
    items: list[ReviewItemOut]
    total: int = Field(description="Records matching the category and method filters.")
    reviewed: int = Field(description="Of those, records with a person's label and no conflict.")
    conflicts: int = Field(default=0, description="Of those, records the labellers disagree on.")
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
    classifier_issue: float | None = Field(
        default=None, description="The classifier's probability that the record is an issue."
    )
    classifier_request: float | None = Field(
        default=None, description="The classifier's probability that it is a feature request."
    )


class ReviewDetailOut(ReviewItemOut):
    why: WhyOut
    history: list[HumanLabelOut] = Field(description="Every saved version, newest first.")
    conflicting: list[HumanLabelOut] = Field(
        default_factory=list,
        description="The disagreeing sheet labels, one per sheet; empty when there is no conflict.",
    )
    conflict_fields: list[str] = Field(
        default_factory=list, description="The fields they answered differently."
    )


class RejectedRowOut(BaseModel):
    row: int = Field(description="Line number in the file; the header is line 1.")
    record_id: str
    reason: str


class SheetImportOut(BaseModel):
    sheet_id: str
    rows: int = Field(description="Data rows in the file.")
    imported: int = Field(description="Rows saved as a new label version.")
    unchanged: int = Field(description="Rows equal to this sheet's label already saved.")
    empty: int = Field(description="Rows with no label filled in, skipped.")
    rejected: list[RejectedRowOut]


class FieldAgreementOut(BaseModel):
    field: str
    pairs: int = Field(description="Records both labellers answered for this field.")
    agreed: int
    kappa: float | None = Field(description="Cohen's kappa; null when there are no pairs.")


class AgreementOut(BaseModel):
    sheets: list[str]
    records: int = Field(description="Records labelled in two or more sheets.")
    fields: list[FieldAgreementOut]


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
