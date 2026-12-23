"""What changed between two analysis runs (IMP-87, proposed): new, growing, shrinking, steady
and gone themes and request groups.

Themes and request groups are rebuilt by every run, so they are matched by the records they
share, like the carry-over of IMP-54: first one-to-one pairs with Jaccard >= 0.5 (the pairs
whose priorities, PRDs and roadmap places carried over), then, among what is left, pairs where
the new group holds at least half of the old group's records (a group that grew past the
Jaccard bar, or was split). Sizes and shares come from the one statistics path of IMP-35 for
each run, so a figure here equals the figure Insights showed for that run.

A change is **significant** when the difference in records is at least ``MIN_CHANGE`` and at
least two standard deviations of the difference of two counts, ``2 * sqrt(before + after)``.
Request groups are rebuilt by every run: two full runs of the same records moved small groups
by 2-4 records and made or lost groups of up to 4 (IMP-87), and the rule keeps that variation
out. A matched group is growing when the change is significant and it has at least ``GROWTH``
times as many records, shrinking by the same rule the other way, steady otherwise. New and
gone groups keep their status and carry the same flag, so a group of 2 records that appeared
is listed but not reported as a change.
"""

from __future__ import annotations

import math
import uuid
from collections import Counter
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from elucis.core.errors import NotFoundError
from elucis.db.models import (
    AggregatedRequest,
    AnalysisRun,
    RequestMembership,
    Theme,
    ThemeMembership,
    Workspace,
)
from elucis.modules.insights.schemas import ChangeOut, ChangesOut, ChangeStatus, RunRefOut
from elucis.modules.insights.stats import GroupStats, request_stats, theme_stats
from elucis.modules.prioritisation.carry import Pair, _members, match

MIN_CHANGE = 5  # two full runs of the same records made and lost groups of up to 4
GROWTH = 1.2
CONTAINED = 0.5

Kind = Literal["theme", "request"]
Match = Literal["same", "contained"]


def _contained(
    old: dict[uuid.UUID, set[uuid.UUID]], new: dict[uuid.UUID, set[uuid.UUID]]
) -> list[Pair]:
    """Pairs where the new group holds at least half of the old group's records, most shared
    first, one-to-one."""
    owner = {record: gid for gid, records in new.items() for record in records}
    candidates = []
    for old_id, records in old.items():
        for new_id, inter in Counter(owner[r] for r in records if r in owner).items():
            if inter / len(records) >= CONTAINED:
                jaccard = inter / (len(records) + len(new[new_id]) - inter)
                candidates.append((-inter, str(old_id), str(new_id), Pair(old_id, new_id, jaccard)))
    pairs, used_old, used_new = [], set(), set()
    for *_, pair in sorted(candidates):
        if pair.old not in used_old and pair.new not in used_new:
            pairs.append(pair)
            used_old.add(pair.old)
            used_new.add(pair.new)
    return pairs


def pairs_between(
    old: dict[uuid.UUID, set[uuid.UUID]], new: dict[uuid.UUID, set[uuid.UUID]]
) -> list[tuple[Pair, Match]]:
    first = match(old, new)
    old_left = {k: v for k, v in old.items() if k not in {p.old for p in first}}
    new_left = {k: v for k, v in new.items() if k not in {p.new for p in first}}
    same: list[tuple[Pair, Match]] = [(p, "same") for p in first]
    return same + [(p, "contained") for p in _contained(old_left, new_left)]


def significant(before: int, after: int) -> bool:
    diff = abs(after - before)
    return diff >= MIN_CHANGE and diff >= 2 * math.sqrt(before + after)


def direction(before: int, after: int) -> ChangeStatus:
    if not significant(before, after):
        return "steady"
    if after >= GROWTH * before:
        return "growing"
    if after * GROWTH <= before:
        return "shrinking"
    return "steady"


