"""Deleting feedback (IMP-89): one record or an import, with the impact shown first, the text
scrubbed from every copy, counts refreshed and the run marked stale. Runs on the real schema
after fake-gateway runs (``test_themes.FEEDBACK``)."""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from functools import partial
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine, text

from elucis.core.config import Settings
from elucis.modules.deletion.service import RENAMING
from elucis.modules.documents import prd
from elucis.modules.ingestion.adapters.file_adapter import parse_file
from elucis.workers.handlers.deletion import delete_import
from elucis.workers.runtime import Worker
from tests.fakes import FakeGateway
from tests.schema_seed import bind, release_queued
from tests.test_themes import _rows, _run, _work, analysed  # noqa: F401 - shared fixture


def _record_in_a_theme(owner: Any, ws: str) -> tuple[str, dict[str, Any]]:
    theme = max(
        owner.call("GET", f"/workspaces/{ws}/themes").json()["items"],
        key=lambda t: t["record_count"],
    )
    records = owner.call("GET", f"/workspaces/{ws}/feedback", params={"theme_id": theme["id"]})
    return str(records.json()["items"][0]["id"]), theme


# The one place a deleted record may still be named: the audit log keeps who deleted what
# and when, as the record ID, never its text.
ALLOWED = {("audit_logs", "target_id")}
SCANNED = ("uuid", "_uuid", "jsonb", "json", "text", "_text", "tsvector")


def _traces(owner_engine: Engine, ws: str, needles: list[str]) -> list[str]:
    """Every table and column (uuid, uuid[], JSON, text) that still contains a needle: the
    record's ID or its text. Read as the owner, bound to the workspace (RLS applies)."""
    found = []
    with owner_engine.begin() as conn:
        bind(conn, uuid.UUID(ws))
        columns = conn.execute(
            text(
                "SELECT c.table_name, c.column_name FROM information_schema.columns c"
                " JOIN information_schema.tables t ON t.table_schema = c.table_schema"
                " AND t.table_name = c.table_name AND t.table_type = 'BASE TABLE'"
                " WHERE c.table_schema = current_schema() AND c.udt_name = ANY(:types)"
                " ORDER BY 1, 2"
            ),
            {"types": list(SCANNED)},
        ).all()
        assert len(columns) > 200  # every table, not a hand-picked list
        for table, column in columns:
            if (table, column) in ALLOWED or table == "alembic_version":
                continue
            hit = conn.execute(
                text(
                    f'SELECT EXISTS (SELECT 1 FROM "{table}" t, unnest(CAST(:n AS text[])) n'
                    f' WHERE strpos(t."{column}"::text, n) > 0)'
                ),
                {"n": needles},
            ).scalar_one()
            if hit:
                found.append(f"{table}.{column}")
    return found


def _unique_record(owner_engine: Engine, ws: str, theme_id: str) -> tuple[str, str]:
    """A record of the theme whose masked text no other record shares."""
    rows = _rows(
        owner_engine,
        ws,
        "SELECT r.id, r.processed_text FROM feedback_records r JOIN theme_memberships m"
        " ON m.record_id = r.id WHERE m.theme_id = :t AND (SELECT count(*) FROM"
        " feedback_records o WHERE strpos(o.processed_text, r.processed_text) > 0) = 1"
        " ORDER BY r.id LIMIT 1",
        t=theme_id,
    )
    return str(rows[0][0]), str(rows[0][1])


def _source(owner_engine: Engine, ws: str, record_id: str) -> tuple[str, str, str]:
    """The record's import, its stored upload and its original text."""
    row = _rows(
        owner_engine,
        ws,
        "SELECT i.id, f.storage_path, r.raw_text FROM feedback_records r JOIN import_jobs i"
        " ON i.id = r.import_job_id JOIN source_files f ON f.id = i.source_file_id"
        " WHERE r.id = :r",
        r=record_id,
    )[0]
    return str(row[0]), str(row[1]), str(row[2])


def _stored(owner_engine: Engine, ws: str, import_id: str) -> str:
    return str(
        _rows(
            owner_engine,
            ws,
            "SELECT f.storage_path FROM import_jobs i JOIN source_files f"
            " ON f.id = i.source_file_id WHERE i.id = :i",
            i=import_id,
        )[0][0]
    )


