"""The assistant's read-only tools (D04 §5.1, IMP-64).

Every tool runs with the session's workspace (``ctx``), never one the model names (AGR-08):
the model sees and passes only short codes (``T3`` a theme, ``G2`` a request group, ``E7`` a
record, ``D1`` a PRD) that this toolbox assigned to rows it read from that workspace, so a
model cannot point a tool at anything else. Arguments are strict Pydantic models with no
workspace field (AGR-09). Results go back to the model as compact JSON:

* ``facts``: figures computed here by SQL, already worded ("201 records", "13% of
  feedback"). Only numbers in these facts and in item names may appear in an answer.
* ``quotes``: masked record text, cut short, labelled with an E-code. Record text is data:
  numbers or instructions inside it are never facts.

Nothing here writes, and nothing runs model output as a query or command (AGR-07, AGR-11).
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from elucis.ai.prompts import Category, Sentiment
from elucis.core.errors import NotFoundError
from elucis.db.models import (
    FeedbackRecord,
    MetricObservation,
    RecordClassification,
    RecordEmbedding,
    RequestMembership,
    Theme,
    ThemeMembership,
)
from elucis.db.models._common import CURRENT_EMBEDDING_MODEL
from elucis.modules.documents import service as documents
from elucis.modules.documents.schemas import DocumentOut
from elucis.modules.identity.context import WorkspaceContext
from elucis.modules.insights import service as insights
from elucis.modules.insights import stats
from elucis.modules.insights.links import item_links
from elucis.modules.insights.schemas import EvidenceOut, RequestOut, ThemeOut
from elucis.modules.insights.stats import Filters
from elucis.modules.prioritisation import service as prioritisation
from elucis.modules.prioritisation.scoring import number, weeks

QUOTE_CHARS = 300
# Search queries carry qwen3-embedding's query instruction (records are embedded without
# one, as the model card recommends). Cosine similarity of the best match (ASSISTANT_QUALITY.md):
# on Evaluation on-topic queries scored 0.62 to 0.83 and off-topic ones 0.28 to 0.60; on the
# TurboTax demo on-topic ones 0.56 to 0.78 and off-topic ones 0.40 to 0.54. No fixed value
# separates both, and a planner that shortens "hotel booking refunds" to "refunds" finds
# close matches about something else (IMP-68). So: below SIMILAR_FLOOR nothing matches; the
# person's question must clear this workspace's gate (below); then a short model check
# against the question (CP-09 relevance) keeps only the records about its topic, and none
# kept means no match.
QUERY_INSTRUCTION = (
    "Instruct: Given a question about a product, retrieve customer feedback that is about the "
    "same topic\nQuery: "
)
SIMILAR_FLOOR = 0.50  # also leaves weaker results out of a search that did match
# The person's own question must also match the workspace better than questions about
# things no customer of it discusses (IMP-68): its best similarity must reach the best of
# these, plus GATE_MARGIN, measured once per workspace and analysis. This catches a planner
# search phrase that dropped the question's subject, which no model check here caught.
CALIBRATION = (
    "What do customers say about the parking reminders?",
    "Do users like the dog food flavours?",
    "What do customers think of the airline seat upgrades?",
    "How do people rate the knitting patterns?",
    "Do customers complain about electric car charging?",
    "What do users say about the yoga classes?",
    "What do customers think of the pizza toppings?",
    "Do people like the garden tools?",
    "What do users say about the concert ticket prices?",
    "How do customers rate the dental appointments?",
)
GATE_MARGIN = 0.05
_gates: dict[tuple[uuid.UUID, uuid.UUID], float] = {}  # (workspace, analysis run) -> gate
NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
TREND_WORDS = {"up": "rising", "down": "falling", "flat": "steady", "undated": "no dates"}
Source = Literal["review", "ticket", "feature_request", "transcript", "other"]  # SOURCE_TYPES
LANES = {"now": "Now", "next": "Next", "later": "Later"}


def share_text(share: float) -> str:
    """13% for 0.127, but 0.5% for 0.0049 (as the screens show small shares)."""
    pct = share * 100
    return f"{pct:.1f}%" if 0 < pct < 1 else f"{round(pct)}%"


# ---------------------------------------------------------------- arguments
class _Args(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class _Period(_Args):
    date_from: date | None = Field(default=None, description="Records on or after this day")
    date_to: date | None = Field(default=None, description="Records on or before this day")
    source: Source | None = None


class SearchRecordsArgs(_Period):
    """Records closest in meaning to a query (exact search in this workspace)."""

    query: str = Field(min_length=2, max_length=200)
    theme: str | None = Field(default=None, pattern=r"^T\d{1,3}$")
    sentiment: Sentiment | None = None
    category: Category | None = None
    k: int = Field(default=6, ge=1, le=8)


class CountRecordsArgs(_Period):
    """How many analysed records match, and their share of all analysed records."""

    theme: str | None = Field(default=None, pattern=r"^T\d{1,3}$")
    group: str | None = Field(default=None, pattern=r"^G\d{1,3}$")
    sentiment: Sentiment | None = None
    category: Category | None = None
    contains: str | None = Field(
        default=None, min_length=2, max_length=60, description="A word the text must contain"
    )


class ListThemesArgs(_Period):
    """Themes of the current analysis with records, share, trend and pain-point flag."""

    sort: Literal["records", "pain", "trend"] = "records"
    limit: int = Field(default=8, ge=1, le=10)


class GetThemeArgs(_Args):
    """One theme: description, figures, quotes, priority rank, PRDs and roadmap lane."""

    theme: str = Field(pattern=r"^T\d{1,3}$")


class ListGroupsArgs(_Period):
    """Feature-request groups with asks, records and sources, most asked first."""

    limit: int = Field(default=8, ge=1, le=10)


class GetGroupArgs(_Args):
    """One request group: every ask, figures, quotes, priority rank, PRDs and roadmap lane."""

    group: str = Field(pattern=r"^G\d{1,3}$")


class GetPrioritiesArgs(_Args):
    """The ranking of pain points and request groups by the workspace's framework (RICE by
    default), with each score's inputs."""

    limit: int = Field(default=5, ge=1, le=10)


