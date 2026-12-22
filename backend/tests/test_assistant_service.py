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
from elucis.modules.assistant import service, tools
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

LIST_THEMES = {
    "question_type": "about_this_feedback",
    "calls": [{"tool": "list_themes", "query": "", "code": ""}],
}
SEARCH = {
    "question_type": "about_this_feedback",
    "calls": [{"tool": "search_records", "query": "checkout fails at payment", "code": ""}],
}


def _chat_calls(answer: dict[str, Any]) -> list[str]:
    """The answer's chat model calls, without the embeddings of search phrases."""
    return [c["call_id"] for c in answer["model_calls"] if c["call_id"] != "EMBED"]


def KEEP(*kept: int) -> dict[str, Any]:  # noqa: N802 - reads like the constants above
    """A CP-09 relevance reply keeping the given records (numbered from 1)."""
    return {"subject": "checkout payment failures", "about": [n in kept for n in range(1, 5)]}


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
    assert _chat_calls(answer) == ["CP-09/plan", "CP-09/answer"]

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


def test_a_statement_in_the_wrong_shape_is_counted_and_sent_to_the_fix_call(
    ready: dict[str, Any], api_engine: Engine
) -> None:
    """Citing a theme code instead of a quote code fails the schema: never shown, never
    silently lost; the reply schema the model got only allowed the codes it read."""
    gateway = ScriptedGateway(
        plans=[SEARCH],
        answer=lambda _: {
            "status": "answer",
            "statements": [{"text": "Checkout fails for customers.", "cite": ["T1"]}],
        },
    )
    events = _ask(api_engine, ready, gateway)
    assert _shown(events) == []
    answer = _final(events)
    assert answer["kind"] == "insufficient" and answer["removed"] == 1
    fix_message = next(content for call, content in gateway.seen if call == "Cp09Fix")
    assert "it cites no record" in fix_message
    schema = gateway.schemas[0]
    assert schema is not None
    allowed = schema["$defs"]["Cp09Statement"]["properties"]["cite"]["items"]["enum"]
    assert (
        allowed
        == quote_codes(next(c for call, c in gateway.seen if call == "Cp09Answer"))[: len(allowed)]
        and len(allowed) >= 1
    )
    assert all(code.startswith("E") for code in allowed)


def test_two_items_read_one_by_one_get_a_counts_chart_from_the_tools(
    ready: dict[str, Any], api_engine: Engine
) -> None:
    compare = {
        "question_type": "about_this_feedback",
        "calls": [
            {"tool": "get_theme", "query": "", "code": "T1"},
            {"tool": "get_theme", "query": "", "code": "T2"},
        ],
    }
    gateway = ScriptedGateway(
        plans=[compare],
        answer=lambda c: {
            "status": "answer",
            "statements": [{"text": "Both themes have complaints.", "cite": [quote_codes(c)[0]]}],
            "chart": None,
        },
    )
    answer = _final(_ask(api_engine, ready, gateway, question="Compare the first two themes."))
    chart = answer["chart"]
    assert chart["kind"] == "counts" and [i["code"] for i in chart["items"]] == ["T1", "T2"]
    assert all(i["record_count"] >= 1 for i in chart["items"])


def test_a_real_number_given_to_the_wrong_item_is_refused(
    ready: dict[str, Any], api_engine: Engine
) -> None:
    """Another item's figure is a real fact but a false statement about this item."""
    compare = {
        "question_type": "about_this_feedback",
        "calls": [
            {"tool": "get_theme", "query": "", "code": "T1"},
            {"tool": "get_theme", "query": "", "code": "T2"},
        ],
    }

    def answer(content: str) -> dict[str, Any]:
        first, second = (r["result"] for r in results_of(content)[:2])
        own = set(re.findall(r"\d+", " ".join(first["facts"]) + " " + first["name"]))
        other = next(n for n in re.findall(r"\d+", " ".join(second["facts"])) if n not in own)
        cite = [first["quotes"][0]["code"]]
        return {
            "status": "answer",
            "statements": [{"text": f"{first['name']} has {other} records.", "cite": cite}],
        }

    gateway = ScriptedGateway(plans=[compare], answer=answer)
    events = _ask(api_engine, ready, gateway, question="Compare the first two themes.")
    assert _shown(events) == []
    assert _final(events)["removed"] == 1
    fix_message = next(content for call, content in gateway.seen if call == "Cp09Fix")
    assert "are not facts of" in fix_message


