"""Labelling sheets read as human labels (IMP-60): strict parsing and row checks, no database.

A sheet is a CSV in the format of docs/evaluation/LABELLING_GUIDE.md: the full sheet
(``is_issue``, ``category``, ``is_feature_request``, ``request_group``, ``theme_group``) or a
team sheet (``batch``, ``task``, ``theme_group``, ``request_group``). ``labeller``, ``notes``
and ``text`` are read past and never kept, so no initials or names are stored.

    parse(filename, content) -> Sheet       raises SheetError for a file that cannot be read
    agreement(pairs)         -> per field   Cohen's kappa between two labellers
"""

from __future__ import annotations

import csv
import io
import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from elucis.ai.prompts import ISSUE_CATEGORIES
from elucis.modules.evaluation.metrics import cohen_kappa

CATEGORIES = (
    "bug_report",
    "feature_request",
    "usability_issue",
    "performance_issue",
    "praise",
    "question",
    "other",
)
LABEL_COLUMNS = ("is_issue", "category", "is_feature_request", "theme_group", "request_group")
IGNORED_COLUMNS = ("batch", "task", "text", "labeller", "notes")
KNOWN_COLUMNS = frozenset({"record_id", *LABEL_COLUMNS, *IGNORED_COLUMNS})
MAX_BYTES = 2 * 1024 * 1024
MAX_ROWS = 5000
GROUP_MAX = 80
SHEET_ID = re.compile(r"^sheet-[0-9]{1,3}$")
SHEET_NAME = re.compile(r"^(sheet-[0-9]{1,3})(?:[-_. ]|$)", re.IGNORECASE)
YES_NO = {"yes": True, "no": False}
TASKS = {"theme", "request", "theme + request"}
# Fields compared between labellers, with the sheet column each comes from.
FIELDS = {
    "is_issue": "is_issue",
    "category": "category",
    "is_request": "is_feature_request",
    "theme_group": "theme_group",
    "request_group": "request_group",
}


class SheetError(ValueError):
    """The file as a whole cannot be read as a labelling sheet."""


@dataclass(frozen=True, slots=True)
class SheetLabel:
    row: int  # 1-based line number in the file, the header being line 1
    record_ref: str  # the sheet's record_id: the source's own ID or the record's UUID
    category: str | None
    is_issue: bool | None
    is_request: bool | None
    theme_group: str | None
    request_group: str | None

    def values(self) -> dict[str, Any]:
        return {name: getattr(self, name) for name in FIELDS}


@dataclass(frozen=True, slots=True)
class Rejection:
    row: int
    record_id: str
    reason: str


@dataclass(slots=True)
class Sheet:
    sheet_id: str
    rows: int = 0
    labels: list[SheetLabel] = field(default_factory=list)
    empty: int = 0
    rejected: list[Rejection] = field(default_factory=list)


def sheet_id_from(filename: str, given: str | None) -> str:
    """The sheet's ID: the one given, or ``sheet-N`` from the start of the file name (a name
    after it, as in ``sheet-1-<name>.csv``, is dropped)."""
    if given:
        if not SHEET_ID.match(given):
            raise SheetError("The sheet ID must look like sheet-1 (sheet- and a number).")
        return given
    found = SHEET_NAME.match(filename.strip())
    if not found:
        raise SheetError(
            "Name the file sheet-<number>.csv (for example sheet-3.csv) or give a sheet ID, so"
            " the labels are tagged with the sheet and never with a person's name."
        )
    return found.group(1).lower()


def normalise_group(name: str) -> str:
    """How group names are compared between labellers: case and spacing ignored."""
    return " ".join(name.split()).lower()


def _yes_no(value: str, column: str, problems: list[str]) -> bool | None:
    if not value:
        return None
    if value.lower() not in YES_NO:
        problems.append(f"{column} must be yes, no or empty, not {value!r}")
        return None
    return YES_NO[value.lower()]


def _group(value: str, column: str, problems: list[str]) -> str | None:
    if not value:
        return None
    if len(value) > GROUP_MAX:
        problems.append(f"{column} is longer than {GROUP_MAX} characters")
        return None
    return value


