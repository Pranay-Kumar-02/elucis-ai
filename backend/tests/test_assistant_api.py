"""Assistant API (API-74 to API-77) over HTTP with a scripted model (marker ``db``).

The stream's event order, sessions private to their user, one question at a time per
session, Viewers allowed, no workspace in the request body, and nothing to ask before an
analysis has run.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from sqlalchemy import Engine

from elucis.core.config import Settings
from elucis.modules.assistant import router as assistant
from tests.assistant_fakes import ScriptedGateway, quote_codes
from tests.conftest import ApiClient
from tests.fakes import FakeGateway
from tests.test_themes import _run, _work, analysed  # noqa: F401 - shared fixture

Browser = Callable[[], ApiClient]
pytestmark = pytest.mark.db

PLAN = {
    "question_type": "about_this_feedback",
    "calls": [{"tool": "list_themes", "query": "", "code": ""}],
}


def _answer(content: str) -> dict[str, Any]:
    code = quote_codes(content)[0]
    return {
        "status": "answer",
        "statements": [{"text": "Customers say checkout fails.", "cite": [code]}],
    }


@pytest.fixture
def ready(
    analysed: dict[str, Any],  # noqa: F811 - the shared fixture
    worker_engine: Engine,
    api_settings: Settings,
) -> Iterator[dict[str, Any]]:
    _run(analysed["owner"], analysed["ws"])
    _work(worker_engine, api_settings, FakeGateway())
    app = analysed["owner"].http.app
    app.dependency_overrides[assistant.get_gateway_factory] = lambda: (
        lambda: ScriptedGateway(plans=[PLAN], answer=_answer)
    )
    yield analysed
    app.dependency_overrides.pop(assistant.get_gateway_factory, None)


def _events(body: str) -> list[tuple[str, dict[str, Any]]]:
    out = []
    for block in body.split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.splitlines() if ": " in line)
        if "event" in lines:
            out.append((lines["event"], json.loads(lines["data"])))
    return out


def _chat(b: ApiClient, ws: str) -> str:
    r = b.call("POST", f"/workspaces/{ws}/chat/sessions", json={})
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


def _ask(b: ApiClient, ws: str, chat: str, content: str = "Why does checkout fail?") -> Any:
    return b.call(
        "POST", f"/workspaces/{ws}/chat/sessions/{chat}/messages", json={"content": content}
    )


def test_asking_streams_steps_statements_and_the_answer_then_keeps_the_history(
    ready: dict[str, Any],
) -> None:
    owner, ws = ready["owner"], ready["ws"]
    chat = _chat(owner, ws)
    r = _ask(owner, ws, chat)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
    events = _events(r.text)
    names = [name for name, _ in events]
    assert names[0] == "status" and names[-1] == "answer"
    assert names.index("tool") < names.index("statement") < names.index("answer")
    answer = events[-1][1]
    assert answer["kind"] == "answer" and answer["text"] == "Customers say checkout fails."

    sessions = owner.call("GET", f"/workspaces/{ws}/chat/sessions").json()["items"]
    assert [(s["id"], s["title"]) for s in sessions] == [(chat, "Why does checkout fail?")]
    history = owner.call("GET", f"/workspaces/{ws}/chat/sessions/{chat}/messages").json()["items"]
    assert [m["role"] for m in history] == ["user", "assistant"]
    assert history[1]["id"] == answer["message_id"]
    assert history[1]["answer"]["statements"] == answer["statements"]
    assert history[1]["answer"]["tools"][0]["tool_name"] == "list_themes"  # how it was built

    path = f"/workspaces/{ws}/chat/messages/{answer['message_id']}/feedback"
    assert owner.call("POST", path, json={"feedback": "helpful"}).status_code == 204
    history = owner.call("GET", f"/workspaces/{ws}/chat/sessions/{chat}/messages").json()["items"]
    assert history[1]["feedback"] == "helpful"
    user_message = f"/workspaces/{ws}/chat/messages/{history[0]['id']}/feedback"
    assert owner.call("POST", user_message, json={"feedback": "helpful"}).status_code == 404


def test_viewers_can_ask_but_sessions_are_private_to_their_user(
    ready: dict[str, Any], browser: Browser
) -> None:
    owner, ws = ready["owner"], ready["ws"]
    viewer = browser()
    email = viewer.sign_up()
    assert owner.call("POST", f"/workspaces/{ws}/members", json={"email": email}).status_code == 201
    mine = _chat(viewer, ws)
    assert _events(_ask(viewer, ws, mine).text)[-1][0] == "answer"

    theirs = _chat(owner, ws)
    assert _ask(viewer, ws, theirs).status_code == 404
    assert (
        viewer.call("GET", f"/workspaces/{ws}/chat/sessions/{theirs}/messages").status_code == 404
    )
    listed = viewer.call("GET", f"/workspaces/{ws}/chat/sessions").json()["items"]
    assert [s["id"] for s in listed] == [mine]
    answer_id = _events(_ask(owner, ws, theirs).text)[-1][1]["message_id"]
    path = f"/workspaces/{ws}/chat/messages/{answer_id}/feedback"
    assert viewer.call("POST", path, json={"feedback": "incorrect"}).status_code == 404

    stranger = browser()
    stranger.sign_up()
    assert stranger.call("GET", f"/workspaces/{ws}/chat/sessions").status_code == 404


def test_the_request_cannot_name_a_workspace_and_input_is_bounded(ready: dict[str, Any]) -> None:
    owner, ws = ready["owner"], ready["ws"]
    chat = _chat(owner, ws)
    path = f"/workspaces/{ws}/chat/sessions/{chat}/messages"
    other = "00000000-0000-0000-0000-000000000001"
    assert (
        owner.call("POST", path, json={"content": "Hi there", "workspace_id": other}).status_code
        == 422
    )
    assert owner.call("POST", path, json={"content": "x"}).status_code == 422
    assert owner.call("POST", path, json={"content": "x" * 501}).status_code == 422


def test_one_question_at_a_time_per_session(ready: dict[str, Any]) -> None:
    owner, ws = ready["owner"], ready["ws"]
    chat = _chat(owner, ws)
    assistant._running.add(uuid.UUID(chat))  # as if an answer were still being written
    try:
        r = _ask(owner, ws, chat)
        assert r.status_code == 409 and r.json()["error"]["code"] == "conflict"
    finally:
        assistant._running.discard(uuid.UUID(chat))
    assert _events(_ask(owner, ws, chat).text)[-1][0] == "answer"
    assert uuid.UUID(chat) not in assistant._running  # released when the answer ends


def test_an_unavailable_model_streams_an_error_event(ready: dict[str, Any]) -> None:
    owner, ws = ready["owner"], ready["ws"]
    owner.http.app.dependency_overrides[assistant.get_gateway_factory] = lambda: (
        lambda: ScriptedGateway(plans=[], down=True)
    )
    events = _events(_ask(owner, ws, _chat(owner, ws)).text)
    assert events[-1][0] == "error" and events[-1][1]["code"] == "model_unavailable"


def test_nothing_to_ask_before_an_analysis(browser: Browser) -> None:
    b = browser()
    b.sign_up()
    ws = b.call("POST", "/workspaces", json={"name": "Empty"}).json()["id"]
    r = _ask(b, ws, _chat(b, ws))
    assert r.status_code == 409 and r.json()["error"]["code"] == "no_analysis"