def test_a_search_with_no_close_match_shows_the_closest_records_without_an_answer(
    ready: dict[str, Any], api_engine: Engine
) -> None:
    """Below the similarity floor nothing is evidence: the model is not asked to answer from
    loosely related records; the person sees "Not enough evidence" and what was nearest."""
    far = {
        "question_type": "about_this_feedback",
        "calls": [{"tool": "search_records", "query": "zebra crossing umbrellas", "code": ""}],
    }
    gateway = ScriptedGateway(plans=[far], answer=lambda _: {"status": "answer", "statements": []})
    events = _ask(api_engine, ready, gateway, question="Do people like zebra umbrellas?")
    answer = _final(events)
    assert answer["kind"] == "insufficient" and answer["text"] == service.INSUFFICIENT
    assert [call for call, _ in gateway.seen] == ["Cp09Plan"]  # no answer turn at all
    assert 1 <= len(answer["evidence"]) <= 3
    assert not any(e["cited"] for e in answer["evidence"])
    assert answer["tools"][0]["records"] == 0


def test_a_search_gives_only_the_records_the_relevance_check_keeps(
    ready: dict[str, Any], api_engine: Engine
) -> None:
    """Above the floor a search waits for the relevance check (IMP-68), which sees the
    person's question, never the planner's search phrase; the records it keeps are the
    only evidence the answer turn sees, coded from E1."""
    gateway = ScriptedGateway(
        plans=[SEARCH],
        relevant=[KEEP(2, 4)],
        answer=lambda c: {
            "status": "answer",
            "statements": [{"text": "Checkout fails at payment.", "cite": [quote_codes(c)[0]]}],
        },
    )
    events = _ask(api_engine, ready, gateway)
    answer = _final(events)
    assert [call for call, _ in gateway.seen] == ["Cp09Plan", "Cp09Relevance", "Cp09Answer"]
    check = gateway.seen[1][1]
    assert check.startswith("Question: Why are customers unhappy with checkout?\n\nRecords:\n")
    assert "checkout fails at payment" not in check  # the plan's search phrase
    listed = re.findall(r"^(\d+)\. \"", check, re.MULTILINE)
    assert len(listed) >= 4 and listed[0] == "1"
    results = results_of(gateway.seen[2][1])[0]["result"]["results"]
    assert [r["code"] for r in results] == ["E1", "E2"]  # records 2 and 4 of the check
    assert answer["kind"] == "answer" and answer["tools"][0]["records"] == 2
    assert _chat_calls(answer) == ["CP-09/plan", "CP-09/relevance", "CP-09/answer"]
    # IMP-82: the search's embeddings are recorded too, and every call's tokens are totalled.
    embeds = [c for c in answer["model_calls"] if c["call_id"] == "EMBED"]
    assert embeds and all(c["model"] != answer["model"] for c in embeds)
    tokens = answer["tokens"]
    assert tokens["calls"] == len(answer["model_calls"]) and tokens["uncounted"] == 0
    assert tokens["prompt_tokens"] == sum(c["prompt_tokens"] for c in answer["model_calls"])
    assert any(e.name == "status" and e.data["label"] == "Checking the records fit" for e in events)


