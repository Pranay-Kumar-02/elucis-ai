"""User stories for PRDs (IMP-71, proposed): the citation and number rules, assembly, the edit
check and the export; then the CP-06 stories step through the job queue with the fake gateway,
from a PRD and together with a new PRD."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from sqlalchemy import Engine

from elucis.ai.prompts import CP06_STORIES, Cp06StoriesOut
from elucis.core.config import Settings
from elucis.modules.analysis.tasks import OutputRuleError
from elucis.modules.documents import prd
from tests.conftest import ApiClient
from tests.fakes import FakeGateway
from tests.test_prd import _start, _work_all, run  # noqa: F401 - shared fixture
from tests.test_themes import _rows, analysed  # noqa: F401 - shared fixture

Browser = Callable[[], ApiClient]
FACTS = ["Supporting records: 1,201 (reviews: 1,201)", "Priority: rank 2 of 9 by RICE score 40.2"]
CODES = frozenset({"E1", "E2", "E3"})


def _out(**over: Any) -> Cp06StoriesOut:
    story: dict[str, Any] = {
        "as_a": "As a customer paying on mobile",
        "i_want": "I want to pay without the screen freezing",
        "so_that": "so that I can place my order.",
        "evidence": ["E1", "E2", "E1"],
        "criteria": [
            {
                "given": "a customer has items in the basket",
                "when": "they tap Pay",
                "then": "The payment completes or fails with a reason.",
            }
        ],
    }
    second = {**story, "as_a": "support agent", "evidence": ["E3"]}
    return Cp06StoriesOut.model_validate({"stories": [{**story, **over}, second]})


# ---------------------------------------------------------------- rules
def test_stories_citing_given_records_with_known_numbers_pass() -> None:
    out = _out(so_that="the 1,201 reviewers stop reporting it (E1)")
    prd.check_stories_output(out, codes=CODES, fact_lines=FACTS)


@pytest.mark.parametrize(
    ("over", "message"),
    [
        ({"evidence": ["E9"]}, "not given"),
        ({"evidence": []}, "cites no record"),
        (
            {
                "criteria": [
                    {"given": "a basket", "when": "they pay", "then": "it takes 30 seconds"}
                ]
            },
            "numbers not among the facts or requirements",
        ),
    ],
)
def test_unknown_ids_uncited_stories_and_invented_numbers_are_refused(
    over: dict[str, Any], message: str
) -> None:
    with pytest.raises(OutputRuleError, match=message):
        prd.check_stories_output(_out(**over), codes=CODES, fact_lines=FACTS)


def test_numbers_restated_from_the_requirements_are_allowed() -> None:
    out = _out(so_that="help is there 24/7")
    with pytest.raises(OutputRuleError, match=r"\['24', '7'\]"):
        prd.check_stories_output(out, codes=CODES, fact_lines=FACTS)
    prd.check_stories_output(
        out, codes=CODES, fact_lines=FACTS, requirements="- Support is reachable 24/7."
    )


def test_assembled_stories_drop_repeated_prefixes_and_duplicate_citations() -> None:
    story = prd.assemble_stories(_out())[0]
    assert story == {
        "as_a": "customer paying on mobile",
        "i_want": "pay without the screen freezing",
        "so_that": "place my order",
        "evidence": ["E1", "E2"],
        "criteria": [
            {
                "given": "a customer has items in the basket",
                "when": "they tap Pay",
                "then": "the payment completes or fails with a reason",
            }
        ],
    }
    assert prd.story_sentence(story) == (
        "As a customer paying on mobile, I want to pay without the screen freezing, "
        "so that I can place my order."
    )
    assert prd.check_stories(prd.assemble_stories(_out()), CODES) == []


@pytest.mark.parametrize(
    "so_that",
    [
        "to authenticate after app updates",
        "To authenticate after app updates.",
        "so that I can to authenticate after app updates",
        "I can to authenticate after app updates",
        "so that I can authenticate after app updates",
    ],
)
def test_a_leading_to_is_dropped_so_the_story_reads_as_a_sentence(so_that: str) -> None:
    """#70: 4 of 13 stories on Evaluation read "so that I can to authenticate"."""
    story = prd.assemble_stories(_out(so_that=so_that))[0]
    assert story["so_that"] == "authenticate after app updates"
    assert "so that I can authenticate after app updates." in prd.story_sentence(story)
    kept = prd.assemble_stories(_out(so_that="today's orders arrive on time"))[0]
    assert kept["so_that"] == "today's orders arrive on time"


