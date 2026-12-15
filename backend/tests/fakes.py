"""A deterministic stand-in for the model gateway, so analysis tests need no GPU.

Embeddings: texts that mention one of a few topic words get a vector near that topic's
direction (plus small text-specific noise); other texts get a hash-based vector. Chat:
answers CP-02, CP-03 and CP-04 by simple keyword rules. None of this is product logic; it
only gives the pipeline predictable inputs. The real models are exercised by the tests
marked ``ollama``.
"""

from __future__ import annotations

import hashlib
import re
from typing import Any

import numpy as np
from pydantic import BaseModel

from elucis.ai.ollama import CallStats, EmbedResult, InvalidModelOutputError
from elucis.ai.prompts import Cp03Out, Cp04Out, Cp06Out, Cp06StoriesOut, Cp08Out, Cp11Out
from elucis.core.errors import ModelUnavailableError

STATS = CallStats("fake", 3, 4, None, 1.0, 2.0, 3.0)
TOPICS = ("checkout", "export", "dark mode", "login")
DIM = 1024
_TAG = re.compile(r'<customer_feedback id="([^"]+)">(.*?)</customer_feedback>', re.S)


def _seed(text: str) -> np.random.Generator:
    return np.random.default_rng(int.from_bytes(hashlib.sha256(text.encode()).digest()[:8], "big"))


def fake_vector(text: str) -> list[float]:
    """Not normalised on purpose: the pipeline must normalise."""
    lowered = text.lower()
    topic = next((t for t in TOPICS if t in lowered), None)
    if topic is None:
        return list(_seed(text).normal(0, 1, DIM) * 3)
    base = _seed("topic:" + topic).normal(0, 1, DIM)
    return list((base + _seed(text).normal(0, 0.15, DIM)) * 3)


def records_in(content: str) -> list[tuple[str, str]]:
    return _TAG.findall(content)


def label(text: str) -> tuple[str, str]:
    t = text.lower()
    if "please add" in t or "would love" in t or "i wish" in t:
        return "feature_request", "neutral"
    if "slow" in t:
        return "performance_issue", "negative"
    if "love" in t or "great" in t:
        return "praise", "positive"
    return "bug_report", "negative"