def _rows_point_at_their_own_text(
    owner_engine: Engine, ws: str, import_id: str, data: bytes
) -> int:
    """Every record of the import still reads its own row of the stored file."""
    parsed = parse_file(data, "f.csv")
    col = parsed.columns.index("review")
    by_row = {n: parsed.rows[i][col] for i, n in enumerate(parsed.row_numbers)}
    records = _rows(
        owner_engine,
        ws,
        "SELECT row_number, raw_text FROM feedback_records WHERE import_job_id = :i",
        i=import_id,
    )
    assert records and all(by_row.get(n) == raw for n, raw in records), records
    return len(records)


def _row_cut_out(
    owner_engine: Engine,
    ws: str,
    *,
    import_id: str,
    upload_dir: Path,
    original: bytes,
    raw: str,
    body: str,
) -> None:
    new_file = _stored(owner_engine, ws, import_id)
    rewritten = (upload_dir / new_file).read_bytes()
    assert raw.encode() not in rewritten and body.encode() not in rewritten
    line = next(x for x in original.split(b"\n") if raw.encode() in x) + b"\n"
    assert rewritten == original.replace(line, b"", 1)
    assert _rows_point_at_their_own_text(owner_engine, ws, import_id, rewritten) == 36
    size, digest = _rows(
        owner_engine,
        ws,
        "SELECT size_bytes, sha256 FROM source_files WHERE storage_path = :p",
        p=new_file,
    )[0]
    assert size == len(rewritten) and bytes(digest) == hashlib.sha256(rewritten).digest()


def _theme_count(owner: Any, ws: str, theme_id: str) -> int:
    themes = owner.call("GET", f"/workspaces/{ws}/themes").json()["items"]
    return next(t["record_count"] for t in themes if t["id"] == theme_id)


def _copies(owner_engine: Engine, ws: str, record_id: str) -> None:
    """A report version, a milestone-free answer and a theme citation that hold the text."""
    rid = uuid.UUID(record_id)
    with owner_engine.begin() as conn:
        bind(conn, uuid.UUID(ws))
        user = conn.execute(text("SELECT user_id FROM workspace_memberships LIMIT 1")).scalar_one()
        body = conn.execute(
            text("SELECT processed_text FROM feedback_records WHERE id = :r"), {"r": rid}
        ).scalar_one()
        doc = conn.execute(
            text(
                "INSERT INTO documents (workspace_id, doc_type, title, status, current_version,"
                " created_by) VALUES (:ws, 'executive_summary', 'Summary', 'draft', 1, :u)"
                " RETURNING id"
            ),
            {"ws": ws, "u": user},
        ).scalar_one()
        item = {
            "code": "E1",
            "record_id": record_id,
            "text": body,
            "source_type": "review",
            "occurred_at": None,
        }
        conn.execute(
            text(
                "INSERT INTO document_versions (workspace_id, document_id, version, content,"
                " evidence_pack, model_tags, prompt_versions) VALUES (:ws, :d, 1,"
                " CAST(:c AS jsonb), CAST(:p AS jsonb), '{}', '{}')"
            ),
            {
                "ws": ws,
                "d": doc,
                "c": json.dumps({"sections": [{"key": "s", "title": "S", "markdown": "- A [E1]"}]}),
                "p": json.dumps({"items": [item]}),
            },
        )
        session = conn.execute(
            text("INSERT INTO chat_sessions (workspace_id, user_id) VALUES (:ws, :u) RETURNING id"),
            {"ws": ws, "u": user},
        ).scalar_one()
        answer = {
            "kind": "answer",
            "text": "Customers report it.",
            "statements": [
                {
                    "index": 0,
                    "text": "Customers report it.",
                    "quote": body[:20],
                    "citations": [{"code": "E1", "record_id": record_id}],
                }
            ],
            "evidence": [{**item, "phrase": body[:20], "cited": True}],
        }
        conn.execute(
            text(
                "INSERT INTO chat_messages (workspace_id, session_id, role, content, status,"
                " answer) VALUES (:ws, :s, 'assistant', 'Customers report it.', 'complete',"
                " CAST(:a AS jsonb))"
            ),
            {"ws": ws, "s": session, "a": json.dumps(answer)},
        )


