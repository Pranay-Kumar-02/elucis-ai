"""Labelling sheets imported as human labels (IMP-60): strict row checks with reasons, labels
tagged with the sheet (never a name), versioned and audited like Review-page labels, conflicts
between two labellers shown until a person settles them, and Cohen's kappa per field.

The fixture sheets are made up here; no real sheet is read."""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from sqlalchemy import Engine, text

from elucis.modules.review import sheets
from tests.schema_seed import bind
from tests.test_review import _label, _queue, run  # noqa: F401 - shared fixture
from tests.test_themes import _rows, analysed  # noqa: F401 - shared fixture

FULL = (
    "record_id,text,is_issue,category,is_feature_request,request_group,theme_group,labeller,notes"
)
TEAM = "batch,record_id,task,text,theme_group,request_group,labeller,notes"


def _csv(header: str, *rows: str) -> bytes:
    return ("﻿" + "\n".join([header, *rows]) + "\n").encode()


# ---------------------------------------------------------------- parsing (no database)
def test_the_sheet_id_comes_from_the_file_name_without_the_name_after_it() -> None:
    assert sheets.sheet_id_from("sheet-4-someone.csv", None) == "sheet-4"
    assert sheets.sheet_id_from("Sheet-12.csv", None) == "sheet-12"
    assert sheets.sheet_id_from("anything.csv", "sheet-2") == "sheet-2"
    for bad in ("labels.csv", "sheet-x.csv", "my-sheet-1.csv"):
        with pytest.raises(sheets.SheetError, match="sheet-<number>"):
            sheets.sheet_id_from(bad, None)
    with pytest.raises(sheets.SheetError, match="sheet- and a number"):
        sheets.sheet_id_from("sheet-1.csv", "Priya")


def test_a_file_that_is_not_a_labelling_sheet_is_refused_whole() -> None:
    cases = {
        b"text,category\nhello,praise\n": "no record_id column",
        _csv("record_id,category,rating", "r1,praise,5"): "Unknown columns: rating",
        _csv("record_id,text,labeller", "r1,hi,AB"): "none of the label columns",
        _csv("record_id,category,category", "r1,praise,praise"): "appears twice",
        "record_id,category\nr1,praise\n".encode("utf-16"): "CSV UTF-8",
    }
    for content, message in cases.items():
        with pytest.raises(sheets.SheetError, match=message):
            sheets.parse("sheet-1.csv", content)


def test_every_row_is_checked_and_bad_rows_are_rejected_with_their_reasons() -> None:
    sheet = sheets.parse(
        "sheet-1.csv",
        _csv(
            FULL,
            "r1,Checkout freezes,yes,bug_report,no,,checkout,AB,",  # good
            "r2,Add dark mode,No,feature_request,Yes,dark-mode,,AB,",  # good; case ignored
            "r3,Love it,,,,,,AB,unsure",  # nothing filled in: skipped
            "r4,Slow,maybe,performance_issue,no,,,AB,",
            "r5,Hm,yes,praise,no,,,AB,",
            "r6,More,no,feature_request,no,,,AB,",
            "r7,Export,no,question,no,export-pdf,,AB,",
            "r8,Odd,,spam,,,,AB,",
            ",No id,yes,bug_report,no,,,AB,",
            "r9,One,yes,bug_report,no,,,AB,",
            "r9,Two,yes,bug_report,no,,,AB,",
            f"r10,Long,,,,,{'x' * 81},AB,",
        ),
    )
    assert (sheet.sheet_id, sheet.rows, sheet.empty) == ("sheet-1", 12, 1)
    assert [(label.row, label.record_ref) for label in sheet.labels] == [(2, "r1"), (3, "r2")]
    assert sheet.labels[1].values() == {
        "is_issue": False,
        "category": "feature_request",
        "is_request": True,
        "theme_group": None,
        "request_group": "dark-mode",
    }
    reasons = {r.row: r.reason for r in sheet.rejected}
    assert reasons == {
        5: "is_issue must be yes, no or empty, not 'maybe'",
        6: "category praise is not an issue, but is_issue is yes",
        7: "category feature_request needs is_feature_request yes",
        8: "request_group is filled but is_feature_request is no",
        9: (
            "category must be one of bug_report, feature_request, usability_issue,"
            " performance_issue, praise, question, other, not 'spam'"
        ),
        10: "record_id is empty",
        11: "record_id appears more than once in this sheet",
        12: "record_id appears more than once in this sheet",
        13: "theme_group is longer than 80 characters",
    }


def test_a_team_sheet_fills_only_the_groups_its_task_asks_for() -> None:
    sheet = sheets.parse(
        "sheet-2.csv",
        _csv(
            TEAM,
            "A,r1,theme,Checkout freezes,checkout,,CD,",
            "A,r2,theme + request,Add dark mode,appearance,dark-mode,CD,",
            "B,r3,theme,Export please,,export-pdf,CD,",
            "B,r4,request,Text,,,CD,",
            "B,r5,review,Text,x,,CD,",
        ),
    )
    assert [label.record_ref for label in sheet.labels] == ["r1", "r2"]
    assert sheet.empty == 1
    assert {r.row: r.reason for r in sheet.rejected} == {
        4: "request_group is filled but the row's task does not ask for it",
        6: "task must be theme, request or theme + request, not 'review'",
    }


