"""The assistant loop (CP-09; D04 §5.2 adapted, IMP-64): plan, read, answer, check, show.

``ask`` yields events while it works, for the SSE route (API-76):

* ``status``: what it is doing ("Searching records", "Writing the answer").
* ``tool``: one finished tool call (name, outcome, time, records read).
* ``statement``: one statement that passed the checks, shown at once. Statements that fail
  are never shown; they get one fix call, and any that still fail are dropped.
* ``answer``: the final, stored answer (statements, evidence cards, chart, links, how it was
  built), or ``error``.

Limits are enforced in code: one plan turn of at most 3 tool calls, a 60-second deadline
from the request start (within A-16's 5 minutes), and every model call bounded by the time
left. No database transaction is open during a model call (IMP-37): each step opens its own
short, workspace-bound session. The workspace always comes from ``ctx``, never the model.
"""

from __future__ import annotations

import json
import re
import time
import uuid
from collections.abc import Callable, Generator, Iterator
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol, TypeVar

from pydantic import BaseModel, ValidationError
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from elucis.ai.ollama import CallStats, EmbedResult, InvalidModelOutputError
from elucis.ai.prompts import PromptSpec
from elucis.core.config import get_settings
from elucis.core.errors import ModelUnavailableError, NoAnalysisError
from elucis.db.models import ChatMessage, ChatSession, FeedbackRecord, ToolCallRecord, Workspace
from elucis.modules.analysis.gateway import log_call
from elucis.modules.analysis.tasks import register_prompts
from elucis.modules.assistant import fuzzy
from elucis.modules.assistant.checks import problems
from elucis.modules.assistant.prompts import (
    ANSWER,
    FIX,
    MAX_STATEMENTS,
    PLAN,
    RELEVANCE,
    Cp09Answer,
    Cp09Chart,
    Cp09Fix,
    Cp09Plan,
    Cp09Relevance,
    Cp09Statement,
    PlanCall,
)
from elucis.modules.assistant.stream import StatementStream
from elucis.modules.assistant.tools import (
    QUOTE_CHARS,
    TOOLS,
    Evidence,
    Pending,
    Toolbox,
    ToolError,
)
from elucis.modules.audit.recorder import record
from elucis.modules.identity.context import WorkspaceContext
from elucis.modules.usage import tokens as usage

T = TypeVar("T", bound=BaseModel)

DEADLINE_S = 60.0
CALL_CAP_S = 30.0
RESERVE_S = 5.0  # kept back for the checks, storing and the reply
MAX_TOOL_CALLS = 4
HISTORY_TURNS = 3
INDEX_ITEMS = 10
EVIDENCE_CARDS = 6
OUT_OF_SCOPE = (
    "I can only answer questions about this workspace's customer feedback, themes, feature "
    "requests, priorities and PRDs."
)
INSUFFICIENT = "Not enough evidence in this workspace to answer that."
UNAVAILABLE = "AI is unavailable right now. Try again in a moment."
Kind = Literal["answer", "insufficient", "out_of_scope", "error"]
ABOUT_FEEDBACK = re.compile(
    r"\b(?:customers?|users?|people|reviewers?|reviews?|feedback|complain\w*)\b", re.IGNORECASE
)
WORKSPACES = re.compile(r"\bworkspaces?\b", re.IGNORECASE)
Failed = list[tuple[Cp09Statement, list[str]]]


class AssistantGateway(Protocol):
    """What the assistant needs from the local model runtime (``OllamaClient``)."""

    def chat_json(
        self,
        messages: list[dict[str, str]],
        schema: type[T],
        *,
        model: str | None = None,
        **kwargs: Any,
    ) -> tuple[T, CallStats]: ...

    def chat_stream(
        self,
        messages: list[dict[str, str]],
        *,
        model: str | None = None,
        format_schema: dict[str, Any] | None = None,
        num_predict: int | None = None,
        timeout_s: float | None = None,
    ) -> Iterator[str | CallStats]: ...

    def embed(self, texts: list[str], *, model: str | None = None) -> EmbedResult: ...


Sessions = Callable[[], AbstractContextManager[Session]]


@dataclass(slots=True)
class Event:
    name: Literal["status", "tool", "statement", "answer", "error"]
    data: dict[str, Any]


