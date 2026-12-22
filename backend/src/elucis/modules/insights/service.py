"""Insights read models: what the dashboard shows for the current run (or a chosen one),
filtered by period and source. Every figure is computed by ``stats`` from the stored run;
no model is called here (D03: the LLM never computes counts, customers or trends).

Call chain::

    insights(db, ctx, filters)          -> InsightsOut (dashboard, one request)
      _run(...)                         -> the current succeeded run, or None
      theme_list(...) / request_list()  -> stats.theme_stats / stats.request_stats + evidence
    theme_detail(...) / request_detail() -> one group with more evidence (API-34, API-38)
"""

from __future__ import annotations

import uuid
from datetime import UTC
from typing import Any

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from elucis.core.errors import NotFoundError
from elucis.db.models import (
    AggregatedRequest,
    AnalysisRun,
    FeedbackRecord,
    ImportJob,
    RecordClassification,
    RecordEmbedding,
    RequestMembership,
    SourceFile,
    Theme,
    ThemeMembership,
    ThemeRunStats,
    Workspace,
)
from elucis.db.models._common import CURRENT_EMBEDDING_MODEL
from elucis.modules.identity.context import WorkspaceContext
from elucis.modules.insights import stats
from elucis.modules.insights.schemas import (
    AskOut,
    EvidenceOut,
    GroupStatsOut,
    ImportScopeOut,
    InsightsOut,
    RequestOut,
    ThemeDetailOut,
    ThemeOut,
    WeekOut,
)
from elucis.modules.insights.stats import Filters, GroupStats, shown_trend

LIST_EVIDENCE = 3
DETAIL_EVIDENCE = 10


def _run(db: Session, ws: uuid.UUID, run_id: uuid.UUID | None) -> AnalysisRun | None:
    if run_id is None:
        run_id = db.execute(
            select(Workspace.current_analysis_run_id).where(Workspace.id == ws)
        ).scalar_one_or_none()
        if run_id is None:
            return None
    run = db.execute(
        select(AnalysisRun).where(
            AnalysisRun.workspace_id == ws,
            AnalysisRun.id == run_id,
            AnalysisRun.status == "succeeded",
        )
    ).scalar_one_or_none()
    if run is None:
        raise NotFoundError("The analysis run was not found.")
    return run


def _stats_out(s: GroupStats) -> dict[str, Any]:
    return GroupStatsOut(
        record_count=s.record_count,
        known_customers=s.known_customers,
        unknown_identity_records=s.unknown_identity_records,
        identity_coverage=round(s.identity_coverage, 4),
        share=round(s.share, 4),
        sentiment=s.sentiment,
        sources=s.sources,
        weekly=[WeekOut(**w) for w in s.weekly],
        undated=s.undated,
        trend=shown_trend(s),  # type: ignore[arg-type]
    ).model_dump()