@pytest.mark.db
def test_an_owner_sees_the_impact_then_deletes_a_record_everywhere(
    analysed: dict[str, Any],  # noqa: F811
    worker_engine: Engine,
    owner_engine: Engine,
    api_settings: Settings,
) -> None:
    owner, ws = analysed["owner"], analysed["ws"]
    run_id = _run(owner, ws)
    _work(worker_engine, api_settings, FakeGateway())
    _any, theme = _record_in_a_theme(owner, ws)
    record_id, body = _unique_record(owner_engine, ws, theme["id"])
    before = _theme_count(owner, ws, theme["id"])
    _copies(owner_engine, ws, record_id)
    import_id, stored_file, raw = _source(owner_engine, ws, record_id)
    original = (api_settings.upload_dir / stored_file).read_bytes()
    assert raw.encode() in original
    # The scan sees the record before: it is spread over many tables.
    seen = set(_traces(owner_engine, ws, [record_id, body]))
    assert {
        "feedback_records.id",
        "feedback_records.processed_text",
        "record_classifications.record_id",
        "theme_memberships.record_id",
        "document_versions.evidence_pack",
        "chat_messages.answer",
    } <= seen

    impact = owner.call("GET", f"/workspaces/{ws}/feedback/{record_id}/deletion-impact")
    assert impact.status_code == 200, impact.text
    assert impact.json() == {
        "records": 1,
        "analysed": 1,
        "themes": 1,
        "request_groups": impact.json()["request_groups"],
        "documents": 1,
        "milestones": 0,
        "answers": 1,
        "human_labels": 0,
        "files": 1,
        "theme_names": impact.json()["theme_names"],
        "group_names": 0,
    }
    # Nothing was deleted by reading the impact.
    assert owner.call("GET", f"/workspaces/{ws}/feedback/{record_id}").status_code == 200

    deleted = owner.call("DELETE", f"/workspaces/{ws}/feedback/{record_id}")
    assert deleted.status_code == 200, deleted.text
    assert deleted.json() == {"record_id": record_id, "deleted": 1}
    assert owner.call("GET", f"/workspaces/{ws}/feedback/{record_id}").status_code == 404
    again = owner.call("DELETE", f"/workspaces/{ws}/feedback/{record_id}")
    assert again.status_code == 404

    # Counts drop at once, and the run says how many records left it.
    assert _theme_count(owner, ws, theme["id"]) == before - 1
    run = owner.call("GET", f"/workspaces/{ws}/analysis-runs/{run_id}").json()
    assert run["report"]["deleted_records"] == 1
    stored = _rows(
        owner_engine,
        ws,
        "SELECT record_count, cited_record_ids FROM theme_run_stats"
        " WHERE analysis_run_id = :run AND theme_id = :t",
        run=run_id,
        t=theme["id"],
    )[0]
    assert stored[0] == before - 1 and uuid.UUID(record_id) not in stored[1]

    # No orphan anywhere: no column of any table holds the record's ID or text, except the
    # audit log's who/what/when (the ID only).
    assert _traces(owner_engine, ws, [record_id, body]) == []
    audit_text = _rows(owner_engine, ws, "SELECT details::text FROM audit_logs")
    assert all(body not in a[0] for a in audit_text)
    # The upload held the original text: its row is cut out, and the rest of the file is kept
    # byte for byte, so the other 36 records still point at their own rows.
    assert not (api_settings.upload_dir / stored_file).exists()
    _row_cut_out(
        owner_engine,
        ws,
        import_id=import_id,
        upload_dir=api_settings.upload_dir,
        original=original,
        raw=raw,
        body=body,
    )
    assert _rows(owner_engine, ws, "SELECT count(*) FROM feedback_records")[0][0] == 36
    # The citations stay, marked deleted.
    pack = _rows(owner_engine, ws, "SELECT evidence_pack FROM document_versions")[0][0]
    assert pack["items"][0] == {
        "code": "E1",
        "record_id": None,
        "text": "",
        "source_type": "review",
        "occurred_at": None,
        "deleted": True,
    }
    answer = _rows(owner_engine, ws, "SELECT answer FROM chat_messages")[0][0]
    assert answer["evidence"][0]["deleted"] is True and answer["evidence"][0]["phrase"] is None
    assert answer["statements"][0]["quote"] is None
    assert answer["statements"][0]["evidence_lost"] is True
    assert answer["statements"][0]["citations"] == [{"code": "E1", "record_id": None}]

    # The report reader flags the statement that lost its evidence.
    doc_id = _rows(owner_engine, ws, "SELECT id FROM documents")[0][0]
    report = owner.call("GET", f"/workspaces/{ws}/reports/{doc_id}").json()
    assert report["evidence"][0]["deleted"] is True and report["evidence"][0]["text"] == ""
    assert any(i["kind"] == "deleted_evidence" for i in report["issues_list"])

    audit = _rows(
        owner_engine,
        ws,
        "SELECT details FROM audit_logs WHERE action = 'feedback.deleted' AND target_id = :r",
        r=record_id,
    )
    assert audit == [({"removed": 1},)]