def _names(db: Session, ws: uuid.UUID, kind: Kind, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    if not ids:
        return {}
    if kind == "theme":
        query = select(Theme.id, Theme.name).where(Theme.workspace_id == ws, Theme.id.in_(ids))
    else:
        r = AggregatedRequest
        query = select(r.id, r.title).where(r.workspace_id == ws, r.id.in_(ids))
    return dict(db.execute(query).all())


def _changes(
    db: Session, ws: uuid.UUID, kind: Kind, before: uuid.UUID, after: uuid.UUID
) -> list[ChangeOut]:
    membership, column, stats = (
        (ThemeMembership, ThemeMembership.theme_id, theme_stats)
        if kind == "theme"
        else (RequestMembership, RequestMembership.request_id, request_stats)
    )
    old = _members(db, ws, before, membership, column)
    new = _members(db, ws, after, membership, column)
    s_old: dict[uuid.UUID, GroupStats] = stats(db, ws, before)
    s_new: dict[uuid.UUID, GroupStats] = stats(db, ws, after)
    names = _names(db, ws, kind, set(old) | set(new))
    out: list[ChangeOut] = []

    def item(
        status: ChangeStatus,
        old_id: uuid.UUID | None,
        new_id: uuid.UUID | None,
        how: Match | None = None,
    ) -> ChangeOut:
        a = s_old.get(old_id) if old_id else None
        b = s_new.get(new_id) if new_id else None
        before_n = a.record_count if a else 0
        after_n = b.record_count if b else 0
        return ChangeOut(
            kind=kind,
            status=status,
            id=new_id,
            previous_id=old_id,
            name=names.get(new_id) if new_id else names.get(old_id) if old_id else None,
            previous_name=names.get(old_id) if old_id else None,
            records=after_n,
            previous_records=before_n,
            significant=status != "steady" and significant(before_n, after_n),
            share=round(b.share, 4) if b else 0.0,
            previous_share=round(a.share, 4) if a else 0.0,
            pain_point=bool(b.pain_point) if b else bool(a and a.pain_point),
            matched_by=how,
        )

    paired = pairs_between(old, new)
    for pair, how in paired:
        a, b = s_old.get(pair.old), s_new.get(pair.new)
        before_n = a.record_count if a else len(old[pair.old])
        after_n = b.record_count if b else len(new[pair.new])
        out.append(item(direction(before_n, after_n), pair.old, pair.new, how))
    for new_id in set(new) - {p.new for p, _ in paired}:
        out.append(item("new", None, new_id))
    for old_id in set(old) - {p.old for p, _ in paired}:
        out.append(item("gone", old_id, None))
    order = {"new": 0, "growing": 1, "shrinking": 2, "gone": 3, "steady": 4}
    return sorted(
        out,
        key=lambda c: (
            not c.significant,
            order[c.status],
            -abs(c.records - c.previous_records),
            -max(c.records, c.previous_records),
            c.name or "",
        ),
    )


def _run_ref(db: Session, ws: uuid.UUID, run_id: uuid.UUID) -> RunRefOut:
    row = db.execute(
        select(AnalysisRun.id, AnalysisRun.finished_at, AnalysisRun.status).where(
            AnalysisRun.workspace_id == ws, AnalysisRun.id == run_id
        )
    ).one_or_none()
    if row is None or row.status != "succeeded":
        raise NotFoundError("The analysis run was not found.")
    return RunRefOut(id=row.id, finished_at=row.finished_at)


def run_changes(
    db: Session, ws: uuid.UUID, run_id: uuid.UUID | None, against: uuid.UUID | None
) -> ChangesOut:
    """``run_id`` defaults to the current run, ``against`` to the run it replaced."""
    if run_id is None:
        run_id = db.execute(
            select(Workspace.current_analysis_run_id).where(Workspace.id == ws)
        ).scalar_one_or_none()
        if run_id is None:
            return ChangesOut(run=None, previous=None, themes=[], requests=[])
    after = _run_ref(db, ws, run_id)
    if against is None:
        against = db.execute(
            select(AnalysisRun.previous_run_id).where(
                AnalysisRun.workspace_id == ws, AnalysisRun.id == run_id
            )
        ).scalar_one_or_none()
        if against is None:
            return ChangesOut(run=after, previous=None, themes=[], requests=[])
    before = _run_ref(db, ws, against)
    return ChangesOut(
        run=after,
        previous=before,
        themes=_changes(db, ws, "theme", before.id, after.id),
        requests=_changes(db, ws, "request", before.id, after.id),
    )
