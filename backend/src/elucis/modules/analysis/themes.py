"""Steps ``cluster`` and ``name`` (SVC-11, SVC-10 step 7, CP-03): themes and pain points.

``cluster``: the vectors of every classified record in the run -> PCA to at most 50
components (``random_state=42``) -> HDBSCAN (``min_cluster_size = max(5, n / 200)``,
``eom``). Runs below 200 records use smaller groups and keep praise apart (IMP-95). Each
cluster becomes a theme of this run; HDBSCAN's noise is the "Unassigned" group (FR-THM-07).
Same input, same themes (AIR-04).

``name``: CP-03 names each theme from its 5 most central and 3 boundary records (masked)
and must cite record IDs it was given. When the call fails, the theme stays "Unnamed theme
<n>" and the dashboard shows its most central records as evidence instead.

Simplified for milestone 2 (IMP-33): every run makes new themes (no identity matching across
runs, no overrides, no second pass for small themes); themes of earlier runs are archived
when a run is activated.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Any

import numpy as np
from sklearn.cluster import HDBSCAN
from sklearn.decomposition import PCA
from sqlalchemy import and_, delete, func, select, update

from elucis.ai.prompts import CP03, ISSUE_CATEGORIES, Cp03Out, render_records
from elucis.db.models import (
    FeedbackRecord,
    RecordClassification,
    RecordEmbedding,
    Theme,
    ThemeMembership,
    ThemeRunStats,
)
from elucis.db.models._common import CURRENT_EMBEDDING_MODEL
from elucis.modules.analysis.context import RunContext
from elucis.modules.analysis.progress import StepClock
from elucis.modules.analysis.tasks import (
    OutputRuleError,
    TaskContext,
    flush_calls,
    register_prompts,
    run_task,
)
from elucis.modules.insights.stats import theme_stats
from elucis.workers.runtime import JobContext

PCA_COMPONENTS = 50
MIN_RECORDS = 10  # below this, clustering is not meaningful: everything stays unassigned
CENTRAL, BOUNDARY = 5, 3
UNNAMED = "Unnamed theme"
_DIGIT = re.compile(r"\d")
_WORDS = re.compile(r"[a-z']+")

# ---------------------------------------------------------------- segments (IMP-44 proposed)
# Words that make a name read as a problem, or as praise (matched on word starts).
CONCERN_CUES = (
    "problem", "issue", "bug", "crash", "fail", "error", "broke", "slow", "freez", "expensive",
    "cost", "price", "pricey", "hard", "difficult", "confus", "frustrat", "annoy", "poor", "bad",
    "cannot", "can't", "unable", "lack", "missing", "too", "complain", "glitch", "lag", "stuck",
    "worse", "worst", "terrible", "hate", "disappoint", "scam", "waste",
)  # fmt: skip
PRAISE_CUES = (
    "love", "great", "fun", "enjoy", "easy", "praise", "excellent", "amazing", "awesome", "best",
    "addict", "relax", "favo", "helpful", "nice", "good", "fast", "quick", "smooth", "happy",
    "recommend",
)  # fmt: skip
MAJORITY = 0.5


def segment_of(category: str | None, sentiment: str | None) -> str | None:
    """CP-02 segment for theme clustering: ``concern`` (an issue or negative), ``positive``
    (praise or positive), ``other``; ``None`` for feature requests (request grouping)."""
    if category == "feature_request":
        return None
    if category in ISSUE_CATEGORIES or sentiment == "negative":
        return "concern"
    if category == "praise" or sentiment == "positive":
        return "positive"
    return "other"


def _has_cue(text: str, cues: tuple[str, ...]) -> bool:
    return any(word.startswith(cue) for word in _WORDS.findall(text.casefold()) for cue in cues)


def majority_rule(categories: dict[str, int], sentiment: dict[str, int]) -> Any:
    """A CP-03 check: a theme whose records are mostly praise may not be named as a problem,
    and one that is mostly problems may not be named as praise. Mixed themes are free."""
    n = max(sum(categories.values()), sum(sentiment.values()), 1)
    concern = max(
        sum(v for k, v in categories.items() if k in ISSUE_CATEGORIES),
        sentiment.get("negative", 0),
    )
    positive = max(categories.get("praise", 0), sentiment.get("positive", 0))
    mostly_positive = positive / n >= MAJORITY and concern / n < MAJORITY
    mostly_concern = concern / n >= MAJORITY and positive / n < MAJORITY

    def check(out: Cp03Out) -> None:
        if mostly_positive and _has_cue(out.name, CONCERN_CUES):
            raise OutputRuleError(
                f"most records in this theme are positive ({positive} of {n}); the name must"
                " say what customers like, not a problem"
            )
        if mostly_concern and _has_cue(out.name, PRAISE_CUES):
            raise OutputRuleError(
                f"most records in this theme report problems ({concern} of {n}); the name must"
                " say what goes wrong, not praise it"
            )

    return check


def _mix_line(categories: dict[str, int], sentiment: dict[str, int]) -> str:
    def fmt(counts: dict[str, int]) -> str:
        ranked = sorted(counts.items(), key=lambda kv: -kv[1])
        return ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in ranked)

    return (
        f"Theme statistics ({sum(categories.values())} records). Types: {fmt(categories)}."
        f" Sentiment: {fmt(sentiment)}. Name what most of these records say."
    )


def min_cluster_size(n: int) -> int:
    return max(5, n // 200)


@dataclass(frozen=True, slots=True)
class ThemeParams:
    """Clustering settings (D03 SVC-11, ADR-09). The defaults are the production settings;
    the EXP-06 sweep (``modules/evaluation/sweep.py``) varies them on labelled data.

    * ``pca_components``: PCA before HDBSCAN (None = no reduction);
    * ``min_cluster_size``: None = ``max(5, n / 200)``;
    * ``selection``: HDBSCAN ``eom`` or ``leaf``; ``min_samples``: None = HDBSCAN's default;
    * ``second_pass``: D03's second HDBSCAN pass on the leftovers with ``min_cluster_size=3``
      (results are "small" themes);
    * ``assign_threshold``: **proposed, not in D03** (IMP-40): a leftover joins the nearest
      theme when its cosine similarity to that theme's centroid is at least this value.
    """

    pca_components: int | None = PCA_COMPONENTS
    min_cluster_size: int | None = None
    selection: str = "eom"
    min_samples: int | None = None
    second_pass: bool = False
    assign_threshold: float | None = None
    allow_single_cluster: bool = False  # IMP-44: a CP-02 segment may be one topic

    def label(self) -> str:
        return (
            f"pca={self.pca_components or 'none'} mcs={self.min_cluster_size or 'n/200'} "
            f"{self.selection} ms={self.min_samples or 'default'} "
            f"pass2={'on' if self.second_pass else 'off'} assign={self.assign_threshold or 'off'}"
        )


# With only a few records per topic, the production settings blend the topics into one theme
# (IMP-95). Measured on labelled samples of 40 to 199 records; larger runs are unchanged.
SMALL_RUN = 200
SMALL_PARAMS = ThemeParams(min_cluster_size=3, min_samples=2)


@dataclass(frozen=True, slots=True)
class Clusters:
    labels: np.ndarray  # -1 = unassigned
    strengths: np.ndarray  # HDBSCAN membership strength, or the cosine for assigned records
    small: frozenset[int]  # labels found by the second pass


def _hdbscan(points: np.ndarray, size: int, params: ThemeParams) -> tuple[np.ndarray, np.ndarray]:
    model = HDBSCAN(
        min_cluster_size=size,
        min_samples=params.min_samples,
        cluster_selection_method=params.selection,
        allow_single_cluster=params.allow_single_cluster,
        copy=True,
    )
    labels = model.fit_predict(points)
    return labels, model.probabilities_


def cluster_with(vectors: np.ndarray, params: ThemeParams) -> Clusters:
    """Labels for L2-normalised vectors under ``params`` (deterministic for the same input)."""
    n = len(vectors)
    if n < MIN_RECORDS:
        return Clusters(np.full(n, -1), np.zeros(n), frozenset())
    points = vectors
    if params.pca_components:
        components = min(params.pca_components, n - 1, vectors.shape[1])
        points = PCA(n_components=components, random_state=42).fit_transform(vectors)
    labels, strengths = _hdbscan(points, params.min_cluster_size or min_cluster_size(n), params)
    labels, strengths = labels.copy(), strengths.copy()
    small: set[int] = set()
    if params.second_pass:
        rest = np.flatnonzero(labels == -1)
        if len(rest) >= 2 * 3:
            sub_labels, sub_strengths = _hdbscan(points[rest], 3, params)
            offset = int(labels.max()) + 1
            for i, label, strength in zip(rest, sub_labels, sub_strengths, strict=True):
                if label >= 0:
                    labels[i] = offset + int(label)
                    strengths[i] = strength
                    small.add(offset + int(label))
    if params.assign_threshold is not None and (labels >= 0).any():
        found = sorted({int(x) for x in labels if x >= 0})
        centroids = np.array([_unit_array(vectors[labels == c].mean(axis=0)) for c in found])
        rest = np.flatnonzero(labels == -1)
        if len(rest):
            similarity = vectors[rest] @ centroids.T  # cosine: everything is L2-normalised
            best = similarity.argmax(axis=1)
            for i, b, sim in zip(rest, best, similarity[np.arange(len(rest)), best], strict=True):
                if sim >= params.assign_threshold:
                    labels[i] = found[int(b)]
                    strengths[i] = float(sim)
    return Clusters(labels, strengths, frozenset(small))


def cluster_vectors(vectors: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Production clustering: labels (-1 = noise) and membership strengths."""
    result = cluster_with(vectors, ThemeParams())
    return result.labels, result.strengths