@pytest.mark.db
def test_only_owners_of_the_workspace_delete_and_never_during_an_analysis(
    analysed: dict[str, Any],  # noqa: F811
    worker_engine: Engine,
    api_settings: Settings,
    browser: Any,
) -> None:
    owner, ws = analysed["owner"], analysed["ws"]
    _run(owner, ws)
    _work(worker_engine, api_settings, FakeGateway())
    record_id, _theme = _record_in_a_theme(owner, ws)
    import_id = owner.call("GET", f"/workspaces/{ws}/imports").json()["items"][0]["id"]
    body = {"confirm_name": "f.csv"}

    editor, viewer, other_owner = browser(), browser(), browser()
    for b, role in ((editor, "editor"), (viewer, "viewer")):
        email = b.sign_up()
        added = owner.call("POST", f"/workspaces/{ws}/members", json={"email": email, "role": role})
        assert added.status_code == 201, added.text
    other_owner.sign_up()
    other_ws = other_owner.call("POST", "/workspaces", json={"name": "Other"}).json()["id"]

    calls = [
        ("GET", f"/feedback/{record_id}/deletion-impact", None),
        ("DELETE", f"/feedback/{record_id}", None),
        ("GET", f"/imports/{import_id}/deletion-impact", None),
        ("DELETE", f"/imports/{import_id}", body),
    ]
    for method, path, json_body in calls:
        for b in (editor, viewer):  # members, but not Owners: refused and logged
            r = b.call(method, f"/workspaces/{ws}{path}", json=json_body)
            assert r.status_code == 403, (method, path, r.text)
        # An Owner of another workspace: not a member here, so the IDs can't be probed ...
        r = other_owner.call(method, f"/workspaces/{ws}{path}", json=json_body)
        assert r.status_code == 404, (method, path, r.text)
        # ... and through their own workspace the record and import don't exist.
        r = other_owner.call(method, f"/workspaces/{other_ws}{path}", json=json_body)
        assert r.status_code == 404, (method, path, r.text)
    assert owner.call("GET", f"/workspaces/{ws}/feedback/{record_id}").status_code == 200
    assert owner.call("GET", f"/workspaces/{ws}/imports/{import_id}").status_code == 200

    _run(owner, ws)  # queued, not yet worked
    for method, path, json_body in calls[1::2]:
        busy = owner.call(method, f"/workspaces/{ws}{path}", json=json_body)
        assert busy.status_code == 409, busy.text
        assert busy.json()["error"]["code"] == "analysis_running"
    _work(worker_engine, api_settings, FakeGateway())
    assert owner.call("DELETE", f"/workspaces/{ws}/feedback/{record_id}").status_code == 200
    assert owner.call("DELETE", f"/workspaces/{ws}/feedback/{uuid.uuid4()}").status_code == 404


