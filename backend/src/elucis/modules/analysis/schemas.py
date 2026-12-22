"""API schemas for analysis runs (D09 API-31, API-32)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from elucis.modules.usage.tokens import TokenUsage

RunStatus = Literal["queued", "running", "succeeded", "failed", "cancelled"]


class RunIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: Literal["incremental", "full"] = Field(
        default="incremental",
        description="incremental reuses the current run's labels and asks for records it "
        "already analysed, when the models and prompts are unchanged (IMP-86); full repeats "
        "every model call",
    )


StageStatus = Literal["waiting", "running", "done", "retrying", "failed"]


class StageOut(BaseModel):
    """One pipeline stage of a run (IMP-80): status, times and what it stored."""

    name: str
    status: StageStatus
    started_at: datetime | None = Field(description="First start; a retry keeps it")
    finished_at: datetime | None
    attempt: int | None = Field(description="The job attempt that last ran this stage")
    counts: dict[str, int] = Field(description="Measured from the database when the stage finished")
    error: str | None = Field(description="Why the last attempt of this stage stopped")


class RunOut(BaseModel):
    id: uuid.UUID
    status: RunStatus
    is_current: bool = Field(description="The run the workspace's results come from")
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    job_id: uuid.UUID | None
    step: str | None = Field(description="The step running now, while the run is in progress")
    progress: dict[str, Any] | None = Field(
        description="While in progress: the step, and for counted steps `done` of `total`"
    )
    remaining_seconds: int | None = Field(
        default=None,
        description="Estimated seconds left in the current step; null until the rate so far "
        "can be trusted",
    )
    config: dict[str, Any]
    report: dict[str, Any] | None
    error: str | None
    stages: list[StageOut] = Field(default_factory=list, description="Pipeline stages, in order")
    attempt: int | None = Field(default=None, description="Attempts the job has started")
    max_attempts: int | None = None
    retry_at: datetime | None = Field(
        default=None, description="When a failed attempt will be retried, while it waits"
    )
    tokens: TokenUsage | None = Field(
        default=None, description="Model tokens of this run, by stage (IMP-82)"
    )


class AnalysisStatusOut(BaseModel):
    """What the dashboard needs to offer a run (UI-05)."""

    analysable_records: int
    records_since_last_run: int
    current_run: RunOut | None
    latest_run: RunOut | None
