"""Priorities: every pain point and request group of the current run, scored with the
workspace's framework (RICE by default; ICE, Value vs Effort or Weighted scoring, IMP-72) and
ranked (SVC-15; IMP-50, proposed). Reach, Impact and Confidence are computed when read from
the stored run, the same way Insights figures are (IMP-35); only a person's Effort is stored,
as a ``score_inputs`` row with origin ``person`` on the item's ``opportunities`` row, which is
created the first time someone sets it. Changes never overwrite: the previous row is marked
not current, so the history is kept (D07 §3.6).

Call chain::

    priorities(db, ctx)                    -> PrioritiesOut, ranked
      stats.theme_stats / request_stats    -> counts, categories, sentiment (insights)
      _sources / _efforts / ...            -> the remaining inputs
      _item(...)                           -> one PriorityOut with every reason
    set_effort(db, ctx, kind, id, weeks)   -> the rescored item
    scoring_config / set_scoring           -> the framework, kept as versions (scoring_configs)
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import and_, func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from elucis.core.errors import NotFoundError
from elucis.db.locks import Scope, lock
from elucis.db.models import (
    AggregatedRequest,
    FeedbackRecord,
    MetricDefinition,
    Opportunity,
    RecordClassification,
    RequestMembership,
    Roadmap,
    RoadmapItem,
    ScoreInput,
    ScoringConfig,
    Theme,
    ThemeMembership,
    ThemeRunStats,
)
from elucis.modules.analytics import links
from elucis.modules.audit.recorder import record
from elucis.modules.identity.context import WorkspaceContext
from elucis.modules.insights import service as insights
from elucis.modules.insights import stats
from elucis.modules.insights.stats import Filters, GroupStats, shown_trend
from elucis.modules.prioritisation import scoring
from elucis.modules.prioritisation.schemas import (
    EffortOut,
    Kind,
    PrioritiesOut,
    PriorityOut,
    ScoreInputOut,
    ScoringIn,
    ScoringOut,
    Weights,
)
from elucis.modules.prioritisation.scoring import weeks


def _sources(  # noqa: PLR0917 - a membership table, its group column and a filter
    db: Session,
    ws: uuid.UUID,
    run_id: uuid.UUID,
    membership: Any,
    column: Any,
    filters: Filters,
) -> dict[uuid.UUID, dict[str, int]]:
    """Classified records per source type for every group of a membership table."""
    fr, rc = FeedbackRecord, RecordClassification
    query = (
        select(column, fr.source_type, func.count())
        .select_from(membership)
        .join(fr, and_(fr.workspace_id == membership.workspace_id, fr.id == membership.record_id))
        .join(
            rc,
            and_(
                rc.workspace_id == membership.workspace_id,
                rc.analysis_run_id == membership.analysis_run_id,
                rc.record_id == membership.record_id,
            ),
        )
        .where(
            membership.workspace_id == ws,
            membership.analysis_run_id == run_id,
            rc.status == "classified",
        )
        .group_by(column, fr.source_type)
    )
    rows = db.execute(stats._filtered(query, filters)).all()
    out: dict[uuid.UUID, dict[str, int]] = {}
    for gid, source, n in rows:
        out.setdefault(gid, {})[source] = int(n)
    return out


def _workspace_sources(db: Session, ws: uuid.UUID, run_id: uuid.UUID, filters: Filters) -> int:
    fr, rc = FeedbackRecord, RecordClassification
    query = (
        select(func.count(func.distinct(fr.source_type)))
        .select_from(rc)
        .join(fr, and_(fr.workspace_id == rc.workspace_id, fr.id == rc.record_id))
        .where(rc.workspace_id == ws, rc.analysis_run_id == run_id, rc.status == "classified")
    )
    return int(db.execute(stats._filtered(query, filters)).scalar_one())


def _efforts(db: Session, ws: uuid.UUID) -> dict[uuid.UUID, tuple[float, datetime]]:
    """Current person-set Effort per theme or request ID."""
    o, si = Opportunity, ScoreInput
    rows = db.execute(
        select(func.coalesce(o.theme_id, o.request_id), si.value, si.created_at)
        .join(si, and_(si.workspace_id == o.workspace_id, si.opportunity_id == o.id))
        .where(
            o.workspace_id == ws,
            si.input_name == "effort",
            si.framework.is_(None),
            si.is_current,
        )
    ).all()
    return {gid: (float(v), at) for gid, v, at in rows}


def carried_into(db: Session, ws: uuid.UUID, run_id: uuid.UUID) -> set[uuid.UUID]:
    """Theme and request IDs whose opportunity was carried over into this run (IMP-54)."""
    o = Opportunity
    return {
        gid
        for (gid,) in db.execute(
            select(func.coalesce(o.theme_id, o.request_id)).where(
                o.workspace_id == ws, o.carried_into_run_id == run_id
            )
        ).all()
    }


def _item(
    kind: Kind,
    gid: uuid.UUID,
    title: str,
    s: GroupStats,
    sources: dict[str, int],
    *,
    workspace_sources: int,
    small: bool,
    cited: int | None,
    fallback_share: float | None,
    effort: tuple[float, datetime] | None,
) -> PriorityOut:
    n = s.record_count
    records = f"{n:,} record{'' if n == 1 else 's'}"
    by_source = ", ".join(f"{k.replace('_', ' ')} {v:,}" for k, v in sorted(sources.items()))
    identity = (
        f"{s.known_customers:,} known customers; {s.unknown_identity_records:,} records "
        "without a customer ID."
        if s.known_customers
        else "No customer IDs in this data, so records are counted."
    )
    reach = ScoreInputOut(
        value=n,
        label=records,
        origin="data",
        reasons=[
            f"{records} across {len(sources)} source type{'' if len(sources) == 1 else 's'} "
            f"({by_source}).",
            identity,
        ],
    )
    imp = scoring.impact(s.categories, s.sentiment)
    conf = scoring.confidence(
        records=n,
        small=small,
        top_label_share=max(s.categories.values(), default=0) / n if n else 0.0,
        cited=cited,
        fallback_share=fallback_share,
        sources=len(sources),
        workspace_sources=workspace_sources,
    )
    if effort:
        effort_value, set_at = effort
        effort_out = EffortOut(
            value=effort_value,
            label=weeks(effort_value),
            origin="person",
            reasons=["Estimated by a person, in person-weeks."],
            set_at=set_at,
        )
    else:
        effort_value = scoring.DEFAULT_EFFORT_WEEKS
        effort_out = EffortOut(
            value=effort_value,
            label=weeks(effort_value),
            origin="default",
            reasons=[f"Default of {weeks(effort_value)} until someone estimates it."],
            set_at=None,
        )
    return PriorityOut(
        kind=kind,
        id=gid,
        title=title,
        rank=0,
        score=0,  # set by _score, once every item's Reach is known
        formula="",
        record_count=n,
        known_customers=s.known_customers,
        sources=sources,
        trend=shown_trend(s),  # type: ignore[arg-type]
        reach=reach,
        impact=ScoreInputOut(
            value=imp.value, label=imp.label, origin="data", reasons=list(imp.reasons)
        ),
        confidence=ScoreInputOut(
            value=conf.value, label=conf.label, origin="data", reasons=list(conf.reasons)
        ),
        effort=effort_out,
    )


def _apply_behaviour(item: PriorityOut, config: ScoringOut) -> None:
    """Linked metrics change two inputs, both with their reasons shown (IMP-74):

    * a feedback-versus-behaviour conflict lowers Confidence one level (D03 SVC-15 factor 4,
      FR-PRI-10);
    * with usage reach on, Reach is the linked metric's latest value (D03: "or a linked
      metric's user count"); items without such a link keep counting records, and say so.
    """
    conflicted = [m for m in item.metrics if m.conflict]
    if conflicted:
        levels = scoring.CONFIDENCE_LEVELS
        at = next(
            (k for k, (v, _l) in enumerate(levels) if v == item.confidence.value), len(levels) - 1
        )
        value, label = levels[min(at + 1, len(levels) - 1)]
        kept = [
            r.replace("Not lowered:", "Evidence checks passed:", 1) for r in item.confidence.reasons
        ]
        item.confidence = ScoreInputOut(
            value=value,
            label=label,
            origin=item.confidence.origin,
            reasons=[
                *kept,
                (
                    f"Lowered one level from {item.confidence.label}"
                    if label != item.confidence.label
                    else "Already at the lowest level"
                )
                + ": feedback and a linked metric disagree (see Usage metrics).",
            ],
        )
    metric_id = config.usage_reach_metric_id
    if metric_id is None:
        return
    found = links.usage_reach(item, metric_id)
    name = config.usage_reach_metric_name or "the usage metric"
    if found is None:
        item.reach.reasons.append(
            f"Usage reach is on, but this item has no link to {name} with a value, so Reach "
            "counts records."
        )
        return
    n, reasons = found
    item.reach = ScoreInputOut(
        value=n,
        label=f"{n:,} ({name})",
        origin="usage",
        reasons=[
            f"Usage reach: the latest {name} for the linked dimension"
            f"{'s' if len(reasons) > 1 else ''}.",
            *reasons,
            f"Feedback alone: {item.record_count:,} records.",
        ],
    )


def _score(items: list[PriorityOut], config: ScoringOut) -> None:
    """Score every item with the workspace's framework, from the same inputs."""
    weights = (config.weights or Weights(**scoring.DEFAULT_WEIGHTS)).model_dump()
    max_reach = max((int(i.reach.value) for i in items), default=0)
    for item in items:
        scored = scoring.apply(
            config.framework,
            weights,
            reach=int(item.reach.value),
            impact_value=item.impact.value,
            impact_label=item.impact.label,
            confidence_value=item.confidence.value,
            effort_weeks=item.effort.value,
            max_reach=max_reach,
            reach_label=item.reach.label if item.reach.origin == "usage" else None,
        )
        item.score, item.formula = scored.score, scored.formula
        if config.framework in ("ice", "weighted"):
            e = scoring.ease(item.effort.value)
            item.ease = ScoreInputOut(
                value=e.value, label=e.label, origin=item.effort.origin, reasons=list(e.reasons)
            )


