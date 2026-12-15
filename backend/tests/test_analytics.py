"""Product analytics (Module 3; IMP-73) on the real schema: metric imports with the overlap
choice, series whose gaps stay gaps, and releases as markers (FR-ANA-01 to FR-ANA-03,
AC-ANA-01, AC-ANA-02, DR-41).

The sample is the team's ``samples/product-analytics-sample.csv`` (20 rows: active users and
drop-off rate for four app areas, with gaps). The other CSV rows are test inputs.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine, text

from elucis.core.config import Settings
from tests.conftest import ApiClient
from tests.schema_seed import bind
from tests.test_imports import _run_worker, team  # noqa: F401 - shared fixture

pytestmark = pytest.mark.db

Browser = Callable[[], ApiClient]
SAMPLE = Path(__file__).resolve().parents[2] / "samples" / "product-analytics-sample.csv"
MAPPING = {
    "metric_name": "metric",
    "metric_value": "value",
    "occurred_at": "date",
    "dimension": "area",
}


def _upload(b: ApiClient, ws: str, data: bytes, name: str = "metrics.csv") -> str:
    r = b.call(
        "POST",
        f"/workspaces/{ws}/files",
        files={"file": (name, data, "text/csv")},
        data={"source_type": "metrics"},
    )
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


def _check(b: ApiClient, ws: str, file_id: str) -> Any:
    r = b.call(
        "POST",
        f"/workspaces/{ws}/files/{file_id}/check",
        json={"source_type": "metrics", "column_mapping": MAPPING},
    )
    assert r.status_code == 200, r.text
    return r.json()


def _start(b: ApiClient, ws: str, file_id: str, **extra: Any) -> Any:
    body = {"source_file_id": file_id, "source_type": "metrics", "column_mapping": MAPPING}
    return b.call("POST", f"/workspaces/{ws}/imports", json={**body, **extra})


def _import(
    team: dict[str, Any],  # noqa: F811 - the fixture's value, passed on
    engine: Engine,
    settings: Settings,
    data: bytes,
    **extra: Any,
) -> Any:
    owner, ws = team["owner"], team["ws"]
    started = _start(owner, ws, _upload(owner, ws, data), **extra)
    assert started.status_code == 202, started.text
    _run_worker(engine, settings)
    return owner.call("GET", f"/workspaces/{ws}/imports/{started.json()['resource_id']}").json()


def _metrics(team: dict[str, Any]) -> dict[str, Any]:  # noqa: F811
    items = team["owner"].call("GET", f"/workspaces/{team['ws']}/metrics").json()["items"]
    return {m["name"]: m for m in items}


def _series(team: dict[str, Any], metric_id: str, **params: str) -> Any:  # noqa: F811
    r = team["owner"].call(
        "GET", f"/workspaces/{team['ws']}/metrics/{metric_id}/series", params=params
    )
    assert r.status_code == 200, r.text
    return r.json()


def _values(series: Any) -> dict[str, list[float | None]]:
    return {s["dimension"]: [p["value"] for p in s["points"]] for s in series["series"]}


def test_the_sample_imports_and_its_gaps_stay_gaps(
    team: dict[str, Any],  # noqa: F811
    worker_engine: Engine,
    api_settings: Settings,
) -> None:
    owner, ws = team["owner"], team["ws"]
    file_id = _upload(owner, ws, SAMPLE.read_bytes(), "product-analytics-sample.csv")
    report = _check(owner, ws, file_id)
    assert report["summary"]["valid"] == 20 and report["summary"]["rejected"] == 0
    assert report["existing_overlap"] == 0
    assert "1 blank line before the header was skipped." in report["warnings"]

    detail = _import(team, worker_engine, api_settings, SAMPLE.read_bytes())
    assert detail["status"] == "completed"
    r = detail["report"]
    assert (r["received"], r["imported"], r["rejected"], r["metrics"]) == (20, 20, 0, 2)
    assert r["reconciled"] is True
    assert r["date_range"] == {"from": "2026-11-01", "to": "2026-12-01"}

    found = _metrics(team)
    assert sorted(found) == ["active_users", "drop_off_rate"]
    users, drop = found["active_users"], found["drop_off_rate"]
    assert users["dimensions"] == ["Checkout", "Export", "Login", "Search"]
    assert (users["observations"], drop["observations"]) == (11, 9)

    s = _series(team, users["id"])
    assert s["dates"] == ["2026-11-01", "2026-11-15", "2026-12-01"]
    assert _values(s) == {
        "Checkout": [900, 870, 820],
        "Export": [820, None, 1080],  # no row on 15 Nov: a gap, not a value in between
        "Login": [1200, 1150, 1080],
        "Search": [1500, 1560, 1610],
    }
    assert s["missing_points"] == 1
    d = _values(_series(team, drop["id"]))
    assert d["Export"] == [0.4, None, None]
    assert d["Search"] == [0.1, 0.09, None]
    assert _series(team, drop["id"])["missing_points"] == 3
    only = _series(team, users["id"], dimension="Export", **{"from": "2026-11-10"})
    assert only["dates"] == ["2026-11-15", "2026-12-01"]
    assert _values(only) == {"Export": [None, 1080]}


def test_an_overlap_needs_a_choice_and_keep_or_replace_does_what_it_says(
    team: dict[str, Any],  # noqa: F811
    worker_engine: Engine,
    api_settings: Settings,
) -> None:
    owner, ws = team["owner"], team["ws"]
    _import(team, worker_engine, api_settings, SAMPLE.read_bytes())

    again = _upload(owner, ws, SAMPLE.read_bytes(), "again.csv")
    assert _check(owner, ws, again)["existing_overlap"] == 20
    refused = _start(owner, ws, again)
    assert refused.status_code == 409
    assert refused.json()["error"]["code"] == "metric_overlap"
    assert refused.json()["error"]["details"][0]["rows"] == 20

    kept = _import(team, worker_engine, api_settings, SAMPLE.read_bytes(), metric_overlap="keep")
    k = kept["report"]
    assert (k["imported"], k["kept_existing"], k["replaced"], k["reconciled"]) == (0, 20, 0, True)

    newer = (
        b"metric,date,value,area\n"
        b"ACTIVE_USERS,2026-12-01,999,Login\n"
        b"active_users,2026-12-15,1000,Login\n"
    )
    replaced = _import(team, worker_engine, api_settings, newer, metric_overlap="replace")
    p = replaced["report"]
    assert (p["imported"], p["replaced"], p["kept_existing"], p["reconciled"]) == (2, 1, 0, True)

    users = _metrics(team)["active_users"]  # the name matched case-insensitively
    s = _series(team, users["id"])
    assert s["dates"][-2:] == ["2026-12-01", "2026-12-15"]
    values = _values(s)
    assert values["Login"][-2:] == [999, 1000]
    assert values["Checkout"][-1] is None  # the new date is a gap for the other areas

    reviews = owner.call(
        "POST",
        f"/workspaces/{ws}/imports",
        json={
            "source_file_id": again,
            "source_type": "review",
            "column_mapping": {"text": "metric"},
            "metric_overlap": "keep",
        },
    )
    assert reviews.status_code == 422


def test_invalid_metric_rows_are_listed_with_reasons(
    team: dict[str, Any],  # noqa: F811
    worker_engine: Engine,
    api_settings: Settings,
    owner_engine: Engine,
) -> None:
    data = (
        b"metric,date,value,area\n"
        b"active_users,2026-11-01,10,Login\n"
        b"active_users,2026-11-02,lots,Login\n"  # not a number
        b"active_users,,12,Login\n"  # no date
        b"Active_Users,2026-11-01,11,Login\n"  # repeats row 1, whatever the case
    )
    detail = _import(team, worker_engine, api_settings, data)
    r = detail["report"]
    assert detail["status"] == "completed_with_errors"
    assert (r["received"], r["imported"], r["rejected"], r["reconciled"]) == (4, 1, 3, True)
    errors = (
        team["owner"]
        .call("GET", f"/workspaces/{team['ws']}/imports/{detail['id']}/errors")
        .json()["items"]
    )
    assert [(e["row_number"], e["code"]) for e in errors] == [
        (2, "metric_value_invalid"),
        (3, "metric_date_missing"),
        (4, "duplicate_metric_observation"),
    ]
    with owner_engine.begin() as conn:
        bind(conn, uuid.UUID(team["ws"]))
        assert conn.execute(text("SELECT value FROM metric_observations")).scalars().all() == [10]


def test_releases_are_registered_by_editors_and_mark_the_series(
    team: dict[str, Any],  # noqa: F811
    worker_engine: Engine,
    api_settings: Settings,
    owner_engine: Engine,
) -> None:
    owner, viewer, ws = team["owner"], team["viewer"], team["ws"]
    _import(team, worker_engine, api_settings, SAMPLE.read_bytes())
    path = f"/workspaces/{ws}/releases"
    body = {"version": "2.4.0", "released_on": "2026-11-20", "notes": "New login flow"}
    assert viewer.call("POST", path, json=body).status_code == 403
    created = owner.call("POST", path, json=body)
    assert created.status_code == 201, created.text
    assert created.json()["version"] == "2.4.0"
    assert owner.call("POST", path, json=body).json()["error"]["code"] == "release_exists"
    assert (
        owner.call("POST", path, json={"version": "", "released_on": "2026-11-20"}).status_code
        == 422
    )
    owner.call("POST", path, json={"version": "3.0.0", "released_on": "2027-01-10"})

    listed = viewer.call("GET", path).json()["items"]
    assert [r["version"] for r in listed] == ["3.0.0", "2.4.0"]  # newest first
    users = _metrics(team)["active_users"]
    marks = _series(team, users["id"])["releases"]
    assert [(m["version"], m["released_on"]) for m in marks] == [("2.4.0", "2026-11-20")]

    with owner_engine.begin() as conn:
        bind(conn, uuid.UUID(ws))
        actions = conn.execute(
            text("SELECT action FROM audit_logs WHERE action = 'release.registered'")
        ).all()
    assert len(actions) == 2


def test_series_errors(team: dict[str, Any]) -> None:  # noqa: F811
    owner, ws = team["owner"], team["ws"]
    missing = owner.call("GET", f"/workspaces/{ws}/metrics/{uuid.uuid4()}/series")
    assert missing.status_code == 404
    assert owner.call("GET", f"/workspaces/{ws}/metrics").json() == {
        "items": [],
        "next_cursor": None,
    }
    assert team["outsider"].call("GET", f"/workspaces/{ws}/metrics").status_code == 404
