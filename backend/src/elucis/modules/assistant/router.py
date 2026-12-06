"""Assistant API (API-74 to API-77, D09 §3.10; streamed events IMP-64, proposed for D09 §6).

* ``POST/GET /chat/sessions``: create or list my sessions in this workspace.
* ``GET /chat/sessions/{id}/messages``: my session's history, each answer as it was shown.
* ``POST /chat/sessions/{id}/messages``: ask; Server-Sent Events while it works, then the
  checked answer. One question at a time per session (409 otherwise).
* ``POST /chat/messages/{id}/feedback``: helpful or incorrect.

Every role can use it: the assistant only reads. Sessions are private to their user; another
user's session is not found (404), as with workspaces. The answer runs in its own thread with
short workspace-bound sessions, so it finishes and is stored even if the browser leaves, and
the stream sends a keep-alive comment every 15 seconds while a model call runs.
"""

from __future__ import annotations

import json
import logging
import queue
import threading
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from elucis.ai.ollama import OllamaClient
from elucis.api.auth import DbDep, ViewerDep
from elucis.api.deps import SettingsDep
from elucis.core.config import Settings
from elucis.core.errors import AppError, ConflictError, NoAnalysisError, NotFoundError
from elucis.db.engine import session_scope, workspace_scope
from elucis.db.models import ChatMessage, ChatSession, Workspace
from elucis.modules.assistant.service import CALL_CAP_S, AssistantGateway, Event, ask
from elucis.modules.audit.recorder import record
from elucis.modules.identity.context import WorkspaceContext

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/workspaces/{ws}/chat", tags=["assistant"])

KEEP_ALIVE_S = 15.0
HISTORY_LIMIT = 200
SESSION_LIMIT = 50
_running: set[uuid.UUID] = set()  # sessions with a question in progress (one API process)
_running_lock = threading.Lock()


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SessionIn(_In):
    title: str | None = Field(default=None, max_length=120)


class SessionOut(BaseModel):
    id: uuid.UUID
    title: str | None
    created_at: datetime
    last_active_at: datetime


class SessionsOut(BaseModel):
    items: list[SessionOut]


class MessageOut(BaseModel):
    id: uuid.UUID
    role: str
    content: str
    status: str
    insufficient: bool
    feedback: str | None
    answer: dict[str, Any] | None
    created_at: datetime


class MessagesOut(BaseModel):
    items: list[MessageOut]


class AskIn(_In):
    content: str = Field(min_length=2, max_length=500)


class FeedbackIn(_In):
    feedback: Literal["helpful", "incorrect"]


GatewayFactory = Callable[[], AssistantGateway]


def get_gateway_factory(settings: SettingsDep) -> GatewayFactory:
    """Makes the local model client for one answer; tests replace it with a scripted one.
    The answer's thread opens and closes the client itself, so it outlives the request."""
    return lambda: OllamaClient(settings, timeout_s=CALL_CAP_S)


def _session(db: Session, ctx: WorkspaceContext, session_id: uuid.UUID) -> ChatSession:
    chat = db.execute(
        select(ChatSession).where(
            ChatSession.workspace_id == ctx.workspace_id,
            ChatSession.id == session_id,
            ChatSession.user_id == ctx.principal.user_id,
        )
    ).scalar_one_or_none()
    if chat is None:
        raise NotFoundError()
    return chat


def _session_out(chat: ChatSession) -> SessionOut:
    return SessionOut(
        id=chat.id, title=chat.title, created_at=chat.created_at, last_active_at=chat.last_active_at
    )


@router.post("/sessions", status_code=201, summary="Start a conversation (API-74)")
def create_session(*, body: SessionIn, ctx: ViewerDep, db: DbDep) -> SessionOut:
    title = body.title.strip() if body.title and body.title.strip() else None
    chat = ChatSession(workspace_id=ctx.workspace_id, user_id=ctx.principal.user_id, title=title)
    db.add(chat)
    db.flush()
    db.refresh(chat)
    return _session_out(chat)


@router.get("/sessions", summary="My conversations in this workspace, latest first (API-74)")
def list_sessions(*, ctx: ViewerDep, db: DbDep) -> SessionsOut:
    rows = db.scalars(
        select(ChatSession)
        .where(
            ChatSession.workspace_id == ctx.workspace_id,
            ChatSession.user_id == ctx.principal.user_id,
        )
        .order_by(ChatSession.last_active_at.desc(), ChatSession.id)
        .limit(SESSION_LIMIT)
    ).all()
    return SessionsOut(items=[_session_out(c) for c in rows])