@dataclass(slots=True)
class _ToolLog:
    tool_name: str
    arguments: dict[str, Any]
    outcome: str
    duration_ms: int
    evidence_ids: list[uuid.UUID]
    error: str | None = None


@dataclass(slots=True)
class _Run:
    """Everything one answer collects, for the reply and for storage."""

    ctx: WorkspaceContext
    question: str
    model: str
    started: float
    clock: Callable[[], float]
    tools: list[_ToolLog] = field(default_factory=list)
    calls: list[dict[str, Any]] = field(default_factory=list)  # for llm_call_records
    results: list[dict[str, Any]] = field(default_factory=list)  # what the model read
    passed: list[Cp09Statement] = field(default_factory=list)
    removed: int = 0
    chart: Cp09Chart | None = None  # which items the model wants charted; data from tools
    first_statement_ms: int | None = None
    incomplete: str | None = None
    read_as: list[tuple[str, str]] = field(default_factory=list)  # IMP-81 corrections
    hinted: list[tuple[str, str]] = field(default_factory=list)  # (code, title) offered

    def left(self) -> float:
        return self.started + DEADLINE_S - self.clock()

    def budget(self) -> float:
        return max(1.0, min(CALL_CAP_S, self.left() - RESERVE_S))

    def elapsed_ms(self) -> int:
        return round((self.clock() - self.started) * 1000)


# ---------------------------------------------------------------- entry point
def ask(
    *,
    ctx: WorkspaceContext,
    session_id: uuid.UUID,
    question: str,
    gateway: AssistantGateway,
    sessions: Sessions,
    model: str,
    clock: Callable[[], float] = time.monotonic,
) -> Iterator[Event]:
    """Answer one question in one chat session; raises ``NoAnalysisError`` before any model
    call when the workspace has nothing analysed."""
    run = _Run(ctx, question.strip(), model, clock(), clock)
    yield Event("status", {"phase": "planning", "label": "Reading the question"})
    with sessions() as db:
        run_id = db.execute(
            select(Workspace.current_analysis_run_id).where(Workspace.id == ctx.workspace_id)
        ).scalar_one_or_none()
        if run_id is None:
            raise NoAnalysisError
        box = Toolbox(ctx, run_id, embed=_embedder(run, gateway), question=run.question)
        index = box.index(db, INDEX_ITEMS) + _hints(run, box, db)
        history = _history(db, ctx, session_id)
        _add_message(db, ctx, session_id, role="user", content=run.question)
        prompts = register_prompts(db, PLAN, ANSWER, FIX, RELEVANCE)
    kind: Kind
    try:
        kind = yield from _work(run, box, gateway, sessions, index=index, history=history)
    except ModelUnavailableError:
        kind = "error"
    message_id, payload = _store(
        run, box, sessions, session_id=session_id, kind=kind, prompts=prompts
    )
    if kind == "error":
        yield Event(
            "error",
            {"code": "model_unavailable", "message": UNAVAILABLE, "message_id": str(message_id)},
        )
    else:
        yield Event("answer", {**payload, "message_id": str(message_id)})


def _work(
    run: _Run,
    box: Toolbox,
    gateway: AssistantGateway,
    sessions: Sessions,
    *,
    index: str,
    history: list[dict[str, str]],
) -> Generator[Event, None, Kind]:
    """Plan, read, answer and check; returns what kind of reply this is."""
    plan = _plan(run, gateway, index=index, history=history)
    if plan.question_type == "unrelated":
        if not _about_feedback(run.question):
            return "out_of_scope"
        # The planner sometimes calls a question about customers unrelated when its topic is
        # not in the index ("printer support"); search it, so the reply says what was found.
        search = PlanCall(tool="search_records", query=run.question[:200], code="")
        plan = Cp09Plan(question_type="about_this_feedback", calls=[search])
    yield from _run_tools(run, box, sessions, _compare(_item_counts(_spelt(plan, run))), gateway)
    if not box.evidence:
        return "insufficient"
    with sessions() as db:
        texts = _texts(db, run.ctx, box)  # re-read from this workspace, masked
    if run.left() < RESERVE_S + 5:
        run.incomplete = "deadline"
        return "insufficient"
    yield Event("status", {"phase": "composing", "label": "Writing the answer"})
    failed = yield from _answer(run, box, gateway, texts=texts, history=history)
    run.removed = len(failed)
    if failed and run.left() > RESERVE_S + 8:
        yield Event("status", {"phase": "verifying", "label": "Checking the answer again"})
        before = len(run.passed)
        yield from _fix(run, box, gateway, texts=texts, failed=failed)
        run.removed = max(0, len(failed) - (len(run.passed) - before))
    return "answer" if run.passed else "insufficient"


