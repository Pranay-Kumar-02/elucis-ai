"""Metric links, usage per item and feedback-versus-behaviour conflicts (SVC-13; D09 API-45,
API-46; FR-ANA-04, FR-ANA-05; IMP-74).

A person links a priority item (a pain-point theme or a request group) to a metric and one
of its dimensions, with the relation they expect: ``positive`` when more demand should come
with more of the metric (usage), ``negative`` when with less of it (a drop-off rate).

Per link, ``usage`` reads the metric's last ``WINDOW`` dates. Values are the stored ones,
with null where this dimension has none (a gap, never filled in). Direction is a
least-squares change across the stored values, at least ``MIN_POINTS`` of them, with the
same 5% threshold as feedback trends (D03 SVC-13).

Conflict (D03 SVC-13), shown with both values and never resolved by the system:

* demand is high (feedback trend up, or the item is in the top quarter of its kind by
  known customers, or by records when the data has no customer IDs) while the metric moves
  against the expected relation; or
* a request group in the top quarter while the linked dimension holds under 5% of a
  positive (usage) metric on the latest date.

Call chain::

    attach(db, ws, items, usage_reach_metric_id)  -> fills item.metrics, lowers Confidence
                                                     inputs via conflicts, sets usage Reach
    create_link / remove_link / list_links          -> API-45
    conflicts(db, ws, items)                        -> API-46
"""

from __future__ import annotations

import math
import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from typing import TYPE_CHECKING, Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from elucis.core.errors import ConflictError, NotFoundError, ValidationFailedError
from elucis.db.models import (
    AggregatedRequest,
    MetricDefinition,
    MetricObservation,
    Theme,
    ThemeMetricLink,
)
from elucis.modules.analytics.schemas import (
    ConflictOut,
    ConflictsOut,
    LinkedMetricOut,
    MetricLinkIn,
    MetricLinkOut,
    PointOut,
)
from elucis.modules.audit.recorder import record
from elucis.modules.identity.context import WorkspaceContext

if TYPE_CHECKING:
    from elucis.modules.prioritisation.schemas import PriorityOut

WINDOW = 8
MIN_POINTS = 3
MIN_RELATIVE_CHANGE = 0.05  # D03 SVC-13, as for feedback trends
LOW_SHARE = 0.05
NO_BEHAVIOUR_DATA = "No behaviour data exists in this workspace: import product metrics first."


def pct(x: float) -> str:
    return f"{round(x * 100)}%"


def fmt(v: float) -> str:
    return f"{v:,.0f}" if abs(v) >= 100 or v == int(v) else f"{v:,.4g}"


def _day(d: date) -> str:
    return f"{d.day} {d.strftime('%b %Y')}"


# ---------------------------------------------------------------- links, API-45
def _subject(db: Session, ws: uuid.UUID, kind: str, item_id: uuid.UUID) -> str | None:
    if kind == "theme":
        return db.execute(
            select(Theme.name).where(Theme.workspace_id == ws, Theme.id == item_id)
        ).scalar_one_or_none()
    return db.execute(
        select(AggregatedRequest.title).where(
            AggregatedRequest.workspace_id == ws, AggregatedRequest.id == item_id
        )
    ).scalar_one_or_none()


def _link_out(row: ThemeMetricLink, metric_name: str, title: str | None) -> MetricLinkOut:
    return MetricLinkOut(
        id=row.id,
        kind="theme" if row.theme_id else "request",
        item_id=row.theme_id or row.request_id,  # type: ignore[arg-type]
        item_title=title,
        metric_id=row.metric_id,
        metric_name=metric_name,
        dimension=row.dimension,
        expected_relation=row.expected_relation,  # type: ignore[arg-type]
        origin=row.origin,  # type: ignore[arg-type]
        accepted=row.accepted,
        created_at=row.created_at,
    )