def cluster_run(
    vectors: np.ndarray, categories: Sequence[str | None]
) -> tuple[np.ndarray, np.ndarray]:
    """The themes of one run: from ``SMALL_RUN`` records on, production clustering; below it,
    praise apart from everything else and the smaller groups of ``SMALL_PARAMS`` (IMP-95)."""
    if len(vectors) >= SMALL_RUN:
        return cluster_vectors(vectors)
    praise = np.array([c == "praise" for c in categories])
    return _cluster_apart(vectors, [np.flatnonzero(~praise), np.flatnonzero(praise)], SMALL_PARAMS)


def _cluster_apart(
    vectors: np.ndarray, groups: Sequence[np.ndarray], params: ThemeParams
) -> tuple[np.ndarray, np.ndarray]:
    """Cluster each group of records on its own; a record in no group stays unassigned (-1).
    A group about one thing has no parts to find, so it becomes one theme."""
    labels = np.full(len(vectors), -1)
    strengths = np.zeros(len(vectors))
    offset = 0
    for idx in groups:
        if len(idx) == 0:
            continue
        found_in = cluster_with(vectors[idx], params)
        if not (found_in.labels >= 0).any():
            found_in = cluster_with(vectors[idx], replace(params, allow_single_cluster=True))
        found = found_in.labels >= 0
        labels[idx[found]] = found_in.labels[found] + offset
        strengths[idx] = found_in.strengths
        if found.any():
            offset = int(labels.max()) + 1
    return labels, strengths