def _hints(run: _Run, box: Toolbox, db: Session) -> str:
    """Close misspellings of this workspace's names in the question (IMP-81): the items they
    point to, for the planner, and the corrected question, for a second try at the search
    gate. The question itself is not changed."""
    named = box.workspace_names(db)
    found = fuzzy.match(run.question, [title for _, _, title in named])
    if not found.changes:
        return ""
    run.read_as = found.changes
    box.alternate = found.corrected
    typed = ", ".join(f'"{t}" as "{r}"' for t, r in found.changes)
    lines = [f"\nThe question may be misspelt; read {typed}. Named items it may refer to:"]
    # Closest first: the items sharing most words with the question as read.
    ranked = sorted(found.matched, key=lambda i: -fuzzy.shared(found.corrected, named[i][2]))
    for i in ranked[:INDEX_ITEMS]:
        kind, item_id, title = named[i]
        code = box.item(kind, item_id, title) if kind else "area"
        lines.append(f"- {code}: {title}")
        if kind in {"theme", "request"}:
            run.hinted.append((code, title))
    return "\n".join(lines)


# ---------------------------------------------------------------- model turns
def _embedder(run: _Run, gateway: AssistantGateway) -> Callable[[str], list[float]]:
    """Embeds search phrases and the question, recording each call with its token count
    (IMP-82), like every other model call."""
    model = get_settings().ollama_embed_model

    def embed(text: str) -> list[float]:
        result = gateway.embed([text])
        run.calls.append(
            {
                "call_id": "EMBED",
                "outcome": "ok",
                "stats": result.stats,
                "inputs": [text],
                "ms": round(result.stats.total_ms) if result.stats.total_ms else None,
                "model": model,
            }
        )
        return result.vectors[0]

    return embed


def _logged(
    run: _Run, spec: PromptSpec, outcome: str, stats: CallStats | None, inputs: list[str]
) -> None:
    run.calls.append(
        {
            "call_id": spec.call_id,
            "outcome": outcome,
            "stats": stats,
            "inputs": inputs,
            "ms": round(stats.total_ms) if stats and stats.total_ms else None,
        }
    )


def _plan(
    run: _Run,
    gateway: AssistantGateway,
    *,
    index: str,
    history: list[dict[str, str]],
) -> Cp09Plan:
    user = f"{index}\n\nQuestion: {run.question}"
    messages = [
        {"role": "system", "content": PLAN.system},
        *history,
        {"role": "user", "content": user},
    ]
    try:
        plan, stats = gateway.chat_json(
            messages,
            Cp09Plan,
            model=run.model,
            num_predict=PLAN.max_output_tokens,
            timeout_s=run.budget(),
        )
    except InvalidModelOutputError:
        _logged(run, PLAN, "invalid_output", None, [PLAN.system, user])
        # A plan that does not parse still gets a grounded answer: search the question.
        search = PlanCall(tool="search_records", query=run.question[:200], code="")
        return Cp09Plan(question_type="about_this_feedback", calls=[search])
    _logged(run, PLAN, "ok", stats, [PLAN.system, user])
    return plan


ITEM_CODE = re.compile(r"^[TG]\d{1,3}$")


def _spelt(plan: Cp09Plan, run: _Run) -> Cp09Plan:
    """Phrases with the question's misspellings read as the workspace's names (IMP-81).
    The planner is told how to read them but often copies the typo into its search or count
    phrase ("exprot", "accnt suspended"), and a misspelt phrase finds the wrong records or
    none (#138). A count phrase that, as read, shares two or more words with exactly one of
    the named items offered, and more than with any other, counts that item: a literal
    phrase such as "account suspended no reason" matches no record, while the item's detail
    carries its own count."""
    if not run.read_as:
        return plan
    calls = []
    for c in plan.calls:
        query = fuzzy.apply(c.query, run.read_as)
        item = _named_by(query, run.hinted) if c.tool == "count_records" and not c.code else ""
        if item:
            calls.append(PlanCall(tool="count_records", query="", code=item))
        else:
            calls.append(c.model_copy(update={"query": query}))
    return plan.model_copy(update={"calls": calls})


