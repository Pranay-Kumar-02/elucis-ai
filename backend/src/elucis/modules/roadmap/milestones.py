"""Milestone suggestions on a roadmap (IMP-75, proposed): grouped releases with a goal.

The product decides the groups; the model only words them. Within each lane (Now, Next,
Later), two items are linked when one depends on the other, when they share customer records
(at least ``SHARED_MIN`` and ``SHARED_SHARE`` of the smaller item), or when they are linked to
the same metric. Linked items form one milestone. The remaining items of the lane are grouped
in rank order up to the lane capacity. Items in an accepted milestone are left out of new
suggestions. A dependency on an item planned for a later lane is flagged as a risk.

CP-11 then writes each milestone's title, goal and rationale from masked evidence of its items
and the computed facts. Every goal and rationale statement must cite records in the pack and
use only numbers among the facts and reasons; a broken rule is retried (``run_task``), and a
milestone whose text still breaks them is kept with its computed reasons and no written text.

Call chain::

    start(db, settings, ctx, roadmap_id)     -> JobRef; queues ``suggest_milestones``
    run_suggest_milestones(ctx, settings)    the worker job
      _prepare(...)   one transaction: live lanes, records, dependencies, metrics -> group()
                      -> facts, evidence pack and CP-11 input per group
      run_task(CP-11) per group, no transaction open (IMP-37)
      _save(...)      one transaction: open suggestions superseded, new ones stored
    milestones(db, ctx, roadmap_id)          -> MilestonesOut
    update(db, ctx, roadmap_id, id, body)    -> MilestoneOut; accept, dismiss or edit
"""

from __future__ import annotations

import logging
import re
import uuid
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from functools import partial
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from elucis.ai.ollama import OllamaClient
from elucis.ai.prompts import CP11, Cp11Claim, Cp11Out, render_records
from elucis.core.config import Settings
from elucis.core.errors import ConflictError, NotFoundError, ValidationFailedError
from elucis.db.models import (
    Job,
    RequestMembership,
    RoadmapDependency,
    RoadmapMilestone,
    ThemeMembership,
    Workspace,
)
from elucis.modules.analysis import service as analysis
from elucis.modules.analysis.gateway import ModelGateway
from elucis.modules.analysis.tasks import (
    OutputRuleError,
    TaskContext,
    flush_calls,
    register_prompts,
    run_task,
)
from elucis.modules.audit.recorder import record
from elucis.modules.documents import prd
from elucis.modules.identity.context import WorkspaceContext
from elucis.modules.identity.repository import enqueue_job
from elucis.modules.identity.schemas import JobRef
from elucis.modules.insights import service as insights
from elucis.modules.insights.stats import Filters
from elucis.modules.prioritisation import service as prioritisation
from elucis.modules.prioritisation.schemas import PriorityOut
from elucis.modules.roadmap import service as roadmaps
from elucis.modules.roadmap.schemas import (
    MilestoneIn,
    MilestoneOut,
    MilestonesOut,
    RoadmapItemOut,
)
from elucis.workers.runtime import JobContext

logger = logging.getLogger(__name__)

LANE_ORDER = ("now", "next", "later")
LANE_NAMES = {"now": "Now", "next": "Next", "later": "Later", "unscheduled": "Unscheduled"}
SHARED_MIN = 2  # shared records that link two items ...
SHARED_SHARE = 0.1  # ... when they are also this share of the smaller item's records
PACK_LIMIT = 9  # evidence records per milestone (with 500-character quotes, fits 4,096 tokens)
ACTIVE_JOB = ("queued", "running", "retry_wait")
DIRECTION_WORDS = {
    "up": "rising",
    "down": "falling",
    "flat": "steady",
    "too_few": "without enough values for a direction",
}


# ---------------------------------------------------------------- grouping, no database
@dataclass(frozen=True, slots=True)
class Node:
    item_id: uuid.UUID
    lane: str
    position: int
    title: str
    rank: int | None
    effort: float
    records: frozenset[uuid.UUID] = frozenset()
    metrics: frozenset[str] = frozenset()