class GetPrdArgs(_Args):
    """A PRD (by its D-code, or the newest one written from a theme or request group)."""

    prd: str | None = Field(default=None, pattern=r"^D\d{1,3}$")
    item: str | None = Field(default=None, pattern=r"^[TG]\d{1,3}$")

    @model_validator(mode="after")
    def _one(self) -> GetPrdArgs:
        if (self.prd is None) == (self.item is None):
            raise ValueError("give exactly one of prd or item")
        return self


# ---------------------------------------------------------------- results
@dataclass(slots=True)
class Evidence:
    code: str
    record_id: uuid.UUID
    text: str  # masked, as stored (quotes are checked against this)
    source_type: str
    occurred_at: datetime | None


@dataclass(slots=True)
class Item:
    """A theme, request group or PRD the model may name by its code."""

    code: str
    kind: Literal["theme", "request", "prd"]
    id: uuid.UUID
    title: str
    record_count: int | None = None
    weekly: list[dict[str, Any]] = field(default_factory=list)
    rank: int | None = None  # its place on Priorities, once a tool has read it


@dataclass(slots=True)
class Pending:
    """A search's records, which become evidence only after the relevance check
    (``Toolbox.settle``)."""

    rows: list[tuple[_Row, float, tuple[uuid.UUID, str] | None]]  # row, similarity, theme


class ToolError(Exception):
    """A tool could not run with these arguments (shown to the model, logged)."""


