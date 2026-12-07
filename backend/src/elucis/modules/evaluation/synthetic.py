"""Synthetic feedback for a fictional product, with built-in ground truth (IMP-48).

Everything here is deterministic for a given seed: which theme, source, date, product version,
customer and rating each record gets, which records carry obviously fake personal data, and
the briefs the local model writes the text from. The model call itself lives in
``scripts/generate_synthetic_feedback.py``; this module only plans records and assembles the
output, so it can be tested without a model.

The product, "Brindlewick", is invented (no product by that name was found). Every record is
marked ``"synthetic": true`` and the data must never be presented as real customer feedback.
"""

from __future__ import annotations

import csv
import io
import json
import random
import re
from collections import Counter, defaultdict
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Literal

PRODUCT = "Brindlewick"
PRODUCT_LINE = (
    "Brindlewick is a fictional project-planning app for small teams: boards, timelines, "
    "calendar sync, file attachments, comments and notifications, on the web and in mobile apps."
)
START = date(2026, 3, 1)
END = date(2026, 11, 30)
# Release calendar: version -> release date.
RELEASES: tuple[tuple[str, date], ...] = (
    ("4.0", date(2026, 2, 16)),
    ("4.1", date(2026, 3, 23)),
    ("4.2", date(2026, 4, 27)),
    ("4.3", date(2026, 5, 25)),
    ("4.4", date(2026, 6, 15)),  # fixes the attachment crash
    ("4.5", date(2026, 7, 13)),
    ("4.6", date(2026, 8, 10)),  # introduces the calendar sync bug
    ("4.7", date(2026, 9, 14)),
    ("4.8", date(2026, 10, 19)),
    ("4.9", date(2026, 11, 16)),
)
PRICE_CHANGE = date(2026, 5, 1)

Source = Literal["review", "ticket", "call_note", "feature_request"]
Sentiment = Literal["positive", "neutral", "negative", "mixed"]
Pattern = Literal["flat", "spike", "fade", "rising", "after"]
SOURCES: tuple[Source, ...] = ("review", "ticket", "call_note", "feature_request")
# The import source type for each generated source (call notes are short transcripts).
IMPORT_SOURCE_TYPE: dict[Source, str] = {
    "review": "review",
    "ticket": "ticket",
    "call_note": "transcript",
    "feature_request": "feature_request",
}
ISSUE_CATEGORIES = frozenset({"bug_report", "usability_issue", "performance_issue"})


@dataclass(frozen=True, slots=True)
class Theme:
    id: str
    label: str
    brief: str
    category: str
    sentiment: Sentiment
    share: float
    pattern: Pattern
    sources: dict[Source, float]
    pattern_date: date | None = None

    @property
    def is_issue(self) -> bool:
        return self.category in ISSUE_CATEGORIES

    @property
    def is_request(self) -> bool:
        return self.category == "feature_request"


_PROBLEM: dict[Source, float] = {"review": 0.45, "ticket": 0.40, "call_note": 0.15}
_REQUEST: dict[Source, float] = {"feature_request": 0.55, "review": 0.20, "call_note": 0.25}

