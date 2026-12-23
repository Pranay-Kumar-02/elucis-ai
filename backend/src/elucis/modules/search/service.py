"""Global search (IMP-88, proposed): records, themes, request groups and PRDs of one workspace.

Deterministic and model-free, so it answers in milliseconds and works while the model server
is down:

* **Names.** Each theme (name, then description), request group (title, then its asks) and
  PRD (title, then the item it was written from) of the current analysis is scored word by
  word: a query word matches a word of the text exactly, as its start (3+ letters), or as a
  near spelling (``difflib`` ratio 0.8 or more, 4+ letters, same first letter, as IMP-81).
  Every query word must match; near spellings mark the hit ``close``.
* **Records.** Masked text only (``processed_text``), analysable records only, as everywhere
  evidence is shown. A query word of 4+ letters that is not a word of this workspace's
  feedback is read as its nearest word that is (same rule), so "pasword" finds "password";
  the corrected words are returned so the page can say what it searched for. Every word
  must appear (``ILIKE``, escaped). Measured 43 ms at 10,000 records under RLS (F-06).

RLS scopes every query to the session's workspace; the workspace never comes from input.
The search words are never logged (the access log keeps the path only).
"""

from __future__ import annotations

import difflib
import re
import time
import uuid
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any, Literal

from sqlalchemy import and_, func, select, text
from sqlalchemy.orm import Session

from elucis.ai.prompts import ISSUE_CATEGORIES
from elucis.db.models import (
    AggregatedRequest,
    FeedbackRecord,
    RecordClassification,
    RequestMembership,
    Theme,
    ThemeMembership,
)
from elucis.modules.documents import service as documents
from elucis.modules.identity.context import WorkspaceContext
from elucis.modules.insights import service as insights
from elucis.modules.insights.stats import PAIN_POINT_SHARE
from elucis.modules.search.schemas import (
    Match,
    NameHit,
    RecordHit,
    SearchOut,
    ThemeRef,
    Where,
)

WORD = re.compile(r"[a-z0-9]+")
NEAR = 0.8
NEAR_LETTERS = 4
PREFIX_LETTERS = 3
NAME_HITS = 5
SNIPPET_BEFORE, SNIPPET_AFTER = 70, 130
_STOP_WORDS = """
a an and are as at be by for from how i in is it of on or our the to was we what when where
which who why with
"""
STOP = frozenset(_STOP_WORDS.split())
VOCABULARY_TTL = 600.0  # seconds; new imports change the words a little
VOCABULARY_SIZE = 20_000
_Key = tuple[uuid.UUID, uuid.UUID | None, int]  # workspace, run, records (a deletion changes it)
_vocabularies: OrderedDict[_Key, tuple[float, frozenset[str]]] = OrderedDict()
_CACHE_SIZE = 64
_VOCABULARY = text(
    """
    SELECT w FROM feedback_records fr,
         regexp_split_to_table(lower(fr.processed_text), '[^a-z0-9]+') AS w
    WHERE fr.workspace_id = :ws AND fr.analysable AND length(w) >= :letters
    GROUP BY w ORDER BY count(*) DESC LIMIT :size
    """
)


def words(value: str) -> list[str]:
    return WORD.findall(value.lower())


def query_words(query: str) -> list[str]:
    """The query's words without filler words (unless nothing else is left), in order."""
    found = list(dict.fromkeys(words(query)))
    kept = [w for w in found if w not in STOP]
    return kept or found


def _near(a: str, b: str) -> bool:
    return (
        len(a) >= NEAR_LETTERS
        and a[0] == b[0]
        and difflib.SequenceMatcher(None, a, b).ratio() >= NEAR
    )


def _word_match(word: str, candidates: list[str]) -> Match | None:
    if word in candidates:
        return "exact"
    if len(word) >= PREFIX_LETTERS and any(c.startswith(word) for c in candidates):
        return "exact"
    if any(_near(word, c) for c in candidates):
        return "close"
    return None


def match_text(qwords: list[str], name: str, details: str = "") -> tuple[Match, Where] | None:
    """How every query word matches ``name`` (or, failing that, ``details``); None when one
    word matches neither."""
    if not qwords:
        return None
    places: tuple[tuple[Where, str], ...] = (("name", name), ("details", f"{name} {details}"))
    for where, value in places:
        candidates = words(value)
        found = [_word_match(w, candidates) for w in qwords]
        if all(found):
            return ("close" if "close" in found else "exact"), where
        if not details:
            break
    return None