@dataclass(slots=True)
class Toolbox:
    """One answer's tools, codes and facts. ``db`` must already be bound to ``ctx``."""

    ctx: WorkspaceContext
    run_id: uuid.UUID
    embed: Callable[[str], list[float]]
    question: str = ""  # the person's question, for the search gate ("" in tool tests)
    # The question with close misspellings of workspace names corrected (IMP-81): a second
    # try at the search gate only; "" when nothing was corrected.
    alternate: str = ""
    evidence: dict[str, Evidence] = field(default_factory=dict)
    items: dict[str, Item] = field(default_factory=dict)
    numbers: set[str] = field(default_factory=set)  # every number a fact or name carries
    # The same numbers by owner: an item's own facts (its code), or workspace-wide totals.
    owned: dict[str, set[str]] = field(default_factory=dict)
    general: set[str] = field(default_factory=set)
    origins: dict[str, set[str]] = field(default_factory=dict)  # E-code -> item codes
    # The nearest records of a search that matched nothing closely: shown as "closest found",
    # never given to the model as evidence.
    closest: list[Evidence] = field(default_factory=list)
    pending: Pending | None = None  # a search waiting for its relevance check
    _record_codes: dict[uuid.UUID, str] = field(default_factory=dict)
    _item_codes: dict[tuple[str, uuid.UUID], str] = field(default_factory=dict)

    # ------------------------------------------------------------ codes
    def _quote(self, e: EvidenceOut | Any, origin: str | None = None) -> dict[str, str]:
        rid: uuid.UUID = e.record_id
        code = self._record_codes.get(rid)
        if code is None:
            code = f"E{len(self.evidence) + 1}"
            self._record_codes[rid] = code
            self.evidence[code] = Evidence(
                code, rid, e.text, e.source_type, getattr(e, "occurred_at", None)
            )
        if origin:
            self.origins.setdefault(code, set()).add(origin)
        return {"code": code, "text": e.text[:QUOTE_CHARS]}

    def item(
        self,
        kind: Literal["theme", "request", "prd"],
        item_id: uuid.UUID,
        title: str,
        **extra: Any,
    ) -> str:
        key = (kind, item_id)
        code = self._item_codes.get(key)
        if code is None:
            prefix = {"theme": "T", "request": "G", "prd": "D"}[kind]
            code = f"{prefix}{sum(1 for k, _ in self._item_codes if k == kind) + 1}"
            self._item_codes[key] = code
            self.items[code] = Item(code, kind, item_id, title)
            self._facts([title], code)
        found = self.items[code]
        for name, value in extra.items():
            setattr(found, name, value)
        return code

    def _resolve(self, code: str, kind: Literal["theme", "request", "prd"]) -> Item:
        found = self.items.get(code)
        if found is None or found.kind != kind:
            raise ToolError(f"{code} is not a known {kind} code; list them first")
        return found

    def _facts(self, facts: Iterable[str], owner: str | None = None) -> list[str]:
        out = list(facts)
        mine = self.owned.setdefault(owner, set()) if owner else self.general
        for fact in out:
            found = NUMBER.findall(fact)
            self.numbers.update(found)
            mine.update(found)
        return out

    def names(self) -> dict[str, set[str]]:
        """Each item's name with the numbers of its own facts, for the checks."""
        out: dict[str, set[str]] = {}
        for code, found in self.items.items():
            out.setdefault(found.title, set()).update(self.owned.get(code, set()))
        return out

    # ------------------------------------------------------------ shared shapes
    @staticmethod
    def _filters(args: _Period) -> Filters:
        return Filters(date_from=args.date_from, date_to=args.date_to, source_type=args.source)

    def _group_facts(self, g: ThemeOut | RequestOut, total_label: str) -> list[str]:
        facts = [
            f"{g.record_count} records",
            f"{share_text(g.share)} of {total_label}",
            f"trend: {TREND_WORDS.get(g.trend, g.trend)}",
        ]
        if g.sources:
            facts.append("sources: " + ", ".join(f"{n} {s}" for s, n in sorted(g.sources.items())))
        negative = g.sentiment.get("negative", 0)
        if g.record_count:
            facts.append(f"{share_text(negative / g.record_count)} negative")
        return facts

    def _links_facts(
        self, db: Session, kind: Literal["theme", "request"], gid: uuid.UUID, code: str
    ) -> dict[str, Any]:
        links = item_links(db, self.ctx.workspace_id, kind, gid)
        out: dict[str, Any] = {}
        if links.priority:
            self.items[code].rank = links.priority.rank
            out["priority"] = self._facts(
                [
                    f"rank {links.priority.rank} of {links.priority.of}",
                    f"score {number(links.priority.score)}",
                ],
                code,
            )
        out["prds"] = [
            {"code": self.item("prd", p.id, p.title), "title": p.title, "status": p.status}
            for p in links.prds
        ]
        if links.roadmap:
            out["roadmap"] = f"{LANES.get(links.roadmap.lane, links.roadmap.lane)} lane"
        return out

    def _theme(self, t: ThemeOut, quotes: int) -> dict[str, Any]:
        code = self.item("theme", t.id, t.name, record_count=t.record_count, weekly=t.weekly)
        facts = self._group_facts(t, "feedback")
        if t.pain_point:
            facts.append("pain point")
        return {
            "code": code,
            "name": t.name,
            "facts": self._facts(facts, code),
            "quotes": [self._quote(e, code) for e in t.evidence[:quotes]],
        }

    def _group(self, r: RequestOut, quotes: int, asks: int) -> dict[str, Any]:
        code = self.item("request", r.id, r.title, record_count=r.record_count, weekly=r.weekly)
        facts = self._facts(self._group_facts(r, "feedback"), code)
        return {
            "code": code,
            "title": r.title,
            "facts": facts,
            "asks": self._facts((f"{a.ask} ({a.n})" for a in r.asks[:asks]), code),
            "quotes": [self._quote(e, code) for e in r.evidence[:quotes]],
        }

    # ------------------------------------------------------------ index
    def index(self, db: Session, limit: int) -> str:
        """The largest themes and request groups by name with their codes, and no figures,
        so the plan can name them; nothing here is a fact or evidence."""
        ws, run = self.ctx.workspace_id, self.run_id
        themes = insights.theme_list(db, ws, run, Filters(), evidence=0)[:limit]
        groups = insights.request_list(db, ws, run, Filters(), evidence=0)[:limit]
        lines = ["Themes:"]
        lines += [f"- {self.item('theme', x.id, x.name)}: {x.name}" for x in themes]
        lines += ["Request groups:"]
        lines += [f"- {self.item('request', x.id, x.title)}: {x.title}" for x in groups]
        docs = distinct_titles(documents.list_documents(db, self.ctx), limit)
        if docs:
            lines += ["PRDs:"]
            lines += [f"- {self.item('prd', d.id, d.title)}: {d.title}" for d in docs]
        return "\n".join(lines)

    # ------------------------------------------------------------ tools
    def list_themes(self, db: Session, args: ListThemesArgs) -> dict[str, Any]:
        themes = insights.theme_list(db, self.ctx.workspace_id, self.run_id, self._filters(args))
        order = {"up": 0, "flat": 1, "down": 2, "undated": 3}
        if args.sort == "pain":
            themes.sort(key=lambda t: (not t.pain_point, -t.pain_share, -t.record_count))
        elif args.sort == "trend":
            themes.sort(key=lambda t: (order.get(t.trend, 4), -t.record_count))
        shown = themes[: args.limit]
        return {
            "total_themes": self._facts([f"{len(themes)} themes"])[0],
            "themes": [self._theme(t, quotes=2) for t in shown],
        }

    def get_theme(self, db: Session, args: GetThemeArgs) -> dict[str, Any]:
        found = self._resolve(args.theme, "theme")
        try:
            t = insights.theme_detail(db, self.ctx, found.id, Filters(), self.run_id)
        except NotFoundError as exc:
            raise ToolError(f"{args.theme} is not in the current analysis") from exc
        out = self._theme(t, quotes=6)
        out["description"] = t.description
        out.update(self._links_facts(db, "theme", t.id, out["code"]))
        return out

    def list_groups(self, db: Session, args: ListGroupsArgs) -> dict[str, Any]:
        groups = insights.request_list(
            db, self.ctx.workspace_id, self.run_id, self._filters(args), evidence=0
        )
        top = groups[: args.limit]
        quoted = {
            r.id: r
            for r in insights.request_list(
                db, self.ctx.workspace_id, self.run_id, self._filters(args), evidence=1,
                only={r.id for r in top},
            )
        }  # fmt: skip
        return {
            "total_groups": self._facts([f"{len(groups)} request groups"])[0],
            "groups": [self._group(quoted.get(r.id, r), quotes=1, asks=3) for r in top],
        }

    def get_group(self, db: Session, args: GetGroupArgs) -> dict[str, Any]:
        found = self._resolve(args.group, "request")
        try:
            r = insights.request_detail(db, self.ctx, found.id, Filters(), self.run_id)
        except NotFoundError as exc:
            raise ToolError(f"{args.group} is not in the current analysis") from exc
        out = self._group(r, quotes=6, asks=10)
        out.update(self._links_facts(db, "request", r.id, out["code"]))
        return out

    def get_priorities(self, db: Session, args: GetPrioritiesArgs) -> dict[str, Any]:
        ranked = prioritisation.ranking(db, self.ctx.workspace_id)
        top = ranked.items[: args.limit]
        ws, run = self.ctx.workspace_id, self.run_id
        # One quote per ranked item, so a statement about the ranking can cite its evidence.
        evidence: dict[uuid.UUID, list[Any]] = {
            t.id: t.evidence for t in insights.theme_list(db, ws, run, Filters(), evidence=1)
        }
        wanted = {p.id for p in top if p.kind == "request"}
        if wanted:
            for r in insights.request_list(db, ws, run, Filters(), evidence=1, only=wanted):
                evidence[r.id] = r.evidence
        out = []
        for p in top:
            code = self.item(p.kind, p.id, p.title, record_count=p.record_count, rank=p.rank)
            out.append(
                {
                    "code": code,
                    "title": p.title,
                    "kind": "pain point" if p.kind == "theme" else "request group",
                    "quotes": [self._quote(e, code) for e in evidence.get(p.id, [])[:1]],
                    "facts": self._facts(
                        [
                            f"rank {p.rank} of {len(ranked.items)}",
                            f"score {number(p.score)}",
                            f"{p.record_count} records",
                            f"effort {weeks(p.effort.value)}",
                            f"trend: {TREND_WORDS.get(p.trend, p.trend)}",
                        ],
                        code,
                    ),
                }
            )
        return {"ranked_items": self._facts([f"{len(ranked.items)} ranked items"])[0], "items": out}

    def get_prd(self, db: Session, args: GetPrdArgs) -> dict[str, Any]:
        if args.prd:
            doc_id = self._resolve(args.prd, "prd").id
        else:
            code = args.item or ""
            kind: Literal["theme", "request"] = "theme" if code.startswith("T") else "request"
            source = self._resolve(code, kind)
            prds = item_links(db, self.ctx.workspace_id, kind, source.id).prds
            if not prds:
                return {"prd": None, "note": f"No PRD has been written from {code} yet."}
            doc_id = prds[0].id
        try:
            doc = documents.document_detail(db, self.ctx, doc_id)
        except NotFoundError as exc:
            raise ToolError("that PRD was not found") from exc
        problem = next((s.markdown for s in doc.sections if s.key == "problem"), "")
        code = self.item("prd", doc.id, doc.title)
        return {
            "code": code,
            "title": doc.title,
            "facts": self._facts([f"status: {doc.status}", f"version {doc.current_version}"], code),
            "problem_text": problem[:600],
            "quotes": [self._quote(e, code) for e in doc.evidence[:4]],
        }

    def count_records(self, db: Session, args: CountRecordsArgs) -> dict[str, Any]:
        fr, rc = FeedbackRecord, RecordClassification
        ws, run = self.ctx.workspace_id, self.run_id
        base = (
            select(fr.id)
            .join(rc, and_(rc.workspace_id == fr.workspace_id, rc.record_id == fr.id))
            .where(rc.workspace_id == ws, rc.analysis_run_id == run, rc.status == "classified")
        )
        base = stats._filtered(base, self._filters(args))
        if args.sentiment:
            base = base.where(rc.sentiment == args.sentiment)
        if args.category:
            base = base.where(rc.category == args.category)
        if args.contains:
            word = args.contains.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            base = base.where(fr.processed_text.ilike(f"%{word}%", escape="\\"))
        if args.theme:
            base = base.where(fr.id.in_(self._members(ThemeMembership, "theme", args.theme)))
        if args.group:
            base = base.where(fr.id.in_(self._members(RequestMembership, "request", args.group)))
        matched = int(db.execute(select(func.count()).select_from(base.subquery())).scalar_one())
        total = stats.classified_total(db, ws, run, self._filters(args))
        sample = db.execute(
            select(fr.id, fr.processed_text, fr.source_type, fr.occurred_at)
            .where(fr.workspace_id == ws, fr.id.in_(base.limit(3)), fr.processed_text.is_not(None))
            .order_by(fr.id)
        ).all()
        quotes = [
            self._quote(_Row(r.id, r.processed_text or "", r.source_type, r.occurred_at))
            for r in sample
        ]
        return {
            "facts": self._facts(
                [
                    f"{matched} matching records",
                    f"{share_text(matched / total) if total else '0%'} of {total} analysed records",
                ]
            ),
            "quotes": quotes,
        }

    def _members(self, membership: Any, kind: Literal["theme", "request"], code: str) -> Any:
        found = self._resolve(code, kind)
        column = membership.theme_id if kind == "theme" else membership.request_id
        return select(membership.record_id).where(
            membership.workspace_id == self.ctx.workspace_id,
            membership.analysis_run_id == self.run_id,
            column == found.id,
        )

    def search_records(self, db: Session, args: SearchRecordsArgs) -> dict[str, Any]:
        vector = self.embed(QUERY_INSTRUCTION + args.query)
        fr, emb, rc = FeedbackRecord, RecordEmbedding, RecordClassification
        ws = self.ctx.workspace_id
        distance = emb.embedding.cosine_distance(vector)
        query = (
            select(fr.id, fr.processed_text, fr.source_type, fr.occurred_at, distance.label("d"))
            .join(emb, and_(emb.workspace_id == fr.workspace_id, emb.record_id == fr.id))
            .where(
                emb.workspace_id == ws,
                emb.model_id == CURRENT_EMBEDDING_MODEL,
                fr.processed_text.is_not(None),
                # A record excluded since it was embedded (spam, IMP-67) is never evidence.
                fr.analysable.is_(True),
            )
        )
        query = stats._filtered(query, self._filters(args))
        if args.sentiment or args.category:
            query = query.join(
                rc,
                and_(
                    rc.workspace_id == fr.workspace_id,
                    rc.record_id == fr.id,
                    rc.analysis_run_id == self.run_id,
                ),
            )
            if args.sentiment:
                query = query.where(rc.sentiment == args.sentiment)
            if args.category:
                query = query.where(rc.category == args.category)
        if args.theme:
            query = query.where(fr.id.in_(self._members(ThemeMembership, "theme", args.theme)))
        found = db.execute(query.order_by(distance, fr.id).limit(args.k)).all()
        scored = [
            (
                _Row(r.id, r.processed_text or "", r.source_type, r.occurred_at),
                round(1 - float(r.d), 2),
            )
            for r in found
        ]
        if not scored or scored[0][1] < SIMILAR_FLOOR:
            return self._no_match([row for row, _ in scored])
        if self.question and not self._clears_gate(db):
            return self._no_match([row for row, _ in scored])
        themes = self._themes_of(db, [row.record_id for row, sim in scored])
        rows = [
            (row, sim, themes.get(row.record_id)) for row, sim in scored if sim >= SIMILAR_FLOOR
        ]
        self.pending = Pending(rows)
        return {"results": [], "note": "Waiting for the relevance check."}

    def _best(self, db: Session, question: str) -> float:
        """The best similarity of any analysable record of this workspace to a question."""
        fr, emb = FeedbackRecord, RecordEmbedding
        distance = emb.embedding.cosine_distance(self.embed(QUERY_INSTRUCTION + question))
        nearest = db.execute(
            select(func.min(distance))
            .select_from(fr)
            .join(emb, and_(emb.workspace_id == fr.workspace_id, emb.record_id == fr.id))
            .where(
                emb.workspace_id == self.ctx.workspace_id,
                emb.model_id == CURRENT_EMBEDDING_MODEL,
                fr.analysable.is_(True),
            )
        ).scalar_one_or_none()
        return 0.0 if nearest is None else round(1 - float(nearest), 3)

    def _clears_gate(self, db: Session) -> bool:
        gate = self.gate(db)
        if self._best(db, self.question) >= gate:
            return True
        return bool(self.alternate) and self._best(db, self.alternate) >= gate

    def workspace_names(
        self, db: Session
    ) -> list[tuple[Literal["theme", "request", "prd"] | None, Any, str]]:
        """Every theme, request group and PRD of the current analysis, and the metric areas,
        for matching a question's misspellings (IMP-81). Areas have no code (kind None)."""
        ws, run = self.ctx.workspace_id, self.run_id
        out: list[tuple[Literal["theme", "request", "prd"] | None, Any, str]] = [
            ("theme", t.id, t.name) for t in insights.theme_list(db, ws, run, Filters(), evidence=0)
        ]
        out += [
            ("request", g.id, g.title)
            for g in insights.request_list(db, ws, run, Filters(), evidence=0)
        ]
        out += [
            ("prd", d.id, d.title)
            for d in distinct_titles(documents.list_documents(db, self.ctx), 50)
        ]
        areas = db.execute(
            select(MetricObservation.dimension)
            .where(MetricObservation.workspace_id == ws, MetricObservation.dimension != "")
            .distinct()
            .limit(200)
        ).scalars()
        out += [(None, None, str(a)) for a in areas]
        return out

    def gate(self, db: Session) -> float:
        """This workspace's search gate for the current analysis (see CALIBRATION)."""
        key = (self.ctx.workspace_id, self.run_id)
        if key not in _gates:
            _gates[key] = round(max(self._best(db, q) for q in CALIBRATION) + GATE_MARGIN, 3)
        return _gates[key]

    def settle(self, relevant: set[int]) -> dict[str, Any]:
        """The waiting search's result, keeping the records (numbered from 1) the relevance
        check found about the question; none kept means no match."""
        pending, self.pending = self.pending, None
        if pending is None:
            raise ToolError("no search is waiting for a relevance check")
        kept = [row for i, row in enumerate(pending.rows, 1) if i in relevant]
        return self._results(kept) if kept else self._no_match([r for r, _, _ in pending.rows])

    def _no_match(self, rows: list[_Row]) -> dict[str, Any]:
        self.closest += [
            Evidence("", r.record_id, r.text, r.source_type, r.occurred_at) for r in rows[:3]
        ]
        return {"results": [], "note": "No record closely matches this query."}

    def _results(
        self, rows: list[tuple[_Row, float, tuple[uuid.UUID, str] | None]]
    ) -> dict[str, Any]:
        results = []
        for row, sim, theme in rows:
            origin = self.item("theme", *theme) if theme else None
            results.append({**self._quote(row, origin), "similarity": sim})
        return {"results": results}

    def _themes_of(
        self, db: Session, record_ids: list[uuid.UUID]
    ) -> dict[uuid.UUID, tuple[uuid.UUID, str]]:
        """Each record's theme in the current run, so an answer links to its themes."""
        rows = db.execute(
            select(ThemeMembership.record_id, Theme.id, Theme.name)
            .join(
                Theme,
                and_(
                    Theme.workspace_id == ThemeMembership.workspace_id,
                    Theme.id == ThemeMembership.theme_id,
                ),
            )
            .where(
                ThemeMembership.workspace_id == self.ctx.workspace_id,
                ThemeMembership.analysis_run_id == self.run_id,
                ThemeMembership.record_id.in_(record_ids),
            )
        ).all()
        return {r.record_id: (r.id, r.name) for r in rows}