THEMES: tuple[Theme, ...] = (
    Theme(
        "calendar_sync",
        "Calendar sync duplicates events",
        "since a recent update, syncing "
        "with an external calendar creates duplicate events, sometimes dozens of copies",
        "bug_report",
        "negative",
        0.10,
        "spike",
        _PROBLEM,
        date(2026, 8, 10),
    ),
    Theme(
        "attachment_crash",
        "Mobile app crashes on attachment upload",
        "the mobile app crashes or closes when uploading a photo or file attachment to a task",
        "bug_report",
        "negative",
        0.08,
        "fade",
        _PROBLEM,
        date(2026, 6, 15),
    ),
    Theme(
        "session_timeout",
        "Sign-in sessions time out",
        "users are signed out every few minutes or lose unsaved work when the session times out",
        "bug_report",
        "negative",
        0.06,
        "flat",
        _PROBLEM,
    ),
    Theme(
        "slow_boards",
        "Boards load slowly on large projects",
        "boards and timelines with many tasks take a long time to load, scroll or filter",
        "performance_issue",
        "negative",
        0.08,
        "flat",
        _PROBLEM,
    ),
    Theme(
        "permissions",
        "Sharing and permission settings are confusing",
        "it is hard to understand who can see or edit a project; guests see too much or too little",
        "usability_issue",
        "negative",
        0.07,
        "flat",
        _PROBLEM,
    ),
    Theme(
        "notifications",
        "Too many notifications",
        "the app sends too many notifications and "
        "emails, and the settings to reduce them are hard to find",
        "usability_issue",
        "negative",
        0.06,
        "flat",
        _PROBLEM,
    ),
    Theme(
        "price_increase",
        "Per-seat price increase",
        "the new per-seat pricing introduced in May makes the plan too expensive for small teams",
        "other",
        "negative",
        0.08,
        "after",
        {"review": 0.5, "ticket": 0.2, "call_note": 0.3},
        PRICE_CHANGE,
    ),
    Theme(
        "slow_support",
        "Slow support replies",
        "support takes days to answer and replies do not solve the problem",
        "other",
        "negative",
        0.06,
        "flat",
        {"review": 0.4, "ticket": 0.3, "call_note": 0.3},
    ),
    Theme(
        "pdf_export",
        "Export timeline to PDF",
        "asks for a way to export the project timeline or Gantt view to PDF to share with clients",
        "feature_request",
        "neutral",
        0.08,
        "rising",
        _REQUEST,
    ),
    Theme(
        "dark_mode",
        "Dark mode on mobile",
        "asks for a dark mode in the mobile apps",
        "feature_request",
        "neutral",
        0.06,
        "flat",
        _REQUEST,
    ),
    Theme(
        "chat_integration",
        "Team chat integration",
        "asks for an integration that posts "
        "task updates into the team's chat tool and lets people reply from there",
        "feature_request",
        "neutral",
        0.05,
        "flat",
        _REQUEST,
    ),
    Theme(
        "onboarding",
        "Easy onboarding and templates",
        "praises how quick it was to get the "
        "team started, the ready-made templates and the clean design",
        "praise",
        "positive",
        0.12,
        "flat",
        {"review": 0.75, "call_note": 0.25},
    ),
    Theme(
        "export_billing",
        "How do I export or bill",
        "asks how to export data to a spreadsheet, change the billing email or download invoices",
        "question",
        "neutral",
        0.05,
        "flat",
        {"ticket": 0.8, "call_note": 0.2},
    ),
    Theme(
        "none",
        "General comment (no theme)",
        "a short general comment about the app with no "
        "specific topic, for example that it is good or fine",
        "praise",
        "positive",
        0.05,
        "flat",
        {"review": 1.0},
    ),
)

SOURCE_STYLE: dict[Source, tuple[str, int, int]] = {
    "review": ("an app-store style review written by the customer", 12, 60),
    "ticket": ("a support ticket written by the customer to the support team", 25, 90),
    "call_note": (
        "a short note an account manager wrote after a call with the customer, in the "
        "third person (for example 'Customer said ...')",
        12,
        45,
    ),
    "feature_request": ("an idea-portal post where the customer asks for a feature", 12, 55),
}

# Obviously fake personal data, added to some tickets and call notes so masking can be shown.
FAKE_NAMES = ("Jordan Vale", "Priya Okafor", "Mateo Lindqvist", "Hana Brightwater",
              "Samir Castellano", "Ines Holloway", "Tobias Wren", "Aiko Marchetti")  # fmt: skip
PII_RATE = 0.08
# Real brands the text must not name (the prompt forbids them; this catches slips).
BRAND_BLOCKLIST = re.compile(
    r"\b(slack|jira|asana|trello|notion|microsoft|outlook|google|gmail|zoom|clickup|basecamp|"
    r"dropbox|salesforce|apple|iphone|samsung|monday\.com|teams app|whatsapp)\b",
    re.IGNORECASE,
)


@dataclass(slots=True)
class Planned:
    """One record before its text is written."""

    index: int
    theme: Theme
    source: Source
    created_at: datetime
    version: str
    platform: str
    customer_id: str
    rating: int | None
    pii: bool
    text: str = ""


@dataclass(frozen=True, slots=True)
class Brief:
    """One model call: up to ``len(indices)`` messages for records that share a brief."""

    key: tuple[str, Source, int | None]
    indices: tuple[int, ...]


def version_on(day: date) -> str:
    current = RELEASES[0][0]
    for version, released in RELEASES:
        if released <= day:
            current = version
    return current


