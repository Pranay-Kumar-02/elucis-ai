"""Carry a person's work over to the next analysis run (owner decision 5 Dec 2026; IMP-54,
proposed).

Themes and request groups are rebuilt by every run, so their IDs change. A person's Effort
estimate (with its history), roadmap placement and PRDs all hang off one ``opportunities`` row
that points at a theme or a request group. When a run becomes current, each opportunity on a
group of the previous run is matched to a group of the same kind in the new run by the
records they share: Jaccard similarity of the two record sets, at least ``THRESHOLD``. The best
pairs win and each side is used once. A matched opportunity is re-pointed to the new group,
so everything attached to it follows; it records where it came from. An unmatched one keeps
pointing at the old group, with its history, and shows as no longer present.

Called inside ``activate``'s transaction, before the workspace's current run changes::

    carry_over(db, ws, previous_run_id, run_id)
      match(old_sets, new_sets)  -> one-to-one pairs, best first
"""

from __future__ import annotations

import uuid
from collections import Counter, defaultdict
from dataclasses import dataclass

from sqlalchemy import select, update
from sqlalchemy.orm import InstrumentedAttribute, Session

from elucis.db.models import (
    AggregatedRequest,
    Opportunity,
    RequestMembership,
    Theme,
    ThemeMembership,
    ThemeMetricLink,
)
from elucis.modules.analytics import links

THRESHOLD = 0.5


@dataclass(frozen=True, slots=True)
class Pair:
    old: uuid.UUID
    new: uuid.UUID
    jaccard: float


def match(
    old: dict[uuid.UUID, set[uuid.UUID]],
    new: dict[uuid.UUID, set[uuid.UUID]],
    *,
    threshold: float = THRESHOLD,
) -> list[Pair]:
    """One-to-one pairs with Jaccard >= threshold, the most similar first (ties: more shared
    records, then IDs, so the result never depends on dictionary order)."""
    owner = {record: gid for gid, records in new.items() for record in records}
    candidates: list[tuple[float, int, str, str, Pair]] = []
    for old_id, records in old.items():
        shared = Counter(owner[r] for r in records if r in owner)
        for new_id, inter in shared.items():
            jaccard = inter / (len(records) + len(new[new_id]) - inter)
            if jaccard >= threshold:
                pair = Pair(old_id, new_id, jaccard)
                candidates.append((-jaccard, -inter, str(old_id), str(new_id), pair))
    pairs: list[Pair] = []
    used_old: set[uuid.UUID] = set()
    used_new: set[uuid.UUID] = set()
    for *_, pair in sorted(candidates):
        if pair.old not in used_old and pair.new not in used_new:
            pairs.append(pair)
            used_old.add(pair.old)
            used_new.add(pair.new)
    return pairs


def _members(
    db: Session,
    ws: uuid.UUID,
    run_id: uuid.UUID,
    membership: type[ThemeMembership] | type[RequestMembership],
    column: InstrumentedAttribute[uuid.UUID],
    *,
    groups: list[uuid.UUID] | None = None,
) -> dict[uuid.UUID, set[uuid.UUID]]:
    query = select(column, membership.record_id).where(
        membership.workspace_id == ws, membership.analysis_run_id == run_id
    )
    if groups is not None:
        query = query.where(column.in_(groups))
    out: dict[uuid.UUID, set[uuid.UUID]] = defaultdict(set)
    for gid, record_id in db.execute(query).all():
        out[gid].add(record_id)
    return out


def carry_over(db: Session, ws: uuid.UUID, previous: uuid.UUID | None, run_id: uuid.UUID) -> int:
    """Re-point the previous run's opportunities to their matches in ``run_id``; returns how
    many were carried."""
    if previous is None or previous == run_id:
        return 0
    o, t, r = Opportunity, Theme, AggregatedRequest
    carried = 0
    for membership, group, column, link_column, title_query in (
        (
            ThemeMembership,
            ThemeMembership.theme_id,
            o.theme_id,
            ThemeMetricLink.theme_id,
            select(t.id, t.name).where(t.workspace_id == ws, t.first_run_id == run_id),
        ),
        (
            RequestMembership,
            RequestMembership.request_id,
            o.request_id,
            ThemeMetricLink.request_id,
            select(r.id, r.title).where(r.workspace_id == ws, r.first_run_id == run_id),
        ),
    ):
        opportunities: dict[uuid.UUID, uuid.UUID] = {
            gid: opp_id
            for opp_id, gid in db.execute(
                select(o.id, column).where(o.workspace_id == ws, column.is_not(None))
            ).all()
            if gid is not None
        }
        # Metric links follow their group too (IMP-74).
        linked = links.linked_groups(db, ws, link_column)
        old = _members(
            db, ws, previous, membership, group, groups=list(set(opportunities) | linked)
        )
        if not old:
            continue
        titles: dict[uuid.UUID, str] = dict(db.execute(title_query).all())
        for pair in match(old, _members(db, ws, run_id, membership, group)):
            if pair.old in linked:
                links.carry_links(db, ws, link_column, pair.old, pair.new)
            if pair.old not in opportunities or pair.new in opportunities:
                continue  # nothing to carry, or the new group has its own row
            db.execute(
                update(o)
                .where(o.workspace_id == ws, o.id == opportunities[pair.old])
                .values(
                    {
                        column: pair.new,
                        o.title: titles.get(pair.new) or o.title,
                        o.carried_from_id: pair.old,
                        o.carried_into_run_id: run_id,
                        o.carry_overlap: round(pair.jaccard, 4),
                    }
                )
            )
            carried += 1
    return carried
