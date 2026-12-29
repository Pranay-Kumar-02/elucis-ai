"""Classification (CP-02), themes (SVC-11), naming (CP-03) and theme statistics.

Unit tests for the deterministic parts (clustering, rules, weekly series and trends) and
database tests for the whole analysis job with the fake gateway (``tests/fakes.py``). The
feedback lines are test inputs written for these checks, not product data.
"""

from __future__ import annotations

import threading
import uuid
from collections import Counter
from collections.abc import Callable, Iterator
from datetime import UTC, date, datetime, timedelta
from functools import partial
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from pydantic import ValidationError
from sqlalchemy import Engine, text

from elucis.ai.prompts import CP02_LABELS, Cp03Out, cp02_schema
from elucis.core.config import Settings
from elucis.core.errors import ModelUnavailableError
from elucis.modules.analysis import service
from elucis.modules.analysis.classify import split_label
from elucis.modules.analysis.orchestrator import run_analysis
from elucis.modules.analysis.tasks import OutputRuleError
from elucis.modules.analysis.themes import (
    SMALL_RUN,
    cluster_run,
    cluster_vectors,
    exact_phrases,
    naming_rules,
)
from elucis.modules.imports.pipeline import run_ingest
from elucis.modules.insights.stats import (
    GroupStats,
    shown_trend,
    trend_direction,
    weekly_series,
)
from elucis.workers.runtime import Worker
from tests.conftest import ApiClient
from tests.fakes import FakeGateway, fake_vector
from tests.schema_seed import bind, release_queued

Browser = Callable[[], ApiClient]


# ---------------------------------------------------------------- unit: small files (#189)
# samples/app-reviews-sample.csv, in file order: 40 invented reviews about six things.
SAMPLE_TOPICS = (
    ["sync"] * 8 + ["login"] * 8 + ["photo"] * 7 + ["dark"] * 6 + ["pdf"] * 6 + ["praise"] * 5
)
SAMPLE_CATEGORY = {"dark": "feature_request", "pdf": "feature_request", "praise": "praise"}


@pytest.mark.parametrize("seed", [None, 1, 2, 3])
def test_a_small_file_keeps_its_complaints_apart(seed: int | None) -> None:
    """The real embeddings of the sample file (qwen3-embedding:0.6b, masked text). It used to
    give one theme of 31 records and one of 6. Record order must not matter."""
    path = Path(__file__).parent / "fixtures" / "app_reviews_sample_embeddings.npy"
    order = np.arange(40) if seed is None else np.random.default_rng(seed).permutation(40)
    vectors = np.load(path).astype(float)[order]
    topics = [SAMPLE_TOPICS[i] for i in order]
    labels, _ = cluster_run(vectors, [SAMPLE_CATEGORY.get(t, "bug_report") for t in topics])
    found = [
        Counter(t for t, label in zip(topics, labels, strict=True) if label == c)
        for c in sorted(set(labels) - {-1})
    ]
    assert all(len(theme) == 1 for theme in found), found  # one topic each, praise never mixed in
    sizes = {topic: n for theme in found for topic, n in theme.items()}
    assert len(sizes) == len(found)  # no topic is split
    assert sizes["sync"] >= 7 and sizes["login"] >= 7 and sizes["photo"] >= 6


def test_runs_of_200_records_or_more_are_grouped_as_before() -> None:
    rng = np.random.default_rng(5)
    centres = rng.normal(0, 1, (6, 64))
    vectors = centres[np.arange(SMALL_RUN) % 6] + rng.normal(0, 0.9, (SMALL_RUN, 64))
    vectors /= np.linalg.norm(vectors, axis=1, keepdims=True)
    categories = ["praise" if i % 6 == 0 else "bug_report" for i in range(SMALL_RUN)]
    before = cluster_vectors(vectors)
    after = cluster_run(vectors, categories)
    assert SMALL_RUN == 200
    assert (after[0] == before[0]).all() and (after[1] == before[1]).all()
    assert before[0].max() > 0  # there are themes to compare