@dataclass(slots=True)
class Group:
    lane: str
    item_ids: list[uuid.UUID]
    reasons: list[dict[str, str]] = field(default_factory=list)


def shared_records(a: Node, b: Node) -> int:
    """Records two items share, when enough to link them; else 0."""
    n = len(a.records & b.records)
    smaller = min(len(a.records), len(b.records))
    return n if n >= SHARED_MIN and n >= SHARED_SHARE * smaller else 0


def _links(a: Node, b: Node, deps: set[tuple[uuid.UUID, uuid.UUID]]) -> list[dict[str, str]]:
    found = []
    for x, y in ((a, b), (b, a)):
        if (x.item_id, y.item_id) in deps:
            found.append({"kind": "dependency", "text": f"“{x.title}” depends on “{y.title}”."})
    if n := shared_records(a, b):
        found.append(
            {
                "kind": "shared_records",
                "text": f"“{a.title}” and “{b.title}” share {n:,} customer records.",
            }
        )
    for metric in sorted(a.metrics & b.metrics):
        found.append(
            {
                "kind": "shared_metric",
                "text": f"“{a.title}” and “{b.title}” are both linked to the metric {metric}.",
            }
        )
    return found


def _priority_reason(nodes: Sequence[Node], lane: str, capacity: float) -> dict[str, str]:
    name = LANE_NAMES[lane]
    if len(nodes) == 1:
        n = nodes[0]
        where = f"ranked {n.rank}" if n.rank else "no longer in the current analysis"
        return {
            "kind": "priority",
            "text": f"“{n.title}” ({where}) shares no records, dependency or metric with "
            f"another item in {name}, so it is a release of its own.",
        }
    ranks = [str(n.rank) for n in nodes if n.rank]
    listed = f" (ranks {', '.join(ranks)})" if ranks else ""
    return {
        "kind": "priority",
        "text": f"The next items by priority in {name}{listed}, grouped up to the lane "
        f"capacity of {capacity:g} person-weeks.",
    }


def group(
    nodes: Iterable[Node], deps: Iterable[tuple[uuid.UUID, uuid.UUID]], capacity: float
) -> list[Group]:
    """Milestones from the items of the bounded lanes; ``deps`` are (item, depends on)."""
    nodes = list(nodes)
    by_id = {n.item_id: n for n in nodes}
    dep_set = set(deps)
    groups: list[Group] = []
    for lane in LANE_ORDER:
        members = sorted((n for n in nodes if n.lane == lane), key=lambda n: n.position)
        parent = {n.item_id: n.item_id for n in members}

        def find(x: uuid.UUID, parent: dict[uuid.UUID, uuid.UUID] = parent) -> uuid.UUID:
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        pair_reasons: list[tuple[uuid.UUID, dict[str, str]]] = []
        for i, a in enumerate(members):
            for b in members[i + 1 :]:
                found = _links(a, b, dep_set)
                if found:
                    parent[find(b.item_id)] = find(a.item_id)
                    pair_reasons += [(a.item_id, r) for r in found]
        components: dict[uuid.UUID, list[Node]] = {}
        for n in members:
            components.setdefault(find(n.item_id), []).append(n)
        lane_groups: list[tuple[int, Group]] = []
        singles: list[Node] = []
        for root, comp in components.items():
            if len(comp) == 1:
                singles.append(comp[0])
                continue
            reasons = [r for item, r in pair_reasons if find(item) == root]
            lane_groups.append((comp[0].position, Group(lane, [n.item_id for n in comp], reasons)))
        chunks: list[list[Node]] = []
        total = 0.0
        for n in singles:
            if not chunks or total + n.effort > capacity:
                chunks.append([])
                total = 0.0
            chunks[-1].append(n)
            total += n.effort
        for c in chunks:
            reason = _priority_reason(c, lane, capacity)
            lane_groups.append((c[0].position, Group(lane, [n.item_id for n in c], [reason])))
        groups += [g for _, g in sorted(lane_groups, key=lambda pg: pg[0])]
    for item_id, on in dep_set:
        x, y = by_id.get(item_id), by_id.get(on)
        if x and y and LANE_ORDER.index(y.lane) > LANE_ORDER.index(x.lane):
            owner = next(g for g in groups if x.item_id in g.item_ids)
            owner.reasons.append(
                {
                    "kind": "risk",
                    "text": f"“{x.title}” depends on “{y.title}”, which is planned for "
                    f"{LANE_NAMES[y.lane]}.",
                }
            )
    return groups


