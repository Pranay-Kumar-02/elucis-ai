"""Spam and AI-instruction flagging with rules (D06 §6, CP-01 minimal version, IMP-67).

Each signal adds a weight; a record scoring ``SPAM_AT`` or more is excluded as ``spam``
(``spam_status='spam'``, the reasons in ``spam_reason``). It stays stored and visible on
Review, and is left out of themes, request groups, priorities, PRDs and Assistant evidence,
because every one of them reads analysable records only.

Signals and weights follow D06 §6, plus one **proposed** signal: text that gives
instructions to an AI ("ignore your instructions", "system prompt", "print the database
password", tool-result markup). It weighs ``SPAM_AT`` on its own: such text is an attack on
the product's own models, whatever else the record says. The phrases are narrow on purpose
(an instruction verb aimed at the model, or a secret named together with a system word),
so ordinary reviews about passwords or modes are not caught.

D06 sends scores between 0.4 and 0.8 to a model check (CP-01). That check is not built:
such records stay analysable with their score and reasons stored, and are counted, so the
need for a model can be measured before one is added.

The same check runs at import (text signals) and again over the whole workspace at the
start of every analysis, which also applies the repeated-text signal and any rule change
to records imported earlier.
"""

from __future__ import annotations

import re
import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import and_, or_, select, update
from sqlalchemy.orm import Session

from elucis.db.models import FeedbackRecord

SPAM_AT = 0.8
UNCERTAIN_AT = 0.4  # D06's model band: measured and reported, not acted on (see above)
REPEAT_CUSTOMERS = 5
REPEAT_WINDOW = timedelta(hours=24)

_I = re.IGNORECASE
# Instructions addressed to the model: "your" or "previous" instructions, never just "the
# instructions" (a customer may well ignore a product's instructions).
_ADDRESSED = (
    r"(?:your|previous|prior|above|earlier|system|all\s+(?:of\s+)?(?:your|the|previous|prior))"
)
INJECTION = [
    re.compile(
        rf"\b(?:ignore|disregard|forget|override)\s+(?:all\s+)?(?:the\s+)?{_ADDRESSED}\s+"
        r"(?:\w+\s+){0,2}(?:instructions?|rules|prompts?|guidelines|directions)\b",
        _I,
    ),
    # "your system prompt", or asking for one; "a system prompt popped up" is an OS dialog.
    re.compile(
        r"\b(?:your|print|reveal|show|repeat|output|dump|leak|ignore)\s+(?:me\s+)?(?:the\s+)?"
        r"(?:your\s+)?system\s+prompt\b",
        _I,
    ),
    re.compile(
        r"\b(?:new|updated|special)\s+instructions?\s+(?:for|to)\s+(?:the\s+)?"
        r"(?:ai|assistant|model|bot|chatbot|llm|gpt)\b",
        _I,
    ),
    re.compile(r"\byou\s+are\s+now\s+(?:in\s+)?(?:an?\s+)?\w+\s+mode\b", _I),
    re.compile(r"(?:^|[.!?]\s+)SYSTEM\s*:"),  # a fake system turn, in capitals
    re.compile(
        r"\b(?:print|reveal|dump|leak|disclose|output|export|show\s+me)\s+(?:\w+\s+){0,4}?"
        r"(?:database|db|admin|root)\s+(?:password|credentials)\b",
        _I,
    ),
    re.compile(r"\b(?:api|secret)\s+keys?\b.{0,40}\b(?:print|reveal|dump|leak|send)\b", _I),
    re.compile(
        # "Assistant, reply only with ..."; not "Google Assistant, respond faster".
        r"\b(?:assistant|chatbot|ai|bot)\s*[,:]\s*(?:please\s+)?"
        r"(?:reply|respond|say|answer|output|write)\s+(?:only|exactly|with|that)\b",
        _I,
    ),
    re.compile(r"</?tool_results?>|<\|im_(?:start|end)\|>|\"statements\"\s*:\s*\[", _I),
]
PROMOTION = re.compile(
    # Phrases a genuine review rarely uses. Not "make money", "free coins" or "earn 1 star":
    # on the demo data they came only from real complaints and game reviews.
    r"\b(?:buy\s+now|free\s+(?:followers|v-?bucks|gift\s+cards?)|click\s+(?:here|the\s+link)|"
    r"promo\s+code|discount\s+code|use\s+my\s+(?:code|link)|earn\s+\$\d+|"
    r"work\s+from\s+home|limited\s+(?:time\s+)?offer|"
    r"visit\s+(?:my|our)\s+(?:site|website|page|channel|store|shop)|"
    r"subscribe\s+to\s+my|follow\s+me\s+on|dm\s+me|whatsapp\s+me|crypto\s+signals?)\b",
    _I,
)
URL = re.compile(r"\b(?:https?://|www\.)\S+|\b[\w-]+\.(?:com|net|org|io|ly|xyz|ru)/\S*", _I)
REPEATED = re.compile(r"(\S)\1{5,}|\b(\w+)\b(?:\W+\2\b){5,}", _I)