# ---------------------------------------------------------------- evidence
def _evidence(  # noqa: PLR0917 - a membership table and one group in it
    db: Session,
    ws: uuid.UUID,
    run_id: uuid.UUID,
    membership: Any,
    group_column: Any,
    group_id: uuid.UUID,
    *,
    filters: Filters,
    first: list[uuid.UUID],
    by_centroid: bool,
    limit: int,
    phrases: dict[str, str] | None = None,
) -> list[EvidenceOut]:
    """Cited records first, then the most central members (themes, ``by_centroid``) or the most
    recent ones (requests), all inside the filter. Masked text only. The theme's centroid is
    read inside the query: sent as a 1024-number parameter it cost about 50 ms per query on the
    WSL connection, though the query itself takes under 1 ms."""
    if limit == 0:
        return []  # figures only (the assistant's request list reads evidence for its top few)
    fr = FeedbackRecord
    query = (
        select(fr.id, fr.processed_text, fr.occurred_at, fr.rating, fr.source_type)
        .join(
            membership,
            and_(membership.workspace_id == fr.workspace_id, membership.record_id == fr.id),
        )
        .where(
            membership.workspace_id == ws,
            membership.analysis_run_id == run_id,
            group_column == group_id,
            fr.processed_text.is_not(None),
        )
    )
    query = stats._filtered(query, filters)
    if by_centroid:
        emb = RecordEmbedding
        centroid = (
            select(Theme.centroid)
            .where(Theme.workspace_id == ws, Theme.id == group_id)
            .scalar_subquery()
        )
        query = query.join(
            emb,
            and_(
                emb.workspace_id == fr.workspace_id,
                emb.record_id == fr.id,
                emb.model_id == CURRENT_EMBEDDING_MODEL,
            ),
        ).order_by(emb.embedding.cosine_distance(centroid), fr.id)
    else:
        query = query.order_by(fr.occurred_at.desc().nulls_last(), fr.id)
    rows = db.execute(query.limit(limit + len(first))).all()
    cited = set(first)
    if first:
        rows = [*db.execute(stats._filtered(query.where(fr.id.in_(first)), filters)).all(), *rows]
    out: list[EvidenceOut] = []
    seen: set[uuid.UUID] = set()
    for r in rows:
        if r.id in seen:
            continue
        seen.add(r.id)
        out.append(
            EvidenceOut(
                record_id=r.id,
                text=r.processed_text or "",
                occurred_at=r.occurred_at.astimezone(UTC) if r.occurred_at else None,
                rating=r.rating,
                source_type=r.source_type,
                cited=r.id in cited,
                phrase=(phrases or {}).get(str(r.id)),
            )
        )
        if len(out) == limit:
            break
    return out


def _recent_evidence(
    db: Session,
    ws: uuid.UUID,
    run_id: uuid.UUID,
    filters: Filters,
    *,
    limit: int,
) -> dict[uuid.UUID, list[EvidenceOut]]:
    """The ``limit`` most recent members of every request group inside the filter, in one
    query: the same records and order as ``_evidence`` with no citations and no centroid,
    which ran one query per group (290 on the Evaluation workspace)."""
    if limit == 0:
        return {}
    fr, rm = FeedbackRecord, RequestMembership
    rank = (
        func.row_number()
        .over(
            partition_by=rm.request_id,
            order_by=(fr.occurred_at.desc().nulls_last(), fr.id),
        )
        .label("rank")
    )
    ranked = stats._filtered(
        select(
            rm.request_id, fr.id, fr.processed_text, fr.occurred_at, fr.rating, fr.source_type, rank
        )
        .join(fr, and_(fr.workspace_id == rm.workspace_id, fr.id == rm.record_id))
        .where(
            rm.workspace_id == ws,
            rm.analysis_run_id == run_id,
            fr.processed_text.is_not(None),
        ),
        filters,
    ).subquery()
    rows = db.execute(
        select(ranked).where(ranked.c.rank <= limit).order_by(ranked.c.request_id, ranked.c.rank)
    ).all()
    out: dict[uuid.UUID, list[EvidenceOut]] = {}
    for r in rows:
        out.setdefault(r.request_id, []).append(
            EvidenceOut(
                record_id=r.id,
                text=r.processed_text or "",
                occurred_at=r.occurred_at.astimezone(UTC) if r.occurred_at else None,
                rating=r.rating,
                source_type=r.source_type,
                cited=False,
                phrase=None,
            )
        )
    return out


# ---------------------------------------------------------------- themes
def theme_list(
    db: Session,
    ws: uuid.UUID,
    run_id: uuid.UUID,
    filters: Filters,
    *,
    evidence: int = LIST_EVIDENCE,
) -> list[ThemeOut]:
    group = stats.theme_stats(db, ws, run_id, filters)
    themes = db.execute(
        select(
            Theme,
            ThemeRunStats.cited_record_ids,
            ThemeRunStats.cited_phrases,
            ThemeRunStats.vocal_flag,
        )
        .outerjoin(
            ThemeRunStats,
            and_(
                ThemeRunStats.workspace_id == Theme.workspace_id,
                ThemeRunStats.theme_id == Theme.id,
                ThemeRunStats.analysis_run_id == run_id,
            ),
        )
        .where(Theme.workspace_id == ws, Theme.first_run_id == run_id)
    ).all()
    out = []
    for theme, cited, phrases, vocal in themes:
        s = group.get(theme.id)
        if s is None or s.record_count == 0:
            continue  # no records of this theme inside the filter
        out.append(
            ThemeOut(
                **_stats_out(s),
                id=theme.id,
                name=theme.name,
                description=theme.description or None,
                pain_point=s.pain_point,
                pain_share=round(s.pain_share, 4),
                vocal_flag=vocal if filters == Filters() else s.vocal_flag,
                categories=s.categories,
                evidence=_evidence(
                    db,
                    ws,
                    run_id,
                    ThemeMembership,
                    ThemeMembership.theme_id,
                    theme.id,
                    filters=filters,
                    first=list(cited or []),
                    by_centroid=True,
                    limit=evidence,
                    phrases=phrases,
                ),
            )
        )
    return sorted(out, key=lambda t: (-t.record_count, t.name))