def _out(
    framework: str,
    weights: dict[str, float] | None,
    version: int,
    at: Any,
    usage: tuple[uuid.UUID, str] | None = None,
) -> ScoringOut:
    return ScoringOut(
        framework=framework,  # type: ignore[arg-type]
        name=scoring.FRAMEWORK_NAMES[framework],
        formula=scoring.FRAMEWORK_FORMULAS[framework],
        usage_reach_metric_id=usage[0] if usage else None,
        usage_reach_metric_name=usage[1] if usage else None,
        weights=Weights(**weights) if weights else None,
        version=version,
        changed_at=at,
    )


def _active(db: Session, ws: uuid.UUID) -> ScoringConfig | None:
    return db.execute(
        select(ScoringConfig).where(ScoringConfig.workspace_id == ws, ScoringConfig.is_active)
    ).scalar_one_or_none()


def scoring_config(db: Session, ws: uuid.UUID) -> ScoringOut:
    """The workspace's framework: the active ``scoring_configs`` row, or RICE until an Owner
    chooses (IMP-72)."""
    row = _active(db, ws)
    if row is None:
        return _out("rice", None, 0, None)
    usage = None
    if row.usage_reach_metric_id is not None:
        name = db.execute(
            select(MetricDefinition.name).where(
                MetricDefinition.workspace_id == ws,
                MetricDefinition.id == row.usage_reach_metric_id,
            )
        ).scalar_one()
        usage = (row.usage_reach_metric_id, name)
    return _out(row.framework, row.weights, row.version, row.created_at, usage)


