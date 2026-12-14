"""The ``generate_document`` job: one PRD draft from a priority item (SVC-16; IMP-51, proposed).

Call chain::

    run_generate_document(ctx, settings)
      _prepare(...)   one transaction: the item, its facts and evidence pack (masked text)
      run_task(CP-06) no transaction open (IMP-37); the citation and number rules retry
      _save(...)      one transaction: version 1, its citation check, the call records

The model sees masked text only (DR-29) and never a customer ID. A draft that still breaks
the rules after the retries is not saved: the document is marked ``generation_failed``.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass
from functools import partial

from sqlalchemy import and_, select

from elucis.ai.ollama import OllamaClient
from elucis.ai.prompts import CP06, Cp06Out
from elucis.core.config import Settings
from elucis.db.models import (
    Document,
    DocumentVersion,
    Opportunity,
    RequestMembership,
    Theme,
    ThemeMembership,
    ThemeRunStats,
    Workspace,
)
from elucis.modules.analysis.gateway import ModelGateway
from elucis.modules.analysis.tasks import TaskContext, flush_calls, register_prompts, run_task
from elucis.modules.documents import prd
from elucis.modules.insights import service as insights
from elucis.modules.insights.stats import Filters
from elucis.modules.prioritisation import service as prioritisation
from elucis.workers.runtime import JobContext

logger = logging.getLogger(__name__)


def default_gateway(settings: Settings) -> ModelGateway:
    return OllamaClient(settings, timeout_s=600)


@dataclass(slots=True)
class Prepared:
    kind: str
    title: str
    fact_lines: list[str]
    pack: list[prd.PackItem]
    content: str
    prompt_ids: dict[str, uuid.UUID]


def run_generate_document(
    ctx: JobContext,
    settings: Settings,
    gateway_factory: Callable[[Settings], ModelGateway] = default_gateway,
) -> str:
    doc_id = uuid.UUID(str(ctx.job.payload["document_id"]))
    gateway = gateway_factory(settings)
    try:
        prepared = _prepare(ctx, doc_id)
        if prepared is None:
            return "succeeded"  # already finished, removed, or marked failed
        tc = TaskContext(
            gateway, ctx.job.workspace_id, ctx.job.id, settings.ollama_chat_model,
            prepared.prompt_ids,
        )  # fmt: skip
        check = partial(
            prd.check_output,
            codes=frozenset(p.code for p in prepared.pack),
            fact_lines=prepared.fact_lines,
        )
        out = run_task(tc, CP06, prepared.content, Cp06Out, check)
        _save(ctx, doc_id, prepared, out, tc, settings.ollama_chat_model)
        return "succeeded" if out is not None else "failed"
    except Exception:
        if ctx.job.attempts >= ctx.job.max_attempts:
            _mark_failed(ctx, doc_id)
        raise
    finally:
        gateway.close()


def _mark_failed(ctx: JobContext, doc_id: uuid.UUID) -> None:
    with ctx.step() as (db, _queue):
        doc = db.get(Document, doc_id)
        if doc is not None and doc.status == "generating":
            doc.status = "generation_failed"


def _prepare(ctx: JobContext, doc_id: uuid.UUID) -> Prepared | None:
    ws = ctx.job.workspace_id
    with ctx.step() as (db, _queue):
        doc = db.get(Document, doc_id)
        if doc is None or doc.status != "generating":
            return None
        opp = db.get(Opportunity, doc.opportunity_id)
        ranking = prioritisation.ranking(db, ws)
        item_id = (opp.theme_id or opp.request_id) if opp else None
        item = next((i for i in ranking.items if i.id == item_id), None)
        if item is None or ranking.run_id is None:
            doc.status = "generation_failed"  # the item is not in the current analysis
            return None
        if item.kind == "theme":
            _theme, cited = db.execute(
                select(Theme, ThemeRunStats.cited_record_ids)
                .outerjoin(
                    ThemeRunStats,
                    and_(
                        ThemeRunStats.workspace_id == Theme.workspace_id,
                        ThemeRunStats.theme_id == Theme.id,
                        ThemeRunStats.analysis_run_id == ranking.run_id,
                    ),
                )
                .where(Theme.workspace_id == ws, Theme.id == item.id)
            ).one()
            evidence = insights._evidence(
                db, ws, ranking.run_id, ThemeMembership, ThemeMembership.theme_id, item.id,
                filters=Filters(), first=list(cited or []), by_centroid=True,
                limit=prd.PACK_SIZE,
            )  # fmt: skip
        else:
            rm = RequestMembership
            evidence = insights._evidence(
                db, ws, ranking.run_id, rm, rm.request_id, item.id,
                filters=Filters(), first=[], by_centroid=False, limit=prd.PACK_SIZE,
            )  # fmt: skip
        pack = prd.pack_items(evidence)
        fact_lines = prd.facts(item, len(ranking.items), ranking.scoring.name)
        product = db.execute(
            select(Workspace.product_name, Workspace.product_description).where(Workspace.id == ws)
        ).one()
        content = prd.user_content(
            product=" - ".join(p for p in product if p),
            kind=item.kind,
            title=item.title,
            fact_lines=fact_lines,
            pack=pack,
        )
        return Prepared(
            item.kind, item.title, fact_lines, pack, content, register_prompts(db, CP06)
        )


def _save(  # noqa: PLR0917 - the job's results in one transaction
    ctx: JobContext,
    doc_id: uuid.UUID,
    prepared: Prepared,
    out: Cp06Out | None,
    tc: TaskContext,
    model: str,
) -> None:
    with ctx.step() as (db, _queue):
        flush_calls(db, tc)
        doc = db.get(Document, doc_id)
        if doc is None or doc.status != "generating":
            return
        if out is None:
            logger.warning("PRD draft broke the rules after retries", extra={"doc": str(doc_id)})
            doc.status = "generation_failed"
            return
        sections = prd.assemble(out, prepared.fact_lines)
        issues = prd.check_sections(sections, (p.code for p in prepared.pack))
        db.add(
            DocumentVersion(
                workspace_id=ctx.job.workspace_id,
                document_id=doc_id,
                version=1,
                content={
                    "sections": sections,
                    "issues": prd.issues_json(issues),
                    "facts": prepared.fact_lines,
                },
                evidence_pack={"items": [asdict(p) for p in prepared.pack]},
                model_tags={"chat": model},
                prompt_versions={CP06.call_id: CP06.version},
                created_by=None,
                change_note="Generated",
            )
        )
        doc.title = out.title
        doc.status = "draft"
        doc.current_version = 1
