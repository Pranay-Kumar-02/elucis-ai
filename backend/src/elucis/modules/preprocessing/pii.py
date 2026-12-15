"""PII masking (SVC-06, DR-28, DR-29).

Presidio's analyzer with the small spaCy English model finds e-mail addresses, card
numbers (Luhn-checked), Aadhaar numbers (checksum-validated) and personal names. Our own
pattern recognisers add what the built-ins score too low for this product: phone numbers
(Indian mobiles, international, US and UK formats, and a 7-digit number after a phone cue)
and PAN numbers. Small cue rules mask a capitalised name after "my name is", "thanks",
"regards" and similar, or before "from support", which the small NER model often misses;
NER names that are emoji or one product word ("Dashboard") are dropped (IMP-77). Every
detection becomes a typed placeholder::

    "Email me at riya@example.com, Riya" -> "Email me at [EMAIL], [NAME]"

A workspace can name words that are never masked as a person's name (F-14), such as its
own product name, which the NER model often takes for one: ``allow`` holds those words,
compared exactly and case-insensitively with the whole detected name. Only NAME detections
are affected; an e-mail address or number is masked whatever it contains, and a longer name
that contains an allowed word ("Brindlewick Smith") is still masked.

The engine loads once per process (about 30 s cold, then ~25 ms per record). Callers must
fail closed: if ``mask`` raises, the record is not analysable (``pii_failed``).
"""

from __future__ import annotations

import logging
import re
import threading
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from presidio_analyzer import AnalyzerEngine

SCORE_THRESHOLD = 0.5  # D03 SVC-06

PLACEHOLDERS = {
    "EMAIL_ADDRESS": "EMAIL",
    "PHONE_NUMBER": "PHONE",
    "ELUCIS_PHONE": "PHONE",
    "CREDIT_CARD": "CARD",
    "IN_AADHAAR": "ID",
    "ELUCIS_PAN": "ID",
    "US_SSN": "ID",
    "PERSON": "NAME",
    "ELUCIS_CUE_NAME": "NAME",
}
ENTITIES = [e for e in PLACEHOLDERS if e != "ELUCIS_CUE_NAME"]  # the cue rule runs in our code

# Indian mobile numbers (+91 / 0 prefix optional, 10 digits starting 6-9) and international
# numbers written with a + country code; US-style (415) 555-0132, 415-555-0132 and
# 415 555 0132 (Presidio scores the last two below the threshold); UK numbers with a leading
# 0 in groups (020 7946 0958, 07700 900123).
_PHONE_PATTERNS = (
    r"(?<![\w+])(?:\+91[\s-]?|0)?[6-9]\d{4}[\s-]?\d{5}(?!\d)",
    r"(?<![\w])\+\d{1,3}(?:[\s-]?\d{2,5}){2,4}(?!\d)",
    r"(?<!\w)\(\d{3}\)\s?\d{3}-\d{4}(?!\d)",
    r"(?<![\w.+-])\d{3}([\s.-])\d{3}\1\d{4}(?![\w-])",
    r"(?<![\w+])0\d{2,4}[\s-]\d{3,4}[\s-]?\d{3,4}(?![\w-])",
)
# A 7-digit local number (555-0132) is too like a build or order number to mask on its own;
# it is masked only after a phone cue ("call 555-0132", "my number is 555 0132").
_CUE_PHONE = re.compile(
    r"\b(?i:call|phone|tel|text|mobile|cell|whatsapp|ring|number)\b[^\d\n]{0,12}?"
    r"(?<![\d-])(\d{3}[\s-]\d{4})(?![\w-])"
)
_PAN = r"\b[A-Z]{3}[ABCFGHLJPT][A-Z]\d{4}[A-Z]\b"  # 4th letter: holder type
# Cue words are matched in any case; the name itself must be capitalised.
_CUE_NAME = re.compile(
    r"\b(?i:my name is|thanks|thank you|regards|cheers|sincerely|spoke (?:to|with)|"
    r"agent named|called)\b[,:]?\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)"
)
# "Rahul from support": a capitalised word before a support or sales team.
_FROM_TEAM = re.compile(
    r"\b([A-Z][a-z]+)\s+from\s+(?i:support|customer (?:service|support|care)|the support team|"
    r"billing|sales)\b"
)
# Capitalised words after a cue that are not names ("Thanks Team", "I am Unable").
_NOT_NAMES = frozenset(
    {"team", "support", "you", "again", "all", "everyone", "guys", "so", "very", "not", "the",
     "a", "an", "unable", "able", "happy", "sad", "using", "still", "really", "just", "for",
     "in", "on", "a lot", "your", "app", "and", "someone", "nobody", "anyone", "help",
     "reply", "response", "email", "message", "call", "nothing", "people", "agents"}
)  # fmt: skip
# Product and interface words the NER model tags as a person at the start of a sentence
# ("Dashboard takes forever"). A workspace's own product names go in its allow-list (F-14).
_PRODUCT_WORDS = frozenset(
    {"dashboard", "app", "menu", "settings", "login", "checkout", "cart", "search", "export",
     "sync", "update", "café", "cafe", "profile", "account", "page", "inbox", "calendar",
     "notifications", "invoice", "invoices", "billing", "support", "upload", "onboarding"}
)  # fmt: skip


