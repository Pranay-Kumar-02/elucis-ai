"""Deleting feedback (IMP-89): one record, or an import with its records (API-19). Owner only;
each deletion is shown with its impact first."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Header, status

from elucis.api.auth import DbDep, OwnerDep
from elucis.api.deps import SettingsDep
from elucis.modules.deletion import service
from elucis.modules.deletion.schemas import (
    DeletionImpactOut,
    ImportImpactOut,
    RecordDeletedOut,
    RemoveImportIn,
)
from elucis.modules.identity.schemas import JobRef
from elucis.modules.imports.storage import remove_file
from elucis.modules.search.service import forget

router = APIRouter(prefix="/workspaces/{ws}", tags=["deletion"])


@router.get(
    "/feedback/{record_id}/deletion-impact", summary="What deleting a record changes (IMP-89)"
)
def record_impact(record_id: uuid.UUID, ctx: OwnerDep, db: DbDep) -> DeletionImpactOut:
    return service.record_impact(db, ctx, record_id)


@router.delete("/feedback/{record_id}", summary="Delete a record and its copies (IMP-89)")
def delete_record(
    record_id: uuid.UUID,
    ctx: OwnerDep,
    db: DbDep,
    settings: SettingsDep,
    tasks: BackgroundTasks,
) -> RecordDeletedOut:
    """Permanent. The record's row is cut out of its stored upload: the copy without it is
    written now, and the old file is removed after the commit (background tasks run once the
    response is sent, so after the transaction)."""
    out, files = service.delete_record(db, ctx, record_id, settings.upload_dir)
    forget(ctx.workspace_id)
    for path in files:
        tasks.add_task(remove_file, settings.upload_dir, path)
    return out


@router.get(
    "/imports/{import_id}/deletion-impact", summary="What removing an import changes (IMP-89)"
)
def import_impact(import_id: uuid.UUID, ctx: OwnerDep, db: DbDep) -> ImportImpactOut:
    return service.import_impact(db, ctx, import_id)


@router.delete(
    "/imports/{import_id}",
    status_code=status.HTTP_202_ACCEPTED,
    summary="API-19 Remove an import and its records",
)
def remove_import(
    import_id: uuid.UUID,
    data: RemoveImportIn,
    ctx: OwnerDep,
    db: DbDep,
    idempotency_key: Annotated[str | None, Header(max_length=64)] = None,
) -> JobRef:
    return service.request_import_removal(db, ctx, import_id, data, idempotency_key)
