"""Token totals from ``llm_call_records`` (IMP-82).

Every model call is already recorded with the provider's own counts: Ollama's
``prompt_eval_count`` and ``eval_count`` (Gemini's ``usageMetadata``). Nothing is estimated
here; a call recorded without counts (a timeout, an error) is counted as ``uncounted`` so a
total never looks complete when it is not.

Calls are attributed by the job that made them:

* an analysis run's job, split into its pipeline stages by call ID. Embedding calls come
  from two steps: ``embed`` and, for request asks, ``requests``. The steps run one after
  the other, and record IDs only increase, so an embedding recorded after the run's first
  other model call is the requests step's (exact, and true for runs from before IMP-82);
* every ``generate_document`` job of a PRD or report, split into the PRD and its user
  stories (CP-06, CP-06/stories) or the report (CP-08).

Assistant answers carry their calls' counts in the stored answer (``model_calls``).
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Iterable
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from elucis.db.models.analysis import LlmCallRecord
from elucis.db.models.ingestion import Job

# Analysis stage of each call ID (EMBED is split by position, see above).
STAGE_OF = {"CP-02": "classify", "CP-03": "name", "CP-04": "requests"}
# Part of a document each call ID writes.
PART_OF = {"CP-06": "prd", "CP-06/stories": "stories", "CP-08": "report"}


class TokenTotals(BaseModel):
    calls: int = Field(description="Model calls, including embedding calls")
    prompt_tokens: int = Field(description="Input tokens, as counted by the model server")
    output_tokens: int = Field(description="Generated tokens, as counted by the model server")
    uncounted: int = Field(
        description="Calls recorded without counts (timeouts, errors); not in the totals"
    )


class TokenUsage(TokenTotals):
    parts: dict[str, TokenTotals] = Field(
        description="Per pipeline stage for a run; per part (prd, stories, report) for a document"
    )


Row = tuple[int, uuid.UUID | None, str, int | None, int | None]


def _add(into: dict[str, int], prompt: int | None, output: int | None) -> None:
    into["calls"] += 1
    if prompt is None and output is None:
        into["uncounted"] += 1
        return
    into["prompt_tokens"] += prompt or 0
    into["output_tokens"] += output or 0


def _usage(rows: Iterable[tuple[str, int | None, int | None]]) -> TokenUsage | None:
    total: dict[str, int] = defaultdict(int)
    parts: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for part, prompt, output in rows:
        _add(total, prompt, output)
        _add(parts[part], prompt, output)
    if not total:
        return None
    keys = ("calls", "prompt_tokens", "output_tokens", "uncounted")
    return TokenUsage(
        **{k: total[k] for k in keys},
        parts={name: TokenTotals(**{k: p[k] for k in keys}) for name, p in parts.items()},
    )


def _calls(db: Session, ws: uuid.UUID, job_ids: Iterable[uuid.UUID]) -> list[Row]:
    ids = list(set(job_ids))
    if not ids:
        return []
    r = LlmCallRecord
    return [
        (row[0], row[1], row[2], row[3], row[4])
        for row in db.execute(
            select(r.id, r.job_id, r.call_id, r.prompt_tokens, r.output_tokens)
            .where(r.workspace_id == ws, r.job_id.in_(ids))
            .order_by(r.id)
        ).all()
    ]


def run_stage(rows: list[Row]) -> list[tuple[str, int | None, int | None]]:
    """One run's calls (in record order) with the stage each belongs to."""
    first_other = next((i for i, row in enumerate(rows) if row[2] != "EMBED"), len(rows))
    out = []
    for i, (_id, _job, call_id, prompt, output) in enumerate(rows):
        if call_id == "EMBED":
            stage = "embed" if i < first_other else "requests"
        else:
            stage = STAGE_OF.get(call_id.split("/")[0], "other")
        out.append((stage, prompt, output))
    return out


def for_runs(
    db: Session, ws: uuid.UUID, job_ids: Iterable[uuid.UUID | None]
) -> dict[uuid.UUID, TokenUsage]:
    """Token usage of each analysis run's job, by stage."""
    by_job: dict[uuid.UUID, list[Row]] = defaultdict(list)
    for row in _calls(db, ws, [j for j in job_ids if j is not None]):
        if row[1] is not None:
            by_job[row[1]].append(row)
    out = {}
    for job_id, rows in by_job.items():
        usage = _usage(run_stage(rows))
        if usage is not None:
            out[job_id] = usage
    return out


def for_document(db: Session, ws: uuid.UUID, doc_id: uuid.UUID) -> TokenUsage | None:
    """Token usage of every job that wrote this PRD or report, including rewrites."""
    jobs = db.execute(
        select(Job.id).where(
            Job.workspace_id == ws,
            Job.job_type == "generate_document",
            Job.payload["document_id"].astext == str(doc_id),
        )
    ).scalars()
    rows = _calls(db, ws, jobs)
    return _usage((PART_OF.get(r[2], "other"), r[3], r[4]) for r in rows)


def for_answer(calls: Iterable[dict[str, Any]]) -> TokenUsage | None:
    """Token usage of one Assistant answer, from its stored model calls."""
    return _usage(
        (str(c.get("call_id", "")), c.get("prompt_tokens"), c.get("output_tokens")) for c in calls
    )