# ---------------------------------------------------------------- facts, pack and rules
def item_lines(
    item: RoadmapItemOut, live: PriorityOut | None, total: int, framework: str
) -> list[str]:
    origin = "a person's estimate" if item.effort_origin == "person" else "the default"
    if live is None:
        return [
            f"{item.title}: not in the current analysis; effort {item.effort_weeks:g} "
            f"person-weeks ({origin})"
        ]
    lines = [
        f"{item.title}: rank {live.rank} of {total} by {framework} score {live.score:g}; "
        f"{live.record_count:,} supporting records; effort {item.effort_weeks:g} person-weeks "
        f"({origin})"
    ]
    for m in live.metrics:
        name = f"{m.metric_name} ({m.dimension})" if m.dimension else m.metric_name
        change = f" ({m.change:+.0%})" if m.change is not None and m.direction != "too_few" else ""
        lines.append(
            f"{item.title}: linked metric {name} is {DIRECTION_WORDS[m.direction]}{change}"
        )
        if m.conflict:
            lines.append(f"{item.title}: feedback and the metric {name} disagree")
    return lines


def facts(
    lane: str, items: Sequence[RoadmapItemOut], lines: Sequence[str], capacity: float
) -> list[str]:
    effort = sum(i.effort_weeks for i in items)
    return [
        f"Lane: {LANE_NAMES[lane]}",
        f"Items in this milestone: {len(items)}",
        f"Total effort: {effort:g} person-weeks (lane capacity {capacity:g} person-weeks)",
        *lines,
    ]


def user_content(
    *,
    product: str,
    lane: str,
    items: Sequence[tuple[RoadmapItemOut, list[str]]],
    reasons: Sequence[dict[str, str]],
    fact_lines: Sequence[str],
    pack: Sequence[prd.PackItem],
) -> str:
    listed = [
        f"- {i.title} ({'pain point' if i.kind == 'theme' else 'feature request'})"
        + (f"; its records: {', '.join(codes)}" if codes else "")
        for i, codes in items
    ]
    return "\n".join(
        [
            f"Product: {product or 'not described'}",
            f"Describe this milestone in the {LANE_NAMES[lane]} lane. Roadmap items in it:",
            *listed,
            "Why they were grouped:",
            *(f"- {r['text']}" for r in reasons),
            "Facts:",
            *(f"- {line}" for line in fact_lines),
            "Customer feedback records (masked; use their ids as evidence):",
            render_records([(p.code, p.text) for p in pack]),
        ]
    )


def allowed_numbers(lines: Iterable[str]) -> set[str]:
    return set().union(*(prd._numbers(line) for line in lines))


# Support (#67): a cited record that exists can still say nothing about the statement. Without
# a model call, a statement must share at least one content word, and at least 1 in 10 of its
# content words, with the records it cites. Words of 3+ letters are compared by their first
# letters (up to 5), so "log in" meets "login" and "errors" meets "error". On Evaluation's 20
# suggested statements the two unsupported ones shared 0 of 5 and 1 of 12 words; every other
# shared at least 2 of 16 (OUTPUT_QUALITY.md).
SUPPORT_SHARE = 0.1
SUPPORT_WORD = re.compile(r"[a-z]{3,}")
# fmt: off
SUPPORT_STOP = frozenset([
    "the", "and", "for", "are", "not", "but", "all", "has", "was", "its", "our", "can", "get",
    "any", "may", "who", "how", "why", "use", "one", "two", "that", "this", "with", "from",
    "they", "have", "when", "were", "their", "them", "what", "about", "which", "there", "would",
    "could", "should", "into", "than", "then", "some", "more", "most", "also", "very", "only",
    "does", "doesn", "will", "able", "make", "made", "need", "needs", "want", "wants",
    "customers", "customer", "users", "user", "people", "report", "reports", "reported", "says",
    "said",
])
# fmt: on