# ---------------------------------------------------------------- unit: rules
def test_cp02_schema_needs_every_key_once_with_a_known_label() -> None:
    """CP-02 1.1.0 (IMP-56): the schema itself lists every key and the 28 allowed values, so
    constrained decoding and the Pydantic check reject a missing key, an extra key or an
    unknown label (AIR-01)."""
    schema = cp02_schema(2)
    assert schema.model_json_schema()["required"] == ["r1", "r2"]
    assert len(CP02_LABELS) == 28 and "bug_report negative" in CP02_LABELS
    ok = schema.model_validate({"r2": "bug_report negative", "r1": "other neutral"})
    assert split_label(ok.model_dump()["r2"]) == ("bug_report", "negative")
    for bad in (
        {"r1": "other neutral"},
        {"r1": "other neutral", "r2": "other neutral", "r3": "other neutral"},
        {"r1": "other neutral", "r2": "complaint negative"},
        {"r1": "other neutral", "r2": "other"},
    ):
        with pytest.raises(ValidationError):
            schema.model_validate(bad)


def test_cp03_rule_needs_supplied_ids_and_no_numbers() -> None:
    check = naming_rules(["E1", "E2"])
    check(
        Cp03Out.model_validate(
            {
                "name": "Checkout freezes",
                "description": "Customers report a freeze.",
                "citations": [{"id": "E1", "phrase": "freezes"}],
            }
        )
    )
    with pytest.raises(OutputRuleError):
        check(
            Cp03Out.model_validate(
                {
                    "name": "Checkout freezes",
                    "description": "Customers report it.",
                    "citations": [{"id": "E7", "phrase": "freezes"}],
                }
            )
        )
    with pytest.raises(OutputRuleError):
        check(
            Cp03Out.model_validate(
                {
                    "name": "Top 3 bugs",
                    "description": "Customers report bugs.",
                    "citations": [{"id": "E1", "phrase": "bugs"}],
                }
            )
        )


def _cited(*pairs: tuple[str, str]) -> Cp03Out:
    return Cp03Out.model_validate(
        {
            "name": "Checkout freezes",
            "description": "Customers report a freeze.",
            "citations": [{"id": k, "phrase": p} for k, p in pairs],
        }
    )


def test_a_cited_phrase_is_kept_only_when_it_is_in_the_record_word_for_word() -> None:
    texts = {"E1": "Checkout spins forever after I tap Pay.", "E2": "Export is slow."}
    out = _cited(
        ("E1", "spins forever"),  # exact: kept
        ("E2", "export is slow"),  # case differs: dropped
    )
    assert exact_phrases(out, texts) == {"E1": "spins forever"}


def test_an_invented_or_empty_phrase_gives_no_highlight() -> None:
    texts = {"E1": "Checkout spins forever after I tap Pay."}
    assert exact_phrases(_cited(("E1", "the app crashes constantly")), texts) == {}
    assert exact_phrases(_cited(("E1", "   ")), texts) == {}
    assert exact_phrases(_cited(("E9", "spins forever")), texts) == {}  # not a given record


def test_quotes_around_a_phrase_are_not_part_of_it() -> None:
    texts = {"E1": "Checkout spins forever after I tap Pay."}
    assert exact_phrases(_cited(("E1", '"spins forever"')), texts) == {"E1": "spins forever"}


# ---------------------------------------------------------------- unit: clustering
def _unit(v: list[float]) -> np.ndarray:
    a = np.asarray(v)
    return a / np.linalg.norm(a)