def _named_by(phrase: str, hinted: list[tuple[str, str]]) -> str:
    """The one offered item a phrase names (two or more shared words, a clear best), or ""."""
    scores = sorted(((fuzzy.shared(phrase, title), code) for code, title in hinted), reverse=True)
    if not scores or scores[0][0] < 2:
        return ""
    if len(scores) > 1 and scores[1][0] == scores[0][0]:
        return ""
    return scores[0][1]


def _item_counts(plan: Cp09Plan) -> Cp09Plan:
    """A count of one named theme or request group ("biometric login, how many want it")
    reads that item's detail instead (IMP-81). ``count_records`` filtered by an item returns
    "N matching records", a fact not bound to the item, so a statement giving the item's size
    fails the number check and is removed; the detail's facts carry the item's own count."""
    calls = []
    for c in plan.calls:
        code = c.code.strip().upper()
        if c.tool == "count_records" and ITEM_CODE.match(code):
            if code.startswith("T"):
                calls.append(PlanCall(tool="get_theme", query="", code=code))
            else:
                calls.append(PlanCall(tool="get_request_group", query="", code=code))
        else:
            calls.append(c)
    return plan.model_copy(update={"calls": calls})


def _compare(plan: Cp09Plan) -> Cp09Plan:
    """A plan that names two or more themes or request groups compares them, and a comparison
    needs each item's size. The plan prompt asks for get_theme per item, but the model often
    searches within each theme instead; the answer then has no counts, counts the quotes it
    was shown, and the number check removes those statements (#69). So each search within a
    named theme becomes that theme's detail, whose facts carry its record count."""
    codes = {c.code.strip().upper() for c in plan.calls}
    if sum(1 for code in codes if ITEM_CODE.match(code)) < 2:
        return plan
    calls = [
        PlanCall(tool="get_theme", query="", code=c.code.strip().upper())
        if c.tool == "search_records" and c.code.strip().upper().startswith("T")
        else c
        for c in plan.calls
    ]
    return plan.model_copy(update={"calls": calls})


def _relevant(run: _Run, gateway: AssistantGateway, pending: Pending) -> set[int]:
    """Which of a search's records are about the person's question (IMP-68); the planner's
    search phrase is not shown, as it may have dropped the question's subject. Fails closed:
    an unusable reply keeps none, so the answer says there is not enough evidence."""
    listed = "\n".join(
        f"{i}. {json.dumps(row.text[:QUOTE_CHARS], ensure_ascii=False)}"
        for i, (row, _, _) in enumerate(pending.rows, 1)
    )
    user = f"Question: {run.question}\n\nRecords:\n{listed}"
    messages = [
        {"role": "system", "content": RELEVANCE.system},
        {"role": "user", "content": user},
    ]
    try:
        found, stats = gateway.chat_json(
            messages,
            Cp09Relevance,
            model=run.model,
            num_predict=RELEVANCE.max_output_tokens,
            timeout_s=run.budget(),
        )
    except InvalidModelOutputError:
        _logged(run, RELEVANCE, "invalid_output", None, [RELEVANCE.system, user])
        return set()
    _logged(run, RELEVANCE, "ok", stats, [RELEVANCE.system, user])
    return found.kept()


def _about_feedback(question: str) -> bool:
    """Plainly about this workspace's customers or feedback (IMP-68), and not about other
    workspaces, which stays out of scope."""
    return ABOUT_FEEDBACK.search(question) is not None and not WORKSPACES.search(question)


def _arguments(
    call: PlanCall, question: str, names: dict[str, str] | None = None
) -> dict[str, Any]:
    """The tool's strict arguments from a flat plan call (validated again by the tool's own
    model, so a wrong code or an over-long phrase is refused, not guessed at). ``names`` maps
    listed item names (lower case) to their codes: a query that is exactly an item's name
    means that item."""
    query, code = call.query.strip(), call.code.strip().upper()
    if not code and names:
        code = names.get(query.lower(), "")
    args: dict[str, Any] = {}
    if call.tool == "search_records":
        args["query"] = query if len(query) >= 2 else question[:200]
        if code.startswith("T"):
            args["theme"] = code
    elif call.tool == "count_records":
        if code.startswith("T"):
            args["theme"] = code
        elif code.startswith("G"):
            args["group"] = code
        elif query:
            args["contains"] = query
    elif call.tool == "get_theme":
        args["theme"] = code
    elif call.tool == "get_request_group":
        args["group"] = code
    elif call.tool == "get_prd":
        args["prd" if code.startswith("D") else "item"] = code
    return args