def theme_detail(
    db: Session,
    ctx: WorkspaceContext,
    theme_id: uuid.UUID,
    filters: Filters,
    run_id: uuid.UUID | None,
) -> ThemeDetailOut:
    run = _run(db, ctx.workspace_id, run_id)
    found = run and next(
        (
            t
            for t in theme_list(db, ctx.workspace_id, run.id, filters, evidence=DETAIL_EVIDENCE)
            if t.id == theme_id
        ),
        None,
    )
    if not found:
        raise NotFoundError("The theme was not found in this analysis.")
    return ThemeDetailOut(**found.model_dump())


# ---------------------------------------------------------------- requests
def request_list(
    db: Session,
    ws: uuid.UUID,
    run_id: uuid.UUID,
    filters: Filters,
    *,
    evidence: int = LIST_EVIDENCE,
    only: set[uuid.UUID] | None = None,
) -> list[RequestOut]:
    """Every request group of the run inside the filter (or only the ``only`` ones)."""
    group = stats.request_stats(db, ws, run_id, filters)
    rm, fr = RequestMembership, FeedbackRecord
    ask_query = (
        select(
            rm.request_id,
            rm.canonical_ask,
            func.count().label("n"),
            func.count().filter(rm.low_confidence).label("low"),
        )
        .join(fr, and_(fr.workspace_id == rm.workspace_id, fr.id == rm.record_id))
        .where(rm.workspace_id == ws, rm.analysis_run_id == run_id)
        .group_by(rm.request_id, rm.canonical_ask)
    )
    asks: dict[uuid.UUID, list[AskOut]] = {}
    low: dict[uuid.UUID, int] = {}
    for r in db.execute(stats._filtered(ask_query, filters)).all():
        asks.setdefault(r.request_id, []).append(AskOut(ask=r.canonical_ask, n=r.n))
        low[r.request_id] = low.get(r.request_id, 0) + int(r.low)
    evidence_of = _recent_evidence(db, ws, run_id, filters, limit=evidence)
    out = []
    for request in db.execute(
        select(AggregatedRequest).where(
            AggregatedRequest.workspace_id == ws, AggregatedRequest.first_run_id == run_id
        )
    ).scalars():
        s = group.get(request.id)
        if s is None or s.record_count == 0 or (only is not None and request.id not in only):
            continue
        out.append(
            RequestOut(
                **_stats_out(s),
                id=request.id,
                title=request.title,
                asks=sorted(asks.get(request.id, []), key=lambda a: (-a.n, a.ask)),
                low_confidence=low.get(request.id, 0),
                evidence=evidence_of.get(request.id, []),
            )
        )
    return sorted(out, key=lambda r: (-r.record_count, r.title))


def request_detail(
    db: Session,
    ctx: WorkspaceContext,
    request_id: uuid.UUID,
    filters: Filters,
    run_id: uuid.UUID | None,
) -> RequestOut:
    run = _run(db, ctx.workspace_id, run_id)
    found = run and next(
        (
            r
            for r in request_list(db, ctx.workspace_id, run.id, filters, evidence=DETAIL_EVIDENCE)
            if r.id == request_id
        ),
        None,
    )
    if not found:
        raise NotFoundError("The request group was not found in this analysis.")
    return found


# ---------------------------------------------------------------- scope by import
FINISHED_IMPORTS = ("completed", "completed_with_errors")


