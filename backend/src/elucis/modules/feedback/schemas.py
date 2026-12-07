"""API-27 response (D09 §4 RecordDetailOut). Masked text by default; the original text only
for Owners (A-22). ``theme_name``, ``request_title``, ``source_record_id`` and
``source_filename`` are additions for the evidence drawer (IMP-43, proposed for D09), and
``cited_phrase`` too (IMP-69, proposed for D09)."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from elucis.modules.review.schemas import HumanLabelOut


class RecordOut(BaseModel):
    """One record in a list (API-26): masked text and its labels in the run."""

    id: uuid.UUID
    text: str = Field(description="Masked text")
    source_type: str
    occurred_at: datetime | None
    rating: int | None
    category: str | None
    sentiment: str | None


class RecordDetailOut(BaseModel):
    id: uuid.UUID
    source_type: str
    processed_text: str | None = Field(description="Masked text; null when masking failed")
    occurred_at: datetime | None
    rating: int | None
    product_version: str | None
    customer_ref: str | None = Field(description="Short pseudonymous reference, never the ID")
    identity_known: bool
    # Labels and grouping in the analysis run (the current one unless run_id is given).
    run_status: str | None
    category: str | None
    sentiment: str | None
    sarcasm: bool | None
    confidence: float | None
    label_method: str | None = Field(
        default=None,
        description="Who set category and sentiment: 'classifier' (fast classifier, IMP-55), "
        "'llm' (the local model) or 'human'",
    )
    human_label: HumanLabelOut | None = Field(
        default=None,
        description="The newest label a person saved in the review queue (IMP-59); the "
        "model's labels above are unchanged by it.",
    )
    theme_id: uuid.UUID | None
    theme_name: str | None
    cited_phrase: str | None = Field(
        default=None,
        description="The words of this record the theme's name cites (CP-03), an exact part of "
        "processed_text; null when the theme name did not cite this record",
    )
    request_id: uuid.UUID | None
    request_title: str | None
    # Flags and provenance.
    analysable: bool
    exclusion_reason: str | None
    spam_status: str
    spam_score: float | None
    spam_reason: str | None = Field(default=None, description="Why the spam rules flagged it")
    duplicate_of: uuid.UUID | None
    near_duplicate_of: uuid.UUID | None
    pii_counts: dict[str, int]
    import_job_id: uuid.UUID
    row_number: int
    source_record_id: str | None
    source_filename: str | None
    raw_text: str | None = Field(default=None, description="Original text; Owners only (A-22)")