def list_links(db: Session, ws: uuid.UUID) -> list[MetricLinkOut]:
    tl, md = ThemeMetricLink, MetricDefinition
    rows = db.execute(
        select(tl, md.name)
        .join(md, (md.workspace_id == tl.workspace_id) & (md.id == tl.metric_id))
        .where(tl.workspace_id == ws)
        .order_by(tl.created_at, tl.id)
    ).all()
    themes = dict(db.execute(select(Theme.id, Theme.name).where(Theme.workspace_id == ws)).all())
    requests = dict(
        db.execute(
            select(AggregatedRequest.id, AggregatedRequest.title).where(
                AggregatedRequest.workspace_id == ws
            )
        ).all()
    )
    return [
        _link_out(
            row,
            name,
            themes.get(row.theme_id) if row.theme_id else requests.get(row.request_id),  # type: ignore[arg-type]
        )
        for row, name in rows
    ]


def create_link(db: Session, ctx: WorkspaceContext, body: MetricLinkIn) -> MetricLinkOut:
    ws = ctx.workspace_id
    title = _subject(db, ws, body.kind, body.item_id)
    if title is None:
        raise NotFoundError(
            f"The {'theme' if body.kind == 'theme' else 'request group'} was not found."
        )
    metric = db.execute(
        select(MetricDefinition).where(
            MetricDefinition.workspace_id == ws, MetricDefinition.id == body.metric_id
        )
    ).scalar_one_or_none()
    if metric is None:
        raise NotFoundError("The metric was not found.")
    dims = set(
        db.execute(
            select(MetricObservation.dimension)
            .where(
                MetricObservation.workspace_id == ws,
                MetricObservation.metric_id == metric.id,
            )
            .distinct()
        ).scalars()
    )
    if body.dimension not in dims:
        raise ValidationFailedError(
            f"{metric.name} has no values for that dimension.",
            details=[{"field": "dimension", "issue": "unknown_dimension"}],
        )
    row = ThemeMetricLink(
        workspace_id=ws,
        theme_id=body.item_id if body.kind == "theme" else None,
        request_id=body.item_id if body.kind == "request" else None,
        metric_id=metric.id,
        dimension=body.dimension,
        expected_relation=body.expected_relation,
        origin="person",
        accepted=True,  # a person's own link needs no acceptance (FR-ANA-06 is for suggestions)
    )
    try:
        with db.begin_nested():
            db.add(row)
            db.flush()
    except IntegrityError:
        raise ConflictError(
            "That metric and dimension are already linked to this item.", code="link_exists"
        ) from None
    db.refresh(row)
    record(
        db,
        action="metric_link.created",
        workspace_id=ws,
        actor_user_id=ctx.principal.user_id,
        target_type="theme_metric_link",
        target_id=row.id,
        details={
            "item_kind": body.kind,
            "item_id": str(body.item_id),
            "metric_id": str(metric.id),
            "expected_relation": body.expected_relation,
        },
        ip=ctx.principal.ip,
    )
    return _link_out(row, metric.name, title)


def remove_link(db: Session, ctx: WorkspaceContext, link_id: uuid.UUID) -> None:
    ws = ctx.workspace_id
    row = db.execute(
        select(ThemeMetricLink).where(
            ThemeMetricLink.workspace_id == ws, ThemeMetricLink.id == link_id
        )
    ).scalar_one_or_none()
    if row is None:
        raise NotFoundError("The link was not found.")
    db.delete(row)
    db.flush()
    record(
        db,
        action="metric_link.removed",
        workspace_id=ws,
        actor_user_id=ctx.principal.user_id,
        target_type="theme_metric_link",
        target_id=link_id,
        ip=ctx.principal.ip,
    )


# ---------------------------------------------------------------- usage per link
@dataclass(slots=True)
class _Link:
    id: uuid.UUID
    item_id: uuid.UUID
    metric_id: uuid.UUID
    metric_name: str
    dimension: str
    relation: str


def direction(points: list[tuple[date, float]]) -> tuple[str, float | None]:
    """Least-squares change across the stored values, relative to their mean."""
    if len(points) < MIN_POINTS:
        return "too_few", None
    t0 = points[0][0]
    xs = [(d - t0).days for d, _ in points]
    ys = [v for _, v in points]
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx == 0 or my == 0:
        return "flat", 0.0
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True)) / sxx
    change = slope * (xs[-1] - xs[0]) / abs(my)
    if change >= MIN_RELATIVE_CHANGE:
        return "up", change
    if change <= -MIN_RELATIVE_CHANGE:
        return "down", change
    return "flat", change