@dataclass(frozen=True, slots=True)
class Masked:
    text: str
    counts: dict[str, int]


@dataclass(frozen=True, slots=True)
class _Span:
    start: int
    end: int
    label: str
    score: float


class PiiMasker:
    """Thread-safe lazy wrapper around one Presidio engine."""

    def __init__(self) -> None:
        self._engine: AnalyzerEngine | None = None
        self._lock = threading.Lock()

    def _load(self) -> AnalyzerEngine:
        with self._lock:
            if self._engine is None:
                self._engine = _build_engine()
            return self._engine

    def mask(self, text: str, allow: frozenset[str] = frozenset()) -> Masked:
        if not text:
            return Masked(text, {})
        engine = self._load()
        spans = [
            _Span(r.start, r.end, PLACEHOLDERS[r.entity_type], r.score)
            for r in engine.analyze(
                text=text, language="en", entities=ENTITIES, score_threshold=SCORE_THRESHOLD
            )
            if r.entity_type in PLACEHOLDERS
        ]
        spans = [s for s in spans if s.label != "NAME" or _could_be_name(text[s.start : s.end])]
        spans += _cue_names(text) + _cue_phones(text)
        if allow:
            spans = [
                s
                for s in spans
                if not (s.label == "NAME" and text[s.start : s.end].casefold() in allow)
            ]
        return _replace(text, spans)


def _could_be_name(found: str) -> bool:
    """NER names with no letter (emoji) or that are one product word are not names."""
    return any(c.isalpha() for c in found) and found.strip().casefold() not in _PRODUCT_WORDS


def _cue_names(text: str) -> list[_Span]:
    found = []
    for pattern in (_CUE_NAME, _FROM_TEAM):
        for match in pattern.finditer(text):
            first = match.group(1).split()[0]
            if first.casefold() in _NOT_NAMES:
                continue
            found.append(_Span(match.start(1), match.end(1), "NAME", 0.6))
    return found


def _cue_phones(text: str) -> list[_Span]:
    return [_Span(m.start(1), m.end(1), "PHONE", 0.7) for m in _CUE_PHONE.finditer(text)]


def _replace(text: str, spans: list[_Span]) -> Masked:
    """Overlapping detections keep the higher score, then the longer span."""
    chosen: list[_Span] = []
    for span in sorted(spans, key=lambda s: (-s.score, -(s.end - s.start), s.start)):
        if all(span.end <= c.start or span.start >= c.end for c in chosen):
            chosen.append(span)
    counts: Counter[str] = Counter()
    out = text
    for span in sorted(chosen, key=lambda s: s.start, reverse=True):
        out = out[: span.start] + f"[{span.label}]" + out[span.end :]
        counts[span.label] += 1
    return Masked(out, dict(counts))


def _build_engine() -> AnalyzerEngine:
    from presidio_analyzer import (  # noqa: PLC0415 - heavy import, loaded on first use
        AnalyzerEngine,
        Pattern,
        PatternRecognizer,
        RecognizerRegistry,
    )
    from presidio_analyzer.nlp_engine import NlpEngineProvider  # noqa: PLC0415
    from presidio_analyzer.predefined_recognizers import InAadhaarRecognizer  # noqa: PLC0415

    # Presidio warns once per call about spaCy labels it does not map (CARDINAL, DATE...);
    # we only ask for the DR-28 entities, so those warnings carry no information.
    logging.getLogger("presidio-analyzer").setLevel(logging.ERROR)
    nlp = NlpEngineProvider(
        nlp_configuration={
            "nlp_engine_name": "spacy",
            "models": [{"lang_code": "en", "model_name": "en_core_web_sm"}],
        }
    ).create_engine()
    registry = RecognizerRegistry(supported_languages=["en"])
    registry.load_predefined_recognizers(languages=["en"], nlp_engine=nlp)
    registry.add_recognizer(InAadhaarRecognizer())
    registry.add_recognizer(
        PatternRecognizer(
            supported_entity="ELUCIS_PHONE",
            patterns=[Pattern(f"phone_{i}", p, 0.7) for i, p in enumerate(_PHONE_PATTERNS)],
        )
    )
    registry.add_recognizer(
        PatternRecognizer(supported_entity="ELUCIS_PAN", patterns=[Pattern("pan", _PAN, 0.8)])
    )
    return AnalyzerEngine(nlp_engine=nlp, registry=registry, supported_languages=["en"])


_default = PiiMasker()


def allow_set(names: Iterable[str]) -> frozenset[str]:
    """The comparison form of a workspace's never-masked names (F-14)."""
    return frozenset(n.strip().casefold() for n in names if n.strip())


def mask(text: str, allow: frozenset[str] = frozenset()) -> Masked:
    """Mask with the process-wide engine; ``allow`` comes from ``allow_set``."""
    return _default.mask(text, allow)
