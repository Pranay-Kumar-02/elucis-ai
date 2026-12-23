"""API schemas for stored files and imports (D09 ``SourceFileOut``, ``ImportIn``,
``ImportOut``, ``RowErrorOut``)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from elucis.modules.ingestion.adapters.base import ColumnMapping, SourceType
from elucis.modules.ingestion.schemas import FilePreviewOut

ImportStatus = Literal[
    "queued", "processing", "completed", "completed_with_errors", "failed", "cancelled"
]


class DuplicateFileOut(BaseModel):
    """An earlier upload with identical content (DR-10)."""

    id: uuid.UUID
    original_filename: str
    uploaded_at: datetime


class SourceFileOut(FilePreviewOut):
    id: uuid.UUID
    duplicate_of_file: DuplicateFileOut | None = Field(
        description="Set when the workspace already has a file with the same content (DR-10); "
        "the import can still go ahead"
    )


class CheckIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_type: SourceType
    column_mapping: ColumnMapping | None = None


MetricOverlap = Literal["replace", "keep"]


class ImportIn(CheckIn):
    source_file_id: uuid.UUID
    metric_overlap: MetricOverlap | None = Field(
        default=None,
        description="Metric files only: replace the stored values or keep them where the file "
        "repeats a metric, date and dimension. Required when there is any overlap (IMP-73)",
    )


class ImportProgressOut(BaseModel):
    processed: int
    total: int
    seconds: dict[str, float] = Field(
        default_factory=dict, description="Seconds spent so far in each stage (IMP-80)"
    )


class ImportOut(BaseModel):
    id: uuid.UUID
    source_type: SourceType
    status: ImportStatus
    original_filename: str | None
    source_file_id: uuid.UUID | None
    submitted_by: uuid.UUID
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    job_id: uuid.UUID | None
    progress: ImportProgressOut | None
    error: str | None = Field(description="Why the import failed, when it did")
    report: dict[str, Any] | None = Field(
        description="Reconciliation snapshot at completion (D06 §10.1)"
    )
    attempt: int | None = Field(default=None, description="Attempts the job has started")
    max_attempts: int | None = None
    retry_at: datetime | None = Field(
        default=None, description="When a failed attempt will be retried, while it waits"
    )
    removing: bool = Field(
        default=False, description="An Owner asked to remove this import and it is in progress"
    )


class StoredRowErrorOut(BaseModel):
    id: uuid.UUID
    row_number: int
    kind: Literal["rejected", "failed"]
    stage: str
    field: str | None
    code: str
    message: str