def test_clustering_separates_topics_reproducibly() -> None:
    texts = [
        f"{topic} problem number {i}"
        for topic in ("checkout", "export", "login")
        for i in range(12)
    ]
    vectors = np.array([_unit(fake_vector(t)) for t in texts])
    labels, strengths = cluster_vectors(vectors)
    groups = [set(labels[i * 12 : (i + 1) * 12]) for i in range(3)]
    assert all(len(g) == 1 and -1 not in g for g in groups)  # one cluster per topic
    assert len({next(iter(g)) for g in groups}) == 3
    assert ((strengths >= 0) & (strengths <= 1)).all()
    again, _ = cluster_vectors(vectors)
    assert (again == labels).all()  # AIR-04


def test_too_few_records_stay_unassigned() -> None:
    vectors = np.array([_unit(fake_vector(f"checkout {i}")) for i in range(5)])
    labels, _ = cluster_vectors(vectors)
    assert (labels == -1).all()


# ---------------------------------------------------------------- unit: weekly and trend
def _days(start: date, counts: list[int]) -> list[datetime]:
    out = []
    for week, n in enumerate(counts):
        day = datetime.combine(start + timedelta(weeks=week), datetime.min.time(), UTC)
        out += [day] * n
    return out


def test_weekly_series_fills_empty_weeks() -> None:
    series = weekly_series(_days(date(2026, 9, 28), [2, 0, 3]))  # Mondays
    assert [(w["week"], w["n"]) for w in series] == [
        ("2026-W40", 2),
        ("2026-W41", 0),
        ("2026-W42", 3),
    ]


@pytest.mark.parametrize(
    ("counts", "trend"),
    [
        ([1, 1, 2, 2, 3, 3, 4, 5], "up"),
        ([5, 4, 4, 3, 2, 2, 1, 1], "down"),
        ([3, 3, 3, 3, 3, 3, 3, 3], "flat"),
        ([0, 0, 0, 0, 0, 0, 1, 1], "flat"),  # too few records in the window to call it
    ],
)
def test_trend_direction(counts: list[int], trend: str) -> None:
    start = date(2026, 8, 3)
    series = weekly_series(_days(start, counts))
    end = start + timedelta(weeks=len(counts) - 1)
    assert trend_direction(series, end) == trend


def test_records_without_dates_have_no_trend_rather_than_a_steady_one() -> None:
    undated = GroupStats(uuid.uuid4(), record_count=5, undated=5)
    assert shown_trend(undated) == "undated"
    dated = GroupStats(uuid.uuid4(), weekly=weekly_series(_days(date(2026, 8, 3), [3, 3])))
    assert shown_trend(dated) == "flat"


# ---------------------------------------------------------------- database: the whole run
FEEDBACK = (
    "\n".join(
        ["review,user,date"]
        + [
            f"Checkout fails when I tap pay on screen {i},c{i},2026-10-{1 + i % 20:02d}"
            for i in range(12)
        ]
        + [
            f"Export to Excel is slow with report {i},e{i},2026-10-{1 + i % 20:02d}"
            for i in range(12)
        ]
        + [f"Please add dark mode to page {i},d{i},2026-10-{1 + i % 20:02d}" for i in range(12)]
        + ["Love it,z1,2026-10-05"]
    )
    + "\n"
)


def _work(engine: Engine, settings: Settings, gateway: FakeGateway) -> None:
    worker = Worker(
        engine,
        {
            "ingest": partial(run_ingest, settings=settings),
            "analysis": partial(
                run_analysis, settings=settings, gateway_factory=lambda _s: gateway
            ),
        },
        worker_id="w-themes",
    )
    release_queued(engine)
    while worker.run_once():
        pass