@pytest.mark.db
def test_a_reviewed_label_goes_with_its_record(
    analysed: dict[str, Any],  # noqa: F811
    worker_engine: Engine,
    owner_engine: Engine,
    api_settings: Settings,
) -> None:
    owner, ws = analysed["owner"], analysed["ws"]
    _run(owner, ws)
    _work(worker_engine, api_settings, FakeGateway())
    item = owner.call("GET", f"/workspaces/{ws}/review", params={"limit": 1}).json()["items"][0]
    model = item["model"]
    saved = owner.call(
        "PUT",
        f"/workspaces/{ws}/review/{item['record_id']}",
        json={
            "base_version": 0,
            "category": model["category"],
            "sentiment": model["sentiment"],
            "is_issue": model["is_issue"],
            "is_request": model["is_request"],
        },
    )
    assert saved.status_code == 200, saved.text
    rid = item["record_id"]
    impact = owner.call("GET", f"/workspaces/{ws}/feedback/{rid}/deletion-impact").json()
    assert impact["human_labels"] == 1
    assert owner.call("DELETE", f"/workspaces/{ws}/feedback/{rid}").status_code == 200
    left = _rows(owner_engine, ws, "SELECT count(*) FROM human_labels WHERE record_id = :r", r=rid)
    assert left[0][0] == 0


@pytest.mark.db
def test_names_and_cited_phrases_from_a_deleted_record_are_not_kept(
    analysed: dict[str, Any],  # noqa: F811
    worker_engine: Engine,
    owner_engine: Engine,
    api_settings: Settings,
) -> None:
    owner, ws = analysed["owner"], analysed["ws"]
    run_id = _run(owner, ws)
    _work(worker_engine, api_settings, FakeGateway())
    ranked = owner.call("GET", f"/workspaces/{ws}/priorities").json()["items"]
    pain_points = [uuid.UUID(i["id"]) for i in ranked if i["kind"] == "theme"]
    # The record a theme's name cites, with the phrase the name highlights.
    theme_id, cited, phrases = _rows(
        owner_engine,
        ws,
        "SELECT theme_id, cited_record_ids, cited_phrases FROM theme_run_stats"
        " WHERE analysis_run_id = :run AND cardinality(cited_record_ids) > 0"
        " AND theme_id = ANY(:ranked) ORDER BY record_count DESC LIMIT 1",
        run=run_id,
        ranked=pain_points,
    )[0]
    named_by = str(cited[0])
    old_name, old_description = _rows(
        owner_engine, ws, "SELECT name, description FROM themes WHERE id = :t", t=theme_id
    )[0]
    phrase = phrases[named_by]
    # A request group titled with one member's own ask, as when the analysis picks it.
    group_id, titled_by = _rows(
        owner_engine,
        ws,
        "SELECT request_id, record_id FROM request_memberships ORDER BY record_id LIMIT 1",
    )[0]
    own_ask = "Let me switch the app to a darker look at night"
    with owner_engine.begin() as conn:
        bind(conn, uuid.UUID(ws))
        conn.execute(
            text("UPDATE request_memberships SET canonical_ask = :a WHERE record_id = :r"),
            {"a": own_ask, "r": titled_by},
        )
        conn.execute(
            text("UPDATE aggregated_requests SET title = :a WHERE id = :g"),
            {"a": own_ask, "g": group_id},
        )
    others = _rows(
        owner_engine,
        ws,
        "SELECT DISTINCT canonical_ask FROM request_memberships WHERE request_id = :g"
        " AND record_id <> :r",
        g=group_id,
        r=titled_by,
    )
    for kind, item in (("theme", theme_id), ("request", group_id)):  # copies of the names
        path = f"/workspaces/{ws}/priorities/{kind}/{item}/effort"
        assert owner.call("PUT", path, json={"weeks": 3}).status_code == 200

    for record_id, field in ((named_by, "theme_names"), (str(titled_by), "group_names")):
        impact = owner.call("GET", f"/workspaces/{ws}/feedback/{record_id}/deletion-impact")
        assert impact.json()[field] == 1, impact.text
        deleted = owner.call("DELETE", f"/workspaces/{ws}/feedback/{record_id}")
        assert deleted.status_code == 200, deleted.text

    # The theme reads as a neutral placeholder until the next analysis names it again, and
    # its description and cited phrases are gone with the name they supported.
    name, description = _rows(
        owner_engine, ws, "SELECT name, description FROM themes WHERE id = :t", t=theme_id
    )[0]
    assert name.startswith("Theme ") and name.endswith(RENAMING) and description is None
    stats = _rows(
        owner_engine,
        ws,
        "SELECT cited_record_ids, cited_phrases FROM theme_run_stats WHERE theme_id = :t",
        t=theme_id,
    )
    assert stats and all(ids == [] and cp == {} for ids, cp in stats)
    listed = owner.call("GET", f"/workspaces/{ws}/themes").json()["items"]
    shown = next(t for t in listed if t["id"] == str(theme_id))
    assert shown["name"] == name and old_name not in json.dumps(listed)
    # The group takes the ask its remaining records share.
    title = _rows(
        owner_engine, ws, "SELECT title FROM aggregated_requests WHERE id = :g", g=group_id
    )[0][0]
    assert (title,) in others and title != own_ask
    # Copies of the names follow, and neither old name nor the record's ask is kept anywhere.
    copies = _rows(
        owner_engine,
        ws,
        "SELECT theme_id, request_id, title FROM opportunities"
        " WHERE theme_id = :t OR request_id = :g",
        t=theme_id,
        g=group_id,
    )
    assert copies and all(c[2] == (name if c[0] else title) for c in copies)
    assert _traces(owner_engine, ws, [old_name, old_description, own_ask]) == []
    stored_phrases = _rows(owner_engine, ws, "SELECT cited_phrases::text FROM theme_run_stats")
    assert all(phrase not in p[0] for p in stored_phrases if p[0] != "{}")
    assert all(
        uuid.UUID(named_by) not in ids
        for (ids,) in _rows(owner_engine, ws, "SELECT cited_record_ids FROM theme_run_stats")
    )
    # A name a person set is theirs: it stays even if it cites a deleted record.
    with owner_engine.begin() as conn:
        bind(conn, uuid.UUID(ws))
        locked, cites = conn.execute(
            text(
                "SELECT s.theme_id, s.cited_record_ids[1] FROM theme_run_stats s"
                " WHERE s.analysis_run_id = :run AND cardinality(s.cited_record_ids) > 0"
                " LIMIT 1"
            ),
            {"run": run_id},
        ).one()
        conn.execute(
            text("UPDATE themes SET name = 'Checkout trouble', name_locked = true WHERE id = :t"),
            {"t": locked},
        )
    assert owner.call("DELETE", f"/workspaces/{ws}/feedback/{cites}").status_code == 200
    kept = _rows(owner_engine, ws, "SELECT name FROM themes WHERE id = :t", t=locked)[0][0]
    assert kept == "Checkout trouble"