def set_scoring(db: Session, ctx: WorkspaceContext, body: ScoringIn) -> ScoringOut:
    """Choose the framework (Owner). Each change is a new version; the old one stays stored,
    inactive. Choosing the current framework and weights again changes nothing."""
    ws = ctx.workspace_id
    weights = (
        (body.weights or Weights(**scoring.DEFAULT_WEIGHTS)).model_dump()
        if body.framework == "weighted"
        else None
    )
    current = db.execute(
        select(ScoringConfig)
        .where(ScoringConfig.workspace_id == ws, ScoringConfig.is_active)
        .with_for_update()
    ).scalar_one_or_none()
    previous = current.framework if current else "rice"
    previous_usage = current.usage_reach_metric_id if current else None
    if body.usage_reach_metric_id is not None and (
        db.execute(
            select(MetricDefinition.id).where(
                MetricDefinition.workspace_id == ws,
                MetricDefinition.id == body.usage_reach_metric_id,
            )
        ).scalar_one_or_none()
        is None
    ):
        raise NotFoundError("The metric was not found.")
    if (
        previous == body.framework
        and (current.weights if current else None) == weights
        and previous_usage == body.usage_reach_metric_id
    ):
        return scoring_config(db, ws)
    version = (
        db.execute(
            select(func.coalesce(func.max(ScoringConfig.version), 0)).where(
                ScoringConfig.workspace_id == ws
            )
        ).scalar_one()
        + 1
    )
    if current is not None:
        current.is_active = False
        db.flush()  # one active row per workspace (uq_scoring_configs_active)
    row = ScoringConfig(
        workspace_id=ws,
        framework=body.framework,
        weights=weights,
        # The fixed rules the inputs were read with, kept with the version (D07 §3.6).
        impact_scale={label: value for value, label in scoring.IMPACT_SCALE},
        confidence_rules={label: value for value, label in scoring.CONFIDENCE_LEVELS},
        usage_reach_metric_id=body.usage_reach_metric_id,
        version=version,
        is_active=True,
    )
    db.add(row)
    db.flush()
    details: dict[str, Any] = {
        "framework": body.framework,
        "previous_framework": previous,
        "version": version,
    }
    if weights:
        details["weights"] = weights
    if body.usage_reach_metric_id or previous_usage:
        details["usage_reach_metric_id"] = (
            str(body.usage_reach_metric_id) if body.usage_reach_metric_id else None
        )
    record(
        db,
        action="scoring.changed",
        workspace_id=ws,
        actor_user_id=ctx.principal.user_id,
        target_type="scoring_config",
        target_id=row.id,
        details=details,
        ip=ctx.principal.ip,
    )
    return scoring_config(db, ws)