def _check_row(cells: dict[str, str], problems: list[str]) -> SheetLabel | None:
    """The row's labels, or None when it holds none. Problems are appended, not raised."""
    category = cells.get("category", "")
    if category and category not in CATEGORIES:
        problems.append(f"category must be one of {', '.join(CATEGORIES)}, not {category!r}")
        category = ""
    is_issue = _yes_no(cells.get("is_issue", ""), "is_issue", problems)
    is_request = _yes_no(cells.get("is_feature_request", ""), "is_feature_request", problems)
    theme = _group(cells.get("theme_group", ""), "theme_group", problems)
    request = _group(cells.get("request_group", ""), "request_group", problems)
    # The guide's rules: an issue category is an issue and nothing else is; a feature-request
    # category is a request; only a request has a request group.
    if category and is_issue is not None and (category in ISSUE_CATEGORIES) != is_issue:
        problems.append(
            f"category {category} {'is' if category in ISSUE_CATEGORIES else 'is not'} an issue,"
            f" but is_issue is {'yes' if is_issue else 'no'}"
        )
    if category == "feature_request" and is_request is False:
        problems.append("category feature_request needs is_feature_request yes")
    if request and is_request is False:
        problems.append("request_group is filled but is_feature_request is no")
    task = cells.get("task", "")
    if task:
        if task not in TASKS:
            problems.append(f"task must be theme, request or theme + request, not {task!r}")
        else:
            if theme and "theme" not in task:
                problems.append("theme_group is filled but the row's task does not ask for it")
            if request and "request" not in task:
                problems.append("request_group is filled but the row's task does not ask for it")
    if not any(v is not None and v != "" for v in (category, is_issue, is_request, theme, request)):
        return None
    return SheetLabel(
        row=0,
        record_ref="",
        category=category or None,
        is_issue=is_issue,
        is_request=is_request,
        theme_group=theme,
        request_group=request,
    )


def _header(cells: list[str]) -> list[str]:
    header = [h.strip() for h in cells]
    named = [h for h in header if h]
    if "record_id" not in named:
        raise SheetError("The sheet has no record_id column.")
    unknown = sorted(set(named) - KNOWN_COLUMNS)
    if unknown:
        raise SheetError(f"Unknown columns: {', '.join(unknown)}. Keep the guide's columns only.")
    if len(named) != len(set(named)):
        raise SheetError("A column name appears twice in the header.")
    if not set(named) & set(LABEL_COLUMNS):
        raise SheetError("The sheet has none of the label columns.")
    return header


def parse(filename: str, content: bytes, sheet_id: str | None = None) -> Sheet:
    """Every row checked; good rows become labels, bad ones rejections with their reasons."""
    sheet = Sheet(sheet_id=sheet_id_from(filename, sheet_id))
    if len(content) > MAX_BYTES:
        raise SheetError(f"The sheet is larger than {MAX_BYTES // (1024 * 1024)} MB.")
    try:
        decoded = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise SheetError("Save the sheet as CSV UTF-8 and try again.") from exc
    reader = csv.reader(io.StringIO(decoded, newline=""))
    header = _header(next(reader, []))
    rows: list[tuple[int, dict[str, str]]] = []
    for line, values in enumerate(reader, start=2):
        if not any(v.strip() for v in values):
            continue  # a blank line
        sheet.rows += 1
        if sheet.rows > MAX_ROWS:
            raise SheetError(f"The sheet has more than {MAX_ROWS} rows.")
        if len(values) > len(header) and any(v.strip() for v in values[len(header) :]):
            sheet.rejected.append(
                Rejection(line, "", "the row has more cells than the header has columns")
            )
            continue
        cells = {h: v.strip() for h, v in zip(header, values, strict=False) if h}
        rows.append((line, cells))

    seen = Counter(cells.get("record_id", "") for _, cells in rows)
    for line, cells in rows:
        record_ref = cells.get("record_id", "")
        problems: list[str] = []
        if not record_ref:
            problems.append("record_id is empty")
        elif seen[record_ref] > 1:
            problems.append("record_id appears more than once in this sheet")
        label = _check_row(cells, problems)
        if problems:
            sheet.rejected.append(Rejection(line, record_ref, "; ".join(problems)))
        elif label is None:
            sheet.empty += 1
        else:
            sheet.labels.append(
                SheetLabel(
                    row=line,
                    record_ref=record_ref,
                    category=label.category,
                    is_issue=label.is_issue,
                    is_request=label.is_request,
                    theme_group=label.theme_group,
                    request_group=label.request_group,
                )
            )
    sheet.rejected.sort(key=lambda r: r.row)
    return sheet


def _comparable(name: str, value: Any) -> Any:
    return normalise_group(value) if name in ("theme_group", "request_group") else value


def differs(a: dict[str, Any], b: dict[str, Any]) -> list[str]:
    """The fields both labellers filled in and answered differently."""
    return [
        name
        for name in FIELDS
        if a.get(name) is not None
        and b.get(name) is not None
        and _comparable(name, a[name]) != _comparable(name, b[name])
    ]


@dataclass(frozen=True, slots=True)
class FieldAgreement:
    field: str
    pairs: int  # records both labellers answered for this field
    agreed: int
    kappa: float | None


def agreement(pairs: Sequence[tuple[dict[str, Any], dict[str, Any]]]) -> list[FieldAgreement]:
    """Cohen's kappa per field over pairs of labels for the same record by two sheets. Only
    pairs where both answered the field count; group names are compared normalised."""
    out = []
    for name in FIELDS:
        both = [
            (_comparable(name, a[name]), _comparable(name, b[name]))
            for a, b in pairs
            if a.get(name) is not None and b.get(name) is not None
        ]
        first = [x for x, _ in both]
        second = [y for _, y in both]
        out.append(
            FieldAgreement(
                field=name,
                pairs=len(both),
                agreed=sum(1 for x, y in both if x == y),
                kappa=cohen_kappa(first, second),
            )
        )
    return out