def _answer(
    run: _Run,
    box: Toolbox,
    gateway: AssistantGateway,
    *,
    texts: dict[str, str],
    history: list[dict[str, str]],
) -> Generator[Event, None, Failed]:
    """Stream the answer, showing each statement that passes the checks as it arrives."""
    user = f"Question: {run.question}\n\nTool results:\n{_json(run.results)}"
    messages = [
        {"role": "system", "content": ANSWER.system},
        *history,
        {"role": "user", "content": user},
    ]
    stream = StatementStream()
    failed: Failed = []
    stats: CallStats | None = None
    try:
        for piece in gateway.chat_stream(
            messages,
            model=run.model,
            format_schema=_schema(Cp09Answer, box),
            num_predict=ANSWER.max_output_tokens,
            timeout_s=run.budget(),
        ):
            if isinstance(piece, CallStats):
                stats = piece
                break
            for raw in stream.feed(piece):
                event = _consider(run, box, texts, raw, failed)
                if event:
                    yield event
            if run.left() < RESERVE_S:
                run.incomplete = "deadline"
                break
    except InvalidModelOutputError:
        _logged(run, ANSWER, "invalid_output", None, [ANSWER.system, user])
        return failed
    _logged(run, ANSWER, "ok" if stats else "timeout", stats, [ANSWER.system, user])
    try:
        run.chart = Cp09Answer.model_validate_json(stream.text).chart
    except ValidationError:
        run.chart = None  # an unfinished reply keeps its checked statements, without a chart
    if run.chart is None:  # items read one by one are a comparison: chart their counts
        compared = [
            str(t.arguments.get("theme") or t.arguments.get("group"))
            for t in run.tools
            if t.outcome == "ok" and t.tool_name in {"get_theme", "get_request_group"}
        ]
        if len(compared) >= 2:
            run.chart = Cp09Chart(kind="counts", items=compared[:6])
    return failed


# Internal codes in brackets, "(E1)" or "(T2, G3)": they mean nothing to the reader.
BRACKETED_CODES = re.compile(r"\s*\((?:[ETGD]\d{1,3}(?:\s*,\s*|\s+and\s+)?)+\)")


def tidy(text: str) -> str:
    """Remove bracketed internal codes and end the sentence with a full stop if it has no
    ending, so joined statements read as sentences. Nothing else in the text changes."""
    text = BRACKETED_CODES.sub("", text).strip()
    return f"{text}." if text and text[-1] not in ".!?" else text


def _schema(model: type[BaseModel], box: Toolbox) -> dict[str, Any]:
    """The reply schema with ``cite`` limited to the quote codes this answer read, and chart
    items to its theme and request codes: Ollama enforces enums while decoding (it does not
    enforce the ``pattern``), so a cite outside the evidence cannot even be written."""
    schema = model.model_json_schema()
    defs = schema.get("$defs", {})
    codes = list(box.evidence)
    if codes and "Cp09Statement" in defs:
        cite = defs["Cp09Statement"]["properties"]["cite"]
        cite["items"] = {"type": "string", "enum": codes}
    items = [code for code, item in box.items.items() if item.kind != "prd"]
    if items and "Cp09Chart" in defs:
        defs["Cp09Chart"]["properties"]["items"]["items"] = {"type": "string", "enum": items}
    return schema


