"""PRD drafts (SVC-16, IMP-51 proposed): citation and number rules, assembly, the edit
check, the Markdown export, then generation through the job queue with the fake gateway."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from functools import partial
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy import Engine, text

from elucis.ai.prompts import Cp06Out
from elucis.core.config import Settings
from elucis.modules.analysis.orchestrator import run_analysis
from elucis.modules.analysis.tasks import OutputRuleError
from elucis.modules.documents import prd
from elucis.modules.documents.job import run_generate_document
from elucis.modules.imports.pipeline import run_ingest
from elucis.modules.prioritisation.schemas import PriorityOut
from elucis.workers.runtime import Worker
from tests.conftest import ApiClient
from tests.fakes import FakeGateway
from tests.schema_seed import release_queued
from tests.test_themes import _rows, _run, _work, analysed  # noqa: F401 - shared fixture

Browser = Callable[[], ApiClient]
FACTS = ["Supporting records: 1,201 (reviews: 1,201)", "Priority: rank 2 of 9 by RICE score 40.2"]
CODES = frozenset({"E1", "E2", "E3"})


def _out(**over: Any) -> Cp06Out:
    base: dict[str, Any] = {
        "title": "Reliable checkout",
        "problem": [{"text": "Checkout freezes when customers pay.", "evidence": ["E1"]}],
        "evidence": [
            {"text": "Customers report the spinner never stops.", "evidence": ["E1", "E2"]},
            {"text": "Some customers abandon the purchase.", "evidence": ["E3"]},
        ],
        "users_affected": "Customers paying on mobile.",
        "goals": ["Payments complete."],
        "requirements": ["Payment finishes or fails with a reason.", "No double charges."],
        "success_metrics": ["Fewer checkout reports per week."],
        "open_questions": ["Which payment methods fail?"],
    }
    return Cp06Out.model_validate({**base, **over})


# ---------------------------------------------------------------- rules
def test_a_draft_citing_only_given_records_with_known_numbers_passes() -> None:
    out = _out(
        problem=[{"text": "1,201 reviews say checkout freezes (see E1).", "evidence": ["E1"]}]
    )
    prd.check_output(out, codes=CODES, fact_lines=FACTS)  # 1201 is a fact; E1 is not a number


@pytest.mark.parametrize(
    ("over", "message"),
    [
        ({"problem": [{"text": "Checkout freezes for people.", "evidence": ["E9"]}]}, "not given"),
        ({"problem": [{"text": "Checkout freezes for people.", "evidence": []}]}, "cites no"),
        ({"users_affected": "About 70% of mobile customers."}, "numbers not among the facts"),
    ],
)
def test_unknown_ids_uncited_statements_and_invented_numbers_are_refused(
    over: dict[str, Any], message: str
) -> None:
    with pytest.raises(OutputRuleError, match=message):
        prd.check_output(_out(**over), codes=CODES, fact_lines=FACTS)


def test_goals_may_set_targets_the_facts_do_not_contain() -> None:
    prd.check_output(_out(goals=["Cut checkout reports by 50%."]), codes=CODES, fact_lines=FACTS)


def test_assembled_sections_follow_the_template_and_pass_the_citation_check() -> None:
    sections = prd.assemble(_out(), FACTS)
    assert [s["key"] for s in sections] == list(prd.SECTION_KEYS)
    assert sections[0]["markdown"] == "- Checkout freezes when customers pay. [E1]"
    assert sections[1]["markdown"].splitlines()[0].endswith("[E1] [E2]")
    assert sections[2]["markdown"].startswith("- Supporting records: 1,201")
    assert prd.check_sections(sections, CODES) == []


def test_edits_are_checked_unknown_markers_and_uncited_statements_are_flagged() -> None:
    sections = prd.assemble(_out(), FACTS)
    sections[1]["markdown"] += "\n- A new claim with no source.\n- Another one. [E7]"
    sections[3]["markdown"] += "\n- Goals need no citations."
    issues = prd.check_sections(sections, CODES)
    assert [(i.section, i.kind) for i in issues] == [
        ("evidence", "unknown_citation"),
        ("evidence", "uncited_statement"),
        ("evidence", "uncited_statement"),
    ]
    assert "[E7]" in issues[0].detail and "A new claim" in issues[1].detail


def test_the_pack_is_capped_and_long_quotes_are_cut() -> None:
    rec = SimpleNamespace(
        record_id="r",
        text="x" * 900,
        source_type="review",
        occurred_at=datetime(2026, 1, 2, tzinfo=UTC),
    )
    pack = prd.pack_items([rec] * 15)
    assert [p.code for p in pack] == [f"E{n}" for n in range(1, prd.PACK_SIZE + 1)]
    assert len(pack[0].text) == prd.MAX_QUOTE_CHARS and pack[0].text.endswith("…")


def test_markdown_export_has_a_draft_notice_sections_flags_and_evidence() -> None:
    sections = prd.assemble(_out(), FACTS)
    pack = [
        {"code": "E1", "record_id": "rec-1", "text": "Spins  forever.", "source_type": "review",
         "occurred_at": "2026-10-02T00:00:00+00:00"},
    ]  # fmt: skip
    flags = [{"section": "evidence", "kind": "uncited_statement", "detail": "No evidence cited"}]
    text = prd.to_markdown("Reliable checkout", sections, pack, flags)
    assert text.startswith("# Reliable checkout\n\n> Draft generated by a local model")
    assert "## Problem\n\n- Checkout freezes when customers pay. [E1]" in text
    assert "## Citation flags\n\n- Evidence: No evidence cited" in text
    assert "- **E1** (reviews, 2026-10-02, record rec-1): “Spins forever.”" in text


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
        worker_id="w-prd",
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
    items = analysed["owner"].call("GET", f"/workspaces/{analysed['ws']}/priorities").json()
    return {**analysed, "item": items["items"][0]}


def _start(run: dict[str, Any]) -> Any:
    item = run["item"]
    return run["owner"].call(
        "POST", f"/workspaces/{run['ws']}/priorities/{item['kind']}/{item['id']}/prd"
    )


@pytest.mark.db
def test_a_prd_is_generated_with_checked_citations_then_edited_and_exported(
    run: dict[str, Any], worker_engine: Engine, api_settings: Settings, owner_engine: Engine
) -> None:
    owner, ws = run["owner"], run["ws"]
    started = _start(run)
    assert started.status_code == 202, started.text
    doc_id = started.json()["resource_id"]
    assert _start(run).status_code == 409  # one draft at a time per item
    listed = owner.call("GET", f"/workspaces/{ws}/documents").json()["items"]
    assert [(d["id"], d["status"]) for d in listed] == [(doc_id, "generating")]

    _work_all(worker_engine, api_settings, FakeGateway())
    doc = owner.call("GET", f"/workspaces/{ws}/documents/{doc_id}").json()
    assert doc["status"] == "draft" and doc["current_version"] == 1
    assert doc["title"] == "Make the reported flow reliable"
    assert doc["source_title"] == run["item"]["title"]
    assert doc["source_in_current_run"] is True
    assert [s["key"] for s in doc["sections"]] == list(prd.SECTION_KEYS)
    assert doc["issues_list"] == [] and doc["issues"] == 0
    assert doc["prompt_version"] == "1.0.0" and doc["facts"]
    codes = {e["code"] for e in doc["evidence"]}
    assert codes and set(prd.MARKER.findall(doc["sections"][0]["markdown"])) <= codes
    assert all("@" not in e["text"] for e in doc["evidence"])  # masked text only
    calls = _rows(owner_engine, ws, "SELECT outcome FROM llm_call_records WHERE call_id = 'CP-06'")
    assert [c[0] for c in calls] == ["ok"]
    used = doc["tokens"]  # IMP-82: the fake model counts 3 prompt and 4 output tokens a call
    assert used["parts"]["prd"] == {
        "calls": 1,
        "prompt_tokens": 3,
        "output_tokens": 4,
        "uncounted": 0,
    }
    assert used["calls"] == sum(p["calls"] for p in used["parts"].values())

    sections = [{"key": s["key"], "markdown": s["markdown"]} for s in doc["sections"]]
    sections[1]["markdown"] += "\n- Customers love it. [E42]\n- Nobody said this."
    body = {"base_version": 1, "title": "Checkout PRD", "sections": sections}
    edited = owner.call("PATCH", f"/workspaces/{ws}/documents/{doc_id}", json=body)
    assert edited.status_code == 200, edited.text
    assert edited.json()["current_version"] == 2 and edited.json()["title"] == "Checkout PRD"
    assert [i["kind"] for i in edited.json()["issues_list"]] == [
        "unknown_citation",
        "uncited_statement",
        "uncited_statement",
    ]
    stale = owner.call("PATCH", f"/workspaces/{ws}/documents/{doc_id}", json=body)
    assert (stale.status_code, stale.json()["error"]["code"]) == (409, "version_conflict")
    shuffled = {**body, "base_version": 2, "sections": sections[::-1]}
    assert (
        owner.call("PATCH", f"/workspaces/{ws}/documents/{doc_id}", json=shuffled).status_code
        == 422
    )

    export = owner.call("GET", f"/workspaces/{ws}/documents/{doc_id}/export")
    assert export.status_code == 200
    assert export.headers["content-type"].startswith("text/markdown")
    assert 'filename="checkout-prd.md"' in export.headers["content-disposition"]
    assert export.text.startswith("# Checkout PRD") and "## Citation flags" in export.text

    # When its pain point is no longer in the latest analysis, the PRD says so (and stays).
    with owner_engine.begin() as conn:
        conn.execute(
            text("UPDATE workspaces SET current_analysis_run_id = NULL WHERE id = :ws"), {"ws": ws}
        )
    listed = owner.call("GET", f"/workspaces/{ws}/documents").json()["items"]
    assert [(d["id"], d["source_in_current_run"]) for d in listed] == [(doc_id, False)]


@pytest.mark.db
def test_a_draft_that_keeps_citing_unknown_records_is_not_saved(
    run: dict[str, Any], worker_engine: Engine, api_settings: Settings, owner_engine: Engine
) -> None:
    doc_id = _start(run).json()["resource_id"]
    _work_all(worker_engine, api_settings, FakeGateway(bad_cp06=True))
    doc = run["owner"].call("GET", f"/workspaces/{run['ws']}/documents/{doc_id}").json()
    assert doc["status"] == "generation_failed" and doc["sections"] == []
    calls = _rows(
        owner_engine, run["ws"], "SELECT outcome FROM llm_call_records WHERE call_id = 'CP-06'"
    )
    assert [c[0] for c in calls] == ["invalid_output"] * 3  # two retries, then refused
    export = run["owner"].call("GET", f"/workspaces/{run['ws']}/documents/{doc_id}/export")
    assert export.status_code == 409


@pytest.mark.parametrize(
    ("trend", "line"),
    [
        ("undated", "Trend over recent weeks: not known, the records carry no dates"),
        ("flat", "Trend over recent weeks: steady"),
        ("up", "Trend over recent weeks: rising"),
    ],
)
def test_the_facts_never_call_undated_records_steady(trend: str, line: str) -> None:
    item = PriorityOut.model_construct(
        sources={"review": 3},
        impact=SimpleNamespace(reasons=[]),
        record_count=3,
        known_customers=0,
        trend=trend,
        rank=1,
        score=4.5,
    )
    assert line in prd.facts(item, 10)
