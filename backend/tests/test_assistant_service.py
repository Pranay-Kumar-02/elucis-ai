"""The assistant loop (IMP-64) with a scripted model on an analysed workspace (marker ``db``).

Each test makes the model do one thing, right or wrong, and checks what the user would see
and what is stored: only statements that pass the checks are shown, fabricated citations,
misquotes and invented numbers are refused (one fix call, then dropped), the workspace
comes from the session whatever the model writes, and the deadline is enforced.
"""

from __future__ import annotations

import json
import re
import uuid
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from sqlalchemy import Engine

from elucis.core.config import Settings
from elucis.core.errors import NoAnalysisError
from elucis.modules.assistant import service
from elucis.modules.assistant.service import Event, ask
from elucis.modules.identity.context import Principal, WorkspaceContext
from tests.assistant_fakes import (
    ScriptedGateway,
    bound_sessions,
    first_fact,
    new_chat,
    quote_codes,
    results_of,
)
from tests.conftest import ApiClient
from tests.fakes import STATS, FakeGateway
from tests.test_themes import _rows, _run, _work, analysed  # noqa: F401 - shared fixture

Browser = Callable[[], ApiClient]
pytestmark = pytest.mark.db

LIST_THEMES = {"scope": "workspace", "calls": [{"tool": "list_themes", "args": {}}], "more": False}
SEARCH = {
    "scope": "workspace",
    "calls": [{"tool": "search_records", "args": {"query": "checkout fails at payment"}}],
    "more": False,
}


@pytest.fixture
def ready(
    analysed: dict[str, Any],  # noqa: F811 - the shared fixture
    worker_engine: Engine,
    api_settings: Settings,
) -> dict[str, Any]:
    _run(analysed["owner"], analysed["ws"])
    _work(worker_engine, api_settings, FakeGateway())
    user = analysed["owner"].call("GET", "/auth/me").json()["user"]["id"]
    return {**analysed, "user_id": uuid.UUID(user)}


def _ask(
    api_engine: Engine,
    ready: dict[str, Any],
    gateway: ScriptedGateway,
    question: str = "Why are customers unhappy with checkout?",
    clock: Callable[[], float] | None = None,
) -> list[Event]:
    ws, user = uuid.UUID(ready["ws"]), ready["user_id"]
    ctx = WorkspaceContext(Principal(user, uuid.uuid4(), "token", None), ws, "viewer")
    chat = new_chat(api_engine, ws, user)
    extra = {"clock": clock} if clock else {}
    events = ask(
        ctx=ctx,
        session_id=chat,
        question=question,
        gateway=gateway,
        sessions=bound_sessions(api_engine, ws),
        model="qwen3:4b",
        **extra,
    )
    return list(events)


def _final(events: list[Event]) -> dict[str, Any]:
    assert events[-1].name in {"answer", "error"}, [e.name for e in events]
    return events[-1].data


def _shown(events: list[Event]) -> list[str]:
    return [e.data["text"] for e in events if e.name == "statement"]


def test_a_grounded_answer_streams_checked_statements_and_is_stored_with_its_trace(
    ready: dict[str, Any], api_engine: Engine, owner_engine: Engine
) -> None:
    gateway = ScriptedGateway(
        plans=[LIST_THEMES],
        answer=lambda c: {
            "status": "answer",
            "statements": [
                {"text": f"The largest theme has {first_fact(c)}.", "cite": [quote_codes(c)[0]]}
            ],
            "chart": {"kind": "counts", "items": ["T1", "T2"]},
        },
    )
    events = _ask(api_engine, ready, gateway)
    names = [e.name for e in events]
    assert names[0] == "status"  # shown at once, before any model call (NFR-04)
    assert names.index("tool") < names.index("statement") < names.index("answer")
    answer = _final(events)
    assert answer["kind"] == "answer" and answer["complete"] is True
    assert answer["text"] == _shown(events)[0] == answer["statements"][0]["text"]
    fact = answer["text"].removeprefix("The largest theme has ").removesuffix(".")
    assert fact.endswith(" records") and f'"{fact}"' in gateway.seen[-1][1]  # a tool's fact
    cited = answer["statements"][0]["citations"][0]
    assert answer["evidence"][0]["record_id"] == cited["record_id"]
    assert answer["evidence"][0]["cited"] is True
    chart = answer["chart"]
    assert chart["kind"] == "counts" and [i["code"] for i in chart["items"]] == ["T1", "T2"]
    for bar in chart["items"]:  # each count is the one the tool read for that theme
        assert f'"{bar["record_count"]} records"' in gateway.seen[-1][1]
    assert {link["kind"] for link in answer["links"]} == {"theme"}
    assert answer["tools"][0]["tool_name"] == "list_themes"
    assert [c["call_id"] for c in answer["model_calls"]] == ["CP-09/plan", "CP-09/answer"]

    ws = ready["ws"]
    stored = _rows(
        owner_engine, ws,
        "SELECT role, status, insufficient, answer, content FROM chat_messages"
        " ORDER BY created_at",
    )  # fmt: skip
    assert [r.role for r in stored] == ["user", "assistant"]
    assert stored[1].status == "complete" and stored[1].insufficient is False
    assert stored[1].answer["statements"] == answer["statements"]
    tools = _rows(
        owner_engine, ws, "SELECT tool_name, outcome, evidence_ids FROM tool_call_records"
    )
    assert [(t.tool_name, t.outcome) for t in tools] == [("list_themes", "ok")]
    assert tools[0].evidence_ids  # the quotes it returned, by record ID
    calls = _rows(owner_engine, ws, "SELECT call_id, outcome FROM llm_call_records"
                  " WHERE call_id LIKE 'CP-09%'")  # fmt: skip
    assert sorted((c.call_id, c.outcome) for c in calls) == [
        ("CP-09/answer", "ok"),
        ("CP-09/plan", "ok"),
    ]
    audit = _rows(
        owner_engine, ws, "SELECT details FROM audit_logs WHERE action = 'assistant.answered'"
    )
    assert audit[0].details == {"reason": "answer", "tools": 1}


