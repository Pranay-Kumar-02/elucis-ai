"""PRD drafts (IMP-51, proposed): the evidence pack, the facts the model may quote, the
output rules, assembly into Markdown sections, the citation check and the Markdown export.
Pure functions: no database and no model, so every rule is unit-tested.

A PRD is a list of sections, each Markdown text. In the problem and evidence sections every
statement is one line ending in evidence markers such as ``[E3]``; a marker names a record in
the version's evidence pack (``E3 -> record ID``). ``check_sections`` runs after generation
and after every edit, and flags markers that name no record in the pack and statements that
cite none, so a claim without real evidence is always visible.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass
from typing import Any

from elucis.ai.prompts import Cp06Claim, Cp06Out, render_records
from elucis.modules.analysis.tasks import OutputRuleError
from elucis.modules.prioritisation.schemas import PriorityOut

SECTIONS: tuple[tuple[str, str], ...] = (
    ("problem", "Problem"),
    ("evidence", "Evidence"),
    ("users_affected", "Users affected"),
    ("goals", "Goals"),
    ("requirements", "Requirements"),
    ("success_metrics", "Success metrics"),
    ("open_questions", "Open questions"),
)
SECTION_KEYS = tuple(key for key, _ in SECTIONS)
CITED_SECTIONS = frozenset({"problem", "evidence"})
FACT_SECTIONS = ("problem", "evidence", "users_affected")
PACK_SIZE = 10  # with 500-character quotes this fits the 4,096-token context with the reply
MAX_QUOTE_CHARS = 500
MARKER = re.compile(r"\[(E\d{1,3})\]")
NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
EVIDENCE_ID = re.compile(r"\bE\d{1,3}\b")
TREND_WORDS = {"up": "rising", "down": "falling"}
SOURCE_NAMES = {
    "review": "reviews",
    "ticket": "support tickets",
    "feature_request": "idea-portal posts",
    "transcript": "call notes",
    "other": "other feedback",
}


@dataclass(frozen=True, slots=True)
class PackItem:
    code: str
    record_id: str
    text: str
    source_type: str
    occurred_at: str | None


@dataclass(frozen=True, slots=True)
class Issue:
    section: str
    kind: str  # "unknown_citation" | "uncited_statement"
    detail: str


def pack_items(records: Iterable[Any]) -> list[PackItem]:
    """Evidence records (masked text) as E1..En, cut to a length the context can hold."""
    out = []
    for n, r in enumerate(records, start=1):
        text = r.text if len(r.text) <= MAX_QUOTE_CHARS else r.text[: MAX_QUOTE_CHARS - 1] + "…"
        out.append(
            PackItem(
                code=f"E{n}",
                record_id=str(r.record_id),
                text=text,
                source_type=r.source_type,
                occurred_at=r.occurred_at.isoformat() if r.occurred_at else None,
            )
        )
        if n == PACK_SIZE:
            break
    return out


def facts(item: PriorityOut, total_items: int, framework: str = "RICE") -> list[str]:
    """Figures computed by the product; the only numbers the model may write (AIR-16)."""
    sources = ", ".join(f"{SOURCE_NAMES.get(k, k)}: {v:,}" for k, v in sorted(item.sources.items()))
    negative = next((r for r in item.impact.reasons if "negative" in r), "")
    lines = [
        f"Supporting records: {item.record_count:,} ({sources})",
        (
            f"Known customers: {item.known_customers:,}"
            if item.known_customers
            else "Known customers: not recorded in this data"
        ),
        "Trend over recent weeks: not known, the records carry no dates"
        if item.trend == "undated"
        else f"Trend over recent weeks: {TREND_WORDS.get(item.trend, 'steady')}",
        f"Priority: rank {item.rank} of {total_items} by {framework} score {item.score:g}",
    ]
    if negative:
        lines.append(f"Sentiment: {negative.split(',')[0]}")
    return lines


def _numbers(text: str) -> set[str]:
    """Numbers in prose, ignoring evidence IDs such as E3 and thousands separators."""
    return {n.replace(",", "") for n in NUMBER.findall(EVIDENCE_ID.sub("", text))}


def user_content(
    *, product: str, kind: str, title: str, fact_lines: Sequence[str], pack: Sequence[PackItem]
) -> str:
    noun = "pain point" if kind == "theme" else "feature request"
    return "\n".join(
        [
            f"Product: {product or 'not described'}",
            f"Write a PRD for this {noun}: {title}",
            "Facts:",
            *(f"- {line}" for line in fact_lines),
            "Customer feedback records (masked; use their ids as evidence):",
            render_records([(p.code, p.text) for p in pack]),
        ]
    )


def check_output(out: Cp06Out, *, codes: frozenset[str], fact_lines: Sequence[str]) -> None:
    """The call's own rules: every problem and evidence statement cites at least one record
    in the pack, no unknown IDs, and no number that is not among the facts. A broken rule
    makes run_task retry with the problem fed back."""
    problems: list[str] = []
    for section in ("problem", "evidence"):
        claims: list[Cp06Claim] = getattr(out, section)
        for n, claim in enumerate(claims, start=1):
            unknown = [e for e in claim.evidence if e not in codes]
            if unknown:
                problems.append(f"{section} item {n} cites ids that were not given: {unknown}")
            if not [e for e in claim.evidence if e in codes]:
                problems.append(f"{section} item {n} cites no record")
    allowed = set().union(*(_numbers(line) for line in fact_lines))
    texts = [c.text for c in (*out.problem, *out.evidence)] + [out.users_affected]
    invented = sorted(set().union(*(_numbers(t) for t in texts)) - allowed)
    if invented:
        problems.append(f"numbers not among the facts: {invented}; use the facts or no numbers")
    if problems:
        raise OutputRuleError("; ".join(problems))


def _cited_lines(claims: Sequence[Cp06Claim]) -> str:
    return "\n".join(
        f"- {c.text.strip()} " + " ".join(f"[{e}]" for e in dict.fromkeys(c.evidence))
        for c in claims
    )


def _bullets(items: Sequence[str]) -> str:
    return "\n".join(f"- {i.strip()}" for i in items)


def assemble(out: Cp06Out, fact_lines: Sequence[str]) -> list[dict[str, str]]:
    """Model output -> the seven Markdown sections, in template order."""
    body = {
        "problem": _cited_lines(out.problem),
        "evidence": _cited_lines(out.evidence),
        "users_affected": _bullets(fact_lines[:3]) + "\n\n" + out.users_affected.strip(),
        "goals": _bullets(out.goals),
        "requirements": _bullets(out.requirements),
        "success_metrics": _bullets(out.success_metrics),
        "open_questions": _bullets(out.open_questions),
    }
    return [{"key": key, "title": title, "markdown": body[key]} for key, title in SECTIONS]


def check_sections(sections: Sequence[dict[str, str]], codes: Iterable[str]) -> list[Issue]:
    """Flag markers naming no record in the pack, and problem or evidence statements (lines)
    that cite no record. Run on every version, generated or edited."""
    known = set(codes)
    issues: list[Issue] = []
    for section in sections:
        key, text = section["key"], section["markdown"]
        for code in dict.fromkeys(MARKER.findall(text)):
            if code not in known:
                issues.append(Issue(key, "unknown_citation", f"[{code}] names no evidence record"))
        if key not in CITED_SECTIONS:
            continue
        for line in text.splitlines():
            statement = line.strip().lstrip("-*").strip()
            if statement and not any(c in known for c in MARKER.findall(statement)):
                short = statement if len(statement) <= 80 else statement[:79] + "…"
                issues.append(Issue(key, "uncited_statement", f"No evidence cited: “{short}”"))
    return issues


def issues_json(issues: Sequence[Issue]) -> list[dict[str, str]]:
    return [asdict(i) for i in issues]


def to_markdown(
    title: str,
    sections: Sequence[dict[str, str]],
    pack: Sequence[dict[str, Any]],
    issues: Sequence[dict[str, str]],
) -> str:
    """The export (API-67): a draft notice, the sections, any flags and the evidence list."""
    lines = [
        f"# {title}",
        "",
        "> Draft generated by a local model from masked customer feedback. Check every "
        "statement against its evidence before use.",
        "",
    ]
    for s in sections:
        lines += [f"## {s['title']}", "", s["markdown"].strip() or "_Empty._", ""]
    if issues:
        lines += ["## Citation flags", ""]
        lines += [
            f"- {dict(SECTIONS).get(i['section'], i['section'])}: {i['detail']}" for i in issues
        ]
        lines.append("")
    lines += ["## Evidence records", ""]
    for p in pack:
        when = f", {p['occurred_at'][:10]}" if p.get("occurred_at") else ""
        quote = " ".join(str(p["text"]).split())
        lines.append(
            f"- **{p['code']}** ({SOURCE_NAMES.get(p['source_type'], p['source_type'])}{when}, "
            f"record {p['record_id']}): “{quote}”"
        )
    return "\n".join(lines).rstrip() + "\n"
