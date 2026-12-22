"""Incremental analysis (IMP-86): a run reuses the current run's labels and asks for records
it already analysed, asks the model only about new records, and gives the same results as a
full run; a full run and a change of model or prompt ask about every record again."""

from __future__ import annotations

import uuid
from dataclasses import replace
from typing import Any

import pytest
from sqlalchemy import Engine, text

from elucis.ai import prompts
from elucis.core.config import Settings
from elucis.modules.analysis import config as analysis_config
from tests.conftest import ApiClient
from tests.fakes import FakeGateway
from tests.schema_seed import bind
from tests.test_themes import _work, analysed  # noqa: F401 - shared fixture

pytestmark = pytest.mark.db

MORE = (
    "review,user,date\n"
    + "".join(f"Checkout fails when I tap pay on screen {i},c{i},2026-10-21\n" for i in (20, 21))
    + "Please add dark mode to page 30,d30,2026-10-22\n"
)


def _import_more(owner: ApiClient, ws: str, engine: Engine, settings: Settings) -> None:
    file_id = owner.call(
        "POST",
        f"/workspaces/{ws}/files",
        files={"file": ("more.csv", MORE.encode(), "text/csv")},
        data={"source_type": "review"},
    ).json()["id"]
    mapping = {"text": "review", "customer_id": "user", "occurred_at": "date"}
    body = {"source_file_id": file_id, "source_type": "review", "column_mapping": mapping}
    assert owner.call("POST", f"/workspaces/{ws}/imports", json=body).status_code == 202
    _work(engine, settings, FakeGateway())


def _run(
    a: dict[str, Any], engine: Engine, settings: Settings, mode: str | None
) -> tuple[str, FakeGateway]:
    body = {} if mode is None else {"mode": mode}
    r = a["owner"].call("POST", f"/workspaces/{a['ws']}/analysis-runs", json=body)
    assert r.status_code == 202, r.text
    gateway = FakeGateway()
    _work(engine, settings, gateway)
    return str(r.json()["resource_id"]), gateway


def _labels(engine: Engine, ws: str, run: str) -> dict[str, tuple[str, str, str]]:
    with engine.begin() as conn:
        bind(conn, uuid.UUID(ws))
        rows = conn.execute(
            text(
                "SELECT record_id, category, sentiment, method FROM record_classifications"
                " WHERE analysis_run_id = :r AND status = 'classified'"
            ),
            {"r": run},
        ).all()
    return {str(r.record_id): (r.category, r.sentiment, r.method) for r in rows}


def _asks(engine: Engine, ws: str, run: str) -> dict[str, str]:
    with engine.begin() as conn:
        bind(conn, uuid.UUID(ws))
        rows = conn.execute(
            text(
                "SELECT record_id, canonical_ask FROM request_memberships"
                " WHERE analysis_run_id = :r"
            ),
            {"r": run},
        ).all()
    return {str(r.record_id): r.canonical_ask for r in rows}


def _run_out(a: dict[str, Any], run: str) -> dict[str, Any]:
    out = a["owner"].call("GET", f"/workspaces/{a['ws']}/analysis-runs/{run}").json()
    assert out["status"] == "succeeded", out
    return dict(out)


def _stage(out: dict[str, Any], name: str) -> dict[str, int]:
    return dict(next(s for s in out["stages"] if s["name"] == name)["counts"])


def test_an_incremental_run_asks_only_about_new_records_and_matches_a_full_run(
    analysed: dict[str, Any],  # noqa: F811
    worker_engine: Engine,
    owner_engine: Engine,
    api_settings: Settings,
) -> None:
    ws = analysed["ws"]
    first, g1 = _run(analysed, worker_engine, api_settings, "full")
    assert g1.chat_calls.count("Cp04Out") == 2  # 12 dark-mode requests in batches of 10
    _import_more(analysed["owner"], ws, worker_engine, api_settings)

    incremental, g2 = _run(analysed, worker_engine, api_settings, None)  # the default
    out = _run_out(analysed, incremental)
    assert out["config"]["mode"] == "incremental"
    assert out["config"]["reuse_from"] == first
    cp02 = [c for c in g2.chat_calls if c.startswith("Cp02Out")]
    assert len(cp02) == 1  # 20 labels reused (one whole batch); 17 + 3 new in one batch
    assert g2.chat_calls.count("Cp04Out") == 1  # only the new request is asked about
    assert _stage(out, "classify")["reused"] == 20
    assert _stage(out, "classify")["labelled"] == 40
    assert _stage(out, "requests")["reused"] == 12

    full, g3 = _run(analysed, worker_engine, api_settings, "full")
    assert _run_out(analysed, full)["config"]["reuse_from"] is None
    assert len([c for c in g3.chat_calls if c.startswith("Cp02Out")]) == 2  # 40 records
    assert "reused" not in _stage(_run_out(analysed, full), "classify")

    # The same labels and asks as the full run of the same records.
    assert _labels(owner_engine, ws, incremental) == _labels(owner_engine, ws, full)
    assert _asks(owner_engine, ws, incremental) == _asks(owner_engine, ws, full)
    a, b = (_run_out(analysed, r)["report"] for r in (incremental, full))
    assert (a["themes"], a["requests"], a["classified"]) == (
        b["themes"],
        b["requests"],
        b["classified"],
    )


def test_a_new_prompt_version_or_model_means_nothing_is_reused(
    analysed: dict[str, Any],  # noqa: F811
    worker_engine: Engine,
    api_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _run(analysed, worker_engine, api_settings, "full")
    newer = replace(prompts.CP02, version="9.9.9")
    monkeypatch.setattr(analysis_config, "CP02", newer)
    second, gateway = _run(analysed, worker_engine, api_settings, "incremental")
    out = _run_out(analysed, second)
    assert out["config"]["reuse_from"] is None
    assert len([c for c in gateway.chat_calls if c.startswith("Cp02Out")]) == 2  # all 37 again


def test_an_unknown_mode_is_refused(analysed: dict[str, Any]) -> None:  # noqa: F811
    r = analysed["owner"].call(
        "POST", f"/workspaces/{analysed['ws']}/analysis-runs", json={"mode": "partial"}
    )
    assert r.status_code == 422