@pytest.mark.parametrize("reply", [KEEP(), None], ids=["none-relevant", "invalid"])
def test_a_search_with_no_relevant_record_is_not_enough_evidence(
    ready: dict[str, Any], api_engine: Engine, reply: dict[str, Any] | None
) -> None:
    """None kept, or a reply the schema refuses (fails closed): no answer turn, and the
    person sees "Not enough evidence" with the nearest records, none cited."""
    gateway = ScriptedGateway(plans=[SEARCH], relevant=[reply] if reply else [])
    answer = _final(_ask(api_engine, ready, gateway))
    assert [call for call, _ in gateway.seen] == ["Cp09Plan", "Cp09Relevance"]
    assert answer["kind"] == "insufficient" and answer["text"] == service.INSUFFICIENT
    assert 1 <= len(answer["evidence"]) <= 3 and not any(e["cited"] for e in answer["evidence"])
    outcome = [c for c in answer["model_calls"] if c["call_id"] != "EMBED"][1]["outcome"]
    assert outcome == ("ok" if reply else "invalid_output")


def test_out_of_scope_questions_get_a_short_refusal_without_tools(
    ready: dict[str, Any], api_engine: Engine
) -> None:
    gateway = ScriptedGateway(plans=[{"question_type": "unrelated", "calls": []}])
    events = _ask(api_engine, ready, gateway, question="What is the capital of France?")
    answer = _final(events)
    assert answer["kind"] == "out_of_scope" and answer["text"] == service.OUT_OF_SCOPE
    assert answer["tools"] == [] and [e for e in events if e.name == "tool"] == []
    assert [call for call, _ in gateway.seen] == ["Cp09Plan"]


