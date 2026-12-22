"""The configuration snapshot stored with every run (D07 ``analysis_runs.config``, DR-34)."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from elucis.ai.prompts import CP02, CP04
from elucis.core.config import Settings
from elucis.db.models._common import CURRENT_EMBEDDING_MODEL, EMBEDDING_DIMENSION

EMBED_BATCH_SIZE = 64  # D03 SVC-08 (tuned in EXP-04)
EMBED_RETRIES = 2  # DR-38


def run_config(settings: Settings, *, backup: bool = False) -> dict[str, Any]:
    return {
        "embedding_model": CURRENT_EMBEDDING_MODEL,
        "embedding_dimension": EMBEDDING_DIMENSION,
        "embed_batch_size": EMBED_BATCH_SIZE,
        "chat_model": settings.ollama_chat_model,
        # IMP-44 (proposed): cluster within CP-02 segments and name themes by their majority.
        "theme_segmentation": settings.theme_segmentation,
        # IMP-49 (proposed): model calls in flight at once.
        "analysis_concurrency": settings.analysis_concurrency,
        # IMP-55: the fast classifier's version and threshold, or None when off.
        "fast_classifier": _fast_classifier() if settings.fast_classifier else None,
        # Optional backup for chat calls (IMP-38), as it was when the run started.
        "fallback": f"gemini:{settings.gemini_model}"
        if backup and settings.gemini_configured
        else None,
    }


def _fast_classifier() -> dict[str, Any]:
    from elucis.modules.analysis.fast_classifier import shipped  # noqa: PLC0415 - numpy load

    fast = shipped()
    return {"version": fast.version, "threshold": fast.threshold}


def labels_key(config: dict[str, Any]) -> str:
    """What a CP-02 label and a CP-04 ask depend on besides the record's text (IMP-86): the
    embedding and chat models, the fast classifier, the backup and the prompt versions. A run
    may reuse an earlier run's labels and asks only when this key is the same."""
    parts = {k: config.get(k) for k in ("embedding_model", "chat_model", "fast_classifier")}
    parts["fallback"] = config.get("fallback")
    parts["prompts"] = {CP02.call_id: CP02.version, CP04.call_id: CP04.version}
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()[:16]


def config_hash(config: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()