def _support_words(text: str) -> set[str]:
    return {w for w in SUPPORT_WORD.findall(text.lower()) if w not in SUPPORT_STOP}


def supported(text: str, sources: Iterable[str]) -> bool:
    """True when the statement shares enough content words with its cited records."""
    mine = _support_words(text)
    theirs = set().union(*(_support_words(t) for t in sources))
    if not mine:
        return True  # nothing to compare: the citation rule still applies
    shared = [a for a in mine if any(_same_word(a, b) for b in theirs)]
    return bool(shared) and len(shared) >= SUPPORT_SHARE * len(mine)


def _same_word(a: str, b: str) -> bool:
    n = min(5, len(a), len(b))
    return a[:n] == b[:n]


def check_output(
    out: Cp11Out,
    *,
    codes: frozenset[str],
    allowed: frozenset[str],
    texts: Mapping[str, str] | None = None,
) -> None:
    """Every goal and rationale statement cites at least one record in the pack, no unknown
    IDs, no number outside the facts and reasons, and (given the pack's texts) shares a
    content word with what it cites. A broken rule makes run_task retry; the reason quotes
    the statement, as a retry at temperature 0 otherwise repeats itself."""
    problems: list[str] = []
    for section in ("goal", "rationale"):
        claims: list[Cp11Claim] = getattr(out, section)
        for n, claim in enumerate(claims, start=1):
            unknown = [e for e in claim.evidence if e not in codes]
            if unknown:
                problems.append(f"{section} item {n} cites ids that were not given: {unknown}")
            cited = [e for e in claim.evidence if e in codes]
            if not cited:
                problems.append(f"{section} item {n} cites no record")
            elif texts is not None and not supported(claim.text, (texts[e] for e in cited)):
                problems.append(
                    f'{section} item {n} "{claim.text}" is not about what its records '
                    f"{cited} say; cite records that say it, or write only what they say"
                )
    written = [out.title, *(c.text for c in (*out.goal, *out.rationale))]
    invented = sorted(set().union(*(prd._numbers(t) for t in written)) - allowed)
    if invented:
        problems.append(f"numbers not among the facts: {invented}; use the facts or no numbers")
    if problems:
        raise OutputRuleError("; ".join(problems))


def check_text(goal: str, rationale: str, codes: Iterable[str]) -> list[prd.Issue]:
    """Flags on stored text, generated or edited: markers naming no record in the pack, and
    statements that cite none."""
    known = set(codes)
    issues: list[prd.Issue] = []
    for key, text in (("goal", goal), ("rationale", rationale)):
        for code in dict.fromkeys(prd.MARKER.findall(text)):
            if code not in known:
                issues.append(
                    prd.Issue(key, "unknown_citation", f"[{code}] names no evidence record")
                )
        for line in text.splitlines():
            statement = line.strip().lstrip("-*").strip()
            if statement and not any(c in known for c in prd.MARKER.findall(statement)):
                short = statement if len(statement) <= 80 else statement[:79] + "…"
                issues.append(prd.Issue(key, "uncited_statement", f"No evidence cited: “{short}”"))
    return issues


def cited_lines(claims: Sequence[Cp11Claim]) -> str:
    """Claims as Markdown lines with their markers, as PRD sections are stored."""
    return "\n".join(
        f"- {c.text.strip()} " + " ".join(f"[{e}]" for e in dict.fromkeys(c.evidence))
        for c in claims
    )


def fallback_title(lane: str, titles: Sequence[str]) -> str:
    more = f" and {len(titles) - 1} more" if len(titles) > 1 else ""
    return f"{LANE_NAMES[lane]}: {titles[0]}{more}"[:120]


# ---------------------------------------------------------------- API
def _roadmap_jobs(db: Session, ws: uuid.UUID, roadmap_id: uuid.UUID) -> list[str]:
    """Statuses of the roadmap's suggestion runs, newest first."""
    return list(
        db.execute(
            select(Job.status)
            .where(
                Job.workspace_id == ws,
                Job.job_type == "suggest_milestones",
                Job.payload["roadmap_id"].astext == str(roadmap_id),
            )
            .order_by(Job.created_at.desc(), Job.id.desc())
            .limit(5)
        ).scalars()
    )


