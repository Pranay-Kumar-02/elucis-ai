"""Executive summary and product strategy report (FR-DSH-03, AC-DSH-02, FR-DSH-09; IMP-76).

Rules are tested without a database; the API tests run the ``generate_document`` job with the
fake gateway on the real schema (``test_themes.FEEDBACK``)."""

from __future__ import annotations

from collections.abc import Callable
from functools import partial
from typing import Any

import pytest
from sqlalchemy import Engine

from elucis.ai.prompts import CP08, Cp08Out, Cp11Claim
from elucis.core.config import Settings
from elucis.modules.analysis.orchestrator import run_analysis
from elucis.modules.analysis.tasks import OutputRuleError
from elucis.modules.documents import prd
from elucis.modules.documents.job import run_generate_document
from elucis.modules.imports.pipeline import run_ingest
from elucis.modules.reports import summary
from elucis.workers.runtime import Worker
from tests.conftest import ApiClient
from tests.fakes import FakeGateway
from tests.schema_seed import release_queued
from tests.test_themes import _rows, _run, _work, analysed  # noqa: F401 - shared fixture

Browser = Callable[[], ApiClient]

SNAP: dict[str, Any] = {
    "generated_at": "2026-12-15T10:00:00+00:00",
    "run_finished_at": None,
    "framework": "RICE",
    "item_count": 40,
    "pain_points": [{"rank": 1, "title": "Checkout freezes", "records": 120, "trend": "up"}],
    "requests": [{"rank": 2, "title": "Dark mode", "records": 30}],
    "priorities": [
        {
            "rank": 1,
            "kind": "theme",
            "title": "Checkout freezes",
            "score": 30.5,
            "effort": 2,
            "records": 120,
        },
    ],
    "usage": {"behaviour_data": False, "message": None, "linked": [], "conflicts": []},
    "roadmap": None,
}


def _out(text: str = "Customers lose work.", cite: list[str] | None = None) -> Cp08Out:
    claim = {"text": text, "evidence": cite if cite is not None else ["E1"]}
    return Cp08Out.model_validate(
        {
            "summary": [claim, claim], "pain_points": [claim], "feedback_usage": [],
            "priorities": [claim], "roadmap": [], "risks": [claim],
            "open_questions": ["Which customers are affected most?"],
        }
    )  # fmt: skip


# ---------------------------------------------------------------- rules
def test_facts_word_every_figure_and_say_what_is_missing() -> None:
    lines = summary.fact_lines(SNAP)
    assert lines[0] == "Priority items ranked: 40 by RICE"
    assert "Pain point “Checkout freezes”: rank 1, 120 records, trend rising" in lines
    assert "Priority rank 1: “Checkout freezes”, RICE score 30.5, effort 2 person-weeks" in lines
    assert "Usage data: none imported, so feedback cannot be compared with usage" in lines
    assert "Roadmap: none proposed yet" in lines
    one = {**SNAP, "pain_points": [{**SNAP["pain_points"][0], "records": 1}]}
    assert "Pain point “Checkout freezes”: rank 1, 1 record, trend rising" in (
        summary.fact_lines(one)
    )


def test_only_given_citations_and_numbers_from_the_facts_pass() -> None:
    allowed = summary.allowed_numbers(summary.fact_lines(SNAP))
    codes = frozenset({"E1"})
    summary.check_output(_out("About 120 records describe it."), codes=codes, allowed=allowed)
    for out, problem in (
        (_out(cite=["E7"]), "not given"),
        (_out(cite=[]), "cites no record"),
        (_out("Fixing it saves 45% of sessions."), "numbers not among the facts"),
    ):
        with pytest.raises(OutputRuleError, match=problem):
            summary.check_output(out, codes=codes, allowed=allowed)


def test_undated_pain_points_get_one_line_and_no_trend_claims() -> None:
    undated = {**SNAP, "pain_points": [{**SNAP["pain_points"][0], "trend": "undated"}]}
    lines = summary.fact_lines(undated)
    assert "Pain point “Checkout freezes”: rank 1, 120 records" in lines
    assert "Pain points without dated records have no trend" in lines
    assert not summary.has_trend(undated) and summary.has_trend(SNAP)
    codes, allowed = frozenset({"E1"}), frozenset()
    growing = _out("Checkout complaints are growing.")
    summary.check_output(growing, codes=codes, allowed=allowed, trend=True)
    with pytest.raises(OutputRuleError, match="“Checkout complaints are growing\\.”"):
        summary.check_output(growing, codes=codes, allowed=allowed, trend=False)