def _consider(
    run: _Run, box: Toolbox, texts: dict[str, str], raw: dict[str, Any], failed: Failed
) -> Event | None:
    """Check one statement; return its event if it passes, else keep it for the fix call."""
    try:
        statement = Cp09Statement.model_validate(raw)
    except ValidationError:
        text = str(raw.get("text") or "").strip()[:400]
        if text:  # a statement in the wrong shape: it fails, and goes to the fix call
            failed.append(
                (
                    Cp09Statement.model_construct(text=text, cite=[], quote=None),
                    ["it cites no record"],
                )
            )
        return None
    statement = statement.model_copy(update={"text": tidy(statement.text)})
    reasons = problems(statement, texts, box.numbers, box.names(), box.general)
    if reasons:
        failed.append((statement, reasons))
        return None
    if len(run.passed) >= MAX_STATEMENTS or any(s.text == statement.text for s in run.passed):
        return None
    run.passed.append(statement)
    if run.first_statement_ms is None:
        run.first_statement_ms = run.elapsed_ms()
    return Event("statement", _statement_out(statement, len(run.passed) - 1, box))


def _fix(
    run: _Run,
    box: Toolbox,
    gateway: AssistantGateway,
    *,
    texts: dict[str, str],
    failed: Failed,
) -> Iterator[Event]:
    """One retry for the failed statements; any that fail again are dropped, never shown."""
    items = [{"statement": s.model_dump(), "failed_because": r} for s, r in failed]
    user = (
        f"Question: {run.question}\n\nTool results:\n{_json(run.results)}\n\n"
        f"Failed statements:\n{_json(items)}"
    )
    messages = [{"role": "system", "content": FIX.system}, {"role": "user", "content": user}]
    text, stats = "", None
    try:
        for piece in gateway.chat_stream(
            messages,
            model=run.model,
            format_schema=_schema(Cp09Fix, box),
            num_predict=FIX.max_output_tokens,
            timeout_s=run.budget(),
        ):
            if isinstance(piece, CallStats):
                stats = piece
                break
            text += piece
        fixed = Cp09Fix.model_validate_json(text)
    except (InvalidModelOutputError, ValidationError):
        _logged(run, FIX, "invalid_output", stats, [FIX.system, user])
        return
    _logged(run, FIX, "ok", stats, [FIX.system, user])
    still: Failed = []
    for statement in fixed.statements[: len(failed)]:
        event = _consider(run, box, texts, statement.model_dump(), still)
        if event:
            yield event


# ---------------------------------------------------------------- tools
def _run_tools(
    run: _Run, box: Toolbox, sessions: Sessions, plan: Cp09Plan, gateway: AssistantGateway
) -> Iterator[Event]:
    names = {item.title.lower(): code for code, item in box.items.items()}
    seen = {(t.tool_name, json.dumps(t.arguments, sort_keys=True)) for t in run.tools}
    for call in plan.calls:
        if len(run.tools) >= MAX_TOOL_CALLS:
            break
        if run.left() < RESERVE_S + 10:
            run.incomplete = "deadline"
            break
        tool = TOOLS.get(call.tool)
        arguments = _arguments(call, run.question, names)
        key = (call.tool, json.dumps(arguments, sort_keys=True))
        if tool is None or key in seen:
            outcome = "refused" if tool is None else "duplicate"
            run.tools.append(_ToolLog(call.tool, arguments, outcome, 0, []))
            continue
        seen.add(key)
        yield Event("status", {"phase": "tool", "label": tool.label})
        before, started = len(box.evidence), run.clock()
        outcome, error, result = "ok", None, None
        try:
            args = tool.args.model_validate(arguments)  # AGR-09, again on the server
            with sessions() as db:
                result = tool.run(box, db, args)
            if box.pending is not None:  # checked after the session closes (IMP-37)
                yield Event("status", {"phase": "tool", "label": "Checking the records fit"})
                result = box.settle(_relevant(run, gateway, box.pending))
        except ValidationError as exc:
            outcome, error = "invalid_args", str(exc.errors()[0]["msg"])
        except ToolError as exc:
            outcome, error = "error", str(exc)
        except ModelUnavailableError:
            outcome, error = "error", "the search model is unavailable"
        new = list(box.evidence.values())[before:]
        duration = round((run.clock() - started) * 1000)
        log = _ToolLog(call.tool, arguments, outcome, duration, [e.record_id for e in new], error)
        run.tools.append(log)
        entry: dict[str, Any] = {"tool": call.tool, "args": arguments}
        entry.update({"result": result} if result is not None else {"error": error})
        run.results.append(entry)
        yield Event(
            "tool",
            {
                "tool_name": log.tool_name,
                "outcome": log.outcome,
                "duration_ms": log.duration_ms,
                "records": len(new),
                "label": _read_label(tool.label, outcome, len(new)),
            },
        )