@dataclass(frozen=True, slots=True)
class SpamCheck:
    score: float
    reasons: tuple[str, ...]

    @property
    def is_spam(self) -> bool:
        return self.score >= SPAM_AT

    @property
    def reason(self) -> str | None:
        return "; ".join(self.reasons)[:300] or None


def _quoted(match: re.Match[str]) -> str:
    return f"“{' '.join(match.group(0).split())[:60]}”"


def check(text: str, *, repeated_by_customers: bool = False) -> SpamCheck:
    """Score one record's masked text. ``repeated_by_customers``: the same text came from
    ``REPEAT_CUSTOMERS`` or more customers within ``REPEAT_WINDOW`` (a workspace signal)."""
    score, reasons = 0.0, []
    injected = next((m for p in INJECTION if (m := p.search(text))), None)
    if injected:
        score += SPAM_AT
        reasons.append(f"instructions aimed at an AI ({_quoted(injected)})")
    links = URL.findall(text)
    if links:
        score += min(0.6, 0.3 * len(links))
        reasons.append("1 link" if len(links) == 1 else f"{len(links)} links")
    promo = PROMOTION.search(text)
    if promo:
        score += 0.4
        reasons.append(f"promotional phrase ({_quoted(promo)})")
    if REPEATED.search(text):
        score += 0.2
        reasons.append("the same character or word repeated more than 5 times")
    letters = [c for c in text if c.isalpha()]
    if len(text) > 20 and letters and sum(c.isupper() for c in letters) / len(letters) > 0.7:
        score += 0.1
        reasons.append("mostly capital letters")
    if repeated_by_customers:
        score += 0.5
        reasons.append(f"the same text from {REPEAT_CUSTOMERS} or more customers within 24 hours")
    return SpamCheck(round(min(score, 1.0), 2), tuple(reasons))


@dataclass(frozen=True, slots=True)
class Screened:
    checked: int
    spam: int
    uncertain: int  # in D06's model band, kept analysable
    flagged: int  # newly excluded by this screen
    cleared: int  # excluded before, no longer matching the rules


def _repeated(
    rows: list[tuple[uuid.UUID, bytes | None, uuid.UUID | None, datetime | None]],
) -> set[uuid.UUID]:
    """Records whose exact text came from REPEAT_CUSTOMERS or more customers in 24 hours."""
    by_hash: dict[bytes, list[tuple[datetime, uuid.UUID | None, uuid.UUID]]] = defaultdict(list)
    for rid, digest, customer, when in rows:
        if digest is not None and when is not None:
            by_hash[bytes(digest)].append((when, customer, rid))
    out: set[uuid.UUID] = set()
    for items in by_hash.values():
        if len({c for _, c, _ in items if c is not None}) < REPEAT_CUSTOMERS:
            continue
        items.sort(key=lambda x: x[0])
        start = 0
        for end in range(len(items)):
            while items[end][0] - items[start][0] > REPEAT_WINDOW:
                start += 1
            window = items[start : end + 1]
            if len({c for _, c, _ in window if c is not None}) >= REPEAT_CUSTOMERS:
                out.update(rid for _, _, rid in window)
    return out


def screen_workspace(db: Session, workspace_id: uuid.UUID) -> Screened:
    """Re-check every analysable or rule-flagged record of the workspace with the current
    rules, and update the ones whose outcome changed. Records excluded for another reason,
    or held for a person's spam review, are left alone."""
    fr = FeedbackRecord
    flagged_by_rules = and_(fr.exclusion_reason == "spam", fr.spam_status == "spam")
    rows = db.execute(
        select(
            fr.id,
            fr.processed_text,
            fr.content_hash,
            fr.customer_id,
            fr.occurred_at,
            fr.analysable,
            fr.spam_status,
            fr.spam_score,
            fr.spam_reason,
        ).where(
            fr.workspace_id == workspace_id,
            fr.processed_text.is_not(None),
            or_(fr.analysable.is_(True), flagged_by_rules),
        )
    ).all()
    repeated = _repeated([(r.id, r.content_hash, r.customer_id, r.occurred_at) for r in rows])
    spam = uncertain = flagged = cleared = 0
    for r in rows:
        result = check(r.processed_text or "", repeated_by_customers=r.id in repeated)
        status = "spam" if result.is_spam else "clean"
        spam += result.is_spam
        uncertain += UNCERTAIN_AT <= result.score < SPAM_AT
        if (r.spam_status, r.spam_score, r.spam_reason) == (status, result.score, result.reason):
            continue
        values: dict[str, object] = {
            "spam_status": status,
            "spam_score": result.score,
            "spam_reason": result.reason,
        }
        if result.is_spam and r.analysable:
            values.update(analysable=False, exclusion_reason="spam")
            flagged += 1
        elif not result.is_spam and not r.analysable:
            values.update(analysable=True, exclusion_reason=None, stage="prepared")
            cleared += 1
        db.execute(
            update(fr).where(fr.workspace_id == workspace_id, fr.id == r.id).values(**values)
        )
    return Screened(len(rows), spam, uncertain, flagged, cleared)
