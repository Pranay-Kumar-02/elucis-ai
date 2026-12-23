"""Worker process entry point (``elucis-worker`` / ``python -m elucis.workers.main``).

Job handlers are registered here as each module is implemented (``delete_workspace``,
``ingest``, ``analysis`` and ``generate_document`` so far; the others follow). Jobs without a
handler fail cleanly; the worker never invents work.
"""

from __future__ import annotations

import logging
import sys
from functools import partial

from elucis.core.config import Settings, get_settings
from elucis.core.logging import configure_logging
from elucis.db.engine import get_engine
from elucis.modules.analysis.orchestrator import run_analysis
from elucis.modules.documents.job import run_generate_document
from elucis.modules.imports.pipeline import run_ingest
from elucis.modules.roadmap.milestones import run_suggest_milestones
from elucis.workers.handlers.deletion import delete_import
from elucis.workers.handlers.workspaces import delete_workspace
from elucis.workers.maintenance import MAINTENANCE_INTERVAL_S, purge_expired
from elucis.workers.runtime import Handler, Worker

logger = logging.getLogger("elucis.worker")


def build_handlers(settings: Settings) -> dict[str, Handler]:
    return {
        "delete_workspace": partial(delete_workspace, upload_dir=settings.upload_dir),
        "delete_import": partial(delete_import, upload_dir=settings.upload_dir),
        "ingest": partial(run_ingest, settings=settings),
        "analysis": partial(run_analysis, settings=settings),
        "generate_document": partial(run_generate_document, settings=settings),
        "suggest_milestones": partial(run_suggest_milestones, settings=settings),
    }


def main() -> int:
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_format.value)
    worker = Worker(
        get_engine("worker", settings),
        build_handlers(settings),
        poll_interval_s=settings.worker_poll_interval_s,
        heartbeat_interval_s=settings.worker_heartbeat_interval_s,
        maintenance=partial(purge_expired, session_idle_minutes=settings.session_idle_minutes),
        maintenance_interval_s=MAINTENANCE_INTERVAL_S,
    )
    worker.install_signal_handlers()
    worker.run_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
