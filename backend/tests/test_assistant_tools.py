"""The assistant's read-only tools (IMP-64) on an analysed workspace (marker ``db``).

The workspace is the 37-record one from ``test_themes`` (checkout, export, dark mode), run
through the analysis with the fake gateway. The tools run as ``app_api`` under RLS, with the
workspace taken from the context only.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any, get_args

import pytest
from pydantic import ValidationError
from sqlalchemy import Engine, select, text
from sqlalchemy.orm import Session

from elucis.core.config import Settings
from elucis.db.engine import workspace_scope
from elucis.db.models import Workspace
from elucis.modules.assistant.prompts import ToolName
from elucis.modules.assistant.tools import (
    NUMBER,
    TOOLS,
    CountRecordsArgs,
    GetPrdArgs,
    GetThemeArgs,
    ListGroupsArgs,
    ListThemesArgs,
    SearchRecordsArgs,
    Toolbox,
    ToolError,
)
from elucis.modules.identity.context import WorkspaceContext
from tests.conftest import SIGNED_IN, ApiClient
from tests.fakes import FakeGateway
from tests.schema_seed import bind
from tests.test_themes import _rows, _run, _work, analysed  # noqa: F401 - shared fixture

Browser = Callable[[], ApiClient]
pytestmark = pytest.mark.db


@contextmanager
def toolbox(api_engine: Engine, ws: str) -> Iterator[tuple[Session, Toolbox]]:
    gateway = FakeGateway()
    workspace = uuid.UUID(ws)
    with Session(api_engine) as db, db.begin():
        workspace_scope(db, workspace)
        run_id = db.execute(
            select(Workspace.current_analysis_run_id).where(Workspace.id == workspace)
        ).scalar_one()
        assert run_id is not None
        ctx = WorkspaceContext(SIGNED_IN, workspace, "viewer")
        yield db, Toolbox(ctx, run_id, embed=lambda q: gateway.embed([q]).vectors[0])


@pytest.fixture
def ready(
    analysed: dict[str, Any],  # noqa: F811 - the shared fixture
    worker_engine: Engine,
    api_settings: Settings,
) -> dict[str, Any]:
    _run(analysed["owner"], analysed["ws"])
    _work(worker_engine, api_settings, FakeGateway())
    return analysed


def _strings(value: Any, keys: set[str]) -> list[str]:
    """Every string under the given keys anywhere in a tool result."""
    if isinstance(value, dict):
        out = []
        for k, v in value.items():
            if k in keys:
                out += [v] if isinstance(v, str) else [x for x in v if isinstance(x, str)]
            out += _strings(v, keys)
        return out
    if isinstance(value, list):
        return [s for v in value for s in _strings(v, keys)]
    return []


def test_themes_come_with_coded_facts_and_quotes_from_this_workspace(
    ready: dict[str, Any], api_engine: Engine, owner_engine: Engine
) -> None:
    with toolbox(api_engine, ready["ws"]) as (db, box):
        listed = box.list_themes(db, ListThemesArgs())
        assert listed["total_themes"] == "3 themes"
        first = listed["themes"][0]
        assert first["code"] == "T1"
        assert first["facts"][0].endswith(" records")
        detail = box.get_theme(db, GetThemeArgs(theme="T1"))
        assert detail["code"] == "T1"  # the same theme keeps its code
        assert "priority" in detail and detail["prds"] == []
        quotes = detail["quotes"]
        assert quotes and all(q["code"].startswith("E") for q in quotes)
    # every quote is the record's masked text, and the record is in this workspace
    for q in quotes:
        record = box.evidence[q["code"]]
        stored = _rows(
            owner_engine,
            ready["ws"],
            "SELECT processed_text FROM feedback_records WHERE id = :id AND workspace_id = :w",
            id=record.record_id,
            w=ready["ws"],
        )
        assert stored and stored[0].processed_text.startswith(q["text"])
    # numbers allowed in an answer come only from facts and names, never from record text
    shown = _strings(listed, {"facts", "total_themes", "name"}) + _strings(
        detail, {"facts", "priority", "name"}
    )
    assert box.numbers == {n for s in shown for n in NUMBER.findall(s)}


def test_counts_match_sql_and_search_finds_the_closest_records(
    ready: dict[str, Any], api_engine: Engine, owner_engine: Engine
) -> None:
    with toolbox(api_engine, ready["ws"]) as (db, box):
        counted = box.count_records(db, CountRecordsArgs(contains="excel"))
        waiting = box.search_records(db, SearchRecordsArgs(query="checkout payment fails", k=4))
        assert waiting["results"] == [] and box.pending is not None  # until checked (IMP-68)
        found = box.settle({1, 2, 3, 4})
    expected = _rows(
        owner_engine,
        ready["ws"],
        "SELECT count(*) AS n FROM feedback_records f JOIN record_classifications c"
        " ON c.record_id = f.id AND c.status = 'classified'"
        " JOIN workspaces w ON w.current_analysis_run_id = c.analysis_run_id"
        " WHERE f.workspace_id = :w AND f.processed_text ILIKE '%excel%'",
        w=ready["ws"],
    )[0].n
    assert expected == 12
    assert counted["facts"][0] == "12 matching records"
    assert counted["facts"][1] == "32% of 37 analysed records"
    assert len(counted["quotes"]) == 3
    results = found["results"]
    assert len(results) == 4
    assert all("Checkout" in r["text"] for r in results)  # the fake embeds by topic word
    assert [r["similarity"] for r in results] == sorted(
        (r["similarity"] for r in results), reverse=True
    )


def test_search_never_returns_a_record_excluded_after_it_was_embedded(
    ready: dict[str, Any], api_engine: Engine, owner_engine: Engine
) -> None:
    """A record flagged as spam (IMP-67) keeps its old embedding, but is never evidence."""
    query = SearchRecordsArgs(query="checkout payment fails", k=4)
    with toolbox(api_engine, ready["ws"]) as (db, box):
        box.search_records(db, query)
        box.settle(set(range(1, 9)))
        top = box.evidence["E1"].record_id
    with owner_engine.begin() as conn:
        bind(conn, uuid.UUID(ready["ws"]))
        conn.execute(
            text(
                "UPDATE feedback_records SET analysable = false, exclusion_reason = 'spam',"
                " spam_status = 'spam' WHERE id = :i"
            ),
            {"i": top},
        )
    with toolbox(api_engine, ready["ws"]) as (db, box):
        box.search_records(db, query)
        box.settle(set(range(1, 9)))
        found = {e.record_id for e in box.evidence.values()}
    assert top not in found and len(found) == 4


def test_a_search_becomes_evidence_only_for_the_records_its_check_keeps(
    ready: dict[str, Any], api_engine: Engine
) -> None:
    """IMP-68: nothing is coded until ``settle``; kept records are coded from E1 in rank
    order, and a search with none kept shows its nearest records as closest only."""
    query = SearchRecordsArgs(query="checkout payment fails", k=4)
    with toolbox(api_engine, ready["ws"]) as (db, box):
        box.search_records(db, query)
        assert box.pending is not None and box.evidence == {}
        ranked = [row.record_id for row, _, _ in box.pending.rows]
        kept = box.settle({2, 4})
        assert [r["code"] for r in kept["results"]] == ["E1", "E2"]
        assert [box.evidence[c].record_id for c in ("E1", "E2")] == [ranked[1], ranked[3]]
        assert box.pending is None and box.closest == []
        with pytest.raises(ToolError, match="no search is waiting"):
            box.settle({1})
    with toolbox(api_engine, ready["ws"]) as (db, box):
        box.search_records(db, query)
        none = box.settle(set())
        assert none["results"] == [] and box.evidence == {}
        assert [e.record_id for e in box.closest] == ranked[:3]


def test_request_groups_priorities_and_a_missing_prd(
    ready: dict[str, Any], api_engine: Engine
) -> None:
    with toolbox(api_engine, ready["ws"]) as (db, box):
        groups = box.list_groups(db, ListGroupsArgs(limit=3))
        assert groups["groups"] and groups["groups"][0]["code"] == "G1"
        assert groups["groups"][0]["quotes"]  # evidence read for the top groups only
        ranked = box.get_priorities(db, TOOLS["get_priorities"].args.model_validate({}))
        assert ranked["items"][0]["facts"][0].startswith("rank 1 of ")
        missing = box.get_prd(db, GetPrdArgs(item="G1"))
        assert missing["prd"] is None and "No PRD" in missing["note"]


@pytest.mark.parametrize(
    ("args", "value"),
    [
        (GetThemeArgs, {"theme": "T1", "workspace_id": str(uuid.uuid4())}),  # no workspace field
        (GetThemeArgs, {"theme": str(uuid.uuid4())}),  # codes only, never raw IDs
        (SearchRecordsArgs, {"query": "x" * 201}),
        (SearchRecordsArgs, {"query": "login", "k": 50}),
        (CountRecordsArgs, {"sentiment": "furious"}),
        (GetPrdArgs, {}),
        (GetPrdArgs, {"prd": "D1", "item": "T1"}),
    ],
)
def test_arguments_are_strict_and_cannot_name_a_workspace_or_an_id(
    args: type[Any], value: dict[str, Any]
) -> None:
    with pytest.raises(ValidationError):
        args.model_validate(value)


def test_codes_resolve_only_to_rows_this_toolbox_read_from_its_own_workspace(
    ready: dict[str, Any], api_engine: Engine, browser: Browser
) -> None:
    other = browser()
    other.sign_up()
    other_ws = other.call("POST", "/workspaces", json={"name": "Other"}).json()["id"]
    with toolbox(api_engine, ready["ws"]) as (db, box):
        box.list_themes(db, ListThemesArgs())
        theme_id = box.items["T1"].id
        with pytest.raises(ToolError, match="not a known theme"):
            box.get_theme(db, GetThemeArgs(theme="T9"))
    # The other workspace's session cannot read the first workspace's theme, even when its
    # toolbox is handed that theme's code (as an injected or confused model might try).
    with Session(api_engine) as db, db.begin():
        workspace_scope(db, uuid.UUID(other_ws))
        assert (
            db.execute(
                text("SELECT count(*) FROM themes WHERE id = :id"), {"id": theme_id}
            ).scalar_one()
            == 0
        )


def test_no_tool_takes_a_workspace_and_every_tool_is_in_the_plan_schema() -> None:
    plan_tools = set(get_args(ToolName))
    for name, tool in TOOLS.items():
        assert name in plan_tools
        assert tool.label
        assert not any("workspace" in f for f in tool.args.model_fields)
    assert plan_tools == set(TOOLS)