@pytest.fixture
def analysed(
    browser: Browser,
    worker_engine: Engine,
    api_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[dict[str, Any]]:
    """A workspace with 37 imported records, ready for analysis."""
    monkeypatch.setattr(service, "check_models", lambda _settings: None)
    owner = browser()
    owner.sign_up()
    ws = owner.call("POST", "/workspaces", json={"name": "Themes"}).json()["id"]
    file_id = owner.call(
        "POST",
        f"/workspaces/{ws}/files",
        files={"file": ("f.csv", FEEDBACK.encode(), "text/csv")},
        data={"source_type": "review"},
    ).json()["id"]
    mapping = {"text": "review", "customer_id": "user", "occurred_at": "date"}
    body = {"source_file_id": file_id, "source_type": "review", "column_mapping": mapping}
    assert owner.call("POST", f"/workspaces/{ws}/imports", json=body).status_code == 202
    _work(worker_engine, api_settings, FakeGateway())
    yield {"ws": ws, "owner": owner}
    _work(worker_engine, api_settings, FakeGateway())


def _run(b: ApiClient, ws: str) -> str:
    r = b.call("POST", f"/workspaces/{ws}/analysis-runs", json={})
    assert r.status_code == 202, r.text
    return str(r.json()["resource_id"])


def _rows(owner_engine: Engine, ws: str, sql: str, **params: Any) -> list[Any]:
    with owner_engine.begin() as conn:
        bind(conn, uuid.UUID(ws))
        return list(conn.execute(text(sql), params).all())


@pytest.mark.db
def test_a_run_classifies_clusters_and_names_themes_with_citations(
    analysed: dict[str, Any], worker_engine: Engine, owner_engine: Engine, api_settings: Settings
) -> None:
    owner, ws = analysed["owner"], analysed["ws"]
    run_id = _run(owner, ws)
    gateway = FakeGateway()
    _work(worker_engine, api_settings, gateway)

    run = owner.call("GET", f"/workspaces/{ws}/analysis-runs/{run_id}").json()
    assert run["status"] == "succeeded", run
    report = run["report"]
    assert report["classified"] == 37 and report["unclassified"] == 0
    assert report["categories"] == {
        "bug_report": 12,
        "performance_issue": 12,
        "feature_request": 12,
        "praise": 1,
    }
    assert report["themes"] == 3
    # HDBSCAN may keep the lone "Love it" in the nearest theme with a low membership
    # strength, or leave it unassigned (FR-THM-07); the three topics are always intact.
    assert report["assigned"] in {36, 37}

    themes = _rows(
        owner_engine,
        ws,
        "SELECT t.id, t.name, t.description, s.record_count, s.known_customers, s.cited_record_ids,"
        " s.cited_phrases, s.trend, s.weekly"
        " FROM themes t JOIN theme_run_stats s ON s.theme_id = t.id"
        " WHERE t.first_run_id = :r ORDER BY t.name",
        r=run_id,
    )
    assert sorted(t.name for t in themes) == [
        "Problems with checkout",
        "Problems with dark mode",
        "Problems with export",
    ]
    for theme in themes:
        members = {
            r.record_id
            for r in _rows(
                owner_engine,
                ws,
                "SELECT record_id FROM theme_memberships WHERE theme_id = :t",
                t=theme.id,
            )
        }
        assert theme.record_count == theme.known_customers == len(members) in {12, 13}
        assert len(theme.cited_record_ids) == 2
        assert set(theme.cited_record_ids) <= members  # citations are real members (AIR-14)
        # The fake cites two records: an exact phrase from the first (kept) and an invented
        # phrase for the second (dropped), so only the first has a highlight.
        first = str(theme.cited_record_ids[0])
        assert list(theme.cited_phrases) == [first]
        text_of = _rows(
            owner_engine,
            ws,
            "SELECT processed_text FROM feedback_records WHERE id = :i",
            i=theme.cited_record_ids[0],
        )[0].processed_text
        assert theme.cited_phrases[first] in text_of
        evidence = owner.call("GET", f"/workspaces/{ws}/themes/{theme.id}").json()["evidence"]
        by_id = {e["record_id"]: e for e in evidence}
        assert by_id[first]["phrase"] == theme.cited_phrases[first]
        assert by_id[str(theme.cited_record_ids[1])]["phrase"] is None
        assert sum(w["n"] for w in theme.weekly) == theme.record_count
    # Only masked text reached the model, and every call was recorded with its prompt version.
    calls = _rows(
        owner_engine,
        ws,
        "SELECT call_id, count(*) AS n, bool_and(prompt_version_id IS NOT NULL) AS versioned"
        " FROM llm_call_records WHERE call_id IN ('CP-02', 'CP-03')"
        " GROUP BY call_id ORDER BY call_id",
    )
    assert [(c.call_id, c.n, c.versioned) for c in calls] == [
        ("CP-02", 2, True),  # 37 records in batches of 20 (CP-02 1.1.0)
        ("CP-03", 3, True),
    ]


@pytest.mark.db
def test_invalid_model_output_falls_back_without_losing_records(
    analysed: dict[str, Any], worker_engine: Engine, owner_engine: Engine, api_settings: Settings
) -> None:
    owner, ws = analysed["owner"], analysed["ws"]
    run_id = _run(owner, ws)
    gateway = FakeGateway(bad_cp02_batches=True, bad_cp03=True)
    _work(worker_engine, api_settings, gateway)
    run = owner.call("GET", f"/workspaces/{ws}/analysis-runs/{run_id}").json()
    assert run["status"] == "succeeded"
    assert run["report"]["classified"] == 37  # batch failed three times, then one by one
    names = [
        r.name
        for r in _rows(
            owner_engine, ws, "SELECT name FROM themes WHERE first_run_id = :r", r=run_id
        )
    ]
    assert sorted(names) == [
        "Unnamed theme 1",
        "Unnamed theme 2",
        "Unnamed theme 3",
    ]  # CP-03 fallback
    cited = _rows(
        owner_engine,
        ws,
        "SELECT cited_record_ids, cited_phrases FROM theme_run_stats WHERE analysis_run_id = :r",
        r=run_id,
    )
    assert all(r.cited_record_ids == [] and r.cited_phrases == {} for r in cited)


@pytest.mark.db
def test_a_new_run_replaces_the_current_themes(
    analysed: dict[str, Any], worker_engine: Engine, owner_engine: Engine, api_settings: Settings
) -> None:
    owner, ws = analysed["owner"], analysed["ws"]
    first = _run(owner, ws)
    _work(worker_engine, api_settings, FakeGateway())
    second = _run(owner, ws)
    _work(worker_engine, api_settings, FakeGateway())
    status = {
        r.first_run_id: r.status
        for r in _rows(owner_engine, ws, "SELECT DISTINCT first_run_id, status FROM themes")
    }
    assert status == {uuid.UUID(first): "archived", uuid.UUID(second): "active"}


class WatchingGateway(FakeGateway):
    """Records, at every model call, whether a worker connection is idle in a transaction."""

    def __init__(self, owner_engine: Engine) -> None:
        super().__init__()
        self.owner_engine = owner_engine
        self.open_transactions: list[int] = []

    def _check(self) -> None:
        with self.owner_engine.connect() as conn:
            self.open_transactions.append(
                int(
                    conn.execute(
                        text(
                            "SELECT count(*) FROM pg_stat_activity WHERE usename = 'app_worker'"
                            " AND state = 'idle in transaction'"
                        )
                    ).scalar_one()
                )
            )

    def embed(self, texts: list[str], **kwargs: Any) -> Any:
        self._check()
        return super().embed(texts, **kwargs)

    def chat_json(self, *args: Any, **kwargs: Any) -> Any:
        self._check()
        return super().chat_json(*args, **kwargs)


@pytest.mark.db
def test_no_transaction_is_open_while_the_model_works(
    analysed: dict[str, Any], worker_engine: Engine, owner_engine: Engine, api_settings: Settings
) -> None:
    """Model calls can take minutes; a transaction held across one would hit the roles'
    60 s idle-in-transaction timeout and hold locks (found on 28 Nov 2026 at real scale)."""
    owner, ws = analysed["owner"], analysed["ws"]
    run_id = _run(owner, ws)
    gateway = WatchingGateway(owner_engine)
    _work(worker_engine, api_settings, gateway)
    assert owner.call("GET", f"/workspaces/{ws}/analysis-runs/{run_id}").json()["status"] == (
        "succeeded"
    )
    assert len(gateway.open_transactions) > 5  # embed, CP-02, CP-03, CP-04 calls were watched
    assert set(gateway.open_transactions) == {0}


def _labels(owner_engine: Engine, ws: str, run_id: str) -> dict[Any, tuple[str, str]]:
    return {
        r.record_id: (r.category, r.sentiment)
        for r in _rows(
            owner_engine,
            ws,
            "SELECT record_id, category, sentiment FROM record_classifications"
            " WHERE analysis_run_id = :r",
            r=run_id,
        )
    }


@pytest.mark.db
def test_concurrent_model_calls_give_the_same_results_as_one_at_a_time(
    analysed: dict[str, Any], worker_engine: Engine, owner_engine: Engine, api_settings: Settings
) -> None:
    """IMP-49: analysis_concurrency only changes how many calls are in flight, not results."""
    owner, ws = analysed["owner"], analysed["ws"]
    sequential = _run(owner, ws)
    _work(worker_engine, api_settings.model_copy(update={"analysis_concurrency": 1}), FakeGateway())
    parallel = _run(owner, ws)
    _work(worker_engine, api_settings.model_copy(update={"analysis_concurrency": 4}), FakeGateway())

    for run_id in (sequential, parallel):
        assert owner.call("GET", f"/workspaces/{ws}/analysis-runs/{run_id}").json()["status"] == (
            "succeeded"
        )
    assert _labels(owner_engine, ws, parallel) == _labels(owner_engine, ws, sequential)

    def names(run_id: str, sql: str) -> list[str]:
        return sorted(r[0] for r in _rows(owner_engine, ws, sql, r=run_id))

    for sql in (
        "SELECT name FROM themes WHERE first_run_id = :r",
        "SELECT title FROM aggregated_requests WHERE first_run_id = :r",
    ):
        assert names(parallel, sql) == names(sequential, sql)


class _DownAfter(FakeGateway):
    """The model goes away after a number of chat calls (a worker or Ollama restart)."""

    def __init__(self, calls: int) -> None:
        super().__init__()
        self.left = calls
        self.lock = threading.Lock()

    def chat_json(self, messages: Any, schema: Any, **kwargs: Any) -> Any:
        with self.lock:
            self.left -= 1
            if self.left < 0:
                raise ModelUnavailableError()
        return super().chat_json(messages, schema, **kwargs)


@pytest.mark.db
def test_an_interrupted_concurrent_run_resumes_without_losing_or_repeating_records(
    analysed: dict[str, Any], worker_engine: Engine, owner_engine: Engine, api_settings: Settings
) -> None:
    owner, ws = analysed["owner"], analysed["ws"]
    settings = api_settings.model_copy(update={"analysis_concurrency": 4})
    run_id = _run(owner, ws)
    _work(worker_engine, settings, _DownAfter(calls=2))  # stops inside classify
    assert owner.call("GET", f"/workspaces/{ws}/analysis-runs/{run_id}").json()["status"] == (
        "running"
    )
    release_queued(worker_engine)
    with owner_engine.begin() as conn:
        bind(conn, uuid.UUID(ws))
        conn.execute(
            text(
                "UPDATE jobs SET run_after = now() - interval '1 hour' WHERE status = 'retry_wait'"
            )
        )
    _work(worker_engine, settings, FakeGateway())
    run = owner.call("GET", f"/workspaces/{ws}/analysis-runs/{run_id}").json()
    assert run["status"] == "succeeded", run
    counts = _rows(
        owner_engine,
        ws,
        "SELECT record_id, count(*) AS n FROM record_classifications"
        " WHERE analysis_run_id = :r GROUP BY record_id",
        r=run_id,
    )
    assert len(counts) == 37 and all(c.n == 1 for c in counts)
    assert run["report"]["classified"] == 37