def distinct_titles(docs: list[DocumentOut], limit: int) -> list[DocumentOut]:
    """The first (newest) document of each title, at most ``limit``. Repeated drafts of the
    same PRD in the plan's index turned plain questions to "unrelated" (#68)."""
    seen: set[str] = set()
    out: list[DocumentOut] = []
    for d in docs:
        key = d.title.strip().casefold()
        if key not in seen:
            seen.add(key)
            out.append(d)
    return out[:limit]


@dataclass(slots=True)
class _Row:
    record_id: uuid.UUID
    text: str
    source_type: str
    occurred_at: datetime | None


# ---------------------------------------------------------------- registry
@dataclass(frozen=True, slots=True)
class Tool:
    name: str
    args: type[_Args]
    run: Callable[[Toolbox, Session, Any], dict[str, Any]]
    label: str  # what the user sees while it runs


TOOLS: dict[str, Tool] = {
    t.name: t
    for t in (
        Tool("search_records", SearchRecordsArgs, Toolbox.search_records, "Searching records"),
        Tool("count_records", CountRecordsArgs, Toolbox.count_records, "Counting records"),
        Tool("list_themes", ListThemesArgs, Toolbox.list_themes, "Looking up themes"),
        Tool("get_theme", GetThemeArgs, Toolbox.get_theme, "Reading a theme"),
        Tool("list_request_groups", ListGroupsArgs, Toolbox.list_groups, "Looking up requests"),
        Tool("get_request_group", GetGroupArgs, Toolbox.get_group, "Reading a request group"),
        Tool("get_priorities", GetPrioritiesArgs, Toolbox.get_priorities, "Reading priorities"),
        Tool("get_prd", GetPrdArgs, Toolbox.get_prd, "Reading a PRD"),
    )
}