@router.get(
    "/sessions/{session_id}/messages",
    summary="A conversation's history, each answer with its evidence and trace (API-75)",
)
def history(*, session_id: uuid.UUID, ctx: ViewerDep, db: DbDep) -> MessagesOut:
    _session(db, ctx, session_id)
    rows = db.scalars(
        select(ChatMessage)
        .where(ChatMessage.workspace_id == ctx.workspace_id, ChatMessage.session_id == session_id)
        .order_by(ChatMessage.created_at, ChatMessage.role.desc())  # user before assistant
        .limit(HISTORY_LIMIT)
    ).all()
    return MessagesOut(
        items=[
            MessageOut(
                id=m.id,
                role=m.role,
                content=m.content,
                status=m.status,
                insufficient=m.insufficient,
                feedback=m.feedback,
                answer=m.answer,
                created_at=m.created_at,
            )
            for m in rows
        ]
    )


def _sse(name: str, data: dict[str, Any]) -> str:
    return f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False, default=str)}\n\n"


def _bound_sessions(settings: Settings, workspace: uuid.UUID) -> Any:
    @contextmanager
    def factory() -> Iterator[Session]:
        with session_scope("api", settings) as db:
            workspace_scope(db, workspace)
            yield db

    return factory


def _release(session_id: uuid.UUID) -> None:
    with _running_lock:
        _running.discard(session_id)


@router.post(
    "/sessions/{session_id}/messages",
    summary="Ask a question: live steps, each checked statement, then the answer (API-76)",
    response_class=StreamingResponse,
    responses={409: {"description": "A question is still running, or nothing is analysed"}},
)
def ask_question(
    *,
    session_id: uuid.UUID,
    body: AskIn,
    ctx: ViewerDep,
    db: DbDep,
    settings: SettingsDep,
    gateways: GatewayFactory = Depends(get_gateway_factory),  # noqa: B008 - FastAPI dependency
) -> StreamingResponse:
    chat = _session(db, ctx, session_id)
    analysed = db.execute(
        select(Workspace.current_analysis_run_id).where(Workspace.id == ctx.workspace_id)
    ).scalar_one_or_none()
    if analysed is None:
        raise NoAnalysisError()
    if chat.title is None:
        chat.title = body.content.strip()[:80]
    with _running_lock:
        if session_id in _running:
            raise ConflictError("The previous question in this conversation is still running.")
        _running.add(session_id)
    events: queue.Queue[Event | None] = queue.Queue()

    def work() -> None:
        gateway: AssistantGateway | None = None
        try:
            gateway = gateways()
            for event in ask(
                ctx=ctx,
                session_id=session_id,
                question=body.content,
                gateway=gateway,
                sessions=_bound_sessions(settings, ctx.workspace_id),
                model=settings.ollama_chat_model,
            ):
                events.put(event)
        except AppError as exc:
            events.put(Event("error", {"code": exc.code, "message": exc.message}))
        except Exception:
            logger.exception("assistant answer failed")
            events.put(Event("error", {"code": "internal_error", "message": "Something failed."}))
        finally:
            close = getattr(gateway, "close", None)
            if close:
                close()
            _release(session_id)
            events.put(None)

    def stream() -> Iterator[str]:
        while True:
            try:
                event = events.get(timeout=KEEP_ALIVE_S)
            except queue.Empty:
                yield ": keep-alive\n\n"
                continue
            if event is None:
                return
            yield _sse(event.name, event.data)

    try:
        threading.Thread(target=work, name=f"assistant-{session_id}", daemon=True).start()
    except Exception:
        _release(session_id)
        raise
    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post(
    "/messages/{message_id}/feedback",
    status_code=204,
    summary="Mark an answer helpful or incorrect (API-77)",
)
def feedback(*, message_id: uuid.UUID, body: FeedbackIn, ctx: ViewerDep, db: DbDep) -> Response:
    mine = select(ChatSession.id).where(
        ChatSession.workspace_id == ctx.workspace_id,
        ChatSession.user_id == ctx.principal.user_id,
    )
    changed = db.execute(
        update(ChatMessage)
        .where(
            ChatMessage.workspace_id == ctx.workspace_id,
            ChatMessage.id == message_id,
            ChatMessage.role == "assistant",
            ChatMessage.session_id.in_(mine),
        )
        .values(feedback=body.feedback)
        .returning(ChatMessage.id)
    ).scalar_one_or_none()
    if changed is None:
        raise NotFoundError()
    record(
        db,
        action="assistant.feedback",
        outcome="success",
        workspace_id=ctx.workspace_id,
        actor_user_id=ctx.principal.user_id,
        target_type="chat_message",
        target_id=message_id,
        details={"reason": body.feedback},
        ip=ctx.principal.ip,
    )
    return Response(status_code=204)