@pytest.mark.db
def test_a_group_left_with_no_request_reads_as_a_placeholder(
    analysed: dict[str, Any],  # noqa: F811
    worker_engine: Engine,
    owner_engine: Engine,
    api_settings: Settings,
) -> None:
    owner, ws = analysed["owner"], analysed["ws"]
    _run(owner, ws)
    _work(worker_engine, api_settings, FakeGateway())
    group_id, title = _rows(
        owner_engine,
        ws,
        "SELECT a.id, a.title FROM aggregated_requests a JOIN request_memberships m"
        " ON m.request_id = a.id GROUP BY a.id, a.title ORDER BY count(*), a.id LIMIT 1",
    )[0]
    members = [
        str(r)
        for (r,) in _rows(
            owner_engine,
            ws,
            "SELECT record_id FROM request_memberships WHERE request_id = :g ORDER BY record_id",
            g=group_id,
        )
    ]
    path = f"/workspaces/{ws}/priorities/request/{group_id}/effort"
    assert owner.call("PUT", path, json={"weeks": 3}).status_code == 200  # a copy of the title
    for i, record_id in enumerate(members):
        impact = owner.call("GET", f"/workspaces/{ws}/feedback/{record_id}/deletion-impact")
        last = i == len(members) - 1
        # While another record still asks the same thing, the title is theirs too and stays.
        assert impact.json()["group_names"] == (1 if last else 0), impact.text
        assert owner.call("DELETE", f"/workspaces/{ws}/feedback/{record_id}").status_code == 200
        now = _rows(
            owner_engine, ws, "SELECT title FROM aggregated_requests WHERE id = :g", g=group_id
        )[0][0]
        assert now == title if not last else now != title

    # No record of the group is left, so no request can name it: a neutral placeholder.
    assert re.fullmatch(rf"Request group \d+{re.escape(RENAMING)}", now), now
    copies = _rows(
        owner_engine, ws, "SELECT title FROM opportunities WHERE request_id = :g", g=group_id
    )
    assert copies == [(now,)]
    # The fake's asks are generic ("Add a dark mode") and also appear in a prompt's examples,
    # so the old title is checked where workspace data could keep it.
    kept = _rows(
        owner_engine,
        ws,
        "SELECT (SELECT count(*) FROM aggregated_requests WHERE title = :t)"
        " + (SELECT count(*) FROM opportunities WHERE title = :t)"
        " + (SELECT count(*) FROM request_memberships WHERE request_id = :g)",
        t=title,
        g=group_id,
    )[0][0]
    assert kept == 0