class FakeGateway:
    """``bad``: texts whose embedding fails; ``down``: every call fails as unreachable;
    ``bad_cp02_batches``: CP-02 replies to multi-record batches with a key missing;
    ``bad_cp03``: CP-03 always cites an unknown ID; ``bad_cp04``: CP-04 never answers validly;
    ``bad_cp06``: CP-06 always cites an unknown ID; ``bad_stories``: the CP-06 stories step
    always invents a number; ``bad_cp11``: CP-11 always cites an unknown ID;
    ``unsupported_cp11``: CP-11's goal is about something its records do not say; ``bad_cp08``:
    CP-08 always invents a number."""

    def __init__(
        self,
        bad: frozenset[str] = frozenset(),
        *,
        down: bool = False,
        bad_cp02_batches: bool = False,
        bad_cp03: bool = False,
        bad_cp04: bool = False,
        bad_cp06: bool = False,
        bad_stories: bool = False,
        bad_cp11: bool = False,
        unsupported_cp11: bool = False,
        bad_cp08: bool = False,
    ) -> None:
        self.bad, self.down = bad, down
        self.bad_cp02_batches, self.bad_cp03 = bad_cp02_batches, bad_cp03
        self.bad_cp04 = bad_cp04
        self.bad_cp06 = bad_cp06
        self.bad_stories = bad_stories
        self.bad_cp11 = bad_cp11
        self.unsupported_cp11 = unsupported_cp11
        self.bad_cp08 = bad_cp08
        self.calls = 0  # embedding calls
        self.chat_calls: list[str] = []  # schema names, in order

    def embed(self, texts: list[str], **_: Any) -> EmbedResult:
        self.calls += 1
        if self.down:
            raise ModelUnavailableError()
        if any(t in self.bad for t in texts):
            raise InvalidModelOutputError("bad input")
        return EmbedResult(vectors=[fake_vector(t) for t in texts], stats=STATS)

    def chat_json(  # noqa: PLR0911 - one reply per call point
        self, messages: list[dict[str, str]], schema: type[BaseModel], **_: Any
    ) -> tuple[BaseModel, CallStats]:
        self.chat_calls.append(schema.__name__)
        if self.down:
            raise ModelUnavailableError()
        found = records_in(messages[1]["content"])
        if schema.__name__.startswith("Cp02Out"):  # CP-02 1.1.0: {"r1": "<category> <sentiment>"}
            if self.bad_cp02_batches and len(found) > 1:
                raise InvalidModelOutputError("reply does not match the schema")  # a key missing
            return schema.model_validate({k: " ".join(label(t)) for k, t in found}), STATS
        if schema is Cp03Out:
            record_text = " ".join(t for _, t in found).lower()
            topic = next((w for w in TOPICS if w in record_text), "general")
            # Two citations: an exact phrase from the first record and an invented one for the
            # second, so tests see the substring check keep one and drop the other.
            citations = (
                [{"id": "E99", "phrase": "not given"}]
                if self.bad_cp03
                else [
                    {"id": k, "phrase": t[:12] if i == 0 else "words nobody wrote"}
                    for i, (k, t) in enumerate(found[:2])
                ]
            )
            out = {
                "name": f"Problems with {topic}",
                "description": f"Customers report problems with {topic}.",
                "citations": citations,
            }
            return Cp03Out.model_validate(out), STATS
        if schema is Cp04Out:
            if self.bad_cp04:
                return Cp04Out(items=[]), STATS
            items = [{"key": k, "ask": _ask(t)} for k, t in found]
            return Cp04Out.model_validate({"items": items}), STATS
        if schema is Cp06Out:
            ids = [k for k, _ in found] or ["E1"]
            cite = ["E99"] if self.bad_cp06 else ids[:1]
            out6 = {
                "title": "Make the reported flow reliable",
                "problem": [
                    {"text": "Customers cannot finish the task they started.", "evidence": cite}
                ],
                "evidence": [
                    {"text": "Several customers describe the same failure.", "evidence": ids[:2]},
                    {"text": "Some customers say they gave up and left.", "evidence": ids[-1:]},
                ],
                "users_affected": "Customers who use this flow on a normal day.",
                "goals": ["The flow completes without errors."],
                "requirements": [
                    "The flow completes on the first try.",
                    "Errors explain what to do.",
                ],
                "success_metrics": ["Fewer reports of this problem per week."],
                "open_questions": ["Which devices are affected most?"],
            }
            return Cp06Out.model_validate(out6), STATS
        if schema is Cp06StoriesOut:
            ids = [k for k, _ in found] or ["E1"]
            benefit = "see 70% fewer failures" if self.bad_stories else "keep my work"
            story = {
                "as_a": "As a customer on mobile",
                "i_want": "I want to finish the task on the first try",
                "so_that": benefit,
                "evidence": ids[:2],
                "criteria": [
                    {
                        "given": "a customer has started the task",
                        "when": "they confirm it",
                        "then": "the task completes and they see a confirmation",
                    }
                ],
            }
            other = {
                **story,
                "as_a": "support agent",
                "i_want": "see why a task failed",
                "so_that": "help the customer",
                "evidence": ids[-1:],
            }
            return Cp06StoriesOut.model_validate({"stories": [story, other]}), STATS
        if schema is Cp11Out:
            ids = [k for k, _ in found] or ["E1"]
            cite = ["E99"] if self.bad_cp11 else ids[:1]

            def said(i: int) -> str:  # a statement about what the cited record says
                return (
                    "Customers no longer hit: "
                    + " ".join(w for w in found[i][1].split()[:8] if w.isalpha())
                    if found
                    else "x"
                )

            goal = (
                "Customers control data sharing with third parties."
                if self.unsupported_cp11
                else said(0)
            )
            out11 = {
                "title": "Reliable everyday use",
                "goal": [{"text": goal, "evidence": cite}],
                "rationale": [{"text": said(-1), "evidence": ids[-1:]}],
            }
            return Cp11Out.model_validate(out11), STATS
        if schema is Cp08Out:
            ids = [k for k, _ in found] or ["E1"]

            def claim(text: str, cite: list[str]) -> dict[str, Any]:
                return {"text": text, "evidence": cite}

            top = "Customers lose work in 99 ways." if self.bad_cp08 else "Customers lose work."
            out8 = {
                "summary": [claim(top, ids[:1]), claim("Two problems lead the list.", ids[-1:])],
                "pain_points": [claim("The leading pain point keeps coming up.", ids[:2])],
                "feedback_usage": [],
                "priorities": [claim("The top items have the most support.", ids[:1])],
                "roadmap": [claim("The first lane tackles the top problem.", ids[:1])],
                "risks": [claim("Evidence for some items is thin.", ids[-1:])],
                "open_questions": ["Which customers are affected most?"],
            }
            return Cp08Out.model_validate(out8), STATS
        raise AssertionError(f"unexpected schema {schema.__name__}")

    def close(self) -> None:
        pass


def _ask(text: str) -> str:
    t = text.lower()
    if "dark mode" in t:
        return "Add a dark mode"
    if "export" in t:
        return "Export reports to Excel"
    return "Improve the app"