def _accepted_items(db: Session, ws: uuid.UUID, roadmap_id: uuid.UUID) -> set[uuid.UUID]:
    rows = db.execute(
        select(RoadmapMilestone.item_ids).where(
            RoadmapMilestone.workspace_id == ws,
            RoadmapMilestone.roadmap_id == roadmap_id,
            RoadmapMilestone.status == "accepted",
        )
    ).scalars()
    return {i for ids in rows for i in ids}


def start(db: Session, settings: Settings, ctx: WorkspaceContext, roadmap_id: uuid.UUID) -> JobRef:
    ws = ctx.workspace_id
    roadmap = roadmaps._roadmap(db, ws, roadmap_id, lock=True)  # one start at a time
    if any(s in ACTIVE_JOB for s in _roadmap_jobs(db, ws, roadmap_id)):
        raise ConflictError(
            "Milestones for this roadmap are already being suggested.",
            code="generation_in_progress",
        )
    accepted = _accepted_items(db, ws, roadmap_id)
    open_items = [
        i
        for i in roadmaps._items(db, ws, roadmap.id)
        if i.lane in LANE_ORDER and i.id not in accepted
    ]
    if not open_items:
        raise ValidationFailedError(
            "Every item in Now, Next and Later is already in an accepted milestone.",
            code="nothing_to_group",
        )
    analysis.check_models(settings)
    job_id = enqueue_job(
        db,
        workspace_id=ws,
        job_type="suggest_milestones",
        payload={"roadmap_id": str(roadmap_id)},
        created_by=ctx.principal.user_id,
        idempotency_key=None,
    )
    record(
        db,
        action="milestones.suggestion_started",
        workspace_id=ws,
        actor_user_id=ctx.principal.user_id,
        target_type="roadmap",
        target_id=roadmap_id,
        details={"job_id": str(job_id)},
        ip=ctx.principal.ip,
    )
    return JobRef(job_id=job_id, resource_id=roadmap_id)


Live = dict[uuid.UUID, tuple[str, RoadmapItemOut]]  # item ID -> (its lane now, the item)


def _milestone_out(row: RoadmapMilestone, live: Live) -> MilestoneOut:
    items = [live[i] for i in row.item_ids if i in live]
    pack = row.evidence_pack.get("items", [])
    content = row.content
    return MilestoneOut.model_validate(
        {
            "id": row.id,
            "status": row.status,
            "lane": row.lane,
            "position": row.position,
            "title": row.title,
            "goal": content.get("goal", ""),
            "rationale": content.get("rationale", ""),
            "written": bool(content.get("written")),
            "edited": row.edited,
            "reasons": content.get("reasons", []),
            "facts": content.get("facts", []),
            "items": [
                {
                    "item_id": i.item_id,
                    "title": i.title,
                    "kind": i.kind,
                    "source_id": i.source_id,
                    "lane": lane,
                    "rank": i.rank,
                    "score": i.score,
                    "effort_weeks": i.effort_weeks,
                }
                for lane, i in items
            ],
            "effort_weeks": sum(i.effort_weeks for _, i in items),
            "evidence": [
                {**{k: p[k] for k in prd.PackItem.__slots__}, "deleted": bool(p.get("deleted"))}
                for p in pack
            ],
            "issues": list(content.get("issues", []))
            + prd.deleted_evidence(
                [("goal", content.get("goal", "")), ("rationale", content.get("rationale", ""))],
                pack,
            ),
            "model": row.model,
            "prompt_version": (row.prompt_versions or {}).get(CP11.call_id),
            "created_at": row.created_at,
            "decided_at": row.decided_at,
        }
    )


def _live_items(db: Session, ws: uuid.UUID, roadmap_id: uuid.UUID) -> Live:
    out = roadmaps._out(db, ws, roadmaps._roadmap(db, ws, roadmap_id))
    return {item.item_id: (lane, item) for lane, items in out.lanes.items() for item in items}