def _unit_array(v: np.ndarray) -> np.ndarray:
    norm = float(np.linalg.norm(v))
    return v / norm if norm else v


def _unit(v: np.ndarray) -> list[float]:
    norm = float(np.linalg.norm(v))
    unit = v / norm if norm else v
    return [float(x) for x in unit]


# ---------------------------------------------------------------- cluster
def cluster_step(ctx: JobContext, run: RunContext) -> None:
    ws, run_id = ctx.job.workspace_id, run.run_id
    rc, emb = RecordClassification, RecordEmbedding
    with ctx.step() as (db, queue):
        # Idempotent: a retried step replaces this run's themes.
        db.execute(
            delete(ThemeRunStats).where(
                ThemeRunStats.workspace_id == ws, ThemeRunStats.analysis_run_id == run_id
            )
        )
        db.execute(
            delete(ThemeMembership).where(
                ThemeMembership.workspace_id == ws, ThemeMembership.analysis_run_id == run_id
            )
        )
        db.execute(delete(Theme).where(Theme.workspace_id == ws, Theme.first_run_id == run_id))
        rows = db.execute(
            select(rc.record_id, emb.embedding, rc.category, rc.sentiment)
            .join(
                emb,
                and_(
                    emb.workspace_id == rc.workspace_id,
                    emb.record_id == rc.record_id,
                    emb.model_id == CURRENT_EMBEDDING_MODEL,
                ),
            )
            .where(rc.workspace_id == ws, rc.analysis_run_id == run_id, rc.status == "classified")
            .order_by(rc.record_id)  # a fixed order, so the same records give the same themes
        ).all()
        if rows:
            ids = [r.record_id for r in rows]
            vectors = np.array([np.asarray(r.embedding, dtype=float) for r in rows])
            if run.segment_themes:
                labels, strengths = _cluster_by_segment(vectors, rows)
            else:
                labels, strengths = cluster_run(vectors, [r.category for r in rows])
            # Theme numbers follow cluster size, largest first.
            order = sorted(
                {int(x) for x in labels if x >= 0}, key=lambda c: (-int((labels == c).sum()), c)
            )
            for number, label in enumerate(order, start=1):
                members = np.flatnonzero(labels == label)
                theme_id = uuid.uuid4()
                db.add(
                    Theme(
                        id=theme_id,
                        workspace_id=ws,
                        name=f"{UNNAMED} {number}",
                        description=None,  # NULL = not named yet (step "name")
                        centroid=_unit(vectors[members].mean(axis=0)),
                        first_run_id=run_id,
                        last_run_id=run_id,
                    )
                )
                db.flush()
                db.add_all(
                    ThemeMembership(
                        workspace_id=ws,
                        analysis_run_id=run_id,
                        theme_id=theme_id,
                        record_id=ids[i],
                        probability=float(strengths[i]),
                    )
                    for i in members
                )
        queue.checkpoint(ctx.job, {"step": "cluster"}, {"step": "cluster", "records": len(rows)})


