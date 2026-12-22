"""``delete_import`` (API-19, IMP-89): an import's records in batches, then the import."""

from __future__ import annotations

import logging
import uuid
from pathlib import Path

from elucis.core.errors import ConflictError
from elucis.modules.deletion import service
from elucis.modules.imports.storage import remove_file
from elucis.workers.runtime import JobContext

logger = logging.getLogger(__name__)


class AnalysisRunningError(RuntimeError):
    """Retried later: records are not deleted under a running analysis."""


def delete_import(ctx: JobContext, upload_dir: Path | None = None) -> str:
    ws = ctx.job.workspace_id
    if "import_id" not in ctx.job.payload:  # finished before; the ID was dropped on completion
        return "succeeded"
    import_id = uuid.UUID(str(ctx.job.payload["import_id"]))
    requested_by = uuid.UUID(str(ctx.job.payload["requested_by"]))
    removed = int((ctx.job.cursor or {}).get("removed", 0))
    while True:  # one transaction per batch; a retry continues with what is left
        with ctx.step() as (db, queue):
            try:
                service.refuse_while_busy(db, ws)
            except ConflictError as exc:
                raise AnalysisRunningError("an analysis is running") from exc
            batch = service.remove_import_step(db, ws, import_id)
            removed += batch.records
            queue.checkpoint(ctx.job, {"removed": removed}, {"removed": removed})
        if upload_dir is not None:  # after the commit
            for path in batch.files:
                remove_file(upload_dir, path)
        if batch.records == 0:
            break
    with ctx.step() as (db, _queue):
        stored = service.finish_import_removal(db, ws, import_id, requested_by, removed)
    if stored is not None and upload_dir is not None:  # after the commit
        remove_file(upload_dir, stored)
    logger.info("import removed", extra={"import_id": str(import_id), "records": removed})
    return "succeeded"