def test_undated_records_still_allow_the_direction_of_a_named_linked_metric() -> None:
    link = {"title": "Dark mode", "rank": 2, "metric": "active_users (Checkout)",
            "direction": "down", "change": -0.09, "conflict": None}  # fmt: skip
    snap = {
        **SNAP,
        "pain_points": [{**SNAP["pain_points"][0], "trend": "undated"}],
        "usage": {**SNAP["usage"], "behaviour_data": True, "linked": [link]},
    }
    moving = summary.metric_directions(snap)
    assert moving == {"active users": "down"}
    codes, allowed = frozenset({"E1"}), summary.allowed_numbers(summary.fact_lines(snap))
    rule = partial(summary.check_output, codes=codes, allowed=allowed, trend=False, moving=moving)
    rule(_out("Active users (Checkout) are declining (-9%)."))
    rising = {"title": "Dark mode", "rank": 2, "demand": "3 records, rising", "conflict": "…"}
    with_conflict = {**snap, "usage": {**snap["usage"], "conflicts": [rising]}}
    assert summary.has_trend(with_conflict) and not summary.has_trend(snap)
    for text in (
        "Active users are rising.",  # the metric falls
        "Dark mode demand is growing while active users are falling.",  # records are undated
        "Checkout complaints are declining.",  # no linked metric named
    ):
        with pytest.raises(OutputRuleError, match="Facts give no trend"):
            rule(_out(text))


def test_without_linked_usage_the_models_usage_text_is_dropped() -> None:
    claim = Cp11Claim(text="Usage agrees with feedback.", evidence=["E9"])
    out = _out().model_copy(update={"feedback_usage": [claim]})
    assert not summary.has_usage(SNAP)
    summary.check_output(out, codes=frozenset({"E1"}), allowed=frozenset(), usage=False)
    with pytest.raises(OutputRuleError, match="feedback_usage item 1 cites ids"):
        summary.check_output(out, codes=frozenset({"E1"}), allowed=frozenset(), usage=True)
    usage = next(s for s in summary.sections(out, usage=False) if s["key"] == "feedback_usage")
    assert usage["markdown"] == ""


def test_sections_follow_the_template_and_open_questions_need_no_citation() -> None:
    sections = summary.sections(_out())
    assert [s["key"] for s in sections] == [k for k, _ in summary.SECTIONS]
    assert summary.check_sections(sections, ["E1"]) == []
    edited = [*sections[:-1], {"key": "risks", "title": "Risks", "markdown": "- Odd [E9]"}]
    assert [i.kind for i in summary.check_sections(edited, ["E1"])] == [
        "unknown_citation", "uncited_statement",
    ]  # fmt: skip


def test_the_markdown_export_has_figures_narrative_and_evidence() -> None:
    sections = summary.sections(_out())
    pack = [{"code": "E1", "record_id": "r1", "text": "Spins forever.", "source_type": "review",
             "occurred_at": None}]  # fmt: skip
    text = summary.to_markdown("Executive summary, 15 Dec 2026", SNAP, sections, pack, [])
    assert text.startswith("# Executive summary, 15 Dec 2026\n\n> Generated 15 Dec 2026 10:00 UTC")
    assert "| 1 | Checkout freezes | 120 | rising |" in text
    assert "| 1 | Checkout freezes (pain point) | 30.5 | 2 person-weeks | 120 |" in text
    assert "No roadmap has been proposed yet." in text
    assert "- Customers lose work. [E1]" in text
    assert "- **E1** (review, record r1): “Spins forever.”" in text


# ---------------------------------------------------------------- API and job
def _work_all(engine: Engine, settings: Settings, gateway: FakeGateway) -> None:
    worker = Worker(
        engine,
        {
            "ingest": partial(run_ingest, settings=settings),
            "analysis": partial(
                run_analysis, settings=settings, gateway_factory=lambda _s: gateway
            ),
            "generate_document": partial(
                run_generate_document, settings=settings, gateway_factory=lambda _s: gateway
            ),
        },
        worker_id="w-reports",
    )
    release_queued(engine)
    while worker.run_once():
        pass


@pytest.fixture
def run(
    analysed: dict[str, Any],  # noqa: F811
    worker_engine: Engine,
    api_settings: Settings,
) -> dict[str, Any]:
    _run(analysed["owner"], analysed["ws"])
    _work(worker_engine, api_settings, FakeGateway())
    return analysed


