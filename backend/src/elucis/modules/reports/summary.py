"""Executive summary and product strategy report (FR-DSH-03, AC-DSH-02; CP-08; IMP-76, proposed).

The report is a dated record of one moment. Its figures and tables come from the database (a
``snapshot``: top pain points and trends, feedback against usage, top priorities with the
workspace's framework, the newest roadmap and its accepted milestones). CP-08 writes short
statements around them. Every statement cites records of the evidence pack (masked text),
and every number it writes must be among the facts, which are worded from the snapshot.

Call chain::

    snapshot(db, ws)            -> dict; the figures, read once
    fact_lines(snap)            -> the only numbers the model may write
    evidence(db, ws, ranking)   -> list[PackItem]; masked records of the top items (E1..E8)
    user_content(...)           -> the CP-08 input
    check_output(out, ...)      -> raises OutputRuleError (run_task retries with the reason)
    sections(out)               -> narrative sections, Markdown with [E3] markers
    to_markdown(...)            -> the export, figures and narrative together
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Iterable, Mapping, Sequence
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from elucis.ai.prompts import Cp08Out, Cp11Claim, render_records
from elucis.db.models import RequestMembership, Roadmap, RoadmapMilestone, ThemeMembership
from elucis.modules.analysis.tasks import OutputRuleError
from elucis.modules.analytics import links
from elucis.modules.documents import prd
from elucis.modules.insights import service as insights
from elucis.modules.insights.stats import Filters
from elucis.modules.prioritisation.schemas import PrioritiesOut, PriorityOut
from elucis.modules.roadmap import service as roadmaps

TOP_PAIN = 5
TOP_REQUESTS = 3
TOP_PRIORITIES = 8
EVIDENCE_ITEMS = 4  # the top priority items whose records make the pack
PER_ITEM = 2
QUOTE_CHARS = 300  # the pack, facts and reply fit the 4,096-token context (D04 §3.1)
TREND = {"up": "rising", "down": "falling", "flat": "steady", "undated": "unknown (no dates)"}
LANE = {"now": "Now", "next": "Next", "later": "Later"}
KIND = {"theme": "pain point", "request": "request"}
SECTIONS = (
    ("summary", "Summary"),
    ("pain_points", "Top pain points and trends"),
    ("feedback_usage", "Feedback and usage"),
    ("priorities", "Top priorities"),
    ("roadmap", "Roadmap and milestones"),
    ("risks", "Risks"),
    ("open_questions", "Open questions"),
)
CITED = frozenset(k for k, _ in SECTIONS) - {"open_questions"}
# Words that claim a direction: refused when no pain point has a dated trend (AIR-16).
TREND_WORDS = re.compile(
    r"\b(trending|rising|falling|growing|increasing|decreasing|declining|surging|on the rise)\b",
    re.IGNORECASE,
)
# The direction each word claims; "trending" names none, so a linked metric never allows it.
WORD_DIRECTION = {
    **dict.fromkeys(("rising", "growing", "increasing", "surging", "on the rise"), "up"),
    **dict.fromkeys(("falling", "decreasing", "declining"), "down"),
}


# ---------------------------------------------------------------- snapshot
def _usage(db: Session, ws: uuid.UUID, items: list[PriorityOut]) -> dict[str, Any]:
    found = links.conflicts(db, ws, items)
    linked = [
        {
            "title": i.title,
            "rank": i.rank,
            "metric": f"{m.metric_name} ({m.dimension})" if m.dimension else m.metric_name,
            "direction": m.direction,
            "change": m.change,
            "conflict": m.conflict,
        }
        for i in items
        for m in i.metrics
    ]
    return {
        "behaviour_data": found.behaviour_data,
        "message": found.message,
        "linked": linked,
        "conflicts": [
            {"title": c.title, "rank": c.rank, "demand": c.demand, "conflict": c.metric.conflict}
            for c in found.items
        ],
    }


def _roadmap(db: Session, ws: uuid.UUID) -> dict[str, Any] | None:
    roadmap = db.execute(
        select(Roadmap)
        .where(Roadmap.workspace_id == ws)
        .order_by(Roadmap.created_at.desc(), Roadmap.id)
        .limit(1)
    ).scalar_one_or_none()
    if roadmap is None:
        return None
    out = roadmaps._out(db, ws, roadmap)
    titles = {i.item_id: i.title for items in out.lanes.values() for i in items}
    efforts = {i.item_id: i.effort_weeks for items in out.lanes.values() for i in items}
    m = RoadmapMilestone
    accepted = db.execute(
        select(m)
        .where(m.workspace_id == ws, m.roadmap_id == roadmap.id, m.status == "accepted")
        .order_by(m.position, m.created_at)
    ).scalars()
    return {
        "name": out.name,
        "capacity": out.capacity_per_lane_weeks,
        "lanes": {lane: [i.title for i in out.lanes[lane]] for lane in LANE},  # type: ignore[index]
        "lane_weeks": {lane: out.lane_weeks[lane] for lane in LANE},  # type: ignore[index]
        "milestones": [
            {
                "title": row.title,
                "lane": row.lane,
                "items": [titles[i] for i in row.item_ids if i in titles],
                "effort": sum(efforts[i] for i in row.item_ids if i in efforts),
            }
            for row in accepted
        ],
    }


def snapshot(db: Session, ws: uuid.UUID, ranking: PrioritiesOut) -> dict[str, Any]:
    items = ranking.items
    themes = [i for i in items if i.kind == "theme"][:TOP_PAIN]
    requests = [i for i in items if i.kind == "request"][:TOP_REQUESTS]
    return {
        "generated_at": datetime.now(UTC).isoformat(),
        "run_finished_at": ranking.run_finished_at.isoformat() if ranking.run_finished_at else None,
        "framework": ranking.scoring.name,
        "item_count": len(items),
        "pain_points": [
            {"rank": i.rank, "title": i.title, "records": i.record_count, "trend": i.trend}
            for i in themes
        ],
        "requests": [
            {"rank": i.rank, "title": i.title, "records": i.record_count} for i in requests
        ],
        "priorities": [
            {
                "rank": i.rank,
                "kind": i.kind,
                "title": i.title,
                "score": i.score,
                "effort": i.effort.value,
                "records": i.record_count,
            }
            for i in items[:TOP_PRIORITIES]
        ],
        "usage": _usage(db, ws, items),
        "roadmap": _roadmap(db, ws),
    }


def _weeks(n: float) -> str:
    return f"{n:g} person-week{'s' if n != 1 else ''}"


def _records(n: int) -> str:
    return f"{n:,} record{'s' if n != 1 else ''}"


def fact_lines(snap: dict[str, Any]) -> list[str]:
    """The figures worded once; the model may write no other number (AIR-16, AC-DSH-02)."""
    lines = [f"Priority items ranked: {snap['item_count']} by {snap['framework']}"]
    for p in snap["pain_points"]:
        trend = "" if p["trend"] == "undated" else f", trend {TREND[p['trend']]}"
        lines.append(
            f"Pain point “{p['title']}”: rank {p['rank']}, {_records(p['records'])}{trend}"
        )
    if any(p["trend"] == "undated" for p in snap["pain_points"]):
        lines.append("Pain points without dated records have no trend")
    for r in snap["requests"]:
        lines.append(f"Feature request “{r['title']}”: rank {r['rank']}, {_records(r['records'])}")
    for p in snap["priorities"]:
        lines.append(
            f"Priority rank {p['rank']}: “{p['title']}”, {snap['framework']} score "
            f"{p['score']:g}, effort {_weeks(p['effort'])}"
        )
    usage = snap["usage"]
    if not usage["behaviour_data"]:
        lines.append("Usage data: none imported, so feedback cannot be compared with usage")
    elif not usage["linked"]:
        lines.append("Usage data: imported, but no priority item is linked to a metric")
    for u in usage["linked"]:
        change = f" ({u['change']:+.0%})" if u["change"] is not None else ""
        lines.append(
            f"“{u['title']}” is linked to the metric {u['metric']}, which is "
            f"{links_direction(u['direction'])}{change}"
        )
    for c in usage["conflicts"]:
        lines.append(f"Conflict on “{c['title']}”: {c['conflict']}")
    return lines + _roadmap_lines(snap["roadmap"])


def _roadmap_lines(road: dict[str, Any] | None) -> list[str]:
    lines: list[str] = []
    if road is None:
        lines.append("Roadmap: none proposed yet")
    else:
        for lane, name in LANE.items():
            titles = road["lanes"][lane]
            listed = "; ".join(f"“{t}”" for t in titles) or "nothing"
            lines.append(
                f"Roadmap {name}: {listed} ({_weeks(road['lane_weeks'][lane])}, capacity "
                f"{_weeks(road['capacity'])})"
                if lane != "later"
                else f"Roadmap {name}: {listed}"
            )
        if not road["milestones"]:
            lines.append("Milestones: none accepted yet")
        for m in road["milestones"]:
            lines.append(
                f"Accepted milestone “{m['title']}” in {LANE[m['lane']]}: "
                f"{len(m['items'])} items, {_weeks(m['effort'])}"
            )
    return lines


def links_direction(direction: str) -> str:
    return {"up": "rising", "down": "falling", "flat": "steady"}.get(
        direction, "without enough values for a direction"
    )


# ---------------------------------------------------------------- evidence and rules
def evidence(db: Session, ws: uuid.UUID, ranking: PrioritiesOut) -> tuple[list[prd.PackItem], str]:
    """Masked records of the top priority items, two each, cut to fit the context, and a line
    saying which item each record is about."""
    if ranking.run_id is None:
        return [], ""
    records: list[Any] = []
    seen: set[str] = set()
    for item in ranking.items[:EVIDENCE_ITEMS]:
        if item.kind == "theme":
            tm = ThemeMembership
            found = insights._evidence(
                db, ws, ranking.run_id, tm, tm.theme_id, item.id,
                filters=Filters(), first=[], by_centroid=True, limit=PER_ITEM,
            )  # fmt: skip
        else:
            rm = RequestMembership
            found = insights._evidence(
                db, ws, ranking.run_id, rm, rm.request_id, item.id,
                filters=Filters(), first=[], by_centroid=False, limit=PER_ITEM,
            )  # fmt: skip
        for r in found:
            if str(r.record_id) not in seen:
                seen.add(str(r.record_id))
                records.append((item.title, r))
    pack = [
        prd.PackItem(
            code=f"E{n}",
            record_id=str(r.record_id),
            text=r.text if len(r.text) <= QUOTE_CHARS else r.text[: QUOTE_CHARS - 1] + "…",
            source_type=r.source_type,
            occurred_at=r.occurred_at.isoformat() if r.occurred_at else None,
        )
        for n, (_title, r) in enumerate(records, start=1)
    ]
    about: dict[str, list[str]] = {}
    for p, (title, _r) in zip(pack, records, strict=True):
        about.setdefault(title, []).append(p.code)
    return pack, "; ".join(f"{', '.join(codes)} are about “{t}”" for t, codes in about.items())


def user_content(
    *, product: str, fact_lines: Sequence[str], pack: Sequence[prd.PackItem], about: str
) -> str:
    return "\n".join(
        [
            f"Product: {product or 'not described'}",
            "Write the narrative of this workspace's executive summary.",
            "Facts:",
            *(f"- {line}" for line in fact_lines),
            f"Customer feedback records (masked; use their ids as evidence). {about}",
            render_records([(p.code, p.text) for p in pack]),
        ]
    )


def has_usage(snap: dict[str, Any]) -> bool:
    """Whether any priority item is linked to a usage metric; otherwise the Feedback and usage
    section shows the database's message and the model's text for it is dropped."""
    return bool(snap["usage"]["linked"])


def has_trend(snap: dict[str, Any]) -> bool:
    """Whether the facts state a feedback direction: a dated pain-point trend, or a conflict
    whose demand is rising (a request group can rise while the workspace has no themes)."""
    return any(p["trend"] in {"up", "down"} for p in snap["pain_points"]) or any(
        "rising" in c["demand"] for c in snap["usage"]["conflicts"]
    )


def _metric_words(name: str) -> str:
    return " ".join(re.sub(r"[_\-]+", " ", name).lower().split())


def metric_directions(snap: dict[str, Any]) -> dict[str, str]:
    """Linked metrics that rise or fall, by name in plain words (``active_users`` → ``active
    users``). Their direction is a fact even when the feedback records are undated."""
    return {
        _metric_words(u["metric"].split(" (")[0]): u["direction"]
        for u in snap["usage"]["linked"]
        if u["direction"] in {"up", "down"}
    }


def _unsupported_direction(text: str, moving: Mapping[str, str]) -> bool:
    """Whether a direction word in ``text`` is not about a named linked metric moving that way."""
    plain = _metric_words(text)
    named = {d for name, d in moving.items() if re.search(rf"\b{re.escape(name)}\b", plain)}
    return any(
        WORD_DIRECTION.get(m.group(1).lower()) not in named for m in TREND_WORDS.finditer(text)
    )


def check_output(
    out: Cp08Out,
    *,
    codes: frozenset[str],
    allowed: frozenset[str],
    usage: bool = True,
    trend: bool = True,
    moving: Mapping[str, str] | None = None,
) -> None:
    problems: list[str] = []
    keys = CITED if usage else CITED - {"feedback_usage"}
    for key in sorted(keys):
        claims: list[Cp11Claim] = getattr(out, key)
        for n, claim in enumerate(claims, start=1):
            unknown = [e for e in claim.evidence if e not in codes]
            if unknown:
                problems.append(f"{key} item {n} cites ids that were not given: {unknown}")
            if not [e for e in claim.evidence if e in codes]:
                problems.append(
                    f"{key} item {n} cites no record; name the items it is about and cite "
                    "their records"
                )
    texts = [c.text for key in keys for c in getattr(out, key)] + list(out.open_questions)
    if not trend:
        worded = [t for t in texts if _unsupported_direction(t, moving or {})]
        if worded:
            quoted = "; ".join(f"“{t}”" for t in worded)
            problems.append(
                f"Facts give no trend (the records are undated), so rewrite without words such "
                f"as growing, rising or falling, except for a linked metric's own direction: "
                f"{quoted}"
            )
    invented = sorted(set().union(*(prd._numbers(t) for t in texts)) - allowed)
    if invented:
        problems.append(f"numbers not among the facts: {invented}; use the facts or no numbers")
    if problems:
        raise OutputRuleError("; ".join(problems))


def allowed_numbers(lines: Iterable[str]) -> frozenset[str]:
    return frozenset(set().union(*(prd._numbers(line) for line in lines)))


def sections(out: Cp08Out, *, usage: bool = True) -> list[dict[str, str]]:
    def cited(claims: Sequence[Cp11Claim]) -> str:
        return "\n".join(
            f"- {c.text.strip()} " + " ".join(f"[{e}]" for e in dict.fromkeys(c.evidence))
            for c in claims
        )

    body = {key: cited(getattr(out, key)) for key in CITED}
    if not usage:
        body["feedback_usage"] = ""
    body["open_questions"] = "\n".join(f"- {q.strip()}" for q in out.open_questions)
    return [{"key": key, "title": title, "markdown": body[key]} for key, title in SECTIONS]


def check_sections(items: Sequence[dict[str, str]], codes: Iterable[str]) -> list[prd.Issue]:
    """Markers naming no pack record, and cited-section statements citing none."""
    known = set(codes)
    issues: list[prd.Issue] = []
    for section in items:
        key, text = section["key"], section["markdown"]
        for code in dict.fromkeys(prd.MARKER.findall(text)):
            if code not in known:
                issues.append(
                    prd.Issue(key, "unknown_citation", f"[{code}] names no evidence record")
                )
        if key not in CITED:
            continue
        for line in text.splitlines():
            statement = line.strip().lstrip("-*").strip()
            if statement and not any(c in known for c in prd.MARKER.findall(statement)):
                short = statement if len(statement) <= 80 else statement[:79] + "…"
                issues.append(prd.Issue(key, "uncited_statement", f"No evidence cited: “{short}”"))
    return issues


# ---------------------------------------------------------------- export
def tables(snap: dict[str, Any]) -> dict[str, list[str]]:
    """The figures of each section as Markdown, from the snapshot."""
    fw = snap["framework"]
    out: dict[str, list[str]] = {key: [] for key, _ in SECTIONS}
    if snap["pain_points"]:
        out["pain_points"] = [
            "| Rank | Pain point | Records | Trend |",
            "|---|---|---|---|",
            *(
                f"| {p['rank']} | {p['title']} | {p['records']:,} | {TREND[p['trend']]} |"
                for p in snap["pain_points"]
            ),
        ]
    usage = snap["usage"]
    if usage["linked"]:
        out["feedback_usage"] = [
            "| Item | Metric | Direction | Conflict |",
            "|---|---|---|---|",
            *(
                f"| {u['title']} | {u['metric']} | {links_direction(u['direction'])}"
                + (f" ({u['change']:+.0%})" if u["change"] is not None else "")
                + f" | {u['conflict'] or 'none'} |"
                for u in usage["linked"]
            ),
        ]
    else:
        out["feedback_usage"] = [
            usage["message"]
            or "No usage data has been imported, so feedback is not compared with usage."
        ]
    if snap["priorities"]:
        out["priorities"] = [
            f"| Rank | Item | {fw} score | Effort | Records |",
            "|---|---|---|---|---|",
            *(
                f"| {p['rank']} | {p['title']} ({KIND[p['kind']]})"
                f" | {p['score']:g} | {_weeks(p['effort'])} | {p['records']:,} |"
                for p in snap["priorities"]
            ),
        ]
    road = snap["roadmap"]
    if road is None:
        out["roadmap"] = ["No roadmap has been proposed yet."]
    else:
        out["roadmap"] = [
            f"- **{name}** ({_weeks(road['lane_weeks'][lane])}): "
            + ("; ".join(road["lanes"][lane]) or "nothing")
            for lane, name in LANE.items()
        ]
        out["roadmap"] += [
            f"- Milestone **{m['title']}** ({LANE[m['lane']]}, {_weeks(m['effort'])}): "
            + "; ".join(m["items"])
            for m in road["milestones"]
        ] or ["- No milestone accepted yet."]
    return out


def to_markdown(
    title: str,
    snap: dict[str, Any],
    narrative: Sequence[dict[str, str]],
    pack: Sequence[dict[str, Any]],
    issues: Sequence[dict[str, str]],
) -> str:
    generated = datetime.fromisoformat(snap["generated_at"]).strftime("%d %b %Y %H:%M UTC")
    lines = [
        f"# {title}",
        "",
        f"> Generated {generated} by a local model from this workspace's data. Figures come "
        "from the database; each statement cites the customer records listed under Evidence.",
        "",
    ]
    figures = tables(snap)
    for section in narrative:
        lines += [f"## {next(t for k, t in SECTIONS if k == section['key'])}", ""]
        if figures.get(section["key"]):
            lines += [*figures[section["key"]], ""]
        if section["markdown"].strip():
            lines += [section["markdown"], ""]
    if issues:
        lines += ["## Citation flags", "", *(f"- {i['detail']}" for i in issues), ""]
    lines += ["## Evidence", ""]
    for p in pack:
        when = f", {p['occurred_at'][:10]}" if p.get("occurred_at") else ""
        lines.append(
            f"- **{p['code']}** ({p['source_type']}{when}, record {p['record_id']}): “{p['text']}”"
        )
    return "\n".join(lines).rstrip() + "\n"