def test_edited_stories_with_unknown_or_no_citations_are_flagged() -> None:
    stories = prd.assemble_stories(_out())
    stories[0]["evidence"] = ["E42"]
    stories[1]["evidence"] = []
    issues = prd.check_stories(stories, CODES)
    assert [(i.section, i.kind) for i in issues] == [
        ("stories", "unknown_citation"),
        ("stories", "uncited_statement"),
        ("stories", "uncited_statement"),
    ]


def test_the_stories_input_has_the_requirements_facts_and_records_but_no_markers() -> None:
    sections = [
        {"key": "problem", "title": "Problem", "markdown": "- Checkout freezes. [E1]"},
        {"key": "requirements", "title": "Requirements", "markdown": "- Payment finishes."},
    ]
    pack = [{"code": "E1", "text": "Spins forever."}]
    content = prd.stories_content(
        product="Shop", title="Reliable checkout", fact_lines=FACTS, sections=sections, pack=pack
    )
    assert "Problem:\n- Checkout freezes." in content and "[E1]" not in content
    assert "Requirements:\n- Payment finishes." in content
    assert f"- {FACTS[0]}" in content
    assert '<customer_feedback id="E1">Spins forever.</customer_feedback>' in content


def test_markdown_export_lists_the_stories_with_their_criteria() -> None:
    stories = prd.assemble_stories(_out())
    text = prd.to_markdown(
        "Reliable checkout",
        [{"key": "problem", "title": "Problem", "markdown": "- Freezes. [E1]"}],
        [],
        [
            {
                "section": "stories",
                "kind": "uncited_statement",
                "detail": "Story 2 cites no evidence",
            }
        ],
        stories,
    )
    assert (
        "## User stories\n\n### Story 1\n\nAs a customer paying on mobile, I want to pay without "
        "the screen freezing, so that I can place my order. [E1] [E2]\n\nAcceptance criteria:"
        "\n\n- **Given** a customer has items in the basket, **when** they tap Pay, **then** "
        "the payment completes or fails with a reason." in text
    )
    assert "- User stories: Story 2 cites no evidence" in text
    assert text.index("## User stories") < text.index("## Citation flags")


# ---------------------------------------------------------------- API and job
def _doc(run: dict[str, Any], doc_id: str) -> dict[str, Any]:  # noqa: F811
    response = run["owner"].call("GET", f"/workspaces/{run['ws']}/documents/{doc_id}")
    assert response.status_code == 200, response.text
    return dict(response.json())


def _stories(run: dict[str, Any], doc_id: str, who: ApiClient | None = None) -> Any:  # noqa: F811
    client = who or run["owner"]
    return client.call("POST", f"/workspaces/{run['ws']}/documents/{doc_id}/stories")