def test_agreement_is_cohens_kappa_per_field_over_answered_pairs() -> None:
    a = [
        {"is_issue": True, "category": "bug_report", "theme_group": "Check out"},
        {"is_issue": False, "category": "praise", "theme_group": "onboarding"},
        {"is_issue": True, "category": "bug_report", "theme_group": None},
        {"is_issue": False, "category": "question", "theme_group": "billing"},
    ]
    b = [
        {"is_issue": True, "category": "bug_report", "theme_group": " check  OUT "},
        {"is_issue": False, "category": "praise", "theme_group": "onboarding"},
        {"is_issue": True, "category": "usability_issue", "theme_group": "speed"},
        {"is_issue": True, "category": "question", "theme_group": "pricing"},
    ]
    result = {f.field: f for f in sheets.agreement(list(zip(a, b, strict=True)))}
    assert (result["is_issue"].pairs, result["is_issue"].agreed) == (4, 3)
    assert result["is_issue"].kappa == pytest.approx(0.5)  # po 0.75, pe 0.5
    assert (result["category"].pairs, result["category"].agreed) == (4, 3)
    assert (result["theme_group"].pairs, result["theme_group"].agreed) == (3, 2)  # spacing, case
    assert (result["request_group"].pairs, result["request_group"].kappa) == (0, None)
    assert sheets.differs(a[2], b[2]) == ["category"]
    assert sheets.differs(a[0], b[0]) == []


# ---------------------------------------------------------------- API
def _import(run: dict[str, Any], name: str, content: bytes, **data: str) -> Any:  # noqa: F811
    return run["owner"].call(
        "POST",
        f"/workspaces/{run['ws']}/review/sheets",
        files={"file": (name, content, "text/csv")},
        data=data,
    )


def _name_records(owner_engine: Engine, ws: str, ids: list[str]) -> list[str]:
    """Give records a source ID (``fx-1`` ...), as an import with a Record ID column does."""
    names = [f"fx-{i + 1}" for i in range(len(ids))]
    with owner_engine.begin() as conn:
        bind(conn, uuid.UUID(ws))
        for rid, name in zip(ids, names, strict=True):
            conn.execute(
                text("UPDATE feedback_records SET source_record_id = :n WHERE id = :r"),
                {"n": name, "r": rid},
            )
    return names


@pytest.mark.db
def test_a_sheet_imports_as_versioned_audited_labels_tagged_with_the_sheet(
    run: dict[str, Any],  # noqa: F811
    owner_engine: Engine,
) -> None:
    ws = run["ws"]
    items = _queue(run, limit=4)["items"]
    ids = [i["record_id"] for i in items]
    names = _name_records(owner_engine, ws, ids[:3])
    model = items[0]["model"]
    category = model["category"]
    is_issue = "yes" if model["is_issue"] else "no"
    other = "praise" if category != "praise" else "question"
    content = _csv(
        FULL,
        f"{names[0]},t,{is_issue},{category},,,checkout,AB,",  # agrees with the model
        f"{names[1]},t,no,{other},no,,,AB,",
        f"{names[2]},t,,,,,,AB,",  # empty
        f"{ids[3]},t,,,,,login,AB,",  # by the record's own ID
        "fx-missing,t,no,praise,no,,,AB,",
        f"{names[1]}x,t,maybe,,,,,AB,",
    )
    response = _import(run, "sheet-1-someone.csv", content)
    assert response.status_code == 200, response.text
    report = response.json()
    assert report | {"rejected": None} == {
        "sheet_id": "sheet-1",
        "rows": 6,
        "imported": 3,
        "unchanged": 0,
        "empty": 1,
        "rejected": None,
    }
    assert [(r["row"], r["record_id"], r["reason"]) for r in report["rejected"]] == [
        (6, "fx-missing", "no record with this ID in the workspace"),
        (7, f"{names[1]}x", "is_issue must be yes, no or empty, not 'maybe'"),
    ]
    stored = _rows(
        owner_engine,
        ws,
        "SELECT record_id::text, version, source, sheet_id, category, sentiment, decision,"
        " theme_group FROM human_labels ORDER BY created_at, record_id",
    )
    assert {r[0] for r in stored} == {ids[0], ids[1], ids[3]}
    assert {(r[1], r[2], r[3], r[5]) for r in stored} == {(1, "labelling_sheet", "sheet-1", None)}
    by_record = {r[0]: r for r in stored}
    assert by_record[ids[0]][6] == "accepted" and by_record[ids[0]][7] == "checkout"
    assert by_record[ids[1]][6] == "corrected"
    assert by_record[ids[3]][6] is None  # only a theme group: nothing to compare
    audit = _rows(
        owner_engine,
        ws,
        "SELECT details FROM audit_logs WHERE action = 'label.imported' ORDER BY id",
    )
    assert len(audit) == 3 and {a[0]["sheet_id"] for a in audit} == {"sheet-1"}

    # The same sheet again adds nothing; a changed row adds its next version.
    again = _import(run, "sheet-1.csv", content).json()
    assert (again["imported"], again["unchanged"]) == (0, 3)
    changed = content.replace(b",checkout,", b",checkout-flow,")
    assert _import(run, "sheet-1.csv", changed).json()["imported"] == 1
    detail = run["owner"].call("GET", f"/workspaces/{ws}/review/{ids[0]}").json()
    assert [(h["version"], h["theme_group"]) for h in detail["history"]] == [
        (2, "checkout-flow"),
        (1, "checkout"),
    ]
    assert detail["human"]["source"] == "labelling_sheet"
    assert detail["human"]["sheet_id"] == "sheet-1" and detail["human"]["reviewed_by"] is None
    assert detail["model"]["category"] == category  # model output untouched
    drawer = run["owner"].call("GET", f"/workspaces/{ws}/feedback/{ids[0]}").json()
    assert drawer["human_label"]["sheet_id"] == "sheet-1"