def _ranked(hits: list[tuple[NameHit, int]]) -> list[NameHit]:
    order = {("exact", "name"): 0, ("close", "name"): 1, ("exact", "details"): 2}
    hits.sort(key=lambda h: (order.get((h[0].match, h[0].matched_in), 3), h[1], h[0].title))
    return [h for h, _ in hits[:NAME_HITS]]


def vocabulary(db: Session, ws: uuid.UUID, run_id: uuid.UUID | None) -> frozenset[str]:
    """The workspace's most frequent feedback words of 4+ letters, cached for a while. The key
    holds the record count, so words of a deleted record are not kept (IMP-89)."""
    records = db.execute(
        select(func.count()).select_from(FeedbackRecord).where(FeedbackRecord.workspace_id == ws)
    ).scalar_one()
    key = (ws, run_id, int(records))
    now = time.monotonic()
    cached = _vocabularies.get(key)
    if cached and now - cached[0] < VOCABULARY_TTL:
        _vocabularies.move_to_end(key)
        return cached[1]
    found = frozenset(
        db.execute(
            _VOCABULARY, {"ws": ws, "letters": NEAR_LETTERS, "size": VOCABULARY_SIZE}
        ).scalars()
    )
    _vocabularies[key] = (now, found)
    while len(_vocabularies) > _CACHE_SIZE:
        _vocabularies.popitem(last=False)
    return found


def forget(ws: uuid.UUID) -> None:
    """Drop a workspace's cached words (after a deletion in this process)."""
    for key in [k for k in _vocabularies if k[0] == ws]:
        del _vocabularies[key]


def correct(qwords: list[str], vocab: frozenset[str]) -> tuple[list[str], bool]:
    """Each word of 4+ letters missing from the feedback read as its nearest feedback word."""
    out, changed = [], False
    for word in qwords:
        if len(word) < NEAR_LETTERS or word in vocab:
            out.append(word)
            continue
        pool = [v for v in vocab if v[0] == word[0] and abs(len(v) - len(word)) <= 2]
        best = difflib.get_close_matches(word, pool, n=1, cutoff=NEAR)
        if best:
            out.append(best[0])
            changed = True
        else:
            out.append(word)
    return out, changed


def snippet(value: str, terms: list[str]) -> str:
    lower = value.lower()
    starts = [i for i in (lower.find(t) for t in terms) if i >= 0]
    at = min(starts) if starts else 0
    start = max(0, at - SNIPPET_BEFORE)
    end = min(len(value), at + SNIPPET_AFTER)
    if start > 0:
        space = value.find(" ", start)
        start = space + 1 if 0 <= space < at else start
    if end < len(value):
        space = value.rfind(" ", at, end)
        end = space if space > at else end
    return ("…" if start > 0 else "") + value[start:end].strip() + ("…" if end < len(value) else "")


@dataclass(frozen=True, slots=True)
class _Group:
    id: uuid.UUID
    name: str
    details: str
    records: int
    pain_point: bool


def _groups(
    db: Session, ws: uuid.UUID, run_id: uuid.UUID, kind: Literal["theme", "request"]
) -> list[_Group]:
    """The run's themes or request groups with the Insights record count (classified records
    only) and pain-point rule, aggregated in SQL: the full statistics of every group are not
    needed to search names."""
    membership: Any = ThemeMembership if kind == "theme" else RequestMembership
    column = membership.theme_id if kind == "theme" else membership.request_id
    rc = RecordClassification
    issue = rc.category.in_(ISSUE_CATEGORIES)
    counts = db.execute(
        select(
            column,
            func.count(),
            func.count().filter(issue),
            func.count().filter(rc.sentiment == "negative"),
        )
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
        .group_by(column)
    ).all()
    if not counts:
        return []
    ids = [c[0] for c in counts]
    if kind == "theme":
        names = {
            t.id: (t.name, t.description or "")
            for t in db.execute(
                select(Theme.id, Theme.name, Theme.description).where(
                    Theme.workspace_id == ws, Theme.id.in_(ids)
                )
            ).all()
        }
    else:
        ar, rm = AggregatedRequest, RequestMembership
        asks: dict[uuid.UUID, str] = dict(
            db.execute(
                select(rm.request_id, func.string_agg(func.distinct(rm.canonical_ask), " "))
                .where(
                    rm.workspace_id == ws,
                    rm.analysis_run_id == run_id,
                    rm.low_confidence.is_(False),
                )
                .group_by(rm.request_id)
            ).all()
        )
        names = {
            g.id: (g.title, asks.get(g.id) or "")
            for g in db.execute(
                select(ar.id, ar.title).where(ar.workspace_id == ws, ar.id.in_(ids))
            ).all()
        }
    out = []
    for gid, n, issues, negative in counts:
        if gid in names:
            pain = bool(n) and max(issues, negative) / n >= PAIN_POINT_SHARE
            out.append(_Group(gid, names[gid][0], names[gid][1], int(n), pain))
    return out