@pytest.mark.db
def test_a_row_another_import_still_uses_stays_in_the_file(
    analysed: dict[str, Any],  # noqa: F811
    worker_engine: Engine,
    owner_engine: Engine,
    api_settings: Settings,
) -> None:
    owner, ws = analysed["owner"], analysed["ws"]
    first = owner.call("GET", f"/workspaces/{ws}/imports").json()["items"][0]["id"]
    file_id = _rows(
        owner_engine, ws, "SELECT source_file_id FROM import_jobs WHERE id = :i", i=first
    )[0][0]
    mapping = {"text": "review", "customer_id": "user", "occurred_at": "date"}
    body = {"source_file_id": str(file_id), "source_type": "review", "column_mapping": mapping}
    assert owner.call("POST", f"/workspaces/{ws}/imports", json=body).status_code == 202
    _work(worker_engine, api_settings, FakeGateway())
    second = next(
        i["id"]
        for i in owner.call("GET", f"/workspaces/{ws}/imports").json()["items"]
        if i["id"] != first
    )
    row = 5
    a, b = (
        str(
            _rows(
                owner_engine,
                ws,
                "SELECT id FROM feedback_records WHERE import_job_id = :i AND row_number = :n",
                i=i,
                n=row,
            )[0][0]
        )
        for i in (first, second)
    )
    _imp, path, raw = _source(owner_engine, ws, a)
    original = (api_settings.upload_dir / path).read_bytes()
    impact = owner.call("GET", f"/workspaces/{ws}/feedback/{a}/deletion-impact").json()
    assert impact["files"] == 0  # the other import's record is the same row
    assert owner.call("DELETE", f"/workspaces/{ws}/feedback/{a}").status_code == 200
    assert _stored(owner_engine, ws, first) == path
    assert (api_settings.upload_dir / path).read_bytes() == original

    # Once no record uses the row, it leaves the file, and both imports move up together.
    assert owner.call("DELETE", f"/workspaces/{ws}/feedback/{b}").status_code == 200
    new_path = _stored(owner_engine, ws, second)
    assert new_path != path and _stored(owner_engine, ws, first) == new_path
    rewritten = (api_settings.upload_dir / new_path).read_bytes()
    assert raw.encode() not in rewritten and not (api_settings.upload_dir / path).exists()
    for imp in (first, second):
        assert _rows_point_at_their_own_text(owner_engine, ws, imp, rewritten) == 36


def _remove_work(engine: Engine, upload_dir: Path) -> None:
    worker = Worker(
        engine,
        {"delete_import": partial(delete_import, upload_dir=upload_dir)},
        worker_id="w-delete",
    )
    release_queued(engine)
    while worker.run_once():
        pass