def priorities(db: Session, ctx: WorkspaceContext, filters: Filters | None = None) -> PrioritiesOut:
    return ranking(db, ctx.workspace_id, filters)


def ranking(db: Session, ws: uuid.UUID, filters: Filters | None = None) -> PrioritiesOut:
    """The ranked items of the workspace's current run (also used by the PRD job).

    With a filter (IMP-83) every input is computed from the matching records only, so the
    ranking answers "what matters in this import"; Effort stays the item's own estimate."""
    filters = filters or Filters()
    config = scoring_config(db, ws)
    run = insights._run(db, ws, None)
    if run is None:
        return PrioritiesOut(
            run_id=None,
            run_finished_at=None,
            default_effort_weeks=scoring.DEFAULT_EFFORT_WEEKS,
            scoring=config,
            items=[],
        )
    tm, rm = ThemeMembership, RequestMembership
    workspace_sources = _workspace_sources(db, ws, run.id, filters)
    efforts = _efforts(db, ws)
    items: list[PriorityOut] = []

    theme_stats = stats.theme_stats(db, ws, run.id, filters)
    theme_sources = _sources(db, ws, run.id, tm, tm.theme_id, filters)
    for theme, cited in db.execute(
        select(Theme, ThemeRunStats.cited_record_ids)
        .outerjoin(
            ThemeRunStats,
            and_(
                ThemeRunStats.workspace_id == Theme.workspace_id,
                ThemeRunStats.theme_id == Theme.id,
                ThemeRunStats.analysis_run_id == run.id,
            ),
        )
        .where(Theme.workspace_id == ws, Theme.first_run_id == run.id)
    ).all():
        s = theme_stats.get(theme.id)
        if s is None or not s.pain_point:
            continue
        items.append(
            _item(
                "theme",
                theme.id,
                theme.name,
                s,
                theme_sources.get(theme.id, {}),
                workspace_sources=workspace_sources,
                small=theme.size_class == "small",
                cited=len(cited or []),
                fallback_share=None,
                effort=efforts.get(theme.id),
            )
        )

    request_stats = stats.request_stats(db, ws, run.id, filters)
    request_sources = _sources(db, ws, run.id, rm, rm.request_id, filters)
    fr = FeedbackRecord
    fallback_query = (
        select(rm.request_id, func.count().filter(rm.low_confidence), func.count())
        .join(fr, and_(fr.workspace_id == rm.workspace_id, fr.id == rm.record_id))
        .where(rm.workspace_id == ws, rm.analysis_run_id == run.id)
        .group_by(rm.request_id)
    )
    fallback = {
        gid: (int(low), int(total))
        for gid, low, total in db.execute(stats._filtered(fallback_query, filters)).all()
    }
    for request in db.execute(
        select(AggregatedRequest).where(
            AggregatedRequest.workspace_id == ws, AggregatedRequest.first_run_id == run.id
        )
    ).scalars():
        s = request_stats.get(request.id)
        if s is None or not s.record_count:
            continue
        low, total = fallback.get(request.id, (0, 0))
        items.append(
            _item(
                "request",
                request.id,
                request.title,
                s,
                request_sources.get(request.id, {}),
                workspace_sources=workspace_sources,
                small=False,
                cited=None,
                fallback_share=low / total if total else 0.0,
                effort=efforts.get(request.id),
            )
        )

    carried = carried_into(db, ws, run.id)
    links.attach(db, ws, items)
    for item in items:
        _apply_behaviour(item, config)
    _score(items, config)
    items.sort(key=lambda i: (-i.score, i.effort.value, -i.record_count, i.title, str(i.id)))
    for rank, item in enumerate(items, start=1):
        item.rank = rank
        item.carried_over = item.id in carried
    return PrioritiesOut(
        run_id=run.id,
        run_finished_at=run.finished_at,
        import_id=filters.import_job_id,
        default_effort_weeks=scoring.DEFAULT_EFFORT_WEEKS,
        scoring=config,
        items=items,
    )