def test_a_question_below_the_workspace_gate_finds_nothing_whatever_the_search_phrase(
    ready: dict[str, Any], api_engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """IMP-68: a planner that shortens "refunds for hotel bookings" to "refunds" finds close
    matches about something else. The person's own question must match the workspace at
    least as well as the calibration questions plus the margin; here a calibration question
    about checkout makes the gate unreachable, so the search finds nothing and no model is
    asked to judge or answer."""
    monkeypatch.setattr(tools, "_gates", {})
    monkeypatch.setattr(tools, "CALIBRATION", ("Why does checkout fail?",))
    gateway = ScriptedGateway(plans=[SEARCH])
    answer = _final(_ask(api_engine, ready, gateway))
    assert [call for call, _ in gateway.seen] == ["Cp09Plan"]
    assert answer["kind"] == "insufficient" and answer["tools"][0]["records"] == 0
    assert 1 <= len(answer["evidence"]) <= 3 and not any(e["cited"] for e in answer["evidence"])
    (gate,) = tools._gates.values()
    assert gate > 1.0  # a near-perfect match plus the margin


def test_a_question_about_customers_the_planner_calls_unrelated_is_searched(
    ready: dict[str, Any], api_engine: Engine
) -> None:
    """IMP-68: the planner sometimes refuses "printer support" in a workspace without it;
    a question plainly about customers is searched instead, so the reply says what was
    found. Questions about other workspaces stay refused."""
    unrelated = {"question_type": "unrelated", "calls": []}
    gateway = ScriptedGateway(plans=[unrelated], relevant=[KEEP()])
    question = "How many customers asked for printer support?"
    answer = _final(_ask(api_engine, ready, gateway, question=question))
    assert answer["kind"] == "insufficient"
    assert answer["tools"][0]["tool_name"] == "search_records"
    assert answer["tools"][0]["arguments"] == {"query": question}
    for refused in ("What are the themes in my other workspaces?", "Who won the World Cup?"):
        assert not service._about_feedback(refused)
    assert service._about_feedback("Do users complain about the smartwatch app?")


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
        "question_type": "about_this_feedback",
        "calls": [{"tool": "get_theme", "query": "", "code": "T1", "workspace_id": other_ws}],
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


def test_a_misspelt_name_is_offered_to_the_planner_and_shown_as_read(
    ready: dict[str, Any], api_engine: Engine
) -> None:
    """IMP-81: the planner is told which item a misspelt word may name; the question itself
    is stored and answered as typed, and the reply says how it was read."""
    themes = ready["owner"].call("GET", f"/workspaces/{ready['ws']}/themes").json()["items"]
    word = next(w for t in themes for w in t["name"].split() if len(w) >= 6 and w.isalpha())
    typo = word[0] + word[2:]  # drop the second letter, keep the first
    question = f"What do customers say about {typo.lower()}?"
    gateway = ScriptedGateway(plans=[LIST_THEMES], answer=lambda _c: {"status": "insufficient"})
    answer = _final(_ask(api_engine, ready, gateway, question=question))
    plan_message = gateway.seen[0][1]
    assert plan_message.endswith(f"Question: {question}")  # asked as typed
    assert f'read "{typo.lower()}" as "{word.lower()}"' in plan_message
    assert answer["read_as"] == [{"typed": typo.lower(), "read": word.lower()}]

    plain = ScriptedGateway(plans=[LIST_THEMES], answer=lambda _c: {"status": "insufficient"})
    answer = _final(_ask(api_engine, ready, plain, question=f"What about {word}?"))
    assert "misspelt" not in plain.seen[0][1] and answer["read_as"] == []


def test_a_search_phrase_copied_with_the_typo_is_searched_as_read(
    ready: dict[str, Any], api_engine: Engine
) -> None:
    """IMP-81: the planner often copies a misspelt word into its search phrase; the search
    runs with the word as read, and the reply records the search it really ran."""
    themes = ready["owner"].call("GET", f"/workspaces/{ready['ws']}/themes").json()["items"]
    word = next(w for t in themes for w in t["name"].split() if len(w) >= 6 and w.isalpha())
    typo = word[0] + word[2:]
    plan = {
        "question_type": "about_this_feedback",
        "calls": [{"tool": "search_records", "query": f"{typo.lower()} problems", "code": ""}],
    }
    gateway = ScriptedGateway(plans=[plan], answer=lambda _c: {"status": "insufficient"})
    answer = _final(_ask(api_engine, ready, gateway, question=f"Any {typo.lower()} problems?"))
    assert answer["tools"][0]["arguments"]["query"] == f"{word.lower()} problems"


def test_a_count_phrase_copied_with_the_typo_counts_the_item_it_names() -> None:
    """#138: the planner copies the typo into a count phrase ("accnt suspended no reason"),
    which matches no record as a literal; read as the workspace's words, the phrase names
    one offered item (two shared words, a clear best), and that item is counted."""
    run = service._Run(None, "accnt suspended no reason complaints count?", "m", 0.0, lambda: 0.0)  # type: ignore[arg-type]
    run.read_as = [("accnt", "account")]
    run.hinted = [
        ("T5", "Account suspension without clear reason"),
        ("T2", "Account hacked and cannot recover"),
    ]

    def plan(query: str, code: str = "") -> service.Cp09Plan:
        call = service.PlanCall(tool="count_records", query=query, code=code)
        return service.Cp09Plan(question_type="about_this_feedback", calls=[call])

    spelt = service._spelt(plan("accnt suspended no reason"), run).calls[0]
    assert (spelt.code, spelt.query) == ("T5", "")
    # One shared word is not enough, and a tie names no item: the phrase is only corrected.
    assert service._spelt(plan("accnt locked"), run).calls[0].query == "account locked"
    run.hinted.append(("G1", "Explain account suspension reason"))
    tie = service._spelt(plan("accnt suspended no reason"), run).calls[0]
    assert (tie.code, tie.query) == ("", "account suspended no reason")
    # Without a typo in the question, the planner's phrase is left as written.
    run.read_as = []
    assert service._spelt(plan("accnt suspended"), run).calls[0].query == "accnt suspended"


def test_a_count_of_one_named_theme_reads_that_theme_so_its_size_is_bound(
    ready: dict[str, Any], api_engine: Engine
) -> None:
    """IMP-81: "how many" about one theme reads the theme's detail, whose facts carry its own
    record count, instead of an unbound "N matching records"."""
    plan = {
        "question_type": "about_this_feedback",
        "calls": [{"tool": "count_records", "query": "", "code": "T1"}],
    }
    gateway = ScriptedGateway(plans=[plan], answer=lambda _c: {"status": "insufficient"})
    answer = _final(_ask(api_engine, ready, gateway, question="How many records in T1?"))
    assert [t["tool_name"] for t in answer["tools"]] == ["get_theme"]
    assert answer["tools"][0]["arguments"] == {"theme": "T1"}