def check_import(db: Session, ws: uuid.UUID, import_id: uuid.UUID) -> None:
    """A filter may only name a finished feedback import of this workspace."""
    found = db.execute(
        select(ImportJob.id).where(
            ImportJob.workspace_id == ws,
            ImportJob.id == import_id,
            ImportJob.source_type != "metrics",
            ImportJob.status.in_(FINISHED_IMPORTS),
        )
    ).scalar_one_or_none()
    if found is None:
        raise NotFoundError("The import was not found in this workspace.")


def import_scopes(db: Session, ws: uuid.UUID, run_id: uuid.UUID | None) -> list[ImportScopeOut]:
    """Finished feedback imports, newest first, with their classified records in the run."""
    ij, fr, rc = ImportJob, FeedbackRecord, RecordClassification
    counts: dict[uuid.UUID, int] = {}
    if run_id is not None:
        counts = {
            iid: int(n)
            for iid, n in db.execute(
                select(fr.import_job_id, func.count())
                .join(rc, and_(rc.workspace_id == fr.workspace_id, rc.record_id == fr.id))
                .where(
                    rc.workspace_id == ws, rc.analysis_run_id == run_id, rc.status == "classified"
                )
                .group_by(fr.import_job_id)
            ).all()
        }
    rows = db.execute(
        select(ij.id, SourceFile.original_filename, ij.source_type, ij.created_at)
        .outerjoin(
            SourceFile,
            and_(SourceFile.workspace_id == ij.workspace_id, SourceFile.id == ij.source_file_id),
        )
        .where(
            ij.workspace_id == ws,
            ij.source_type != "metrics",
            ij.status.in_(FINISHED_IMPORTS),
        )
        .order_by(ij.created_at.desc())
    ).all()
    return [
        ImportScopeOut(
            id=i, original_filename=name, source_type=kind, created_at=at, records=counts.get(i, 0)
        )
        for i, name, kind, at in rows
    ]


# ---------------------------------------------------------------- dashboard
def insights(
    db: Session,
    ctx: WorkspaceContext,
    filters: Filters,
    *,
    pain_points_only: bool,
    run_id: uuid.UUID | None,
) -> InsightsOut:
    ws = ctx.workspace_id
    run = _run(db, ws, run_id)
    applied = {
        "from": filters.date_from.isoformat() if filters.date_from else None,
        "to": filters.date_to.isoformat() if filters.date_to else None,
        "source_type": filters.source_type,
        "import_id": str(filters.import_job_id) if filters.import_job_id else None,
    }
    if run is None:
        return InsightsOut(
            run_id=None,
            run_finished_at=None,
            filters=applied,
            records_analysed=0,
            themes=[],
            unassigned=0,
            pain_points=0,
            requests=[],
            source_types=[],
            date_range={"from": None, "to": None},
        )
    themes = theme_list(db, ws, run.id, filters)
    total = stats.classified_total(db, ws, run.id, filters)
    assigned = sum(t.record_count for t in themes)
    fr, rc = FeedbackRecord, RecordClassification
    in_run = and_(rc.workspace_id == ws, rc.analysis_run_id == run.id, rc.status == "classified")
    joined = select(fr.source_type).join(
        rc, and_(rc.workspace_id == fr.workspace_id, rc.record_id == fr.id)
    )
    source_types = sorted(db.execute(joined.where(in_run).distinct()).scalars())
    first, last = db.execute(
        select(func.min(fr.occurred_at), func.max(fr.occurred_at))
        .join(rc, and_(rc.workspace_id == fr.workspace_id, rc.record_id == fr.id))
        .where(in_run)
    ).one()
    return InsightsOut(
        run_id=run.id,
        run_finished_at=run.finished_at,
        filters=applied,
        records_analysed=total,
        themes=[t for t in themes if t.pain_point] if pain_points_only else themes,
        unassigned=max(total - assigned, 0),
        pain_points=sum(1 for t in themes if t.pain_point),
        requests=request_list(db, ws, run.id, filters),
        source_types=source_types,
        date_range={
            "from": first.astimezone(UTC).date() if first else None,
            "to": last.astimezone(UTC).date() if last else None,
        },
    )