def _weighted[K](rng: random.Random, weights: Mapping[K, float]) -> K:
    keys = list(weights)
    return rng.choices(keys, weights=[weights[k] for k in keys])[0]


def draw_date(rng: random.Random, theme: Theme) -> date:
    """A date between START and END following the theme's time pattern."""
    span = (END - START).days
    pivot = theme.pattern_date
    if theme.pattern == "rising":
        # Density grows linearly over the period: inverse-CDF of a triangular density.
        offset = int(span * (rng.random() ** 0.5))
    elif theme.pattern == "spike" and pivot is not None:
        if rng.random() < 0.7:  # most reports in the six weeks after the release
            offset = (pivot - START).days + int(rng.random() * 42)
        else:
            offset = int(rng.random() * span)
    elif theme.pattern == "fade" and pivot is not None:
        before = (pivot - START).days
        offset = (
            int(rng.random() * before)
            if rng.random() < 0.85
            else (before + int(rng.random() * (span - before)))
        )
    elif theme.pattern == "after" and pivot is not None:
        start = max((pivot - START).days, 0)
        offset = start + int(rng.random() * (span - start))
    else:
        offset = int(rng.random() * span)
    return START + timedelta(days=min(max(offset, 0), span))


def _rating(rng: random.Random, sentiment: Sentiment) -> int:
    choices = {"negative": (1, 2), "mixed": (2, 3), "neutral": (3, 4), "positive": (4, 5)}
    return rng.choice(choices[sentiment])


