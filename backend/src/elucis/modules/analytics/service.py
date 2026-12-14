"""Product analytics reads and releases (SVC-13; D09 API-42 to API-44; IMP-73).

Series are the stored observations, nothing more: a date where one dimension has a value
and another has none is returned as null for the second (a gap), never filled in. Releases
are markers at their registered dates (AC-ANA-02).

Call chain::

    metrics(db, ws)                  -> MetricOut per definition, with its dimensions
    series(db, ws, id, from, to, d)  -> SeriesOut: dates, points (null = gap), releases
    releases / register_release      -> API-44
"""

from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from elucis.core.errors import ConflictError, NotFoundError, ValidationFailedError
from elucis.db.models import MetricDefinition, MetricObservation, ProductRelease
from elucis.modules.analytics.schemas import (
    DimensionSeriesOut,
    MetricOut,
    PointOut,
    ReleaseIn,
    ReleaseOut,
    SeriesOut,
)
from elucis.modules.audit.recorder import record
from elucis.modules.identity.context import WorkspaceContext


def _metric_rows(db: Session, ws: uuid.UUID, metric_id: uuid.UUID | None = None) -> list[MetricOut]:
    md, mo = MetricDefinition, MetricObservation
    query = (
        select(
            md.id,
            md.name,
            md.unit,
            func.count(mo.id),
            func.array_remove(func.array_agg(func.distinct(mo.dimension)), None),
            func.min(mo.observed_on),
            func.max(mo.observed_on),
        )
        .outerjoin(mo, (mo.workspace_id == md.workspace_id) & (mo.metric_id == md.id))
        .where(md.workspace_id == ws)
        .group_by(md.id, md.name, md.unit)
        .order_by(func.lower(md.name))
    )
    if metric_id is not None:
        query = query.where(md.id == metric_id)
    return [
        MetricOut(
            id=i,
            name=name,
            unit=unit,
            observations=int(n),
            dimensions=sorted(dims or []),
            first_on=first,
            last_on=last,
        )
        for i, name, unit, n, dims, first, last in db.execute(query).all()
    ]


def metrics(db: Session, ws: uuid.UUID) -> list[MetricOut]:
    return _metric_rows(db, ws)


def _release_out(r: ProductRelease) -> ReleaseOut:
    return ReleaseOut(
        id=r.id,
        version=r.version,
        released_on=r.released_on,
        notes=r.notes,
        created_at=r.created_at,
    )


def series(
    db: Session,
    ws: uuid.UUID,
    metric_id: uuid.UUID,
    *,
    start: date | None = None,
    end: date | None = None,
    dimension: str | None = None,
) -> SeriesOut:
    found = _metric_rows(db, ws, metric_id)
    if not found:
        raise NotFoundError("The metric was not found.")
    if start and end and start > end:
        raise ValidationFailedError(
            "The start date is after the end date.",
            details=[{"field": "from", "issue": "after_to"}],
        )
    mo = MetricObservation
    query = select(mo.observed_on, mo.dimension, mo.value).where(
        mo.workspace_id == ws, mo.metric_id == metric_id
    )
    if start:
        query = query.where(mo.observed_on >= start)
    if end:
        query = query.where(mo.observed_on <= end)
    rows = db.execute(query).all()
    values: dict[str, dict[date, float]] = {}
    for day, dim, value in rows:
        values.setdefault(dim, {})[day] = float(value)
    dates = sorted({day for day, _d, _v in rows})
    shown = [dimension] if dimension is not None else sorted(values)
    out = []
    for dim in shown:
        own = values.get(dim, {})
        points = [PointOut(date=d, value=own.get(d)) for d in dates]
        out.append(
            DimensionSeriesOut(
                dimension=dim, points=points, missing=sum(p.value is None for p in points)
            )
        )
    low, high = start or (dates[0] if dates else None), end or (dates[-1] if dates else None)
    marks: list[ReleaseOut] = []
    if low and high:
        pr = ProductRelease
        marks = [
            _release_out(r)
            for r in db.execute(
                select(pr)
                .where(pr.workspace_id == ws, pr.released_on.between(low, high))
                .order_by(pr.released_on, pr.version)
            ).scalars()
        ]
    return SeriesOut(
        metric=found[0],
        dates=dates,
        series=out,
        releases=marks,
        missing_points=sum(s.missing for s in out),
    )


def releases(db: Session, ws: uuid.UUID) -> list[ReleaseOut]:
    pr = ProductRelease
    return [
        _release_out(r)
        for r in db.execute(
            select(pr).where(pr.workspace_id == ws).order_by(pr.released_on.desc(), pr.version)
        ).scalars()
    ]


def register_release(db: Session, ctx: WorkspaceContext, body: ReleaseIn) -> ReleaseOut:
    ws = ctx.workspace_id
    pr = ProductRelease
    taken = db.execute(
        select(pr.id).where(pr.workspace_id == ws, pr.version == body.version)
    ).scalar_one_or_none()
    if taken is not None:
        raise ConflictError(f"Release {body.version} is already registered.", code="release_exists")
    row = ProductRelease(
        workspace_id=ws, version=body.version, released_on=body.released_on, notes=body.notes
    )
    db.add(row)
    db.flush()
    db.refresh(row)
    record(
        db,
        action="release.registered",
        workspace_id=ws,
        actor_user_id=ctx.principal.user_id,
        target_type="product_release",
        target_id=row.id,
        ip=ctx.principal.ip,
    )
    return _release_out(row)
