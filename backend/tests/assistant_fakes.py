"""Test helpers for the assistant (IMP-64): a scripted model and workspace-bound sessions.

``ScriptedGateway`` answers the CP-09 calls (plan and relevance by ``chat_json``, answer and
fix streamed) from scripts a test supplies, so a test
can make the model do exactly the wrong thing it wants to check (cite a record no tool
returned, misquote, invent a number, try to name a workspace). Replies are validated
against the real schemas, as ``OllamaClient.chat_json`` does, so a reply the schema refuses
raises ``InvalidModelOutputError`` just as it would with Ollama. Embeddings come from the
analysis fake. None of this is product logic.
"""

from __future__ import annotations

import json
import re
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

from pydantic import BaseModel, ValidationError
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from elucis.ai.ollama import CallStats, EmbedResult, InvalidModelOutputError
from elucis.core.errors import ModelUnavailableError
from elucis.db.engine import workspace_scope
from elucis.db.models import ChatSession
from elucis.modules.assistant.prompts import FIX, Cp09Plan, Cp09Relevance
from tests.fakes import STATS, FakeGateway

Reply = dict[str, Any] | Callable[[str], dict[str, Any]]


def results_of(content: str) -> list[dict[str, Any]]:
    """The tool results the service put in a CP-09 user message."""
    raw = content.split("Tool results:\n", 1)[1].split("\n\nFailed statements:", 1)[0]
    return list(json.loads(raw))


def quote_codes(content: str) -> list[str]:
    return re.findall(r'"code":"(E\d+)"', content)


def first_fact(content: str, suffix: str = " records") -> str:
    """The first fact ending with ``suffix`` in the tool results (a real computed figure)."""
    found = re.search(rf'"(\d[\d.,]*{re.escape(suffix)})"', content)
    assert found, f"no fact ending {suffix!r}"
    return found.group(1)


class ScriptedGateway:
    def __init__(
        self,
        *,
        plans: list[Reply],
        answer: Callable[[str], dict[str, Any] | str] | None = None,
        fixes: list[Reply] | None = None,
        relevant: list[Reply] | None = None,
        down: bool = False,
    ) -> None:
        self.plans, self.answer, self.fixes = list(plans), answer, list(fixes or [])
        # None: every record of a search is about the question (the relevance check keeps all)
        self.relevant = None if relevant is None else list(relevant)
        self.down = down
        self.seen: list[tuple[str, str]] = []  # (call, user message)
        self.schemas: list[dict[str, Any] | None] = []  # the reply schema of each streamed call
        self._embed = FakeGateway()

    def chat_json(
        self, messages: list[dict[str, str]], schema: type[BaseModel], **_: Any
    ) -> tuple[BaseModel, CallStats]:
        if self.down:
            raise ModelUnavailableError()
        content = messages[-1]["content"]
        assert schema in (Cp09Plan, Cp09Relevance), schema  # the answer and fix are streamed
        self.seen.append((schema.__name__, content))
        if schema is Cp09Relevance and self.relevant is None:
            listed = [int(n) for n in re.findall(r"^(\d+)\. ", content, re.MULTILINE)]
            return Cp09Relevance(subject="x", about=[True] * len(listed)), STATS
        script = self.plans if schema is Cp09Plan else self.relevant
        if not script:
            raise InvalidModelOutputError("no scripted reply")
        reply = script.pop(0)
        value = reply(content) if callable(reply) else reply
        try:
            return schema.model_validate(value), STATS
        except ValidationError as exc:
            raise InvalidModelOutputError(f"reply does not match {schema.__name__}") from exc

    def chat_stream(self, messages: list[dict[str, str]], **kw: Any) -> Iterator[str | CallStats]:
        self.schemas.append(kw.get("format_schema"))
        if self.down:
            raise ModelUnavailableError()
        content = messages[-1]["content"]
        value: dict[str, Any] | str
        if messages[0]["content"] == FIX.system:
            self.seen.append(("Cp09Fix", content))
            if not self.fixes:
                raise InvalidModelOutputError("no scripted reply")
            reply = self.fixes.pop(0)
            value = reply(content) if callable(reply) else reply
        else:
            self.seen.append(("Cp09Answer", content))
            assert self.answer is not None, "no scripted answer"
            value = self.answer(content)
        text = value if isinstance(value, str) else json.dumps(value)
        for i in range(0, len(text), 7):  # small pieces, as Ollama streams them
            yield text[i : i + 7]
        yield STATS

    def embed(self, texts: list[str], **kwargs: Any) -> EmbedResult:
        return self._embed.embed(texts, **kwargs)

    def close(self) -> None:
        pass


def bound_sessions(engine: Engine, workspace: uuid.UUID) -> Callable[[], Any]:
    """A factory of short sessions as ``app_api``, bound to one workspace (RLS)."""

    @contextmanager
    def factory() -> Iterator[Session]:
        with Session(engine) as db, db.begin():
            workspace_scope(db, workspace)
            yield db

    return factory


def new_chat(engine: Engine, workspace: uuid.UUID, user_id: uuid.UUID) -> uuid.UUID:
    with bound_sessions(engine, workspace)() as db:
        chat = ChatSession(workspace_id=workspace, user_id=user_id, title=None)
        db.add(chat)
        db.flush()
        return chat.id
