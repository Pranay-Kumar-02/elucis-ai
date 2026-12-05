"""One schema-checked model call with retries and a call record (D04 §4: the LLM gateway).

``run_task`` is the only way analysis steps call the chat model:

* the schema goes to Ollama as ``format`` and is validated again with Pydantic;
* ``check`` adds the call's own rules (every key exactly once, cited IDs among those
  supplied...); a broken rule counts as invalid output;
* invalid output is retried twice with the error fed back (A-15); then the call returns
  ``None`` and the caller uses its fallback;
* an unreachable runtime is retried twice with a short wait, then raised, so the step fails
  and the job retries later rather than marking records as failed;
* every attempt becomes an ``llm_call_records`` row with the prompt version (AIR-12),
  written with the step's results (``flush_calls``), never while a call is in flight.
"""

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from elucis.ai.ollama import InvalidModelOutputError
from elucis.ai.prompts import PromptSpec
from elucis.core.errors import ModelUnavailableError
from elucis.db.models import PromptVersion
from elucis.modules.analysis.gateway import ChatGateway, ModelGateway, log_call

logger = logging.getLogger(__name__)

INVALID_RETRIES = 2  # A-15
TRANSPORT_RETRIES = 2
TRANSPORT_WAIT_S = (2.0, 5.0)


class OutputRuleError(ValueError):
    """The reply matched the schema but broke one of the call's own rules."""


@dataclass(slots=True)
class TaskContext:
    """What a model call needs. It holds **no database session**: model calls can take
    minutes, and a transaction must never stay open across one (the roles'
    ``idle_in_transaction_session_timeout`` is 60 s, and an open transaction holds locks).
    Call records collect in ``pending`` and are written by ``flush_calls`` in the step's
    next transaction, together with the results."""

    gateway: ModelGateway
    workspace_id: uuid.UUID
    job_id: uuid.UUID | None
    model: str
    prompt_ids: dict[str, uuid.UUID]
    pending: list[dict[str, Any]] = field(default_factory=list)
    # Optional backup (IMP-38): used only after the local model failed this call.
    fallback: ChatGateway | None = None
    fallback_model: str | None = None


def register_prompts(db: Session, *specs: PromptSpec) -> dict[str, uuid.UUID]:
    """``{call_id: prompt_versions.id}``, registering the prompts on first use."""
    return {spec.call_id: prompt_version_id(db, spec) for spec in specs}


def flush_calls(db: Session, tc: TaskContext) -> None:
    for entry in tc.pending:
        log_call(db, **entry)
    tc.pending.clear()


def prompt_version_id(db: Session, spec: PromptSpec) -> uuid.UUID:
    """Register the prompt on first use (``prompt_versions`` is global, not per workspace).
    Looked up on every call: one indexed query, and never a stale ID from another database."""
    db.execute(
        pg_insert(PromptVersion)
        .values(
            call_id=spec.call_id,
            version=spec.version,
            content_hash=spec.content_hash,
            template=spec.system,
            output_schema=spec.schema.model_json_schema(),
        )
        .on_conflict_do_nothing(index_elements=["call_id", "version"])
    )
    row = db.execute(
        select(PromptVersion.id, PromptVersion.content_hash).where(
            PromptVersion.call_id == spec.call_id, PromptVersion.version == spec.version
        )
    ).one()
    if bytes(row.content_hash) != spec.content_hash:
        raise RuntimeError(
            f"{spec.call_id} {spec.version} changed without a new version number; bump it"
        )
    return uuid.UUID(str(row.id))


def run_concurrently[I, R](
    fn: Callable[[I], R],
    items: Sequence[I],
    concurrency: int,
    on_done: Callable[[int], None] | None = None,
) -> list[R]:
    """``[fn(item) for item in items]``, with up to ``concurrency`` calls in flight at once
    (IMP-49). Results keep the input order, and an error in any call reaches the caller, as
    in the sequential loop. Callers hold no database transaction while this runs (IMP-37);
    every model call keeps its own ``TaskContext``. ``on_done(index)`` runs in the caller's
    thread as each item finishes (for progress reports)."""
    if concurrency <= 1 or len(items) <= 1:
        results = []
        for index, item in enumerate(items):
            results.append(fn(item))
            if on_done is not None:
                on_done(index)
        return results
    with ThreadPoolExecutor(max_workers=min(concurrency, len(items))) as pool:
        futures = [pool.submit(fn, item) for item in items]
        if on_done is not None:
            index_of = {future: i for i, future in enumerate(futures)}
            for future in as_completed(futures):
                on_done(index_of[future])
        return [future.result() for future in futures]


