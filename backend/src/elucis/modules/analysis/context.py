"""What every analysis step receives besides the job: the run, the model gateway, the chat
model and the workspace's product profile (context for CP-03 and CP-04)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from elucis.modules.analysis.fast_classifier import FastClassifier
from elucis.modules.analysis.gateway import ChatGateway, ModelGateway


@dataclass(frozen=True, slots=True)
class RunContext:
    run_id: uuid.UUID
    gateway: ModelGateway
    chat_model: str
    product: str  # product name, description and users, or "" when not filled in
    fallback: ChatGateway | None = None  # optional backup for chat calls (IMP-38)
    fallback_model: str | None = None
    segment_themes: bool = False  # IMP-44 (proposed), from the run's config snapshot
    concurrency: int = 1  # model calls in flight at once (IMP-49, proposed)
    fast: FastClassifier | None = None  # SVC-09 Stage A (IMP-55), from the snapshot
    reuse_from: uuid.UUID | None = None  # IMP-86: run whose labels and asks are reused
