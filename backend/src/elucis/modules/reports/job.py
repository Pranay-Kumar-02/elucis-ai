"""The executive summary step of the ``generate_document`` job (CP-08; IMP-76, proposed).

run_summary(ctx, settings, gateway, doc_id)
  _prepare(...)   one transaction: snapshot, facts, evidence pack (masked), CP-08 input
  run_task(CP-08) no transaction open (IMP-37); citation and number rules retry
  _save(...)      one transaction: version 1 with the snapshot, or generation_failed
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import asdict, dataclass
from functools import partial
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from elucis.ai.prompts import CP08, Cp08Out
from elucis.core.config import Settings
from elucis.db.models import Document, DocumentVersion, Workspace
from elucis.modules.analysis.gateway import ModelGateway
from elucis.modules.analysis.tasks import TaskContext, flush_calls, register_prompts, run_task
from elucis.modules.documents import prd
from elucis.modules.prioritisation import service as prioritisation
from elucis.modules.reports import summary
from elucis.workers.runtime import JobContext

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class Prepared:
    snapshot: dict[str, Any]
    fact_lines: list[str]
    pack: list[prd.PackItem]
    content: str
    prompt_ids: dict[str, uuid.UUID]


def run_summary(
    ctx: JobContext, settings: Settings, gateway: ModelGateway, doc_id: uuid.UUID
) -> str:
    prepared = _prepare(ctx, doc_id)
    if prepared is None:
        return "failed"
    tc = TaskContext(
        gateway, ctx.job.workspace_id, ctx.job.id, settings.ollama_chat_model, prepared.prompt_ids
    )
    check = partial(
        summary.check_output,
        codes=frozenset(p.code for p in prepared.pack),
        allowed=summary.allowed_numbers(prepared.fact_lines),
        usage=summary.has_usage(prepared.snapshot),
        trend=summary.has_trend(prepared.snapshot),
        moving=summary.metric_directions(prepared.snapshot),
    )
    out = run_task(tc, CP08, prepared.content, Cp08Out, check) if prepared.pack else None
    _save(ctx, doc_id, prepared, out, tc, settings.ollama_chat_model)
    return "succeeded" if out is not None else "failed"


def _product(db: Session, ws: uuid.UUID) -> str:
    product = db.execute(
        select(Workspace.product_name, Workspace.product_description).where(Workspace.id == ws)
    ).one()
    return " - ".join(p for p in product if p)


def _prepare(ctx: JobContext, doc_id: uuid.UUID) -> Prepared | None:
    ws = ctx.job.workspace_id
    with ctx.step() as (db, _queue):
        doc = db.get(Document, doc_id)
        if doc is None or doc.status != "generating":
            return None
        ranking = prioritisation.ranking(db, ws)
        if ranking.run_id is None or not ranking.items:
            doc.status = "generation_failed"  # nothing analysed to summarise
            return None
        snap = summary.snapshot(db, ws, ranking)
        lines = summary.fact_lines(snap)
        pack, about = summary.evidence(db, ws, ranking)
        content = summary.user_content(
            product=_product(db, ws), fact_lines=lines, pack=pack, about=about
        )
        return Prepared(snap, lines, pack, content, register_prompts(db, CP08))


def _save(  # noqa: PLR0917 - the job's results in one transaction
    ctx: JobContext,
    doc_id: uuid.UUID,
    prepared: Prepared,
    out: Cp08Out | None,
    tc: TaskContext,
    model: str,
) -> None:
    with ctx.step() as (db, _queue):
        flush_calls(db, tc)
        doc = db.get(Document, doc_id)
        if doc is None or doc.status != "generating":
            return
        if out is None:
            logger.warning("summary broke the rules after retries", extra={"doc": str(doc_id)})
            doc.status = "generation_failed"
            return
        sections = summary.sections(out, usage=summary.has_usage(prepared.snapshot))
        issues = summary.check_sections(sections, (p.code for p in prepared.pack))
        db.add(
            DocumentVersion(
                workspace_id=ctx.job.workspace_id,
                document_id=doc_id,
                version=1,
                content={
                    "snapshot": prepared.snapshot,
                    "sections": sections,
                    "facts": prepared.fact_lines,
                    "issues": prd.issues_json(issues),
                },
                evidence_pack={"items": [asdict(p) for p in prepared.pack]},
                model_tags={"chat": model},
                prompt_versions={CP08.call_id: CP08.version},
                created_by=None,
                change_note="Generated",
            )
        )
        doc.status = "draft"
        doc.current_version = 1