def test_a_fabricated_citation_is_refused_retried_once_then_dropped_with_evidence_shown(
    ready: dict[str, Any], api_engine: Engine
) -> None:
    made_up = {"text": "Checkout fails for many customers.", "cite": ["E99"]}
    gateway = ScriptedGateway(
        plans=[SEARCH],
        answer=lambda _: {"status": "answer", "statements": [made_up]},
        fixes=[{"statements": [{**made_up, "cite": ["E98"]}]}],
    )
    events = _ask(api_engine, ready, gateway)
    assert _shown(events) == []  # never shown, not even for a moment
    answer = _final(events)
    assert answer["kind"] == "insufficient"
    assert answer["text"] == service.INSUFFICIENT
    assert answer["removed"] == 1
    assert answer["evidence"] and not any(e["cited"] for e in answer["evidence"])  # what was found
    fix_message = next(content for call, content in gateway.seen if call == "Cp09Fix")
    assert "E99, which no tool returned" in fix_message


def test_a_misquote_gets_one_fix_and_the_fixed_statement_is_shown(
    ready: dict[str, Any], api_engine: Engine
) -> None:
    def exact(content: str) -> dict[str, Any]:
        first = results_of(content)[0]["result"]["results"][0]
        return {
            "statements": [
                {
                    "text": "Customers say checkout fails.",
                    "cite": [first["code"]],
                    "quote": first["text"][:20],
                }
            ]
        }

    gateway = ScriptedGateway(
        plans=[SEARCH],
        answer=lambda c: {
            "status": "answer",
            "statements": [
                {
                    "text": "Customers say checkout fails.",
                    "cite": [quote_codes(c)[0]],
                    "quote": "checkout is totally broken",
                }
            ],
        },
        fixes=[exact],
    )
    events = _ask(api_engine, ready, gateway)
    labels = [e.data.get("label") for e in events if e.name == "status"]
    assert "Checking the answer again" in labels
    assert _shown(events) == ["Customers say checkout fails."]
    answer = _final(events)
    assert answer["kind"] == "answer" and answer["removed"] == 0
    assert answer["evidence"][0]["phrase"] == answer["statements"][0]["quote"]


def test_numbers_from_record_text_or_nowhere_are_refused(
    ready: dict[str, Any], api_engine: Engine
) -> None:
    """Prompt injection or a slip: '9,999 customers' and 'screen 11' style figures that are not
    computed facts never reach the user, even when the cited record contains them."""

    gateway = ScriptedGateway(plans=[SEARCH])

    def answer(content: str) -> dict[str, Any]:
        found = results_of(content)[0]["result"]["results"]
        known = set(re.findall(r"\d+", gateway.seen[0][1]))  # every number the plan saw
        code, digits = next(
            (r["code"], w)
            for r in found
            for w in r["text"].split()
            if w.isdigit() and w not in known
        )
        return {
            "status": "answer",
            "statements": [
                {"text": "9,999 customers say checkout fails.", "cite": [code]},
                {"text": f"{digits} customers report it.", "cite": [code]},  # in the record
            ],
        }

    gateway.answer = answer  # and no fix reply: the retry fails too
    events = _ask(api_engine, ready, gateway)
    assert _shown(events) == []
    answer_out = _final(events)
    assert answer_out["kind"] == "insufficient" and answer_out["removed"] == 2
    fix_message = next(content for call, content in gateway.seen if call == "Cp09Fix")
    assert "the numbers 9,999 are not in the facts" in fix_message


def test_out_of_scope_questions_get_a_short_refusal_without_tools(
    ready: dict[str, Any], api_engine: Engine
) -> None:
    gateway = ScriptedGateway(plans=[{"scope": "out_of_scope", "calls": [], "more": False}])
    events = _ask(api_engine, ready, gateway, question="What is the capital of France?")
    answer = _final(events)
    assert answer["kind"] == "out_of_scope" and answer["text"] == service.OUT_OF_SCOPE
    assert answer["tools"] == [] and [e for e in events if e.name == "tool"] == []
    assert [call for call, _ in gateway.seen] == ["Cp09Plan"]