@dataclass(frozen=True, slots=True)
class _Found:
    hits: list[RecordHit]
    total: int


def _like(word: str) -> str:
    return "%" + word.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def _records(
    db: Session, ws: uuid.UUID, run_id: uuid.UUID | None, terms: list[str], limit: int
) -> _Found:
    fr = FeedbackRecord
    where = [fr.workspace_id == ws, fr.analysable.is_(True), fr.processed_text.is_not(None)]
    where += [fr.processed_text.ilike(_like(t), escape="\\") for t in terms]
    total = int(db.execute(select(func.count()).select_from(fr).where(*where)).scalar_one())
    if not total:
        return _Found([], 0)
    query = select(fr.id, fr.processed_text, fr.source_type, fr.occurred_at).where(*where)
    rows = db.execute(
        query.order_by(fr.occurred_at.desc().nulls_last(), fr.created_at.desc(), fr.id).limit(limit)
    ).all()
    themes: dict[uuid.UUID, ThemeRef] = {}
    if run_id is not None and rows:
        tm = ThemeMembership
        for record_id, theme_id, name in db.execute(
            select(tm.record_id, Theme.id, Theme.name)
            .join(Theme, and_(Theme.workspace_id == tm.workspace_id, Theme.id == tm.theme_id))
            .where(
                tm.workspace_id == ws,
                tm.analysis_run_id == run_id,
                tm.record_id.in_([r.id for r in rows]),
            )
        ).all():
            themes[record_id] = ThemeRef(id=theme_id, name=name)
    hits = [
        RecordHit(
            id=r.id,
            snippet=snippet(r.processed_text or "", terms),
            source_type=r.source_type,
            occurred_at=r.occurred_at,
            theme=themes.get(r.id),
        )
        for r in rows
    ]
    return _Found(hits, total)


def search(db: Session, ctx: WorkspaceContext, query: str, limit: int) -> SearchOut:
    ws = ctx.workspace_id
    qwords = query_words(query)
    run = insights._run(db, ws, None)
    run_id = run.id if run else None

    themes: list[tuple[NameHit, int]] = []
    requests: list[tuple[NameHit, int]] = []
    if run is not None:
        kinds: tuple[tuple[Literal["theme", "request"], list[tuple[NameHit, int]]], ...] = (
            ("theme", themes),
            ("request", requests),
        )
        for kind, into in kinds:
            for g in _groups(db, ws, run.id, kind):
                found = match_text(qwords, g.name, g.details)
                if found:
                    hit = NameHit(
                        id=g.id,
                        title=g.name,
                        match=found[0],
                        matched_in=found[1],
                        records=g.records,
                        pain_point=g.pain_point if kind == "theme" else None,
                    )
                    into.append((hit, -g.records))
    prds: list[tuple[NameHit, int]] = []
    for i, d in enumerate(documents.list_documents(db, ctx)):
        found = match_text(qwords, d.title, d.source_title)
        if found:
            hit = NameHit(
                id=d.id,
                title=d.title,
                match=found[0],
                matched_in=found[1],
                status=d.status,
            )
            prds.append((hit, i))

    terms, changed = correct(qwords, vocabulary(db, ws, run_id))
    found_records = _records(db, ws, run_id, terms, limit) if terms else _Found([], 0)
    return SearchOut(
        query=query,
        corrected=" ".join(terms) if changed else None,
        run_id=run_id,
        themes=_ranked(themes),
        requests=_ranked(requests),
        prds=_ranked(prds),
        records=found_records.hits,
        records_total=found_records.total,
    )