def _usage(db: Session, ws: uuid.UUID, links: list[_Link]) -> dict[uuid.UUID, LinkedMetricOut]:
    mo = MetricObservation
    by_metric: dict[uuid.UUID, dict[date, dict[str, float]]] = defaultdict(
        lambda: defaultdict(dict)
    )
    metric_ids = {link.metric_id for link in links}
    if metric_ids:
        for metric_id, day, dim, value in db.execute(
            select(mo.metric_id, mo.observed_on, mo.dimension, mo.value).where(
                mo.workspace_id == ws, mo.metric_id.in_(metric_ids)
            )
        ).all():
            by_metric[metric_id][day][dim] = float(value)
    out: dict[uuid.UUID, LinkedMetricOut] = {}
    for link in links:
        days = by_metric.get(link.metric_id, {})
        window = sorted(days)[-WINDOW:]
        points = [PointOut(date=d, value=days[d].get(link.dimension)) for d in window]
        stored = [(p.date, p.value) for p in points if p.value is not None]
        latest = stored[-1] if stored else None
        trend, change = direction(stored)
        share = None
        if latest and link.dimension:
            total = sum(days[latest[0]].values())
            share = latest[1] / total if total else None
        out[link.id] = LinkedMetricOut(
            link_id=link.id,
            metric_id=link.metric_id,
            metric_name=link.metric_name,
            dimension=link.dimension,
            expected_relation=link.relation,  # type: ignore[arg-type]
            points=points,
            latest_on=latest[0] if latest else None,
            latest_value=latest[1] if latest else None,
            direction=trend,  # type: ignore[arg-type]
            change=change,
            share=share,
            conflict=None,
        )
    return out


def _links_for(db: Session, ws: uuid.UUID, ids: list[uuid.UUID]) -> list[_Link]:
    tl, md = ThemeMetricLink, MetricDefinition
    if not ids:
        return []
    rows = db.execute(
        select(
            tl.id,
            tl.theme_id,
            tl.request_id,
            tl.metric_id,
            md.name,
            tl.dimension,
            tl.expected_relation,
        )
        .join(md, (md.workspace_id == tl.workspace_id) & (md.id == tl.metric_id))
        .where(
            tl.workspace_id == ws,
            tl.accepted,
            (tl.theme_id.in_(ids)) | (tl.request_id.in_(ids)),
        )
        .order_by(md.name, tl.dimension)
    ).all()
    return [
        _Link(i, theme or req, metric, name, dim, rel)  # type: ignore[arg-type]
        for i, theme, req, metric, name, dim, rel in rows
    ]


# ---------------------------------------------------------------- conflicts
def _label(m: LinkedMetricOut) -> str:
    return f"{m.metric_name} ({m.dimension})" if m.dimension else m.metric_name


def _moved(m: LinkedMetricOut) -> str:
    first = next(p for p in m.points if p.value is not None)
    return (
        f"{_label(m)} went from {fmt(first.value or 0)} on {_day(first.date)} to "
        f"{fmt(m.latest_value or 0)} on {_day(m.latest_on or first.date)}"
    )


def _top_quarter(items: list[PriorityOut], kind: str) -> set[uuid.UUID]:
    same = [i for i in items if i.kind == kind]
    if len(same) < 4:
        return set()
    identities = any(i.known_customers for i in same)

    def size(i: PriorityOut) -> int:
        return i.known_customers if identities else i.record_count

    ordered = sorted(same, key=lambda i: -size(i))
    cut = size(ordered[math.ceil(len(same) / 4) - 1])
    return {i.id for i in same if size(i) >= cut and size(i) > 0}


def _demand(item: PriorityOut, top: bool, identities: bool) -> str:
    n = item.known_customers if identities else item.record_count
    noun = ("known customer" if identities else "record") + ("" if n == 1 else "s")
    parts = [f"{n:,} {noun}"]
    if item.trend == "up":
        parts.append("rising")
    if top:
        parts.append(
            f"in the top quarter of {'themes' if item.kind == 'theme' else 'request groups'}"
        )
    return ", ".join(parts)


