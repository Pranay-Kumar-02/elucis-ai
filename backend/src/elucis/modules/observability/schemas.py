"""Observability API models (IMP-85, proposed for D09)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from elucis.modules.analysis.schemas import RunOut
from elucis.modules.feedback.schemas import RecordDetailOut
from elucis.schemas.health import CheckOut

Window = Literal["24h", "7d", "30d"]


class QueueRowOut(BaseModel):
    job_type: str
    queued: int = Field(description="Waiting to start, including jobs waiting to retry")
    running: int


class QueueOut(BaseModel):
    rows: list[QueueRowOut]
    waiting: int
    running: int
    oldest_wait_seconds: int | None = Field(
        description="How long the oldest waiting job has been due; null when none waits"
    )


class JobErrorOut(BaseModel):
    job_id: uuid.UUID
    job_type: str
    status: str = Field(description="failed, or retry_wait while another attempt is due")
    error: str | None = Field(description="The error type the worker recorded; never data")
    attempts: int
    max_attempts: int
    at: datetime
    run_id: uuid.UUID | None = Field(description="The analysis run, for analysis jobs")
    import_id: uuid.UUID | None = Field(description="The import, for import jobs")
    stage: str | None = Field(description="The run stage that stopped, when known")
    stage_error: str | None = Field(description="The stage's message, as shown on the Dashboard")


class ModelLatencyOut(BaseModel):
    call_id: str = Field(description="Prompt contract (CP-02 ...) or EMBED")
    model_tag: str
    provider: str
    calls: int
    failed: int = Field(description="Calls with an outcome other than ok")
    p50_ms: int | None
    p95_ms: int | None
    max_ms: int | None
    prompt_tokens: int
    output_tokens: int


class ObservabilityOut(BaseModel):
    window: Window
    since: datetime
    checked_at: datetime
    health: dict[str, CheckOut] = Field(
        description="Database, model runtime and worker; these serve every workspace"
    )
    queue: QueueOut
    runs: list[RunOut] = Field(description="The latest analysis runs, newest first")
    job_counts: dict[str, int] = Field(description="Jobs finished in the window, by status")
    errors: list[JobErrorOut] = Field(description="Failed or retrying jobs in the window")
    models: list[ModelLatencyOut] = Field(description="Model calls in the window")


class LogLineOut(BaseModel):
    ts: datetime
    level: str
    logger: str
    message: str
    request_id: str | None
    job_id: str | None
    fields: dict[str, Any]


class RouteStatsOut(BaseModel):
    route: str = Field(description="Method and path, with IDs replaced by {id}")
    requests: int
    errors: int = Field(description="Responses with status 500 or above")
    p50_ms: float | None
    p95_ms: float | None


class LogsOut(BaseModel):
    since: datetime = Field(description="When this API process started keeping lines")
    capacity: int
    lines: list[LogLineOut]
    routes: list[RouteStatsOut] = Field(description="This workspace's requests in the kept lines")


class RunModelOut(BaseModel):
    call_id: str
    prompt_version: str | None
    model_tag: str
    provider: str
    calls: int = Field(description="Calls of this model and prompt in the run")


class LineageOut(BaseModel):
    record: RecordDetailOut = Field(description="API-27 detail, masked text only")
    stage: str = Field(description="Where preprocessing left the record")
    import_status: str | None
    import_created_at: datetime | None
    run_id: uuid.UUID | None = Field(description="The run the labels come from")
    run_finished_at: datetime | None
    labelled_by: list[RunModelOut] = Field(
        description="The model and prompt version of the run's CP-02 calls, when the local "
        "model labelled the record; calls are not stored per record"
    )
    theme_source: str | None = Field(description="cluster, or how else the record joined")
    theme_probability: float | None