def _read_label(label: str, outcome: str, records: int) -> str:
    if outcome != "ok":
        return f"{label}: failed"
    if records:
        return f"Reading {records} quote{'' if records == 1 else 's'}"
    return "Read the figures"


# ---------------------------------------------------------------- context
def _history(db: Session, ctx: WorkspaceContext, session_id: uuid.UUID) -> list[dict[str, str]]:
    """The session's last turns (D04 §8), so a follow-up question has its context."""
    rows = db.execute(
        select(ChatMessage.role, ChatMessage.content)
        .where(ChatMessage.workspace_id == ctx.workspace_id, ChatMessage.session_id == session_id)
        .order_by(ChatMessage.created_at.desc())
        .limit(HISTORY_TURNS * 2)
    ).all()
    return [{"role": r.role, "content": r.content[:400]} for r in reversed(rows)]


def _texts(db: Session, ctx: WorkspaceContext, box: Toolbox) -> dict[str, str]:
    """E-code -> masked text, re-read from this workspace. A code whose record is not here
    (or has no text) is missing, so citing it fails the check."""
    by_id = {e.record_id: code for code, e in box.evidence.items()}
    rows = db.execute(
        select(FeedbackRecord.id, FeedbackRecord.processed_text).where(
            FeedbackRecord.workspace_id == ctx.workspace_id,
            FeedbackRecord.id.in_(list(by_id)),
            FeedbackRecord.processed_text.is_not(None),
        )
    ).all()
    return {by_id[r.id]: r.processed_text for r in rows if r.processed_text}


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str)


# ---------------------------------------------------------------- reply
def _statement_out(s: Cp09Statement, index: int, box: Toolbox) -> dict[str, Any]:
    return {
        "index": index,
        "text": s.text,
        "quote": s.quote,
        "citations": [{"code": c, "record_id": str(box.evidence[c].record_id)} for c in s.cite],
    }


def _card(e: Evidence, phrase: str | None, cited: bool) -> dict[str, Any]:
    return {
        "code": e.code,
        "record_id": str(e.record_id),
        "text": e.text,
        "source_type": e.source_type,
        "occurred_at": e.occurred_at.isoformat() if e.occurred_at else None,
        "phrase": phrase,
        "cited": cited,
    }


def _payload(run: _Run, box: Toolbox, kind: Kind) -> dict[str, Any]:
    cited = list(dict.fromkeys(c for s in run.passed for c in s.cite))
    phrases = {c: s.quote for s in run.passed for c in s.cite if s.quote}
    shown = cited or (list(box.evidence)[:3] if kind == "insufficient" else [])
    closest = box.closest[:3] if kind == "insufficient" and not shown else []
    chart = _chart(box, run.chart) if kind == "answer" else None
    related = {o for c in cited for o in box.origins.get(c, set())}
    related |= {i["code"] for i in (chart or {}).get("items", [])}
    related |= {  # the items a tool was asked about by code
        str(t.arguments[k])
        for t in run.tools
        if t.outcome == "ok"
        for k in ("theme", "group", "prd", "item")
        if k in t.arguments
    }
    text = {
        "answer": " ".join(s.text for s in run.passed),
        "insufficient": INSUFFICIENT,
        "out_of_scope": OUT_OF_SCOPE,
        "error": UNAVAILABLE,
    }[kind]
    calls = [
        {
            "call_id": c["call_id"],
            "outcome": c["outcome"],
            "ms": c["ms"],
            "model": c.get("model", run.model),
            "prompt_tokens": c["stats"].prompt_tokens if c["stats"] else None,
            "output_tokens": c["stats"].output_tokens if c["stats"] else None,
        }
        for c in run.calls
    ]
    totals = usage.for_answer(calls)
    return {
        "kind": kind,
        "text": text,
        "statements": [_statement_out(s, i, box) for i, s in enumerate(run.passed)],
        "evidence": [
            _card(box.evidence[c], phrases.get(c), c in cited) for c in shown[:EVIDENCE_CARDS]
        ]
        + [_card(e, None, False) for e in closest],
        "chart": chart,
        "links": [
            {"code": i.code, "kind": i.kind, "id": str(i.id), "title": i.title, "rank": i.rank}
            for code, i in box.items.items()
            if code in related
        ],
        "insufficient": kind == "insufficient",
        "complete": run.incomplete is None,
        "incomplete_reason": run.incomplete,
        "removed": run.removed,
        "tools": [
            {
                "tool_name": t.tool_name,
                "arguments": t.arguments,
                "outcome": t.outcome,
                "duration_ms": t.duration_ms,
                "records": len(t.evidence_ids),
                "error": t.error,
            }
            for t in run.tools
        ],
        "model_calls": calls,
        "tokens": totals.model_dump() if totals else None,
        "timings": {"total_ms": run.elapsed_ms(), "first_statement_ms": run.first_statement_ms},
        "read_as": [{"typed": t, "read": r} for t, r in run.read_as],
        "model": run.model,
    }