@pytest.mark.db
def test_a_report_is_written_from_database_figures_with_checked_citations(
    run: dict[str, Any], worker_engine: Engine, api_settings: Settings, owner_engine: Engine
) -> None:
    owner, ws = run["owner"], run["ws"]
    started = owner.call("POST", f"/workspaces/{ws}/reports")
    assert started.status_code == 202, started.text
    doc_id = started.json()["resource_id"]
    assert owner.call("POST", f"/workspaces/{ws}/reports").status_code == 409
    listed = owner.call("GET", f"/workspaces/{ws}/reports").json()["items"]
    assert [(r["id"], r["status"]) for r in listed] == [(doc_id, "generating")]

    _work_all(worker_engine, api_settings, FakeGateway())
    report = owner.call("GET", f"/workspaces/{ws}/reports/{doc_id}").json()
    assert report["status"] == "draft" and report["issues_list"] == []
    assert [s["key"] for s in report["sections"]] == [k for k, _ in summary.SECTIONS]
    assert report["prompt_version"] == CP08.version
    tokens = report["tokens"]  # IMP-82: the fake model counts 3 and 4 tokens a call
    assert set(tokens["parts"]) == {"report"} and tokens["calls"] >= 1
    assert tokens["prompt_tokens"] == 3 * tokens["calls"]
    codes = {e["code"] for e in report["evidence"]}
    cited = {c for s in report["sections"] for c in prd.MARKER.findall(s["markdown"])}
    assert codes and cited <= codes
    assert all("@" not in e["text"] for e in report["evidence"])  # masked text only

    # Every figure in the report is the database's (AC-DSH-02).
    priorities = owner.call("GET", f"/workspaces/{ws}/priorities").json()
    snap = report["snapshot"]
    assert snap["framework"] == priorities["scoring"]["name"]
    assert [(p["rank"], p["title"], p["score"]) for p in snap["priorities"]] == [
        (i["rank"], i["title"], i["score"]) for i in priorities["items"][:8]
    ]
    allowed = summary.allowed_numbers(report["facts"])
    narrative = " ".join(s["markdown"] for s in report["sections"])
    assert prd._numbers(narrative) <= allowed

    # Summaries are not PRDs.
    assert owner.call("GET", f"/workspaces/{ws}/documents").json()["items"] == []
    assert owner.call("GET", f"/workspaces/{ws}/documents/{doc_id}").status_code == 404

    export = owner.call("GET", f"/workspaces/{ws}/reports/{doc_id}/export")
    assert export.status_code == 200
    assert export.headers["content-type"].startswith("text/markdown")
    assert export.text.startswith(f"# {report['title']}") and "## Evidence" in export.text
    calls = _rows(owner_engine, ws, "SELECT outcome FROM llm_call_records WHERE call_id = 'CP-08'")
    assert [c[0] for c in calls] == ["ok"]


@pytest.mark.db
def test_a_report_that_keeps_inventing_numbers_is_not_saved(
    run: dict[str, Any], worker_engine: Engine, api_settings: Settings, owner_engine: Engine
) -> None:
    owner, ws = run["owner"], run["ws"]
    doc_id = owner.call("POST", f"/workspaces/{ws}/reports").json()["resource_id"]
    _work_all(worker_engine, api_settings, FakeGateway(bad_cp08=True))
    report = owner.call("GET", f"/workspaces/{ws}/reports/{doc_id}").json()
    assert report["status"] == "generation_failed" and report["sections"] == []
    assert owner.call("GET", f"/workspaces/{ws}/reports/{doc_id}/export").status_code == 409
    calls = _rows(owner_engine, ws, "SELECT outcome FROM llm_call_records WHERE call_id = 'CP-08'")
    assert [c[0] for c in calls] == ["invalid_output"] * 3


@pytest.mark.db
def test_reports_need_an_analysis_and_an_editor_and_stay_in_their_workspace(
    run: dict[str, Any], browser: Browser
) -> None:
    owner, ws = run["owner"], run["ws"]
    doc_id = owner.call("POST", f"/workspaces/{ws}/reports").json()["resource_id"]
    viewer = browser()
    email = viewer.sign_up()
    assert owner.call("POST", f"/workspaces/{ws}/members", json={"email": email}).status_code == 201
    assert viewer.call("GET", f"/workspaces/{ws}/reports").status_code == 200
    assert viewer.call("POST", f"/workspaces/{ws}/reports").status_code == 403

    stranger = browser()
    stranger.sign_up()
    other = stranger.call("POST", "/workspaces", json={"name": "Other"}).json()["id"]
    assert stranger.call("GET", f"/workspaces/{other}/reports/{doc_id}").status_code == 404
    empty = stranger.call("POST", f"/workspaces/{other}/reports")
    assert (empty.status_code, empty.json()["error"]["code"]) == (422, "no_priorities")