@pytest.mark.db
def test_stories_are_written_for_a_prd_then_edited_and_exported(
    run: dict[str, Any],  # noqa: F811
    worker_engine: Engine,
    api_settings: Settings,
    owner_engine: Engine,
    browser: Browser,
) -> None:
    owner, ws = run["owner"], run["ws"]
    doc_id = _start(run).json()["resource_id"]
    early = _stories(run, doc_id)
    assert (early.status_code, early.json()["error"]["code"]) == (409, "not_editable")
    _work_all(worker_engine, api_settings, FakeGateway())
    prd_doc = _doc(run, doc_id)
    assert prd_doc["current_version"] == 1 and prd_doc["stories"] == []
    assert prd_doc["stories_status"] == "none"

    viewer = browser()
    email = viewer.sign_up()
    assert owner.call("POST", f"/workspaces/{ws}/members", json={"email": email}).status_code == 201
    assert _stories(run, doc_id, viewer).status_code == 403  # Editors only

    started = _stories(run, doc_id)
    assert started.status_code == 202, started.text
    assert started.json()["resource_id"] == doc_id
    again = _stories(run, doc_id)
    assert (again.status_code, again.json()["error"]["code"]) == (409, "generation_in_progress")
    assert _doc(run, doc_id)["stories_status"] == "writing"

    _work_all(worker_engine, api_settings, FakeGateway())
    doc = _doc(run, doc_id)
    assert doc["current_version"] == 2 and doc["change_note"] == "User stories written"
    assert doc["stories_status"] == "none" and doc["stories_prompt_version"] == CP06_STORIES.version
    assert doc["sections"] == prd_doc["sections"] and doc["issues_list"] == []
    codes = {e["code"] for e in doc["evidence"]}
    assert len(doc["stories"]) == 2
    for story in doc["stories"]:
        assert story["evidence"] and set(story["evidence"]) <= codes  # real records only
        assert not story["as_a"].lower().startswith("as a")
        assert all(c["given"] and c["when"] and c["then"] for c in story["criteria"])
    calls = _rows(
        owner_engine, ws, "SELECT outcome FROM llm_call_records WHERE call_id = 'CP-06/stories'"
    )
    assert [c[0] for c in calls] == ["ok"]
    actions = _rows(
        owner_engine,
        ws,
        "SELECT action FROM audit_logs WHERE workspace_id = CAST(:w AS uuid)",
        w=ws,
    )
    assert ("document.stories_started",) in actions

    # Edits: a story citing an unknown record is flagged; omitting stories keeps them.
    sections = [{"key": s["key"], "markdown": s["markdown"]} for s in doc["sections"]]
    stories = [dict(s) for s in doc["stories"]]
    stories[0] = {**stories[0], "i_want": "pay in one tap", "evidence": ["E42"]}
    body = {"base_version": 2, "title": doc["title"], "sections": sections, "stories": stories}
    edited = owner.call("PATCH", f"/workspaces/{ws}/documents/{doc_id}", json=body)
    assert edited.status_code == 200, edited.text
    assert edited.json()["stories"][0]["i_want"] == "pay in one tap"
    assert [(i["section"], i["kind"]) for i in edited.json()["issues_list"]] == [
        ("stories", "unknown_citation"),
        ("stories", "uncited_statement"),
    ]
    kept = {"base_version": 3, "title": doc["title"], "sections": sections}
    again_edited = owner.call("PATCH", f"/workspaces/{ws}/documents/{doc_id}", json=kept)
    assert again_edited.json()["stories"] == edited.json()["stories"]

    export = owner.call("GET", f"/workspaces/{ws}/documents/{doc_id}/export").text
    assert "## User stories" in export and "I want to pay in one tap" in export
    assert "**Given**" in export and "- User stories: Story 1: [E42]" in export


@pytest.mark.db
def test_stories_that_keep_inventing_numbers_are_not_saved(
    run: dict[str, Any],  # noqa: F811
    worker_engine: Engine,
    api_settings: Settings,
    owner_engine: Engine,
) -> None:
    doc_id = _start(run).json()["resource_id"]
    _work_all(worker_engine, api_settings, FakeGateway())
    assert _stories(run, doc_id).status_code == 202
    _work_all(worker_engine, api_settings, FakeGateway(bad_stories=True))
    doc = _doc(run, doc_id)
    assert doc["stories_status"] == "failed"
    assert doc["current_version"] == 1 and doc["stories"] == []  # the PRD is unchanged
    calls = _rows(
        owner_engine,
        run["ws"],
        "SELECT outcome FROM llm_call_records WHERE call_id = 'CP-06/stories'",
    )
    assert [c[0] for c in calls] == ["invalid_output"] * 3
    assert _stories(run, doc_id).status_code == 202  # can be tried again


@pytest.mark.db
def test_a_request_group_gets_a_prd_and_its_stories_in_one_job(
    run: dict[str, Any],  # noqa: F811
    worker_engine: Engine,
    api_settings: Settings,
) -> None:
    items = run["owner"].call("GET", f"/workspaces/{run['ws']}/priorities").json()["items"]
    item = next(i for i in items if i["kind"] == "request")
    path = f"/workspaces/{run['ws']}/priorities/request/{item['id']}/prd?stories=true"
    started = run["owner"].call("POST", path)
    assert started.status_code == 202, started.text
    doc_id = started.json()["resource_id"]
    assert _doc(run, doc_id)["stories_status"] == "writing"
    _work_all(worker_engine, api_settings, FakeGateway())
    doc = _doc(run, doc_id)
    assert doc["status"] == "draft" and doc["current_version"] == 2
    assert len(doc["stories"]) == 2 and doc["stories_status"] == "none"
    assert (
        doc["prompt_version"] == "1.0.0" and doc["stories_prompt_version"] == CP06_STORIES.version
    )