def run_task[T: BaseModel](
    tc: TaskContext,
    spec: PromptSpec,
    user_content: str,
    schema: type[T],
    check: Callable[[T], None] | None = None,
    *,
    sleep: Callable[[float], None] = time.sleep,
) -> T | None:
    """The local model first; the workspace's backup (if enabled) only when the local model
    gave no valid answer after its retries, or could not be reached at all."""
    try:
        result = _attempts(
            tc, tc.gateway, tc.model, "ollama", spec, user_content, schema, check, sleep
        )
    except ModelUnavailableError:
        if tc.fallback is None:
            raise
        logger.warning(
            "local model unavailable; trying the backup", extra={"call_id": spec.call_id}
        )
        try:
            return _attempts(
                tc,
                tc.fallback,
                tc.fallback_model or "",
                "gemini",
                spec,
                user_content,
                schema,
                check,
                sleep,
            )
        except ModelUnavailableError:
            raise  # both down: the step fails and the job retries later
    if result is not None or tc.fallback is None:
        return result
    logger.warning("local model output invalid; trying the backup", extra={"call_id": spec.call_id})
    try:
        return _attempts(
            tc,
            tc.fallback,
            tc.fallback_model or "",
            "gemini",
            spec,
            user_content,
            schema,
            check,
            sleep,
        )
    except ModelUnavailableError:
        return None  # the backup is down too: the caller's own fallback applies


def _attempts[T: BaseModel](  # noqa: PLR0917 - one call's full retry policy
    tc: TaskContext,
    gateway: ChatGateway,
    model: str,
    provider: str,
    spec: PromptSpec,
    user_content: str,
    schema: type[T],
    check: Callable[[T], None] | None,
    sleep: Callable[[float], None],
) -> T | None:
    version_id = tc.prompt_ids[spec.call_id]
    messages = [
        {"role": "system", "content": spec.system},
        {"role": "user", "content": user_content},
    ]
    attempt, invalid, unavailable = 0, 0, 0
    while True:
        attempt += 1
        try:
            result, stats = gateway.chat_json(
                messages,
                schema,
                model=model,
                think=False,
                temperature=0.0,
                num_predict=spec.max_output_tokens,
            )
            if check is not None:
                check(result)
        except ModelUnavailableError:
            _log(
                tc, spec, version_id, user_content, "error", attempt, model=model, provider=provider
            )
            if unavailable >= TRANSPORT_RETRIES:
                raise
            sleep(TRANSPORT_WAIT_S[unavailable])
            unavailable += 1
            continue
        except (InvalidModelOutputError, OutputRuleError) as exc:
            _log(
                tc,
                spec,
                version_id,
                user_content,
                "invalid_output",
                attempt,
                model=model,
                provider=provider,
            )
            if invalid >= INVALID_RETRIES:
                logger.warning(
                    "model output invalid after retries",
                    extra={"call_id": spec.call_id, "provider": provider},
                )
                return None
            invalid += 1
            messages = [
                *messages[:2],
                {
                    "role": "user",
                    "content": f"Your previous reply was not valid: {exc}. "
                    "Reply again with JSON that matches the schema and the rules.",
                },
            ]
            continue
        _log(
            tc, spec, version_id, user_content, "ok", attempt, stats, model=model, provider=provider
        )
        return result


def _log(  # noqa: PLR0917 - internal helper
    tc: TaskContext,
    spec: PromptSpec,
    version_id: uuid.UUID,
    content: str,
    outcome: str,
    attempt: int,
    stats: object = None,
    *,
    model: str,
    provider: str,
) -> None:
    tc.pending.append(
        {
            "workspace_id": tc.workspace_id,
            "job_id": tc.job_id,
            "call_id": spec.call_id,
            "model": model,
            "inputs": [spec.system, content],
            "outcome": outcome,
            "attempt": attempt,
            "stats": stats,
            "prompt_version_id": version_id,
            "provider": provider,
        }
    )