def milestones(db: Session, ctx: WorkspaceContext, roadmap_id: uuid.UUID) -> MilestonesOut:
    ws = ctx.workspace_id
    live = _live_items(db, ws, roadmap_id)
    m = RoadmapMilestone
    rows = db.execute(
        select(m)
        .where(m.workspace_id == ws, m.roadmap_id == roadmap_id, m.status != "superseded")
        .order_by(m.position, m.created_at, m.id)
    ).scalars()
    jobs = _roadmap_jobs(db, ws, roadmap_id)
    finished = next((s for s in jobs if s not in ACTIVE_JOB and s != "cancelled"), None)
    return MilestonesOut(
        roadmap_id=roadmap_id,
        generating=any(s in ACTIVE_JOB for s in jobs),
        last_run=finished,  # type: ignore[arg-type]
        milestones=[_milestone_out(r, live) for r in rows],
    )


def update(
    db: Session,
    ctx: WorkspaceContext,
    roadmap_id: uuid.UUID,
    milestone_id: uuid.UUID,
    body: MilestoneIn,
) -> MilestoneOut:
    ws = ctx.workspace_id
    roadmap = roadmaps._roadmap(db, ws, roadmap_id, lock=True)
    row = db.execute(
        select(RoadmapMilestone)
        .where(
            RoadmapMilestone.workspace_id == ws,
            RoadmapMilestone.roadmap_id == roadmap_id,
            RoadmapMilestone.id == milestone_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if row is None:
        raise NotFoundError("The milestone was not found.")
    if row.status == "superseded":
        raise ConflictError(
            "A newer suggestion run replaced this milestone.", code="milestone_superseded"
        )
    now = datetime.now(UTC)
    before = row.status
    actions = ["milestone.edited"] if _apply_edits(db, ws, roadmap_id, row, body) else []
    if body.status is not None and body.status != row.status:
        row.status = body.status
        row.decided_by, row.decided_at = ctx.principal.user_id, now
        actions.append(
            {"accepted": "milestone.accepted", "dismissed": "milestone.dismissed"}.get(
                body.status, "milestone.reopened"
            )
        )
    if actions:
        row.updated_at = now
        if "accepted" in {before, row.status}:  # part of the agreed plan (IMP-94)
            roadmap.status = "draft"
        db.flush()
    for action in actions:
        record(
            db,
            action=action,
            workspace_id=ws,
            actor_user_id=ctx.principal.user_id,
            target_type="roadmap_milestone",
            target_id=row.id,
            ip=ctx.principal.ip,
        )
    return _milestone_out(row, _live_items(db, ws, roadmap_id))


def _apply_edits(
    db: Session, ws: uuid.UUID, roadmap_id: uuid.UUID, row: RoadmapMilestone, body: MilestoneIn
) -> bool:
    """Items, title, goal and rationale from an Editor; text is checked again. True if changed."""
    changed = False
    if body.item_ids is not None:
        ids = list(dict.fromkeys(body.item_ids))
        known = {i.id for i in roadmaps._items(db, ws, roadmap_id)}
        if not set(ids) <= known:
            raise ValidationFailedError(
                "Every item must be on this roadmap.", code="unknown_roadmap_item"
            )
        if ids != list(row.item_ids):
            row.item_ids, changed = ids, True
    if body.title is not None and body.title.strip() != row.title:
        row.title, changed = body.title.strip(), True
    content = dict(row.content)
    for key in ("goal", "rationale"):
        value = getattr(body, key)
        if value is not None and value.strip() != content.get(key, ""):
            content[key], changed = value.strip(), True
    if changed:
        codes = [str(p["code"]) for p in row.evidence_pack.get("items", [])]
        content["issues"] = prd.issues_json(
            check_text(content.get("goal", ""), content.get("rationale", ""), codes)
        )
        row.content, row.edited = content, True
    return changed


# ---------------------------------------------------------------- the job
def default_gateway(settings: Settings) -> ModelGateway:
    return OllamaClient(settings, timeout_s=600)


@dataclass(slots=True)
class Prepared:
    group: Group
    title: str  # the fallback title
    fact_lines: list[str]
    allowed: frozenset[str]
    pack: list[prd.PackItem]
    content: str


def run_suggest_milestones(
    ctx: JobContext,
    settings: Settings,
    gateway_factory: Callable[[Settings], ModelGateway] = default_gateway,
) -> str:
    roadmap_id = uuid.UUID(str(ctx.job.payload["roadmap_id"]))
    found = _prepare(ctx, roadmap_id)
    if found is None:
        return "failed"
    prepared, prompt_ids = found
    gateway = gateway_factory(settings)
    try:
        tc = TaskContext(
            gateway, ctx.job.workspace_id, ctx.job.id, settings.ollama_chat_model, prompt_ids
        )
        outs: list[Cp11Out | None] = []
        for p in prepared:
            check = partial(
                check_output,
                codes=frozenset(x.code for x in p.pack),
                allowed=p.allowed,
                texts={x.code: x.text for x in p.pack},
            )
            # With no evidence (items not in the current analysis) nothing could be cited.
            outs.append(run_task(tc, CP11, p.content, Cp11Out, check) if p.pack else None)
    finally:
        gateway.close()
    _save(ctx, roadmap_id, prepared, outs, tc, settings.ollama_chat_model)
    return "succeeded" if all(o is not None for o in outs) else "succeeded_with_errors"


def _records(
    db: Session, ws: uuid.UUID, run_id: uuid.UUID | None, items: Sequence[RoadmapItemOut]
) -> dict[uuid.UUID, frozenset[uuid.UUID]]:
    """Each item's records in the current run, by source (theme or request group) ID."""
    if run_id is None:
        return {}
    out: dict[uuid.UUID, set[uuid.UUID]] = {}
    for membership, column, kind in (
        (ThemeMembership, ThemeMembership.theme_id, "theme"),
        (RequestMembership, RequestMembership.request_id, "request"),
    ):
        ids = [i.source_id for i in items if i.kind == kind and i.in_current_run]
        if not ids:
            continue
        rows = db.execute(
            select(column, membership.record_id).where(
                membership.workspace_id == ws,
                membership.analysis_run_id == run_id,
                column.in_(ids),
            )
        ).all()
        for source_id, record_id in rows:
            out.setdefault(source_id, set()).add(record_id)
    return {k: frozenset(v) for k, v in out.items()}


def _evidence(
    db: Session, ws: uuid.UUID, run_id: uuid.UUID, item: RoadmapItemOut, limit: int
) -> list[Any]:
    if item.kind == "theme":
        tm = ThemeMembership
        return insights._evidence(
            db, ws, run_id, tm, tm.theme_id, item.source_id,
            filters=Filters(), first=[], by_centroid=True, limit=limit,
        )  # fmt: skip
    rm = RequestMembership
    return insights._evidence(
        db, ws, run_id, rm, rm.request_id, item.source_id,
        filters=Filters(), first=[], by_centroid=False, limit=limit,
    )  # fmt: skip


def _prepare(
    ctx: JobContext, roadmap_id: uuid.UUID
) -> tuple[list[Prepared], dict[str, uuid.UUID]] | None:
    ws = ctx.job.workspace_id
    with ctx.step() as (db, _queue):
        try:
            roadmap = roadmaps._roadmap(db, ws, roadmap_id)
        except NotFoundError:
            return None
        live = _live_items(db, ws, roadmap_id)
        ranking = prioritisation.ranking(db, ws)
        current = {(p.kind, p.id): p for p in ranking.items}
        accepted = _accepted_items(db, ws, roadmap_id)
        lanes = {item_id: lane for item_id, (lane, _) in live.items()}
        open_items = [
            i for lane, i in live.values() if lane in LANE_ORDER and i.item_id not in accepted
        ]
        records = _records(db, ws, ranking.run_id, open_items)
        nodes = [
            Node(
                item_id=i.item_id,
                lane=lanes[i.item_id],
                position=i.position,
                title=i.title,
                rank=i.rank,
                effort=i.effort_weeks,
                records=records.get(i.source_id, frozenset()) if i.in_current_run else frozenset(),
                metrics=frozenset(
                    f"{m.metric_name} ({m.dimension})" if m.dimension else m.metric_name
                    for m in getattr(current.get((i.kind, i.source_id)), "metrics", [])
                ),
            )
            for i in open_items
        ]
        deps = db.execute(
            select(RoadmapDependency.item_id, RoadmapDependency.depends_on_item_id).where(
                RoadmapDependency.workspace_id == ws, RoadmapDependency.roadmap_id == roadmap_id
            )
        ).all()
        groups = group(nodes, [(a, b) for a, b in deps], roadmap.capacity_per_lane_weeks)
        product = " - ".join(
            p
            for p in db.execute(
                select(Workspace.product_name, Workspace.product_description).where(
                    Workspace.id == ws
                )
            ).one()
            if p
        )
        prepared: list[Prepared] = []
        for g in groups:
            items = [live[i][1] for i in g.item_ids]
            per_item = max(1, PACK_LIMIT // len(items))
            evidence: list[Any] = []
            sources: dict[str, uuid.UUID] = {}
            for item in items:
                if ranking.run_id is None or not item.in_current_run or len(evidence) >= PACK_LIMIT:
                    continue
                for e in _evidence(db, ws, ranking.run_id, item, per_item):
                    if str(e.record_id) not in sources and len(evidence) < PACK_LIMIT:
                        sources[str(e.record_id)] = item.item_id
                        evidence.append(e)
            pack = prd.pack_items(evidence)
            lines = [
                line
                for item in items
                for line in item_lines(
                    item, current.get((item.kind, item.source_id)), len(ranking.items),
                    ranking.scoring.name,
                )
            ]  # fmt: skip
            fact_lines = facts(g.lane, items, lines, roadmap.capacity_per_lane_weeks)
            codes_by_item = {
                item.item_id: [p.code for p in pack if sources[p.record_id] == item.item_id]
                for item in items
            }
            content = user_content(
                product=product,
                lane=g.lane,
                items=[(i, codes_by_item[i.item_id]) for i in items],
                reasons=g.reasons,
                fact_lines=fact_lines,
                pack=pack,
            )
            allowed = allowed_numbers([*fact_lines, *(r["text"] for r in g.reasons)])
            prepared.append(
                Prepared(
                    g, fallback_title(g.lane, [i.title for i in items]), fact_lines,
                    frozenset(allowed), pack, content,
                )
            )  # fmt: skip
        return prepared, register_prompts(db, CP11)


def _save(  # noqa: PLR0917 - the job's results in one transaction
    ctx: JobContext,
    roadmap_id: uuid.UUID,
    prepared: Sequence[Prepared],
    outs: Sequence[Cp11Out | None],
    tc: TaskContext,
    model: str,
) -> None:
    ws = ctx.job.workspace_id
    with ctx.step() as (db, _queue):
        flush_calls(db, tc)
        now = datetime.now(UTC)
        m = RoadmapMilestone
        for row in db.execute(
            select(m).where(
                m.workspace_id == ws, m.roadmap_id == roadmap_id, m.status == "suggested"
            )
        ).scalars():
            row.status, row.updated_at = "superseded", now
        for position, (p, out) in enumerate(zip(prepared, outs, strict=True)):
            if out is None:
                logger.warning(
                    "milestone text broke the rules after retries", extra={"lane": p.group.lane}
                )
            goal = cited_lines(out.goal) if out else ""
            rationale = cited_lines(out.rationale) if out else ""
            codes = [x.code for x in p.pack]
            db.add(
                RoadmapMilestone(
                    workspace_id=ws,
                    roadmap_id=roadmap_id,
                    job_id=ctx.job.id,
                    position=position,
                    lane=p.group.lane,
                    item_ids=p.group.item_ids,
                    title=out.title.strip() if out else p.title,
                    content={
                        "goal": goal,
                        "rationale": rationale,
                        "written": out is not None,
                        "reasons": p.group.reasons,
                        "facts": p.fact_lines,
                        "issues": prd.issues_json(check_text(goal, rationale, codes)),
                    },
                    evidence_pack={"items": [asdict(x) for x in p.pack]},
                    prompt_versions={CP11.call_id: CP11.version},
                    model=model if out else None,
                )
            )
