"""The ``generate_document`` job: one PRD draft from a priority item (SVC-16; IMP-51, proposed),
and its user stories when the payload has ``"stories": true`` (IMP-71, proposed). An
executive summary document goes to ``reports.job.run_summary`` instead (IMP-76, proposed).

Call chain::

    run_generate_document(ctx, settings)
      _prepare(...)   one transaction: the item, its facts and evidence pack (masked text)
      run_task(CP-06) no transaction open (IMP-37); the citation and number rules retry
      _save(...)      one transaction: version 1, its citation check, the call records
      _write_stories(...)  only with "stories": the current version's problem, requirements,
                      facts and pack -> CP-06/stories -> the next version with the stories

A stories-only job starts on a finished draft and skips the PRD step; a retried combined job
finds the draft already written and goes straight to the stories.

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
from sqlalchemy.orm import Session

from elucis.ai.ollama import OllamaClient
from elucis.ai.prompts import CP06, CP06_STORIES, Cp06Out, Cp06StoriesOut
from elucis.core.config import Settings
from elucis.db.locks import Scope, lock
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
from elucis.modules.reports import job as report_job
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
    wants_stories = bool(ctx.job.payload.get("stories"))
    gateway = gateway_factory(settings)
    try:
        if _doc_type(ctx, doc_id) == "executive_summary":  # IMP-76
            return report_job.run_summary(ctx, settings, gateway, doc_id)
        prepared = _prepare(ctx, doc_id)
        wrote_prd = prepared is not None
        if prepared is not None:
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
            if out is None:
                return "failed"
        if not wants_stories:
            return "succeeded"  # written, or already finished, removed or marked failed
        written = _write_stories(ctx, settings, gateway, doc_id)
        if written is None:
            return "failed"  # no finished draft to write stories for
        if written:
            return "succeeded"
        return "succeeded_with_errors" if wrote_prd else "failed"
    except Exception:
        if ctx.job.attempts >= ctx.job.max_attempts:
            _mark_failed(ctx, doc_id)
        raise
    finally:
        gateway.close()


def _doc_type(ctx: JobContext, doc_id: uuid.UUID) -> str | None:
    with ctx.step() as (db, _queue):
        doc = db.get(Document, doc_id)
        return doc.doc_type if doc else None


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
        content = prd.user_content(
            product=_product(db, ws),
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


def _product(db: Session, ws: uuid.UUID) -> str:
    product = db.execute(
        select(Workspace.product_name, Workspace.product_description).where(Workspace.id == ws)
    ).one()
    return " - ".join(p for p in product if p)


def _current(db: Session, doc_id: uuid.UUID) -> tuple[Document, DocumentVersion] | None:
    """The document and its current version, if it is a finished draft."""
    doc = db.get(Document, doc_id)
    if doc is None or doc.status != "draft" or doc.current_version < 1:
        return None
    version = db.execute(
        select(DocumentVersion).where(
            DocumentVersion.workspace_id == doc.workspace_id,
            DocumentVersion.document_id == doc.id,
            DocumentVersion.version == doc.current_version,
        )
    ).scalar_one()
    return doc, version


def _write_stories(
    ctx: JobContext, settings: Settings, gateway: ModelGateway, doc_id: uuid.UUID
) -> bool | None:
    """User stories for the current draft, saved as its next version. ``None``: no finished
    draft; ``False``: the stories still broke the rules after the retries (nothing saved)."""
    ws = ctx.job.workspace_id
    with ctx.step() as (db, _queue):
        found = _current(db, doc_id)
        if found is None:
            return None
        doc, version = found
        pack = version.evidence_pack.get("items", [])
        fact_lines = list(version.content.get("facts", []))
        requirements = prd.requirements_text(version.content.get("sections", []))
        content = prd.stories_content(
            product=_product(db, ws),
            title=doc.title,
            fact_lines=fact_lines,
            sections=version.content.get("sections", []),
            pack=pack,
        )
        prompt_ids = register_prompts(db, CP06_STORIES)
    tc = TaskContext(gateway, ws, ctx.job.id, settings.ollama_chat_model, prompt_ids)
    check = partial(
        prd.check_stories_output,
        codes=frozenset(str(p["code"]) for p in pack),
        fact_lines=fact_lines,
        requirements=requirements,
    )
    out = run_task(tc, CP06_STORIES, content, Cp06StoriesOut, check)
    with ctx.step() as (db, _queue):
        flush_calls(db, tc)
        if out is None:
            logger.warning("user stories broke the rules after retries", extra={"doc": str(doc_id)})
            return False
        lock(db, Scope.DOCUMENTS, doc_id)  # an edit saved at this moment goes first or after
        found = _current(db, doc_id)
        if found is None:
            return None
        doc, latest = found  # an edit saved meanwhile keeps its sections; the stories join it
        stories = prd.assemble_stories(out)
        codes = [str(p["code"]) for p in latest.evidence_pack.get("items", [])]
        sections = latest.content.get("sections", [])
        issues = prd.check_sections(sections, codes) + prd.check_stories(stories, codes)
        db.add(
            DocumentVersion(
                workspace_id=ws,
                document_id=doc.id,
                version=doc.current_version + 1,
                content={**latest.content, "stories": stories, "issues": prd.issues_json(issues)},
                evidence_pack=latest.evidence_pack,
                model_tags={**(latest.model_tags or {}), "chat": settings.ollama_chat_model},
                prompt_versions={
                    **(latest.prompt_versions or {}),
                    CP06_STORIES.call_id: CP06_STORIES.version,
                },
                created_by=None,
                change_note="User stories written",
            )
        )
        doc.current_version += 1
        return True