def _cluster_by_segment(vectors: np.ndarray, rows: Sequence[Any]) -> tuple[np.ndarray, np.ndarray]:
    """Cluster each CP-02 segment on its own (IMP-44); requests stay unassigned (-1)."""
    segments = [segment_of(r.category, r.sentiment) for r in rows]
    groups = [
        np.array([i for i, s in enumerate(segments) if s == segment], dtype=int)
        for segment in ("concern", "positive", "other")
    ]
    return _cluster_apart(vectors, groups, ThemeParams(allow_single_cluster=True))


# ---------------------------------------------------------------- name (CP-03)
def evidence_for(
    db: Any, ws: uuid.UUID, run_id: uuid.UUID, theme: Theme
) -> list[tuple[uuid.UUID, str]]:
    """The theme's most central records, then its boundary records (cosine to the centroid)."""
    fr, tm, emb = FeedbackRecord, ThemeMembership, RecordEmbedding
    distance = emb.embedding.cosine_distance(theme.centroid)
    base = (
        select(fr.id, fr.processed_text)
        .join(tm, and_(tm.workspace_id == fr.workspace_id, tm.record_id == fr.id))
        .join(
            emb,
            and_(
                emb.workspace_id == fr.workspace_id,
                emb.record_id == fr.id,
                emb.model_id == CURRENT_EMBEDDING_MODEL,
            ),
        )
        .where(tm.workspace_id == ws, tm.analysis_run_id == run_id, tm.theme_id == theme.id)
    )
    central = db.execute(base.order_by(distance, fr.id).limit(CENTRAL)).all()
    seen = {r.id for r in central}
    boundary = [
        r
        for r in db.execute(base.order_by(distance.desc(), fr.id).limit(BOUNDARY)).all()
        if r.id not in seen
    ]
    return [(r.id, r.processed_text or "") for r in [*central, *boundary]]