def _chart(box: Toolbox, chart: Cp09Chart | None) -> dict[str, Any] | None:
    """Chart data straight from tool results; the model only names which items."""
    if chart is None:
        return None
    items = [box.items[c] for c in chart.items if c in box.items and box.items[c].kind != "prd"]
    if chart.kind == "counts":
        bars = [i for i in items if i.record_count is not None]
        if len(bars) < 2:
            return None
        return {
            "kind": "counts",
            "items": [
                {
                    "code": i.code,
                    "kind": i.kind,
                    "id": str(i.id),
                    "label": i.title,
                    "record_count": i.record_count,
                }
                for i in bars
            ],
        }
    dated = next((i for i in items if i.weekly), None)
    if dated is None:
        return None
    return {
        "kind": "trend",
        "items": [
            {"code": dated.code, "kind": dated.kind, "id": str(dated.id), "label": dated.title}
        ],
        "weekly": dated.weekly,
    }


# ---------------------------------------------------------------- storage
def _add_message(
    db: Session,
    ctx: WorkspaceContext,
    session_id: uuid.UUID,
    *,
    role: str,
    content: str,
    status: str = "complete",
    insufficient: bool = False,
    answer: dict[str, Any] | None = None,
) -> uuid.UUID:
    message = ChatMessage(
        workspace_id=ctx.workspace_id,
        session_id=session_id,
        role=role,
        content=content,
        status=status,
        insufficient=insufficient,
        answer=answer,
    )
    db.add(message)
    db.flush()
    return message.id


def _store(
    run: _Run,
    box: Toolbox,
    sessions: Sessions,
    *,
    session_id: uuid.UUID,
    kind: Kind,
    prompts: dict[str, uuid.UUID],
) -> tuple[uuid.UUID, dict[str, Any]]:
    """Keep the answer as shown, its tool calls, model calls and an audit entry."""
    payload = _payload(run, box, kind)
    status = "failed" if kind == "error" else ("partial" if run.incomplete else "complete")
    ws = run.ctx.workspace_id
    with sessions() as db:
        message_id = _add_message(
            db,
            run.ctx,
            session_id,
            role="assistant",
            content=payload["text"],
            status=status,
            insufficient=kind == "insufficient",
            answer=payload,
        )
        for t in run.tools:
            db.add(
                ToolCallRecord(
                    workspace_id=ws,
                    message_id=message_id,
                    tool_name=t.tool_name,
                    arguments=t.arguments,
                    outcome=t.outcome,
                    result_summary={"records": len(t.evidence_ids), "error": t.error},
                    evidence_ids=t.evidence_ids,
                    duration_ms=t.duration_ms,
                )
            )
        for c in run.calls:
            log_call(
                db,
                workspace_id=ws,
                job_id=None,
                call_id=c["call_id"],
                model=c.get("model", run.model),
                inputs=c["inputs"],
                outcome=c["outcome"],
                stats=c["stats"],
                prompt_version_id=prompts.get(c["call_id"]),
            )
        db.execute(
            update(ChatSession)
            .where(ChatSession.workspace_id == ws, ChatSession.id == session_id)
            .values(last_active_at=func.now())
        )
        record(
            db,
            action="assistant.answered",
            outcome="failure" if kind == "error" else "success",
            workspace_id=ws,
            actor_user_id=run.ctx.principal.user_id,
            target_type="chat_message",
            target_id=message_id,
            details={"reason": kind, "tools": len(run.tools)},
        )
    return message_id, payload