@pytest.mark.db
def test_an_owner_removes_an_import_with_its_records_and_file(
    analysed: dict[str, Any],  # noqa: F811
    worker_engine: Engine,
    owner_engine: Engine,
    api_settings: Settings,
) -> None:
    owner, ws = analysed["owner"], analysed["ws"]
    _run(owner, ws)
    _work(worker_engine, api_settings, FakeGateway())
    imports = owner.call("GET", f"/workspaces/{ws}/imports").json()["items"]
    import_id = imports[0]["id"]
    stored = _rows(
        owner_engine,
        ws,
        "SELECT f.storage_path FROM import_jobs i JOIN source_files f ON f.id = i.source_file_id"
        " WHERE i.id = :i",
        i=import_id,
    )[0][0]
    assert (api_settings.upload_dir / stored).exists()
    needles = [
        str(v)
        for row in _rows(owner_engine, ws, "SELECT id, processed_text FROM feedback_records")
        for v in row
    ] + [import_id]

    impact = owner.call("GET", f"/workspaces/{ws}/imports/{import_id}/deletion-impact")
    assert impact.status_code == 200, impact.text
    assert impact.json()["records"] == 37 and impact.json()["analysed"] == 37
    assert impact.json()["name"] == "f.csv" and impact.json()["files"] == 1

    path = f"/workspaces/{ws}/imports/{import_id}"
    # Permanent, so the name must be typed exactly; a wrong name deletes nothing.
    for wrong in ({}, {"confirm_name": "F.csv"}, {"confirm_name": "f.csv "}):
        refused = owner.call("DELETE", path, json=wrong)
        assert refused.status_code == 422, (wrong, refused.text)
    assert owner.call("GET", path).status_code == 200

    key = str(uuid.uuid4())
    body = {"confirm_name": "f.csv"}
    queued = owner.call("DELETE", path, json=body, headers={"Idempotency-Key": key})
    assert queued.status_code == 202, queued.text
    repeat = owner.call("DELETE", path, json=body, headers={"Idempotency-Key": key})
    assert repeat.json()["job_id"] == queued.json()["job_id"]
    assert owner.call("GET", f"/workspaces/{ws}/imports/{import_id}").json()["removing"] is True
    # Neither an analysis nor another deletion starts while it runs.
    started = owner.call("POST", f"/workspaces/{ws}/analysis-runs", json={})
    assert started.status_code == 409 and started.json()["error"]["code"] == "removal_running"

    _remove_work(worker_engine, api_settings.upload_dir)
    assert owner.call("GET", f"/workspaces/{ws}/imports/{import_id}").status_code == 404
    left = _rows(owner_engine, ws, "SELECT count(*) FROM feedback_records")[0][0]
    assert left == 0
    assert not (api_settings.upload_dir / stored).exists()
    assert owner.call("GET", f"/workspaces/{ws}/themes").json()["items"] == []
    assert _rows(owner_engine, ws, "SELECT count(*) FROM customers")[0][0] == 0
    # No orphan in any table: only the audit log names the import (who/what/when).
    assert _traces(owner_engine, ws, needles) == []
    audit = _rows(
        owner_engine,
        ws,
        "SELECT action, details FROM audit_logs WHERE target_id = :i ORDER BY created_at",
        i=import_id,
    )
    # earlier entries (the import starting) stay too: audit rows are never edited
    assert [a for a, _ in audit][-2:] == ["import.removal_requested", "import.removed"]
    assert audit[-1][1] == {"removed": 37}


def test_statements_citing_a_deleted_record_are_flagged_and_exported_without_text() -> None:
    pack = [
        {
            "code": "E1",
            "record_id": None,
            "text": "",
            "source_type": "review",
            "occurred_at": None,
            "deleted": True,
        },
        {
            "code": "E2",
            "record_id": "r2",
            "text": "Export is slow",
            "source_type": "review",
            "occurred_at": "2026-12-01T00:00:00Z",
        },
    ]
    sections = [("problem", "- Exports time out [E1] [E2]\n- Search is slow [E2]")]
    stories = [{"evidence": ["E1"]}, {"evidence": ["E2"]}]
    issues = prd.deleted_evidence(sections, pack, stories)
    assert issues == [
        {
            "section": "problem",
            "kind": "deleted_evidence",
            "detail": "Cites a deleted record (E1): “Exports time out [E1] [E2]”",
        },
        {
            "section": "stories",
            "kind": "deleted_evidence",
            "detail": "Story 1 cites a deleted record (E1)",
        },
    ]
    assert prd.deleted_evidence(sections, pack[1:]) == []
    assert prd.evidence_line(pack[0], "Review") == "- **E1** (record deleted)"
    assert "record r2" in prd.evidence_line(pack[1], "Review")