def naming_rules(keys: list[str]) -> Any:
    def check(out: Cp03Out) -> None:
        if _DIGIT.search(out.name):
            raise OutputRuleError("the name must not contain numbers")
        unknown = [c.id for c in out.citations if c.id not in keys]
        if unknown:
            raise OutputRuleError(f"cited ids {unknown} were not given; use only {keys}")

    return check


def exact_phrases(out: Cp03Out, texts: dict[str, str]) -> dict[str, str]:
    """Key -> the phrase the model cited from that record, kept only when it is an exact,
    case-sensitive substring of the record's masked text (IMP-46). Anything else is dropped,
    not retried: a quote then simply has no highlight. Surrounding whitespace and quotation
    marks are not part of a phrase."""
    kept: dict[str, str] = {}
    for c in out.citations:
        phrase = c.phrase.strip().strip('"\u201c\u201d').strip()
        text = texts.get(c.id)
        if phrase and text and c.id not in kept and phrase in text:
            kept[c.id] = phrase
    return kept


def _both(first: Any, second: Any) -> Any:
    def check(out: Cp03Out) -> None:
        first(out)
        second(out)

    return check


def _label_mix(
    db: Any, ws: uuid.UUID, run_id: uuid.UUID, theme_id: uuid.UUID
) -> tuple[dict[str, int], dict[str, int]]:
    """The theme's CP-02 category and sentiment counts in this run."""
    rc, tm = RecordClassification, ThemeMembership
    rows = db.execute(
        select(rc.category, rc.sentiment)
        .join(
            tm,
            and_(
                tm.workspace_id == rc.workspace_id,
                tm.record_id == rc.record_id,
                tm.analysis_run_id == rc.analysis_run_id,
            ),
        )
        .where(rc.workspace_id == ws, rc.analysis_run_id == run_id, tm.theme_id == theme_id)
    ).all()
    categories: dict[str, int] = {}
    sentiment: dict[str, int] = {}
    for r in rows:
        if r.category:
            categories[r.category] = categories.get(r.category, 0) + 1
        if r.sentiment:
            sentiment[r.sentiment] = sentiment.get(r.sentiment, 0) + 1
    return categories, sentiment