@pytest.mark.db
def test_two_labellers_who_disagree_make_a_conflict_until_a_person_settles_it(
    run: dict[str, Any],  # noqa: F811
    owner_engine: Engine,
) -> None:
    ws = run["ws"]
    items = _queue(run, limit=3)["items"]
    ids = [i["record_id"] for i in items]
    names = _name_records(owner_engine, ws, ids)
    first = _csv(
        TEAM,
        f"A,{names[0]},theme,t,checkout,,AB,",
        f"A,{names[1]},theme,t,login,,AB,",
        f"A,{names[2]},theme,t,speed,,AB,",
    )
    second = _csv(
        TEAM,
        f"A,{names[0]},theme,t,Checkout ,,CD,",  # the same name, other spacing and case
        f"A,{names[1]},theme,t,sign-in,,CD,",  # disagrees
        f"A,{names[2]},theme,t,,,CD,",  # not answered: no conflict
    )
    assert _import(run, "sheet-1.csv", first).status_code == 200
    assert _import(run, "sheet-2.csv", second).json()["imported"] == 2

    queue = _queue(run, status="all", limit=100)
    assert queue["conflicts"] == 1
    flagged = [i["record_id"] for i in queue["items"] if i["conflict"]]
    assert flagged == [ids[1]]
    assert [i["record_id"] for i in _queue(run, status="conflict")["items"]] == [ids[1]]
    assert ids[1] in [i["record_id"] for i in _queue(run, status="open", limit=100)["items"]]
    assert ids[1] not in [i["record_id"] for i in _queue(run, status="reviewed")["items"]]
    detail = run["owner"].call("GET", f"/workspaces/{ws}/review/{ids[1]}").json()
    assert detail["conflict"] is True and detail["conflict_fields"] == ["theme_group"]
    assert [(c["sheet_id"], c["theme_group"]) for c in detail["conflicting"]] == [
        ("sheet-1", "login"),
        ("sheet-2", "sign-in"),
    ]
    export = run["owner"].call("GET", f"/workspaces/{ws}/review/export").text
    assert ids[1] not in export and ids[0] in export  # a conflict waits to be settled

    agreement = run["owner"].call("GET", f"/workspaces/{ws}/review/agreement").json()
    assert agreement["sheets"] == ["sheet-1", "sheet-2"] and agreement["records"] == 2
    theme = next(f for f in agreement["fields"] if f["field"] == "theme_group")
    assert (theme["pairs"], theme["agreed"]) == (2, 1)

    # A third person settles it on the Review page.
    item = next(i for i in queue["items"] if i["record_id"] == ids[1])
    settled = run["owner"].call(
        "PUT", f"/workspaces/{ws}/review/{ids[1]}", json=_label(item, base_version=2)
    )
    assert settled.status_code == 200, settled.text
    assert settled.json()["conflict"] is False and settled.json()["conflicting"] == []
    after = _queue(run, status="all", limit=100)
    assert after["conflicts"] == 0 and not any(i["conflict"] for i in after["items"])


@pytest.mark.db
def test_only_editors_import_and_a_bad_file_says_why(
    run: dict[str, Any],  # noqa: F811
    browser: Any,
) -> None:
    ws = run["ws"]
    bad = _import(run, "labels.csv", _csv(FULL, "r1,t,yes,bug_report,no,,,AB,"))
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "invalid_sheet"
    assert "sheet-<number>" in bad.json()["error"]["message"]
    named = _import(run, "x.csv", _csv(FULL, "r1,t,yes,bug_report,no,,,AB,"), sheet_id="Priya")
    assert named.status_code == 422
    viewer = browser()
    email = viewer.sign_up()
    added = run["owner"].call("POST", f"/workspaces/{ws}/members", json={"email": email})
    assert added.status_code == 201
    denied = viewer.call(
        "POST",
        f"/workspaces/{ws}/review/sheets",
        files={"file": ("sheet-1.csv", _csv(FULL), "text/csv")},
    )
    assert denied.status_code == 403
    assert viewer.call("GET", f"/workspaces/{ws}/review/agreement").status_code == 200
