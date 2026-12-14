"""Transparent RICE inputs for pain points and request groups (SVC-15, FR-PRI-02 to FR-PRI-04;
IMP-50, proposed).

Score = Reach x Impact x Confidence / Effort (D03 SVC-15). Reach, Impact and Confidence are
computed from the stored analysis run by the fixed rules below, and each carries the reasons
the user sees; Effort is entered by a person, with a stated default until then. The same
inputs always give the same score (AC-PRI-01). No model is involved.

* Reach: the records behind the item (distinct sources and known customers shown beside it).
* Impact, on the standard RICE scale {3, 2, 1, 0.5, 0.25}: the level of the item's most
  common category, raised one level when at least half of its records are negative.
* Confidence, on the RICE levels 100% / 80% / 50%: starts high and drops one level per reason
  present, floor at low: too little evidence (fewer than 5 records or a small theme); mixed
  labels (the top category covers under 60%); weak citations (a theme with fewer than 2 quotes
  cited when it was named, or a request group where more than 30% of asks fell back to the
  customer's own words); one source type only, when the workspace has more than one.
* Effort: person-weeks (D03), default 2 until a person sets it.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

IMPACT_SCALE: tuple[tuple[float, str], ...] = (
    (0.25, "minimal"),
    (0.5, "low"),
    (1.0, "medium"),
    (2.0, "high"),
    (3.0, "massive"),
)
CATEGORY_IMPACT: dict[str, float] = {
    "bug_report": 2.0,
    "performance_issue": 2.0,
    "usability_issue": 1.0,
    "feature_request": 1.0,
    "other": 0.5,
    "question": 0.5,
    "praise": 0.25,
}
CATEGORY_NOUN: dict[str, str] = {
    "bug_report": "bug reports",
    "performance_issue": "performance issues",
    "usability_issue": "usability issues",
    "feature_request": "feature requests",
    "other": "other feedback",
    "question": "questions",
    "praise": "praise",
}
NEGATIVE_RAISE = 0.5
CONFIDENCE_LEVELS: tuple[tuple[float, str], ...] = ((1.0, "high"), (0.8, "medium"), (0.5, "low"))
MIN_RECORDS = 5
CONSISTENT_SHARE = 0.6
MIN_CITED = 2
MAX_FALLBACK_SHARE = 0.3
DEFAULT_EFFORT_WEEKS = 2.0
MAX_EFFORT_WEEKS = 104.0
TIMES, DIVIDED_BY = "\N{MULTIPLICATION SIGN}", "\N{DIVISION SIGN}"


@dataclass(frozen=True, slots=True)
class Input:
    value: float
    label: str
    reasons: tuple[str, ...]


def number(x: float) -> str:
    """3.0 -> "3", 0.5 -> "0.5", 1.875 -> "1.88"."""
    return f"{round(x, 2):g}"


def pct(share: float) -> str:
    return f"{round(share * 100)}%"


def weeks(value: float) -> str:
    return f"{number(value)} week{'' if value == 1 else 's'}"


def _level(value: float) -> str:
    return next(label for v, label in IMPACT_SCALE if v == value)


def impact(categories: Mapping[str, int], sentiment: Mapping[str, int]) -> Input:
    n = sum(categories.values())
    if not n:
        return Input(0.25, "minimal", ("No classified records.",))
    top, count = max(
        categories.items(), key=lambda kv: (kv[1], CATEGORY_IMPACT.get(kv[0], 0.5), kv[0])
    )
    base = CATEGORY_IMPACT.get(top, 0.5)
    reasons = [
        f"Mostly {CATEGORY_NOUN.get(top, top)} ({pct(count / n)}): {_level(base)} ({number(base)})."
    ]
    negative = sentiment.get("negative", 0) / max(sum(sentiment.values()), 1)
    value = base
    levels = [v for v, _ in IMPACT_SCALE]
    if negative >= NEGATIVE_RAISE and base < levels[-1]:
        value = levels[levels.index(base) + 1]
        reasons.append(
            f"{pct(negative)} negative, at least half: raised one level to "
            f"{_level(value)} ({number(value)})."
        )
    else:
        reasons.append(f"{pct(negative)} negative, under half: not raised.")
    return Input(value, _level(value), tuple(reasons))


def confidence(
    *,
    records: int,
    small: bool,
    top_label_share: float,
    cited: int | None,
    fallback_share: float | None,
    sources: int,
    workspace_sources: int,
) -> Input:
    """``cited`` applies to themes and ``fallback_share`` to request groups (None otherwise)."""
    found: list[str] = []
    if records < MIN_RECORDS:
        found.append(f"Only {records} supporting records (fewer than {MIN_RECORDS}).")
    elif small:
        found.append("A small theme for this dataset.")
    if top_label_share < CONSISTENT_SHARE:
        found.append(
            f"Mixed labels: the most common category covers {pct(top_label_share)} "
            f"(under {pct(CONSISTENT_SHARE)})."
        )
    if cited is not None and cited < MIN_CITED:
        found.append(f"{cited} quotes cited when the theme was named (fewer than {MIN_CITED}).")
    if fallback_share is not None and fallback_share > MAX_FALLBACK_SHARE:
        found.append(
            f"{pct(fallback_share)} of asks fell back to the customer's own words "
            f"(over {pct(MAX_FALLBACK_SHARE)})."
        )
    if workspace_sources > 1 and sources == 1:
        found.append("Seen in one source type only.")
    value, label = CONFIDENCE_LEVELS[min(len(found), len(CONFIDENCE_LEVELS) - 1)]
    if found:
        return Input(value, label, tuple(found))
    checks = [f"{records} records", f"consistent labels ({pct(top_label_share)})"]
    if cited is not None:
        checks.append(f"{cited} cited quotes")
    if fallback_share is not None:
        checks.append(f"{pct(fallback_share)} of asks fell back")
    checks.append(f"{sources} source type{'' if sources == 1 else 's'}")
    return Input(value, label, (f"Not lowered: {', '.join(checks)}.",))


def rice(reach: int, impact_value: float, confidence_value: float, effort_weeks: float) -> float:
    return round(reach * impact_value * confidence_value / effort_weeks, 2)


# Frameworks (IMP-72, proposed).
# An Owner picks one framework per workspace. Every framework reads the same evidence inputs
# above (Reach, Impact, Confidence, Effort); ICE and Weighted express Effort as Ease.
Framework = Literal["rice", "ice", "value_effort", "weighted"]
FRAMEWORKS: tuple[Framework, ...] = ("rice", "ice", "value_effort", "weighted")
FRAMEWORK_NAMES: dict[str, str] = {
    "rice": "RICE",
    "ice": "ICE",
    "value_effort": "Value vs Effort",
    "weighted": "Weighted",
}
FRAMEWORK_FORMULAS: dict[str, str] = {
    "rice": f"Reach {TIMES} Impact {TIMES} Confidence {DIVIDED_BY} Effort",
    "ice": f"Impact {TIMES} Confidence {TIMES} Ease, each 1 to 10",
    "value_effort": f"Value (Reach {TIMES} Impact) {DIVIDED_BY} Effort",
    "weighted": "Weighted average of Reach, Impact, Confidence and Ease, as a score out of 100",
}
WEIGHT_NAMES: tuple[str, ...] = ("reach", "impact", "confidence", "ease")
DEFAULT_WEIGHTS: dict[str, float] = {"reach": 3.0, "impact": 3.0, "confidence": 2.0, "ease": 2.0}
MAX_WEIGHT = 10.0
# Impact on a 1-10 scale for ICE: the RICE levels spread evenly.
IMPACT_TEN: dict[float, int] = {0.25: 2, 0.5: 4, 1.0: 6, 2.0: 8, 3.0: 10}
# Ease from Effort, in person-weeks: (at most this many weeks, ease 1-10).
EASE_BANDS: tuple[tuple[float, int], ...] = ((1, 10), (2, 8), (4, 6), (8, 4), (16, 2))
MIN_EASE = 1


def ease(effort_weeks: float) -> Input:
    """Ease on a 1-10 scale, the inverse of Effort in fixed bands."""
    for limit, value in EASE_BANDS:
        if effort_weeks <= limit:
            return Input(
                value,
                f"{value} of 10",
                (f"Effort {weeks(effort_weeks)}, at most {weeks(limit)}: ease {value}.",),
            )
    last = EASE_BANDS[-1][0]
    return Input(
        MIN_EASE,
        f"{MIN_EASE} of 10",
        (f"Effort {weeks(effort_weeks)}, over {weeks(last)}: ease {MIN_EASE}.",),
    )


@dataclass(frozen=True, slots=True)
class Scored:
    score: float
    formula: str


def apply(
    framework: str,
    weights: Mapping[str, float],
    *,
    reach: int,
    impact_value: float,
    impact_label: str,
    confidence_value: float,
    effort_weeks: float,
    max_reach: int,
    reach_label: str | None = None,
) -> Scored:
    """One item's score and the formula worked out with its inputs, for a framework.

    ``max_reach`` is the largest Reach in the ranking (Weighted scores Reach relative to it).
    """
    records = reach_label or f"{reach:,} record{'' if reach == 1 else 's'}"
    impact_shown = f"{number(impact_value)} ({impact_label})"
    if framework == "rice":
        score = rice(reach, impact_value, confidence_value, effort_weeks)
        return Scored(
            score,
            f"{records} {TIMES} {impact_shown} {TIMES} {pct(confidence_value)} "
            f"{DIVIDED_BY} {weeks(effort_weeks)} = {number(score)}",
        )
    if framework == "value_effort":
        score = round(reach * impact_value / effort_weeks, 2)
        return Scored(
            score,
            f"({records} {TIMES} {impact_shown}) {DIVIDED_BY} {weeks(effort_weeks)} "
            f"= {number(score)}",
        )
    impact10 = IMPACT_TEN[impact_value]
    confidence10 = round(confidence_value * 10)
    ease10 = ease(effort_weeks).value
    if framework == "ice":
        score = float(impact10 * confidence10 * ease10)
        return Scored(
            score,
            f"impact {impact10} {TIMES} confidence {confidence10} {TIMES} ease {number(ease10)} "
            f"= {number(score)}",
        )
    if framework != "weighted":
        raise ValueError(f"unknown framework: {framework}")
    # Each input scaled 0-1 and rounded to 3 places, so the formula shown reproduces the score.
    parts = {
        "reach": round(reach / max_reach, 3) if max_reach else 0.0,
        "impact": round(impact_value / IMPACT_SCALE[-1][0], 3),
        "confidence": confidence_value,
        "ease": ease10 / 10,
    }
    total = sum(weights[k] for k in WEIGHT_NAMES)
    score = round(100 * sum(weights[k] * parts[k] for k in WEIGHT_NAMES) / total, 2)
    terms = " + ".join(f"{number(weights[k])} {TIMES} {parts[k]:g}" for k in WEIGHT_NAMES)
    return Scored(score, f"100 {TIMES} ({terms}) {DIVIDED_BY} {number(total)} = {number(score)}")