def name_step(ctx: JobContext, run: RunContext) -> None:
    """Per theme: read its evidence (short transaction) -> CP-03 (no transaction open) ->
    write the name, the citations and the call records together."""
    ws, run_id = ctx.job.workspace_id, run.run_id
    with ctx.step() as (db, queue):
        prompt_ids = register_prompts(db, CP03)
        named = Theme.description.is_not(None)
        total, base = db.execute(
            select(func.count(), func.count().filter(named)).where(
                Theme.workspace_id == ws, Theme.first_run_id == run_id
            )
        ).one()
        clock = StepClock("name", total, base)
        queue.checkpoint(ctx.job, {"step": "name"}, clock.at())
    done = clock.base
    while True:
        with ctx.step() as (db, _queue):
            theme = db.execute(
                select(Theme)
                .where(
                    Theme.workspace_id == ws,
                    Theme.first_run_id == run_id,
                    Theme.description.is_(None),
                )
                .order_by(Theme.name)
                .limit(1)
            ).scalar_one_or_none()
            if theme is None:
                return
            theme_id = theme.id
            evidence = evidence_for(db, ws, run_id, theme)
            categories, sentiment = (
                _label_mix(db, ws, run_id, theme_id) if run.segment_themes else ({}, {})
            )
            taken = list(
                db.execute(
                    select(Theme.name).where(
                        Theme.workspace_id == ws,
                        Theme.first_run_id == run_id,
                        Theme.description.is_not(None),
                    )
                ).scalars()
            )
        keys = [f"E{i + 1}" for i in range(len(evidence))]
        lines = [f"Product: {run.product}"] if run.product else []
        if taken:
            lines.append(f"Names already used for other themes (do not repeat): {', '.join(taken)}")
        if run.segment_themes:
            lines.append(_mix_line(categories, sentiment))
        lines += [
            "Records:",
            render_records(list(zip(keys, [t for _, t in evidence], strict=True))),
        ]
        content = "\n".join(lines)
        tc = TaskContext(
            run.gateway,
            ws,
            ctx.job.id,
            run.chat_model,
            prompt_ids,
            fallback=run.fallback,
            fallback_model=run.fallback_model,
        )
        rules = naming_rules(keys)
        if run.segment_themes:
            rules = _both(rules, majority_rule(categories, sentiment))
        out = run_task(tc, CP03, content, Cp03Out, rules) if evidence else None
        cited: list[uuid.UUID] = []
        phrases: dict[str, str] = {}
        if out is not None:
            by_key = dict(zip(keys, [rid for rid, _ in evidence], strict=True))
            cited = list(dict.fromkeys(by_key[c.id] for c in out.citations))
            texts = dict(zip(keys, [t for _, t in evidence], strict=True))
            phrases = {str(by_key[k]): p for k, p in exact_phrases(out, texts).items()}
            values = {"name": out.name.strip().strip('"'), "description": out.description.strip()}
        else:
            values = {"description": ""}  # keeps "Unnamed theme <n>" (D04 CP-03 fallback)
        with ctx.step() as (db, queue):
            db.execute(
                update(Theme).where(Theme.workspace_id == ws, Theme.id == theme_id).values(**values)
            )
            db.execute(
                update(ThemeRunStats)
                .where(
                    ThemeRunStats.workspace_id == ws,
                    ThemeRunStats.analysis_run_id == run_id,
                    ThemeRunStats.theme_id == theme_id,
                )
                .values(cited_record_ids=cited, cited_phrases=phrases)
            )
            flush_calls(db, tc)
            done += 1
            queue.checkpoint(ctx.job, {"step": "name"}, clock.at(done))


def stats_step(ctx: JobContext, run: RunContext) -> None:
    """``theme_run_stats`` for every theme of the run (unfiltered snapshot)."""
    ws, run_id = ctx.job.workspace_id, run.run_id
    with ctx.step() as (db, queue):
        db.execute(
            delete(ThemeRunStats).where(
                ThemeRunStats.workspace_id == ws, ThemeRunStats.analysis_run_id == run_id
            )
        )
        for theme_id, s in theme_stats(db, ws, run_id).items():
            db.add(
                ThemeRunStats(
                    workspace_id=ws,
                    analysis_run_id=run_id,
                    theme_id=theme_id,
                    record_count=s.record_count,
                    known_customers=s.known_customers,
                    unknown_identity_records=s.unknown_identity_records,
                    identity_coverage=s.identity_coverage,
                    share=s.share,
                    sentiment=s.sentiment,
                    weekly=s.weekly,
                    trend=s.trend,
                    top_customer_share=s.top_customer_share,
                    vocal_flag=s.vocal_flag,
                )
            )
        queue.checkpoint(ctx.job, {"step": "stats"}, {"step": "stats"})


def archive_earlier_themes(db: Any, ws: uuid.UUID, run_id: uuid.UUID) -> None:
    """On activation: themes of earlier runs are no longer current (status ``archived``)."""
    db.execute(
        update(Theme)
        .where(Theme.workspace_id == ws, Theme.last_run_id != run_id, Theme.status == "active")
        .values(status="archived")
    )
