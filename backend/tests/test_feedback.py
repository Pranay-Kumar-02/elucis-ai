"""API-27 record detail on the real schema, after an analysis run with the fake gateway
(inputs: ``test_themes.FEEDBACK``)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from sqlalchemy import Engine

from elucis.core.config import Settings
from elucis.modules.feedback.service import customer_ref
from tests.conftest import ApiClient
from tests.fakes import FakeGateway
from tests.test_themes import _run, _work, analysed  # noqa: F401 - shared fixture

Browser = Callable[[], ApiClient]


def test_customer_ref_is_short_and_never_the_key() -> None:
    assert customer_ref(bytes.fromhex("1a2b3c4d5e6f")) == "C-1a2b3c4d"
    assert customer_ref(None) is None


@pytest.fixture
def run(
    analysed: dict[str, Any],  # noqa: F811
    worker_engine: Engine,
    api_settings: Settings,
) -> dict[str, Any]:
    run_id = _run(analysed["owner"], analysed["ws"])
    _work(worker_engine, api_settings, FakeGateway())
    return {**analysed, "run_id": run_id}


def _checkout_evidence(run: dict[str, Any]) -> dict[str, Any]:
    themes = run["owner"].call("GET", f"/workspaces/{run['ws']}/themes").json()["items"]
    checkout = next(t for t in themes if t["name"] == "Problems with checkout")
    detail = run["owner"].call("GET", f"/workspaces/{run['ws']}/themes/{checkout['id']}").json()
    return {"theme": checkout, "record_id": detail["evidence"][0]["record_id"]}


@pytest.mark.db
def test_owner_sees_labels_theme_provenance_and_the_original(run: dict[str, Any]) -> None:
    evidence = _checkout_evidence(run)
    r = run["owner"].call("GET", f"/workspaces/{run['ws']}/feedback/{evidence['record_id']}")
    assert r.status_code == 200
    body = r.json()
    assert body["id"] == evidence["record_id"]
    assert body["processed_text"].startswith("Checkout fails when I tap pay")
    assert body["raw_text"].startswith("Checkout fails when I tap pay")  # Owner (A-22)
    assert body["theme_id"] == evidence["theme"]["id"]
    assert body["theme_name"] == "Problems with checkout"
    assert body["run_status"] == "classified"
    assert body["category"] is not None and body["sentiment"] is not None
    assert body["identity_known"] is True
    assert body["customer_ref"].startswith("C-") and len(body["customer_ref"]) == 10
    assert body["source_filename"] == "f.csv"
    assert body["row_number"] >= 1
    assert body["analysable"] is True


@pytest.mark.db
def test_viewer_never_gets_the_original_text(run: dict[str, Any], browser: Browser) -> None:
    viewer = browser()
    email = viewer.sign_up()
    assert (
        run["owner"].call("POST", f"/workspaces/{run['ws']}/members", json={"email": email})
    ).status_code == 201
    record_id = _checkout_evidence(run)["record_id"]
    body = viewer.call("GET", f"/workspaces/{run['ws']}/feedback/{record_id}").json()
    assert body["processed_text"].startswith("Checkout fails")
    assert body["raw_text"] is None


@pytest.mark.db
def test_records_of_other_workspaces_are_not_found(run: dict[str, Any], browser: Browser) -> None:
    record_id = _checkout_evidence(run)["record_id"]
    outsider = browser()
    outsider.sign_up()
    own = outsider.call("POST", "/workspaces", json={"name": "Elsewhere"}).json()["id"]
    # The record exists, but not in the outsider's workspace: 404, never its content.
    r = outsider.call("GET", f"/workspaces/{own}/feedback/{record_id}")
    assert r.status_code == 404
    assert "Checkout" not in r.text
    # Nor through the owner's workspace without membership.
    assert outsider.call("GET", f"/workspaces/{run['ws']}/feedback/{record_id}").status_code in (
        403,
        404,
    )


@pytest.mark.db
def test_an_unknown_record_is_not_found(analysed: dict[str, Any]) -> None:  # noqa: F811
    owner, ws = analysed["owner"], analysed["ws"]
    r = owner.call("GET", f"/workspaces/{ws}/feedback/00000000-0000-4000-8000-000000000000")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "not_found"
