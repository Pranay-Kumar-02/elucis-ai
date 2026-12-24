"""Deleting feedback an Owner no longer wants kept (IMP-89, FR-ING-12, API-19).

An Owner removes one record, or an import with all its records, after seeing what it affects.
Nothing is deleted automatically. A deletion:

* deletes the record and what exists only because of it: its embedding, model and human labels,
  theme and request memberships, overrides and review items;
* removes its text and ID from every place they were copied. Evidence packs of PRDs, reports
  and milestones (every version) and Assistant answers keep the citation's marker (E3),
  marked ``deleted``, with no text and no record ID; theme citations and cited phrases drop
  it; tool-call logs forget its ID.
  Documents and answers stay, and the statements that cited it are flagged as having lost
  evidence (read time for documents, ``evidence_lost`` on stored answers);
* refreshes the stored theme figures of each run the record was in, and adds the deletion to
  that run's ``report.deleted_records`` so the dashboard can say the grouping is stale.

Score inputs are immutable history (no UPDATE grant) and keep bare record IDs, never text.
Audit entries keep counts only.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from hashlib import sha256
from pathlib import Path
from typing import Any

from sqlalchemy import bindparam, delete, func, select, text
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.orm import Session

from elucis.core.errors import ConflictError, NotFoundError, ValidationFailedError
from elucis.db.locks import Scope, lock
from elucis.db.models import (
    AnalysisRun,
    FeedbackRecord,
    ImportJob,
    Job,
    MetricObservation,
    SourceFile,
    ThemeRunStats,
    Workspace,
)
from elucis.modules.audit.recorder import record
from elucis.modules.deletion.rewrite import RewriteError, without_row
from elucis.modules.deletion.schemas import (
    DeletionImpactOut,
    ImportImpactOut,
    RecordDeletedOut,
    RemoveImportIn,
)
from elucis.modules.identity.context import WorkspaceContext
from elucis.modules.identity.repository import enqueue_job
from elucis.modules.identity.schemas import JobRef
from elucis.modules.imports import storage
from elucis.modules.insights.stats import theme_stats

IDS = bindparam("ids", type_=ARRAY(UUID(as_uuid=True)))


@dataclass
class Deleted:
    records: int = 0
    files: list[str] = field(default_factory=list)  # stored uploads to remove after the commit


BUSY_RUN = ("queued", "running")


def _sql(db: Session, sql: str, ws: uuid.UUID, ids: list[uuid.UUID], **extra: Any) -> Any:
    return db.execute(text(sql).bindparams(IDS), {"ws": ws, "ids": ids, **extra})


def _count(db: Session, sql: str, ws: uuid.UUID, ids: list[uuid.UUID]) -> int:
    return int(_sql(db, sql, ws, ids).scalar_one())


# ---------------------------------------------------------------- guards
def refuse_while_busy(db: Session, ws: uuid.UUID) -> None:
    """A running analysis reads the records; deleting under it would fail its writes."""
    lock(db, Scope.PIPELINE, ws)  # an analysis starting now waits for this deletion
    busy = db.execute(
        select(AnalysisRun.id)
        .where(AnalysisRun.workspace_id == ws, AnalysisRun.status.in_(BUSY_RUN))
        .limit(1)
    ).scalar_one_or_none()
    if busy is not None:
        raise ConflictError(
            "An analysis is running. Delete feedback after it finishes.",
            code="analysis_running",
        )


def refuse_evaluation(db: Session, ws: uuid.UUID, ids: list[uuid.UUID]) -> None:
    sql = (
        "SELECT (SELECT count(*) FROM evaluation_items WHERE workspace_id = :ws"
        " AND record_id = ANY(:ids)) + (SELECT count(*) FROM evaluation_datasets d"
        " JOIN import_jobs i ON i.workspace_id = d.workspace_id AND i.source_file_id ="
        " d.source_file_id JOIN feedback_records r ON r.workspace_id = i.workspace_id"
        " AND r.import_job_id = i.id WHERE d.workspace_id = :ws AND r.id = ANY(:ids))"
    )
    if _count(db, sql, ws, ids):
        raise ConflictError(
            "Some of these records belong to an evaluation dataset and can't be deleted.",
            code="evaluation_records",
        )


# ---------------------------------------------------------------- impact
def _cited_in(table: str, column: str, key: str, owner: str = "t.id", join: str = "") -> str:
    return (
        f"SELECT count(DISTINCT {owner}) FROM {table} t {join}"  # noqa: S608 - constant SQL pieces, values are bound
        " WHERE t.workspace_id = :ws AND EXISTS ("
        f" SELECT 1 FROM jsonb_array_elements(COALESCE(t.{column}->'{key}', '[]'::jsonb)) e"
        " WHERE (e->>'record_id')::uuid = ANY(:ids))"
    )


def impact(db: Session, ws: uuid.UUID, ids: list[uuid.UUID]) -> DeletionImpactOut:
    """What deleting these records changes, read before anything is deleted (FR-ING-12)."""
    run_id = db.execute(
        select(Workspace.current_analysis_run_id).where(Workspace.id == ws)
    ).scalar_one_or_none()
    in_run = {"ws": ws, "ids": ids, "run": run_id}

    def current(sql: str) -> int:
        if run_id is None:
            return 0
        return int(db.execute(text(sql).bindparams(IDS), in_run).scalar_one())

    return DeletionImpactOut(
        records=len(ids),
        analysed=current(
            "SELECT count(*) FROM record_classifications WHERE workspace_id = :ws"
            " AND analysis_run_id = :run AND record_id = ANY(:ids) AND status = 'classified'"
        ),
        themes=current(
            "SELECT count(DISTINCT theme_id) FROM theme_memberships WHERE workspace_id = :ws"
            " AND analysis_run_id = :run AND record_id = ANY(:ids)"
        ),
        request_groups=current(
            "SELECT count(DISTINCT request_id) FROM request_memberships WHERE workspace_id = :ws"
            " AND analysis_run_id = :run AND record_id = ANY(:ids)"
        ),
        documents=_count(
            db,
            _cited_in("document_versions", "evidence_pack", "items", owner="t.document_id"),
            ws,
            ids,
        ),
        milestones=_count(db, _cited_in("roadmap_milestones", "evidence_pack", "items"), ws, ids),
        answers=_count(db, _cited_in("chat_messages", "answer", "evidence"), ws, ids),
        files=sum(1 for row in _source_rows(db, ws, ids) if not row.shared),
        theme_names=len(_named_by(db, ws, ids)),
        group_names=len(_titled_by(db, ws, ids)),
        human_labels=_count(
            db,
            "SELECT count(DISTINCT record_id) FROM human_labels"
            " WHERE workspace_id = :ws AND record_id = ANY(:ids)",
            ws,
            ids,
        ),
    )


# ---------------------------------------------------------------- scrubbing
def _scrub_items(items: list[dict[str, Any]], gone: set[str]) -> bool:
    changed = False
    for item in items:
        if str(item.get("record_id")) in gone:
            item.update(text="", deleted=True, record_id=None)
            if "phrase" in item:
                item["phrase"] = None
            changed = True
    return changed


def _scrub_packs(db: Session, ws: uuid.UUID, ids: list[uuid.UUID]) -> None:
    """Evidence packs keep the citation (code and record ID) and lose the text."""
    gone = {str(i) for i in ids}
    for table, key in (("document_versions", "id"), ("roadmap_milestones", "id")):
        rows = _sql(
            db,
            f"SELECT t.{key}, t.evidence_pack FROM {table} t WHERE t.workspace_id = :ws"  # noqa: S608 - constant SQL pieces, values are bound
            " AND EXISTS (SELECT 1 FROM jsonb_array_elements("
            "COALESCE(t.evidence_pack->'items', '[]'::jsonb)) e"
            " WHERE (e->>'record_id')::uuid = ANY(:ids)) FOR UPDATE",
            ws,
            ids,
        ).all()
        for row_id, stored in rows:
            pack = dict(stored or {})
            items = [dict(i) for i in pack.get("items", [])]
            if _scrub_items(items, gone):
                pack["items"] = items
                db.execute(
                    text(
                        f"UPDATE {table} SET evidence_pack = CAST(:pack AS jsonb)"  # noqa: S608 - constant SQL pieces, values are bound
                        f" WHERE workspace_id = :ws AND {key} = :id"
                    ),
                    {"pack": _json(pack), "ws": ws, "id": row_id},
                )


def _scrub_answers(db: Session, ws: uuid.UUID, ids: list[uuid.UUID]) -> None:
    gone = {str(i) for i in ids}
    rows = _sql(
        db,
        "SELECT t.id, t.answer FROM chat_messages t WHERE t.workspace_id = :ws AND EXISTS ("
        " SELECT 1 FROM jsonb_array_elements(COALESCE(t.answer->'evidence', '[]'::jsonb)) e"
        " WHERE (e->>'record_id')::uuid = ANY(:ids)) FOR UPDATE",
        ws,
        ids,
    ).all()
    for message_id, stored in rows:
        answer = dict(stored)
        evidence = [dict(e) for e in answer.get("evidence", [])]
        _scrub_items(evidence, gone)
        statements = []
        for raw in answer.get("statements", []):
            st = dict(raw)
            citations = [dict(c) for c in st.get("citations", [])]
            if any(str(c.get("record_id")) in gone for c in citations):
                for c in citations:
                    if str(c.get("record_id")) in gone:
                        c["record_id"] = None
                st.update(quote=None, evidence_lost=True, citations=citations)
            statements.append(st)
        answer.update(evidence=evidence, statements=statements)
        db.execute(
            text(
                "UPDATE chat_messages SET answer = CAST(:answer AS jsonb)"
                " WHERE workspace_id = :ws AND id = :id"
            ),
            {"answer": _json(answer), "ws": ws, "id": message_id},
        )


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


# ---------------------------------------------------------------- delete
_ARRAY_MINUS = "ARRAY(SELECT x FROM unnest({col}) x WHERE x <> ALL(:ids))"


def delete_records(db: Session, ws: uuid.UUID, ids: list[uuid.UUID]) -> Deleted:
    """Delete the records and scrub their copies, in the caller's transaction. Records already
    gone are skipped, so a retry is harmless. Theme names that cite a deleted record become a
    placeholder until the next analysis, and request groups titled with a deleted record's ask
    take the ask most of their remaining records share. Customers left with no record are
    deleted. The stored upload is the caller's: one record cuts its row out
    (``rewrite_source``), an import removes the whole file."""
    ids = [
        r
        for (r,) in _sql(
            db,
            "SELECT id FROM feedback_records WHERE workspace_id = :ws AND id = ANY(:ids)"
            " FOR UPDATE",
            ws,
            ids,
        ).all()
    ]
    if not ids:
        return Deleted()
    named = _named_by(db, ws, ids)
    titled = _titled_by(db, ws, ids)
    customers = [
        c
        for (c,) in _sql(
            db,
            "SELECT DISTINCT customer_id FROM feedback_records"
            " WHERE workspace_id = :ws AND id = ANY(:ids) AND customer_id IS NOT NULL",
            ws,
            ids,
        ).all()
    ]
    runs = [
        (run, n)
        for run, n in _sql(
            db,
            "SELECT analysis_run_id, count(*) FILTER (WHERE status = 'classified')"
            " FROM record_classifications WHERE workspace_id = :ws AND record_id = ANY(:ids)"
            " GROUP BY analysis_run_id",
            ws,
            ids,
        ).all()
    ]
    themed = {
        run
        for (run,) in _sql(
            db,
            "SELECT DISTINCT analysis_run_id FROM theme_memberships"
            " WHERE workspace_id = :ws AND record_id = ANY(:ids)",
            ws,
            ids,
        ).all()
    }

    _scrub_packs(db, ws, ids)
    _scrub_answers(db, ws, ids)
    for sql in (
        # copies of the text, and IDs kept next to other data
        "UPDATE claims SET quote = NULL WHERE workspace_id = :ws AND quote IS NOT NULL AND id IN"
        " (SELECT claim_id FROM claim_evidence WHERE workspace_id = :ws AND record_id = ANY(:ids))",
        "DELETE FROM claim_evidence WHERE workspace_id = :ws AND record_id = ANY(:ids)",
        "UPDATE theme_run_stats SET cited_record_ids = "  # noqa: S608 - constant SQL pieces, values are bound
        + _ARRAY_MINUS.format(col="cited_record_ids")
        + ", cited_phrases = cited_phrases - CAST(:ids AS text[])"
        + " WHERE workspace_id = :ws AND cited_record_ids && :ids",
        "UPDATE tool_call_records SET evidence_ids = "  # noqa: S608 - constant SQL pieces, values are bound
        + _ARRAY_MINUS.format(col="evidence_ids")
        + " WHERE workspace_id = :ws AND evidence_ids && :ids",
        # references from records that stay
        "UPDATE record_classifications SET near_duplicate_of = NULL"
        " WHERE workspace_id = :ws AND near_duplicate_of = ANY(:ids)",
        "UPDATE feedback_records SET parent_record_id = NULL"
        " WHERE workspace_id = :ws AND parent_record_id = ANY(:ids)",
        "UPDATE feedback_records SET duplicate_of = NULL"
        " WHERE workspace_id = :ws AND duplicate_of = ANY(:ids)",
        # what exists only because of the record (embeddings and human labels cascade)
        "DELETE FROM review_items WHERE workspace_id = :ws AND record_id = ANY(:ids)",
        "DELETE FROM theme_overrides WHERE workspace_id = :ws AND record_id = ANY(:ids)",
        "DELETE FROM theme_memberships WHERE workspace_id = :ws AND record_id = ANY(:ids)",
        "DELETE FROM request_memberships WHERE workspace_id = :ws AND record_id = ANY(:ids)",
        "DELETE FROM record_classifications WHERE workspace_id = :ws AND record_id = ANY(:ids)",
        "DELETE FROM feedback_records WHERE workspace_id = :ws AND id = ANY(:ids)",
    ):
        _sql(db, sql, ws, ids)

    if customers:  # a customer key exists only because of its records
        _sql(
            db,
            "DELETE FROM customers c WHERE c.workspace_id = :ws AND c.id = ANY(:ids)"
            " AND NOT EXISTS (SELECT 1 FROM feedback_records r"
            " WHERE r.workspace_id = c.workspace_id AND r.customer_id = c.id)",
            ws,
            customers,
        )
    _refresh_theme_stats(db, ws, themed)
    _rename_themes(db, ws, named)
    _retitle_groups(db, ws, titled)
    for run, n in runs:
        if n:
            db.execute(
                text(
                    "UPDATE analysis_runs SET report = jsonb_set(COALESCE(report, '{}'::jsonb),"
                    " '{deleted_records}', to_jsonb(COALESCE((report->>'deleted_records')::int, 0)"
                    " + :n)) WHERE workspace_id = :ws AND id = :run"
                ),
                {"ws": ws, "run": run, "n": int(n)},
            )
    return Deleted(records=len(ids))


# ---------------------------------------------------------------- names from deleted records
RENAMING = ", renaming after deletion"


def _named_by(db: Session, ws: uuid.UUID, ids: list[uuid.UUID]) -> list[uuid.UUID]:
    """Themes whose name (CP-03) cites one of the records; a name a person set stays."""
    return [
        t
        for (t,) in _sql(
            db,
            "SELECT DISTINCT t.id FROM theme_run_stats s JOIN themes t ON t.workspace_id ="
            " s.workspace_id AND t.id = s.theme_id WHERE s.workspace_id = :ws"
            " AND s.cited_record_ids && :ids AND NOT t.name_locked",
            ws,
            ids,
        ).all()
    ]


def _titled_by(db: Session, ws: uuid.UUID, ids: list[uuid.UUID]) -> list[uuid.UUID]:
    """Request groups titled with one of the records' asks, unless a record that stays has the
    same ask (the title is then that record's too); a title a person set stays."""
    return [
        g
        for (g,) in _sql(
            db,
            "SELECT DISTINCT a.id FROM request_memberships m JOIN aggregated_requests a"
            " ON a.workspace_id = m.workspace_id AND a.id = m.request_id"
            " WHERE m.workspace_id = :ws AND m.record_id = ANY(:ids) AND a.title = m.canonical_ask"
            " AND NOT a.title_locked AND NOT EXISTS (SELECT 1 FROM request_memberships o"
            " WHERE o.workspace_id = a.workspace_id AND o.request_id = a.id"
            " AND o.canonical_ask = a.title AND o.record_id <> ALL(:ids))",
            ws,
            ids,
        ).all()
    ]


def _rename_themes(db: Session, ws: uuid.UUID, themes: list[uuid.UUID]) -> None:
    """ "Theme N, renaming after deletion" (N: its place by records in its run) until the next
    analysis names it again. Its description and the phrases its name cited go too: they
    supported a name that is no longer shown."""
    if not themes:
        return
    _sql(
        db,
        "WITH ranked AS (SELECT s.theme_id, row_number() OVER (PARTITION BY s.analysis_run_id"
        " ORDER BY s.record_count DESC, s.theme_id) AS n FROM theme_run_stats s JOIN themes t"
        " ON t.workspace_id = s.workspace_id AND t.id = s.theme_id"
        " AND t.last_run_id = s.analysis_run_id WHERE s.workspace_id = :ws)"
        " UPDATE themes t SET name = 'Theme ' || r.n || :renaming, description = NULL"
        " FROM ranked r WHERE t.workspace_id = :ws AND t.id = r.theme_id AND t.id = ANY(:ids)",
        ws,
        themes,
        renaming=RENAMING,
    )
    _sql(
        db,
        "UPDATE theme_run_stats SET cited_record_ids = '{}', cited_phrases = '{}'::jsonb"
        " WHERE workspace_id = :ws AND theme_id = ANY(:ids)",
        ws,
        themes,
    )
    _sql(
        db,
        "UPDATE opportunities o SET title = t.name FROM themes t WHERE o.workspace_id = :ws"
        " AND t.workspace_id = o.workspace_id AND t.id = o.theme_id AND o.theme_id = ANY(:ids)",
        ws,
        themes,
    )


def _retitle_groups(db: Session, ws: uuid.UUID, groups: list[uuid.UUID]) -> None:
    """The ask most remaining records share (confident asks first), as the analysis would pick
    a member's ask; a group left with none reads "Request group N, renaming after deletion"."""
    if not groups:
        return
    _sql(
        db,
        "WITH ranked AS (SELECT a.id, row_number() OVER (PARTITION BY a.first_run_id ORDER BY"
        " (SELECT count(*) FROM request_memberships m WHERE m.workspace_id = a.workspace_id"
        " AND m.request_id = a.id) DESC, a.id) AS n FROM aggregated_requests a"
        " WHERE a.workspace_id = :ws)"
        " UPDATE aggregated_requests a SET title = COALESCE((SELECT m.canonical_ask"
        " FROM request_memberships m WHERE m.workspace_id = a.workspace_id"
        " AND m.request_id = a.id GROUP BY m.canonical_ask ORDER BY bool_or(NOT m.low_confidence)"
        " DESC, count(*) DESC, m.canonical_ask LIMIT 1),"
        " 'Request group ' || r.n || :renaming) FROM ranked r"
        " WHERE a.workspace_id = :ws AND a.id = r.id AND a.id = ANY(:ids)",
        ws,
        groups,
        renaming=RENAMING,
    )
    _sql(
        db,
        "UPDATE opportunities o SET title = a.title FROM aggregated_requests a"
        " WHERE o.workspace_id = :ws AND a.workspace_id = o.workspace_id"
        " AND a.id = o.request_id AND o.request_id = ANY(:ids)",
        ws,
        groups,
    )


# ---------------------------------------------------------------- the stored upload, less a row
@dataclass(frozen=True, slots=True)
class SourceRow:
    record_id: uuid.UUID
    file_id: uuid.UUID
    storage_path: str
    filename: str
    row_number: int
    segment_index: int
    shared: bool  # a record of another import of the same file comes from this row


def _source_rows(db: Session, ws: uuid.UUID, ids: list[uuid.UUID]) -> list[SourceRow]:
    rows = _sql(
        db,
        "SELECT r.id, f.id, f.storage_path, f.original_filename, r.row_number, r.segment_index,"
        " EXISTS (SELECT 1 FROM feedback_records o JOIN import_jobs oi ON oi.workspace_id ="
        " o.workspace_id AND oi.id = o.import_job_id WHERE o.workspace_id = r.workspace_id"
        " AND oi.source_file_id = f.id AND o.row_number = r.row_number"
        " AND o.segment_index = r.segment_index AND o.id <> ALL(:ids))"
        " FROM feedback_records r JOIN import_jobs i ON i.workspace_id = r.workspace_id"
        " AND i.id = r.import_job_id JOIN source_files f ON f.workspace_id = i.workspace_id"
        " AND f.id = i.source_file_id WHERE r.workspace_id = :ws AND r.id = ANY(:ids)",
        ws,
        ids,
    ).all()
    return [SourceRow(*row) for row in rows]


def rewrite_source(
    db: Session, ws: uuid.UUID, row: SourceRow, upload_dir: Path
) -> tuple[str, str] | None:
    """Cut the record's row out of its stored upload and shift the row numbers after it, in
    every import of that file, so the remaining records still point at their own rows. The
    new file is written under a new path before the commit and the old one is returned for
    removal after it; a rollback leaves the old file in place. Returns (new, old) paths, or
    None when another import still has a record from the row (its text is that record's)."""
    if row.shared:
        return None
    try:
        data, encoding = without_row(
            storage.read_file(upload_dir, row.storage_path),
            row.filename,
            row.row_number,
            row.segment_index,
        )
    except FileNotFoundError:
        return None  # nothing stored to rewrite
    except RewriteError as exc:
        raise ConflictError(
            "The record's row could not be removed from its uploaded file, so nothing was "
            "deleted. Remove the whole import instead.",
            code="file_rewrite_failed",
        ) from exc
    new_path = f"{ws}/{uuid.uuid4()}"
    storage.write_file(upload_dir, new_path, data)
    db.execute(
        text(
            "UPDATE source_files SET storage_path = :path, size_bytes = :size, sha256 = :sha,"
            " detected_encoding = :enc WHERE workspace_id = :ws AND id = :id"
        ),
        {
            "path": new_path,
            "size": len(data),
            "sha": sha256(data).digest(),
            "enc": encoding,
            "ws": ws,
            "id": row.file_id,
        },
    )
    params = {"ws": ws, "file": row.file_id, "n": row.row_number, "s": row.segment_index}
    imports = "SELECT id FROM import_jobs WHERE workspace_id = :ws AND source_file_id = :file"
    if row.filename.lower().endswith(".txt"):  # one transcript: later segments move up
        shifts = [
            ("segment_index = -(segment_index - 1)", "row_number = :n AND segment_index > :s"),
            ("segment_index = -segment_index", "row_number = :n AND segment_index < 0"),
        ]
    else:  # two steps: the row numbers are unique per import at every moment
        shifts = [
            ("row_number = -(row_number - 1)", "row_number > :n"),
            ("row_number = -row_number", "row_number < 0"),
        ]
        db.execute(
            text(
                "UPDATE import_row_errors SET row_number = row_number - 1"  # noqa: S608 - constant SQL pieces, values are bound
                f" WHERE workspace_id = :ws AND import_job_id IN ({imports}) AND row_number > :n"
            ),
            params,
        )
    for set_part, where in shifts:
        db.execute(
            text(
                f"UPDATE feedback_records SET {set_part} WHERE workspace_id = :ws"  # noqa: S608 - constant SQL pieces, values are bound
                f" AND import_job_id IN ({imports}) AND {where}"
            ),
            params,
        )
    return new_path, row.storage_path


def _refresh_theme_stats(db: Session, ws: uuid.UUID, runs: set[uuid.UUID]) -> None:
    """The stored (unfiltered) theme figures of each affected run, from the same SQL path as
    the analysis: every theme of the run, since shares depend on the run's total."""
    for run in runs:
        fresh = theme_stats(db, ws, run)
        rows = db.execute(
            select(ThemeRunStats).where(
                ThemeRunStats.workspace_id == ws, ThemeRunStats.analysis_run_id == run
            )
        ).scalars()
        for row in rows:
            s = fresh.get(row.theme_id)
            if s is None:  # its last record went: an empty theme
                row.record_count = row.known_customers = row.unknown_identity_records = 0
                row.share = row.identity_coverage = 0.0
                row.weekly = []
                continue
            row.record_count = s.record_count
            row.known_customers = s.known_customers
            row.unknown_identity_records = s.unknown_identity_records
            row.identity_coverage = s.identity_coverage
            row.share = s.share
            row.sentiment = s.sentiment
            row.weekly = s.weekly
            row.trend = s.trend
            row.top_customer_share = s.top_customer_share
            row.vocal_flag = s.vocal_flag
    db.flush()


# ---------------------------------------------------------------- one record (synchronous)
def record_impact(db: Session, ctx: WorkspaceContext, record_id: uuid.UUID) -> DeletionImpactOut:
    _record_or_404(db, ctx.workspace_id, record_id)
    return impact(db, ctx.workspace_id, [record_id])


def delete_record(
    db: Session, ctx: WorkspaceContext, record_id: uuid.UUID, upload_dir: Path
) -> tuple[RecordDeletedOut, list[str]]:
    """Returns the stored file to remove after the commit: the upload as it was, now replaced
    by a copy without the record's row."""
    ws = ctx.workspace_id
    _record_or_404(db, ws, record_id)
    refuse_while_busy(db, ws)
    refuse_removal_pending(db, ws)
    refuse_evaluation(db, ws, [record_id])
    sources = _source_rows(db, ws, [record_id])
    result = delete_records(db, ws, [record_id])
    written: list[str] = []
    try:
        for row in sources:
            paths = rewrite_source(db, ws, row, upload_dir)
            if paths is not None:
                written.append(paths[0])
                result.files.append(paths[1])
    except Exception:
        for path in written:  # not committed: the new copy must not linger
            storage.remove_file(upload_dir, path)
        raise
    record(
        db,
        action="feedback.deleted",
        workspace_id=ws,
        actor_user_id=ctx.principal.user_id,
        target_type="feedback_record",
        target_id=record_id,
        details={"removed": result.records},
        ip=ctx.principal.ip,
    )
    return RecordDeletedOut(record_id=record_id, deleted=result.records), result.files


def _record_or_404(db: Session, ws: uuid.UUID, record_id: uuid.UUID) -> None:
    found = db.execute(
        select(FeedbackRecord.id).where(
            FeedbackRecord.workspace_id == ws, FeedbackRecord.id == record_id
        )
    ).scalar_one_or_none()
    if found is None:
        raise NotFoundError("The record was not found. It may have been deleted.")


# ---------------------------------------------------------------- an import (worker job)
JOB_TYPE = "delete_import"
PENDING = ("queued", "running", "retry_wait")
BATCH = 500


def refuse_removal_pending(db: Session, ws: uuid.UUID) -> None:
    """Shared with the analysis start: neither runs while an import is being removed."""
    pending = db.execute(
        select(Job.id)
        .where(Job.workspace_id == ws, Job.job_type == JOB_TYPE, Job.status.in_(PENDING))
        .limit(1)
    ).scalar_one_or_none()
    if pending is not None:
        raise ConflictError(
            "An import is being removed. Try again when it finishes.", code="removal_running"
        )


def _import_or_404(db: Session, ws: uuid.UUID, import_id: uuid.UUID) -> ImportJob:
    job = db.execute(
        select(ImportJob).where(ImportJob.workspace_id == ws, ImportJob.id == import_id)
    ).scalar_one_or_none()
    if job is None:
        raise NotFoundError("The import was not found. It may have been removed.")
    return job


def _import_records(db: Session, ws: uuid.UUID, import_id: uuid.UUID) -> list[uuid.UUID]:
    return list(
        db.execute(
            select(FeedbackRecord.id).where(
                FeedbackRecord.workspace_id == ws, FeedbackRecord.import_job_id == import_id
            )
        ).scalars()
    )


def _file_shared(db: Session, ws: uuid.UUID, job: ImportJob) -> bool:
    """Another import of the same upload still refers to its row (the file itself goes)."""
    if job.source_file_id is None:
        return False
    return bool(
        db.execute(
            select(ImportJob.id)
            .where(
                ImportJob.workspace_id == ws,
                ImportJob.source_file_id == job.source_file_id,
                ImportJob.id != job.id,
            )
            .limit(1)
        ).scalar_one_or_none()
    )


def _file_in_evaluation(db: Session, ws: uuid.UUID, job: ImportJob) -> bool:
    if job.source_file_id is None:
        return False
    used = db.execute(
        text(
            "SELECT EXISTS (SELECT 1 FROM evaluation_datasets"
            " WHERE workspace_id = :ws AND source_file_id = :f)"
        ),
        {"ws": ws, "f": job.source_file_id},
    ).scalar_one()
    return bool(used)


def import_impact(db: Session, ctx: WorkspaceContext, import_id: uuid.UUID) -> ImportImpactOut:
    ws = ctx.workspace_id
    job = _import_or_404(db, ws, import_id)
    base = impact(db, ws, _import_records(db, ws, import_id))
    observations = db.execute(
        select(func.count())
        .select_from(MetricObservation)
        .where(MetricObservation.workspace_id == ws, MetricObservation.import_job_id == import_id)
    ).scalar_one()
    return ImportImpactOut(
        **{
            **base.model_dump(),
            "files": int(job.source_file_id is not None and not _file_shared(db, ws, job)),
        },
        import_id=import_id,
        name=import_name(db, ws, job),
        metric_observations=int(observations),
    )


def import_name(db: Session, ws: uuid.UUID, job: ImportJob) -> str:
    """The name the import page shows, which the Owner types to confirm removal."""
    name = None
    if job.source_file_id is not None:
        name = db.execute(
            select(SourceFile.original_filename).where(
                SourceFile.workspace_id == ws, SourceFile.id == job.source_file_id
            )
        ).scalar_one_or_none()
    return name or "Import"


def request_import_removal(
    db: Session,
    ctx: WorkspaceContext,
    import_id: uuid.UUID,
    data: RemoveImportIn,
    idempotency_key: str | None,
) -> JobRef:
    """Queue ``delete_import`` (API-19). The worker deletes the records in batches, then the
    import, its metric values and its file, and writes ``import.removed``."""
    ws = ctx.workspace_id
    job = _import_or_404(db, ws, import_id)
    if job.status in ("queued", "processing"):
        raise ConflictError(
            "This import is still running. Remove it after it finishes.", code="import_running"
        )
    if data.confirm_name != import_name(db, ws, job):
        raise ValidationFailedError(
            "Type the import's name exactly to confirm removal.",
            details=[{"field": "confirm_name", "issue": "mismatch"}],
        )
    refuse_while_busy(db, ws)
    refuse_evaluation(db, ws, _import_records(db, ws, import_id))
    if _file_in_evaluation(db, ws, job):
        raise ConflictError(
            "This upload is an evaluation dataset and can't be removed.",
            code="evaluation_records",
        )
    if idempotency_key is not None:
        try:
            idempotency_key = str(uuid.UUID(idempotency_key))
        except ValueError as exc:
            raise ValidationFailedError(
                details=[{"field": "Idempotency-Key", "issue": "must be a UUID"}]
            ) from exc
    pending = db.execute(
        select(Job.id).where(
            Job.workspace_id == ws,
            Job.job_type == JOB_TYPE,
            Job.status.in_(PENDING),
            Job.payload["import_id"].astext == str(import_id),
        )
    ).scalar_one_or_none()
    if pending is not None:  # asked twice: the same removal
        return JobRef(job_id=pending, resource_id=import_id)
    refuse_removal_pending(db, ws)
    job_id = enqueue_job(
        db,
        workspace_id=ws,
        job_type=JOB_TYPE,
        payload={"import_id": str(import_id), "requested_by": str(ctx.principal.user_id)},
        created_by=ctx.principal.user_id,
        idempotency_key=idempotency_key,
    )
    record(
        db,
        action="import.removal_requested",
        workspace_id=ws,
        actor_user_id=ctx.principal.user_id,
        target_type="import",
        target_id=import_id,
        details={"job_id": str(job_id)},
        ip=ctx.principal.ip,
    )
    return JobRef(job_id=job_id, resource_id=import_id)


def remove_import_step(db: Session, ws: uuid.UUID, import_id: uuid.UUID) -> Deleted:
    """One batch of the import's records (none deleted when none are left)."""
    ids = list(
        db.execute(
            select(FeedbackRecord.id)
            .where(FeedbackRecord.workspace_id == ws, FeedbackRecord.import_job_id == import_id)
            .order_by(FeedbackRecord.id)
            .limit(BATCH)
        ).scalars()
    )
    return delete_records(db, ws, ids) if ids else Deleted()


def finish_import_removal(
    db: Session, ws: uuid.UUID, import_id: uuid.UUID, requested_by: uuid.UUID, removed: int
) -> str | None:
    """Delete the import itself, its metric values and its upload's row (unless another import
    of the same upload refers to it); returns the stored file to remove after the commit."""
    job = db.execute(
        select(ImportJob).where(ImportJob.workspace_id == ws, ImportJob.id == import_id)
    ).scalar_one_or_none()
    if job is None:
        return None
    file_id = job.source_file_id
    shared = _file_shared(db, ws, job)
    path = (
        db.execute(
            select(SourceFile.storage_path).where(
                SourceFile.workspace_id == ws, SourceFile.id == file_id
            )
        ).scalar_one_or_none()
        if file_id is not None
        else None
    )
    metrics = list(
        db.execute(
            select(MetricObservation.metric_id)
            .where(
                MetricObservation.workspace_id == ws, MetricObservation.import_job_id == import_id
            )
            .distinct()
        ).scalars()
    )
    db.execute(
        delete(MetricObservation).where(
            MetricObservation.workspace_id == ws, MetricObservation.import_job_id == import_id
        )
    )
    if metrics:  # a metric with no values left: its links go, and the metric unless a scoring
        # configuration (kept as history) names it
        params = {"ws": ws, "ids": metrics}
        empty = "NOT EXISTS (SELECT 1 FROM metric_observations o WHERE o.workspace_id ="
        db.execute(
            text(
                "DELETE FROM theme_metric_links l WHERE l.workspace_id = :ws"  # noqa: S608 - constant SQL pieces, values are bound
                f" AND l.metric_id = ANY(:ids) AND {empty} l.workspace_id"
                " AND o.metric_id = l.metric_id)"
            ).bindparams(IDS),
            params,
        )
        db.execute(
            text(
                "DELETE FROM metric_definitions m WHERE m.workspace_id = :ws AND m.id = ANY(:ids)"  # noqa: S608 - constant SQL pieces, values are bound
                f" AND {empty} m.workspace_id AND o.metric_id = m.id)"
                " AND NOT EXISTS (SELECT 1 FROM scoring_configs s WHERE s.workspace_id ="
                " m.workspace_id AND s.usage_reach_metric_id = m.id)"
            ).bindparams(IDS),
            params,
        )
    db.execute(delete(ImportJob).where(ImportJob.workspace_id == ws, ImportJob.id == import_id))
    # The import's own ingest job is gone with it, and the removal job forgets the import's ID
    # once done: only the audit log names it (IMP-89).
    db.execute(
        text(
            "DELETE FROM jobs j WHERE j.workspace_id = :ws AND j.job_type = 'ingest'"
            " AND j.payload->>'import_job_id' = :id AND NOT EXISTS (SELECT 1 FROM"
            " llm_call_records l WHERE l.workspace_id = j.workspace_id AND l.job_id = j.id)"
        ),
        {"ws": ws, "id": str(import_id)},
    )
    db.execute(
        text(
            "UPDATE jobs SET payload = (payload - 'import_id')"
            " || jsonb_build_object('removed', CAST(:n AS integer))"
            " WHERE workspace_id = :ws AND job_type = :type AND payload->>'import_id' = :id"
        ),
        {"ws": ws, "type": JOB_TYPE, "id": str(import_id), "n": removed},
    )
    if file_id is not None and not shared:
        db.execute(
            delete(SourceFile).where(SourceFile.workspace_id == ws, SourceFile.id == file_id)
        )
    record(
        db,
        action="import.removed",
        workspace_id=ws,
        actor_user_id=requested_by,
        target_type="import",
        target_id=import_id,
        details={"removed": removed},
    )
    return path
