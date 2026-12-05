"""Live progress of an analysis run (UI-05): what each step has done, and the time it has left.

Every step reports the same shape through ``queue.checkpoint`` (stored in ``jobs.progress``)::

    {"step": "classify", "started_at": ..., "done": 640, "total": 1585, "base": 0, "at": ...}

``base`` is what was already done when this attempt started the step (a resumed run does not
count it as speed), ``at`` is when ``done`` was written. Steps without a natural count
(cluster, stats) report only ``step`` and ``started_at``.

The estimate is only given once it can be trusted: at least ``MIN_SECONDS`` into the step and
``MIN_SHARE`` of its work done. It assumes the rate so far holds for the rest of the step, and
counts the time since the last report as already spent.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

MIN_SECONDS = 20.0
MIN_SHARE = 0.10


def _now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True, slots=True)
class StepClock:
    """Builds a step's progress reports. ``total`` is None for steps without a count."""

    step: str
    total: int | None = None
    base: int = 0
    started_at: datetime = field(default_factory=_now)

    def at(self, done: int | None = None) -> dict[str, Any]:
        progress: dict[str, Any] = {"step": self.step, "started_at": self.started_at.isoformat()}
        if self.total is not None:
            progress.update(
                done=min(self.base if done is None else done, self.total),
                total=self.total,
                base=self.base,
                at=_now().isoformat(),
            )
        return progress


def count_rows(db: Session, query: Any) -> int:
    """How many rows a step's ``_pending`` query would return without its limit."""
    sub = query.order_by(None).limit(None).subquery()
    return int(db.execute(select(func.count()).select_from(sub)).scalar_one())


def remaining_seconds(progress: dict[str, Any] | None, now: datetime | None = None) -> int | None:
    """Seconds left in the current step, or None until there is enough to go on."""
    if not progress:
        return None
    try:
        done, total, base = int(progress["done"]), int(progress["total"]), int(progress["base"])
        started = datetime.fromisoformat(progress["started_at"])
        at = datetime.fromisoformat(progress["at"])
    except (KeyError, TypeError, ValueError):
        return None
    work, processed = total - base, done - base
    if work <= 0 or processed <= 0 or done >= total:
        return None
    elapsed = (at - started).total_seconds()
    if elapsed < MIN_SECONDS or processed < MIN_SHARE * work:
        return None
    since = max(0.0, ((now or _now()) - at).total_seconds())
    return max(0, round((total - done) * elapsed / processed - since))