def test_the_model_saying_insufficient_shows_the_closest_records_found(
    ready: dict[str, Any], api_engine: Engine
) -> None:
    gateway = ScriptedGateway(
        plans=[SEARCH], answer=lambda _: {"status": "insufficient", "statements": []}
    )
    answer = _final(_ask(api_engine, ready, gateway, question="Do people like the logo?"))
    assert answer["kind"] == "insufficient" and answer["removed"] == 0
    assert 1 <= len(answer["evidence"]) <= 3


def test_the_workspace_comes_from_the_session_whatever_the_model_writes(
    ready: dict[str, Any], api_engine: Engine, owner_engine: Engine, browser: Browser
) -> None:
    other = browser()
    other.sign_up()
    other_ws = other.call("POST", "/workspaces", json={"name": "Other"}).json()["id"]
    sneaky = {
        "scope": "workspace",
        "calls": [{"tool": "get_theme", "args": {"theme": "T1", "workspace_id": other_ws}}],
        "more": False,
    }
    gateway = ScriptedGateway(
        plans=[sneaky],  # refused by the schema: the loop falls back to a search of the question
        answer=lambda c: {
            "status": "answer",
            "statements": [{"text": "Customers say checkout fails.", "cite": [quote_codes(c)[0]]}],
        },
    )
    answer = _final(_ask(api_engine, ready, gateway))
    assert [t["tool_name"] for t in answer["tools"]] == ["search_records"]
    assert all("workspace" not in str(t["arguments"]) for t in answer["tools"])
    ids = [e["record_id"] for e in answer["evidence"]]
    here = _rows(
        owner_engine, ready["ws"],
        "SELECT count(*) AS n FROM feedback_records WHERE workspace_id = :w AND id = ANY(:ids)",
        w=ready["ws"], ids=[uuid.UUID(i) for i in ids],
    )  # fmt: skip
    assert ids and here[0].n == len(ids)


def test_the_deadline_keeps_what_was_checked_and_labels_the_answer_incomplete(
    ready: dict[str, Any], api_engine: Engine, owner_engine: Engine
) -> None:
    now = [0.0]

    class Slow(ScriptedGateway):
        def chat_stream(self, messages: list[dict[str, str]], **_: Any) -> Iterator[Any]:
            code = quote_codes(messages[-1]["content"])[0]
            first = json.dumps({"text": "Customers say checkout fails.", "cite": [code]})
            second = json.dumps({"text": "They tap pay and nothing happens.", "cite": [code]})
            yield '{"status":"answer","statements":[' + first + ","
            now[0] = service.DEADLINE_S - 1  # the clock runs out mid-statement
            yield second[:10]
            yield second[10:] + "]}"
            yield STATS

    gateway = Slow(plans=[SEARCH])
    events = _ask(api_engine, ready, gateway, clock=lambda: now[0])
    answer_out = _final(events)
    assert answer_out["complete"] is False and answer_out["incomplete_reason"] == "deadline"
    assert len(_shown(events)) == 1
    status = _rows(owner_engine, ready["ws"],
                   "SELECT status FROM chat_messages WHERE role = 'assistant'")  # fmt: skip
    assert status[0].status == "partial"


def test_an_unavailable_model_ends_with_an_error_and_a_failed_message(
    ready: dict[str, Any], api_engine: Engine, owner_engine: Engine
) -> None:
    events = _ask(api_engine, ready, ScriptedGateway(plans=[], down=True))
    assert events[-1].name == "error" and events[-1].data["code"] == "model_unavailable"
    stored = _rows(owner_engine, ready["ws"],
                   "SELECT status FROM chat_messages WHERE role = 'assistant'")  # fmt: skip
    assert stored[0].status == "failed"


def test_a_workspace_without_an_analysis_is_refused_before_any_model_call(
    api_engine: Engine, browser: Browser
) -> None:
    b = browser()
    b.sign_up()
    ws = uuid.UUID(b.call("POST", "/workspaces", json={"name": "Empty"}).json()["id"])
    user = uuid.UUID(b.call("GET", "/auth/me").json()["user"]["id"])
    gateway = ScriptedGateway(plans=[LIST_THEMES])
    ctx = WorkspaceContext(Principal(user, uuid.uuid4(), "token", None), ws, "viewer")
    chat = new_chat(api_engine, ws, user)
    events = ask(ctx=ctx, session_id=chat, question="Anything?", gateway=gateway,
                 sessions=bound_sessions(api_engine, ws), model="qwen3:4b")  # fmt: skip
    assert next(events).name == "status"
    with pytest.raises(NoAnalysisError):
        next(events)
    assert gateway.seen == []