def plan_records(n: int, seed: int) -> list[Planned]:
    """Theme, source, date, version, customer, rating and PII flag for ``n`` records."""
    rng = random.Random(seed)  # noqa: S311 - reproducible test data, not security
    customers = max(n // 3, 1)
    # Skewed: a few customers write often, most write once or twice.
    weights = [1 / (k**0.8) for k in range(1, customers + 1)]
    out: list[Planned] = []
    for i in range(n):
        theme = rng.choices(THEMES, weights=[t.share for t in THEMES])[0]
        source = _weighted(rng, theme.sources)
        day = draw_date(rng, theme)
        moment = datetime(day.year, day.month, day.day, rng.randrange(7, 22),
                          rng.randrange(60), tzinfo=UTC)  # fmt: skip
        customer = rng.choices(range(1, customers + 1), weights=weights)[0]
        out.append(
            Planned(
                index=i,
                theme=theme,
                source=source,
                created_at=moment,
                version=version_on(day),
                platform=rng.choice(("web", "web", "ios", "android")),
                customer_id=f"cust-{customer:04d}",
                rating=_rating(rng, theme.sentiment) if source == "review" else None,
                pii=source in ("ticket", "call_note") and rng.random() < PII_RATE,
            )
        )
    return out


def briefs(records: list[Planned], size: int = 20) -> list[Brief]:
    """Group records that can share one model call: same theme, source and rating."""
    groups: dict[tuple[str, Source, int | None], list[int]] = defaultdict(list)
    for r in records:
        groups[(r.theme.id, r.source, r.rating)].append(r.index)
    out: list[Brief] = []
    for key in sorted(groups, key=lambda k: (k[0], k[1], k[2] or 0)):
        idx = groups[key]
        out.extend(Brief(key, tuple(idx[s : s + size])) for s in range(0, len(idx), size))
    return out


def prompt_for(brief: Brief, records: list[Planned], count: int) -> str:
    """The user message for one call. The system message says it is test data."""
    first = records[brief.indices[0]]
    style, lo, hi = SOURCE_STYLE[first.source]
    tone = (
        f"The customer gave {first.rating} out of 5 stars."
        if first.rating is not None
        else f"Overall tone: {first.theme.sentiment}."
    )
    return "\n".join(
        [
            PRODUCT_LINE,
            f"Write {count} different messages. Each is {style}.",
            f"Topic: {first.theme.brief}.",
            tone,
            f"Each message is {lo} to {hi} words. Vary the wording, detail, tone and length; write "
            "like different real people, some brief, some detailed, an occasional typo. Start "
            "the messages in different ways.",
            f"Name {PRODUCT} in only a few messages, and do not start with it. Do not mention "
            "star ratings, version numbers or prices in figures. Do not name any other real "
            "company, product, app store or phone brand. Do not include names, email addresses "
            "or phone numbers.",
            f'Return JSON: {{"messages": ["...", "..."]}} with exactly {count} messages.',
        ]
    )


SYSTEM_PROMPT = (
    "You write realistic but entirely fictional customer feedback for a software test dataset. "
    "The product and all people are invented. Reply with JSON only, exactly matching the schema."
)


def acceptable(text: str, source: Source) -> bool:
    """Length within a tolerance of the brief and no real brand names."""
    _, lo, hi = SOURCE_STYLE[source]
    words = len(text.split())
    return int(lo * 0.6) <= words <= int(hi * 1.6) and not BRAND_BLOCKLIST.search(text)


def normalise(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().lower())


def add_fake_pii(record: Planned) -> str:
    """Append obviously fake contact details (example.com, 555-01xx, invented names)."""
    rng = random.Random(record.index * 7919)  # noqa: S311 - reproducible test data, not security
    name = rng.choice(FAKE_NAMES)
    first, last = name.lower().split()
    email = f"{first}.{last}@example.com"
    phone = f"555-01{rng.randrange(100):02d}"
    if record.source == "call_note":
        extra = f" Contact: {name}, {email}."
    else:
        extra = rng.choice(
            (
                f" You can reach me at {email} or {phone}. Thanks, {name}",
                f" My name is {name}, call me on {phone} if you need more details.",
                f" Please reply to {email}. Regards, {name}",
            )
        )
    return record.text.rstrip() + extra


def to_jsonl_row(r: Planned) -> dict[str, object]:
    row: dict[str, object] = {
        "id": f"syn-{r.index + 1:06d}",
        "synthetic": True,
        "source": r.source,
        "text": r.text,
        "created_at": r.created_at.isoformat().replace("+00:00", "Z"),
        "customer_id": r.customer_id,
        "product_version": r.version,
        "platform": r.platform,
    }
    if r.rating is not None:
        row["rating"] = r.rating
    return row


TRUTH_COLUMNS = ("record_id", "text", "is_issue", "category", "is_feature_request",
                 "request_group", "label_source", "notes", "theme")  # fmt: skip


def truth_csv(records: list[Planned]) -> str:
    """Ground truth in the labels CSV format ``scripts/evaluate.py`` reads, plus ``theme``."""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(TRUTH_COLUMNS)
    for r in records:
        t = r.theme
        writer.writerow(
            [
                f"syn-{r.index + 1:06d}",
                r.text,
                "yes" if t.is_issue else "no",
                t.category,
                "yes" if t.is_request else "no",
                t.id if t.is_request else "",
                "generator (synthetic)",
                f"theme: {t.label}",
                t.id,
            ]
        )
    return buf.getvalue()


def stratified_subset(records: list[Planned], size: int, seed: int) -> list[Planned]:
    """About ``size`` records keeping each (theme, month) cell's share, in original order."""
    if size >= len(records):
        return list(records)
    rng = random.Random(seed)  # noqa: S311 - reproducible test data, not security
    cells: dict[tuple[str, int], list[Planned]] = defaultdict(list)
    for r in records:
        cells[(r.theme.id, r.created_at.month)].append(r)
    keys = sorted(cells)
    # Largest-remainder allocation: exactly ``size`` records, each cell close to its share.
    quotas = {k: len(cells[k]) * size / len(records) for k in keys}
    take = {k: int(quotas[k]) for k in keys}
    by_remainder = sorted(keys, key=lambda k: (-(quotas[k] - take[k]), k))
    for k in by_remainder[: size - sum(take.values())]:
        take[k] += 1
    chosen: list[Planned] = []
    for k in keys:
        chosen.extend(rng.sample(cells[k], take[k]))
    return sorted(chosen, key=lambda r: r.index)


def jsonl(records: list[Planned]) -> str:
    return "".join(json.dumps(to_jsonl_row(r), ensure_ascii=False) + "\n" for r in records)


@dataclass(slots=True)
class Summary:
    total: int
    by_theme: Counter[str] = field(default_factory=Counter)
    by_source: Counter[str] = field(default_factory=Counter)
    customers: int = 0
    with_pii: int = 0


def summarise(records: list[Planned]) -> Summary:
    s = Summary(total=len(records))
    s.by_theme.update(r.theme.id for r in records)
    s.by_source.update(r.source for r in records)
    s.customers = len({r.customer_id for r in records})
    s.with_pii = sum(r.pii for r in records)
    return s
