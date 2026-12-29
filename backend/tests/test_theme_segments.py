"""Theme segmentation and majority-true naming (IMP-44, proposed; off by default).

With ``theme_segmentation`` in a run's config, records are clustered within their CP-02
segment (concerns apart from praise; feature requests left to request grouping), and CP-03
gets the theme's label mix and may not name a theme against its majority.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from sqlalchemy import Engine, text

from elucis.ai.prompts import Cp03Out
from elucis.core.config import Settings
from elucis.modules.analysis import service
from elucis.modules.analysis import themes as themes_step
from elucis.modules.analysis.tasks import OutputRuleError
from elucis.modules.analysis.themes import majority_rule, segment_of
from tests.conftest import ApiClient
from tests.fakes import FakeGateway
from tests.schema_seed import bind
from tests.test_themes import _run, _work

Browser = Callable[[], ApiClient]


# ---------------------------------------------------------------- rules (no database)
@pytest.mark.parametrize(
    ("category", "sentiment", "segment"),
    [
        ("bug_report", "negative", "concern"),
        ("usability_issue", "neutral", "concern"),
        ("praise", "negative", "concern"),  # a negative record is a concern, whatever its type
        ("praise", "positive", "positive"),
        ("other", "positive", "positive"),
        ("question", "neutral", "other"),
        ("feature_request", "neutral", None),  # request grouping handles it
        ("feature_request", "negative", None),
    ],
)
def test_segment_of(category: str, sentiment: str, segment: str | None) -> None:
    assert segment_of(category, sentiment) == segment


def _name(name: str) -> Cp03Out:
    return Cp03Out.model_validate(
        {
            "name": name,
            "description": "What customers say about it.",
            "citations": [{"id": "E1", "phrase": "it"}],
        }
    )


def test_a_mostly_positive_theme_cannot_be_named_as_a_problem() -> None:
    check = majority_rule({"praise": 572, "bug_report": 10}, {"positive": 576, "negative": 25})
    for name in (
        "High cost of progression without spending money",
        "Problems with checkout",
        "Game is too expensive",
    ):
        with pytest.raises(OutputRuleError, match="most records"):
            check(_name(name))
    check(_name("Relaxing and fun to play"))  # agrees with the majority


def test_a_mostly_negative_theme_cannot_be_named_as_praise() -> None:
    check = majority_rule({"bug_report": 40, "praise": 5}, {"negative": 40, "positive": 5})
    with pytest.raises(OutputRuleError, match="most records"):
        check(_name("Customers love the checkout"))
    check(_name("Checkout freezes at payment"))


def test_a_mixed_theme_is_not_constrained() -> None:
    check = majority_rule({"bug_report": 10, "praise": 10}, {"negative": 10, "positive": 10})
    check(_name("Great design but checkout freezes"))


# ---------------------------------------------------------------- a real run (database)
MIXED = (
    "\n".join(
        ["review,user,date"]
        + [f"Checkout fails when I tap pay {i},c{i},2026-10-{1 + i % 20:02d}" for i in range(12)]
        + [f"Checkout is great and quick {i},g{i},2026-10-{1 + i % 20:02d}" for i in range(12)]
        + [f"Please add dark mode to page {i},d{i},2026-10-{1 + i % 20:02d}" for i in range(12)]
    )
    + "\n"
)


@pytest.fixture
def mixed(
    browser: Browser,
    worker_engine: Engine,
    api_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[dict[str, Any]]:
    """36 records: 12 checkout bugs and 12 checkout praise (one topic), 12 requests."""
    monkeypatch.setattr(service, "check_models", lambda _settings: None)
    owner = browser()
    owner.sign_up()
    ws = owner.call("POST", "/workspaces", json={"name": "Mixed"}).json()["id"]
    file_id = owner.call(
        "POST",
        f"/workspaces/{ws}/files",
        files={"file": ("m.csv", MIXED.encode(), "text/csv")},
        data={"source_type": "review"},
    ).json()["id"]
    mapping = {"text": "review", "customer_id": "user", "occurred_at": "date"}
    body = {"source_file_id": file_id, "source_type": "review", "column_mapping": mapping}
    assert owner.call("POST", f"/workspaces/{ws}/imports", json=body).status_code == 202
    _work(worker_engine, api_settings, FakeGateway())
    yield {"ws": ws, "owner": owner}
    _work(worker_engine, api_settings, FakeGateway())


def _segmented_run(mixed: dict[str, Any], owner_engine: Engine, on: bool) -> str:
    run_id = _run(mixed["owner"], mixed["ws"])
    with owner_engine.begin() as conn:
        bind(conn, uuid.UUID(mixed["ws"]))
        conn.execute(
            text("UPDATE analysis_runs SET config = config || CAST(:c AS jsonb) WHERE id = :r"),
            {"c": f'{{"theme_segmentation": {"true" if on else "false"}}}', "r": run_id},
        )
    return run_id


def _themes(owner_engine: Engine, ws: str, run_id: str) -> list[Any]:
    with owner_engine.begin() as conn:
        bind(conn, uuid.UUID(ws))
        return list(
            conn.execute(
                text(
                    "SELECT t.name, array_agg(DISTINCT rc.sentiment) AS sentiments,"
                    " array_agg(DISTINCT rc.category) AS categories"
                    " FROM themes t JOIN theme_memberships tm ON tm.theme_id = t.id"
                    " JOIN record_classifications rc ON rc.record_id = tm.record_id"
                    "  AND rc.analysis_run_id = tm.analysis_run_id"
                    " WHERE tm.analysis_run_id = :r GROUP BY t.id, t.name ORDER BY t.name"
                ),
                {"r": run_id},
            ).all()
        )


@pytest.mark.db
def test_without_segmentation_praise_and_complaints_share_a_theme(
    mixed: dict[str, Any],
    worker_engine: Engine,
    owner_engine: Engine,
    api_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(themes_step, "SMALL_RUN", 0)  # as in a run of 200 records or more
    run_id = _segmented_run(mixed, owner_engine, on=False)
    _work(worker_engine, api_settings, FakeGateway())
    themes = _themes(owner_engine, mixed["ws"], run_id)
    assert any({"negative", "positive"} <= set(t.sentiments) for t in themes)  # the defect


@pytest.mark.db
def test_a_small_run_keeps_praise_and_complaints_apart_without_segmentation(
    mixed: dict[str, Any], worker_engine: Engine, owner_engine: Engine, api_settings: Settings
) -> None:
    run_id = _segmented_run(mixed, owner_engine, on=False)
    _work(worker_engine, api_settings, FakeGateway())
    themes = _themes(owner_engine, mixed["ws"], run_id)
    assert {"negative", "positive"} <= {s for t in themes for s in t.sentiments}
    assert not any({"negative", "positive"} <= set(t.sentiments) for t in themes)


@pytest.mark.db
def test_segmentation_separates_praise_from_complaints_and_names_by_majority(
    mixed: dict[str, Any], worker_engine: Engine, owner_engine: Engine, api_settings: Settings
) -> None:
    run_id = _segmented_run(mixed, owner_engine, on=True)
    _work(worker_engine, api_settings, FakeGateway())
    themes = _themes(owner_engine, mixed["ws"], run_id)
    assert len(themes) == 2
    for t in themes:
        assert not ({"negative", "positive"} <= set(t.sentiments)), t
        assert "feature_request" not in t.categories  # requests stay with request grouping
    positive = next(t for t in themes if t.sentiments == ["positive"])
    # The fake model insists on "Problems with checkout"; the rule refuses it for praise.
    assert not positive.name.startswith("Problems")
    concern = next(t for t in themes if t.sentiments == ["negative"])
    assert concern.name == "Problems with checkout"