def find(out: PrioritiesOut, kind: Kind, item_id: uuid.UUID) -> PriorityOut:
    found = next((i for i in out.items if i.kind == kind and i.id == item_id), None)
    if found is None:
        raise NotFoundError("The item was not found among the current priorities.")
    return found


def opportunity_for(db: Session, ws: uuid.UUID, item: PriorityOut) -> Opportunity:
    """The item's ``opportunities`` row, created the first time anyone acts on the item.

    Two people acting on a new item at once would both find no row; the insert skips on the
    unique constraint, so both read the one row instead of the second failing.
    """
    column = Opportunity.theme_id if item.kind == "theme" else Opportunity.request_id
    find_row = select(Opportunity).where(Opportunity.workspace_id == ws, column == item.id)
    opportunity = db.execute(find_row).scalar_one_or_none()
    if opportunity is None:
        db.execute(
            pg_insert(Opportunity)
            .values(
                workspace_id=ws,
                source_kind=item.kind,
                theme_id=item.id if item.kind == "theme" else None,
                request_id=item.id if item.kind == "request" else None,
                title=item.title,
            )
            .on_conflict_do_nothing()
        )
        opportunity = db.execute(find_row).scalar_one()
    return opportunity


def set_effort(
    db: Session, ctx: WorkspaceContext, kind: Kind, item_id: uuid.UUID, value: float | None
) -> PriorityOut:
    """Set (or clear, with None) a person's Effort estimate; returns the rescored item."""
    ws = ctx.workspace_id
    current = find(priorities(db, ctx), kind, item_id)
    opportunity = opportunity_for(db, ws, current)
    # One current Effort per item: concurrent edits take turns, and the last one wins.
    lock(db, Scope.SCORE_INPUTS, opportunity.id)
    si = ScoreInput
    db.execute(
        update(si)
        .where(
            si.workspace_id == ws,
            si.opportunity_id == opportunity.id,
            si.input_name == "effort",
            si.framework.is_(None),
            si.is_current,
        )
        .values(is_current=False, superseded_at=func.now())
    )
    if value is not None:
        db.add(
            ScoreInput(
                workspace_id=ws,
                opportunity_id=opportunity.id,
                framework=None,
                input_name="effort",
                value=Decimal(str(value)),
                origin="person",
                set_by=ctx.principal.user_id,
            )
        )
    # Efforts are part of a roadmap (IMP-94). Locking every one, not only the
    # approved ones, waits for an approval being saved right now.
    on_roadmaps = select(RoadmapItem.roadmap_id).where(
        RoadmapItem.workspace_id == ws, RoadmapItem.opportunity_id == opportunity.id
    )
    for roadmap in db.execute(
        select(Roadmap)
        .where(Roadmap.workspace_id == ws, Roadmap.id.in_(on_roadmaps))
        .order_by(Roadmap.id)
        .with_for_update()
    ).scalars():
        roadmap.status = "draft"
    db.flush()
    record(
        db,
        action="opportunity.effort_set" if value is not None else "opportunity.effort_cleared",
        workspace_id=ws,
        actor_user_id=ctx.principal.user_id,
        target_type="opportunity",
        target_id=opportunity.id,
        ip=ctx.principal.ip,
    )
    return find(priorities(db, ctx), kind, item_id)
