"""Stored metric observations (D07 ``metric_definitions``, ``metric_observations``; IMP-73).

A metric file's valid rows become observations keyed by (metric, day, dimension). Metric
names match case-insensitively (``uq_metric_definitions_name_lower``). Where a row repeats a
key the workspace already holds, the person chose before the import started: ``replace``
the stored value or ``keep`` it (SRS §3.3 Errors: replace, keep or cancel). Values are
stored exactly as read; nothing is filled in, averaged or interpolated.
"""

from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy import func, select, tuple_
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from elucis.db.models import MetricDefinition
from elucis.db.models import MetricObservation as Observation
from elucis.modules.ingestion.adapters.base import ColumnMapping, SourceType
from elucis.modules.ingestion.service import SourceInput, open_for_rows
from elucis.modules.ingestion.validation import MetricObservation, RowValidator

Key = tuple[str, date, str]  # lower(metric name), day, dimension


def file_keys(src: SourceInput, mapping: ColumnMapping | None) -> set[Key]:
    """The keys of every valid row in a metric file."""
    adapter = open_for_rows(src, SourceType.METRICS, mapping)
    validator = RowValidator(adapter, SourceType.METRICS)
    keys: set[Key] = set()
    for batch, _cursor in adapter.fetch():
        for item in batch:
            result = validator.validate(item)
            if isinstance(result, MetricObservation):
                keys.add((result.metric_name.lower(), result.observed_on, result.dimension))
    return keys


def existing_keys(db: Session, ws: uuid.UUID, keys: set[Key]) -> set[Key]:
    """Which of these keys already hold a value in the workspace."""
    if not keys:
        return set()
    md, mo = MetricDefinition, Observation
    names = {k[0] for k in keys}
    rows = db.execute(
        select(func.lower(md.name), mo.observed_on, mo.dimension)
        .join(mo, (mo.workspace_id == md.workspace_id) & (mo.metric_id == md.id))
        .where(
            md.workspace_id == ws,
            func.lower(md.name).in_(names),
            mo.observed_on.between(min(k[1] for k in keys), max(k[1] for k in keys)),
        )
    ).all()
    return {(n, d, dim) for n, d, dim in rows} & keys


def _definitions(db: Session, ws: uuid.UUID, names: dict[str, str]) -> dict[str, uuid.UUID]:
    """Metric IDs by lower-case name, creating the missing ones with the name as first seen."""
    md = MetricDefinition
    rows = db.execute(
        select(func.lower(md.name), md.id).where(
            md.workspace_id == ws, func.lower(md.name).in_(names)
        )
    ).all()
    found: dict[str, uuid.UUID] = {n: i for n, i in rows}  # noqa: C416 - typed rows
    for lower, shown in names.items():
        if lower not in found:
            row = MetricDefinition(workspace_id=ws, name=shown)
            db.add(row)
            db.flush()
            found[lower] = row.id
    return found


def write(
    db: Session,
    ws: uuid.UUID,
    import_id: uuid.UUID,
    rows: list[MetricObservation],
    overlap: str,
) -> tuple[int, int]:
    """Store one batch; returns (kept, replaced): rows whose key already held a value from
    another import, kept as stored or replaced by this file's value."""
    if not rows:
        return 0, 0
    names: dict[str, str] = {}
    for r in rows:
        names.setdefault(r.metric_name.lower(), r.metric_name)
    ids = _definitions(db, ws, names)
    mo = Observation
    keys = {(r.metric_name.lower(), r.observed_on, r.dimension) for r in rows}
    # Keys holding a value from another import: the rows the overlap choice applies to.
    targets = {(ids[k[0]], k[1], k[2]) for k in keys}
    held = db.execute(
        select(mo.metric_id, mo.observed_on, mo.dimension).where(
            mo.workspace_id == ws,
            mo.import_job_id.is_distinct_from(import_id),
            tuple_(mo.metric_id, mo.observed_on, mo.dimension).in_(targets),
        )
    ).all()
    values = [
        {
            "workspace_id": ws,
            "metric_id": ids[r.metric_name.lower()],
            "observed_on": r.observed_on,
            "dimension": r.dimension,
            "value": r.value,
            "import_job_id": import_id,
        }
        for r in rows
    ]
    statement = pg_insert(Observation).values(values)
    target = ["workspace_id", "metric_id", "observed_on", "dimension"]
    if overlap == "replace":
        statement = statement.on_conflict_do_update(
            index_elements=target,
            set_={"value": statement.excluded.value, "import_job_id": import_id},
        )
    else:
        statement = statement.on_conflict_do_nothing(index_elements=target)
    db.execute(statement)
    hit = len(held)
    return (0, hit) if overlap == "replace" else (hit, 0)