def conflict_for(item: PriorityOut, m: LinkedMetricOut, top: bool) -> str | None:
    """The D03 SVC-13 rule for one link, or None. Both signals are named; nothing is chosen."""
    rising = item.trend == "up"
    against = (m.expected_relation == "positive" and m.direction == "down") or (
        m.expected_relation == "negative" and m.direction == "up"
    )
    if (rising or top) and against:
        why = "rising" if rising else "in the top quarter"
        expected = "with" if m.expected_relation == "positive" else "against"
        return f"Feedback is {why} while {_moved(m)} (expected to move {expected} demand)."
    if (
        item.kind == "request"
        and top
        and m.expected_relation == "positive"
        and m.share is not None
        and m.share < LOW_SHARE
        and m.latest_on is not None
    ):
        return (
            f"Requests are in the top quarter while {m.dimension} holds {pct(m.share)} of "
            f"{m.metric_name} on {_day(m.latest_on)} (under {pct(LOW_SHARE)})."
        )
    return None


def attach(db: Session, ws: uuid.UUID, items: list[PriorityOut]) -> None:
    """Fill each item's linked metrics and mark conflicts (scores are not touched here)."""
    links = _links_for(db, ws, [i.id for i in items])
    usage = _usage(db, ws, links)
    by_item: dict[uuid.UUID, list[LinkedMetricOut]] = defaultdict(list)
    for link in links:
        by_item[link.item_id].append(usage[link.id])
    tops = {kind: _top_quarter(items, kind) for kind in ("theme", "request")}
    for item in items:
        item.metrics = by_item.get(item.id, [])
        for m in item.metrics:
            m.conflict = conflict_for(item, m, item.id in tops[item.kind])


def usage_reach(item: PriorityOut, metric_id: uuid.UUID) -> tuple[int, list[str]] | None:
    """Reach from the item's links to the usage-reach metric: the sum of each linked
    dimension's latest stored value. None when the item has no such link with a value."""
    linked = [m for m in item.metrics if m.metric_id == metric_id and m.latest_value is not None]
    if not linked:
        return None
    total = sum(m.latest_value or 0 for m in linked)
    reasons = [f"{_label(m)}: {fmt(m.latest_value or 0)} on {_day(m.latest_on)}." for m in linked]  # type: ignore[arg-type]
    return round(total), reasons


def has_behaviour_data(db: Session, ws: uuid.UUID) -> bool:
    return (
        db.execute(
            select(MetricObservation.id).where(MetricObservation.workspace_id == ws).limit(1)
        ).first()
        is not None
    )


def conflicts(db: Session, ws: uuid.UUID, items: list[PriorityOut]) -> ConflictsOut:
    if not has_behaviour_data(db, ws):
        return ConflictsOut(behaviour_data=False, message=NO_BEHAVIOUR_DATA, items=[])
    identities = any(i.known_customers for i in items)
    tops = {kind: _top_quarter(items, kind) for kind in ("theme", "request")}
    out = [
        ConflictOut(
            kind=item.kind,
            item_id=item.id,
            title=item.title,
            rank=item.rank,
            demand=_demand(item, item.id in tops[item.kind], identities),
            metric=m,
        )
        for item in items
        for m in item.metrics
        if m.conflict
    ]
    message = None
    if not out:
        message = (
            "No conflicts: no item is linked to a metric yet."
            if not any(i.metrics for i in items)
            else "No conflicts between feedback and the linked metrics."
        )
    return ConflictsOut(behaviour_data=True, message=message, items=out)


def carry_links(db: Session, ws: uuid.UUID, column: Any, old: uuid.UUID, new: uuid.UUID) -> int:
    """Re-point an old group's links to its match in the new run (IMP-54 carry-over)."""
    rows = (
        db.execute(select(ThemeMetricLink).where(ThemeMetricLink.workspace_id == ws, column == old))
        .scalars()
        .all()
    )
    for row in rows:
        setattr(row, column.key, new)
    db.flush()
    return len(rows)


def linked_groups(db: Session, ws: uuid.UUID, column: Any) -> set[uuid.UUID]:
    query = select(column).where(ThemeMetricLink.workspace_id == ws, column.is_not(None))
    return set(db.execute(query).scalars())
