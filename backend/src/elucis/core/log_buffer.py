"""Recent structured log lines kept in memory for the Owner's observability page (IMP-85).

A bounded ring buffer (``MAX_ENTRIES``) attached to the root logger next to the console or JSON
handler, after the same context and redaction filters. It holds this API process's lines since
it started; the worker is a separate process, so its failures are read from the jobs table
instead. Only lines tagged with a workspace (``workspace_id``, set once a request passed the
workspace check) can be read back, and only by that workspace's Owners.

Kept per line: time, level, logger, message, request and job IDs, and the extras the code passed
(already redacted). An exception keeps only its type: exception messages can quote stored values.
"""

from __future__ import annotations

import logging
import threading
from collections import deque
from datetime import UTC, datetime
from typing import Any

MAX_ENTRIES = 5000
_RESERVED = set(logging.LogRecord("", 0, "", 0, "", None, None).__dict__) | {
    "message",
    "asctime",
    "color_message",
    "request_id",
    "job_id",
    "workspace_id",
}
_LEVELS = {"debug": logging.DEBUG, "info": logging.INFO, "warning": logging.WARNING}


def _plain(value: Any) -> Any:
    if value is None or isinstance(value, bool | int | float):
        return value
    return str(value)[:300]


class RecentLogs(logging.Handler):
    def __init__(self, capacity: int = MAX_ENTRIES) -> None:
        super().__init__(level=logging.INFO)
        self._lines: deque[dict[str, Any]] = deque(maxlen=capacity)
        self._lock = threading.Lock()
        self.started_at = datetime.now(UTC)

    @property
    def capacity(self) -> int:
        return self._lines.maxlen or 0

    def emit(self, record: logging.LogRecord) -> None:
        try:
            workspace = getattr(record, "workspace_id", None)
            if not workspace:
                return  # nobody may read a line that belongs to no workspace
            extras = {
                k: _plain(v)
                for k, v in record.__dict__.items()
                if k not in _RESERVED and not k.startswith("_")
            }
            if record.exc_info and record.exc_info[0] is not None:
                extras["exception"] = record.exc_info[0].__name__
            line = {
                "ts": datetime.fromtimestamp(record.created, UTC),
                "level": record.levelname.lower(),
                "levelno": record.levelno,
                "logger": record.name,
                "message": record.getMessage()[:500],
                "request_id": getattr(record, "request_id", None),
                "job_id": getattr(record, "job_id", None),
                "workspace_id": str(workspace),
                "fields": extras,
            }
            with self._lock:
                self._lines.append(line)
        except Exception:  # a log handler must never break the request
            self.handleError(record)

    def read(
        self,
        workspace_id: str,
        *,
        min_level: str = "info",
        request_id: str | None = None,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        """Newest first, this workspace's lines only."""
        floor = _LEVELS.get(min_level, logging.INFO)
        with self._lock:
            lines = list(self._lines)
        found: list[dict[str, Any]] = []
        for line in reversed(lines):
            if line["workspace_id"] != workspace_id or line["levelno"] < floor:
                continue
            if request_id and line["request_id"] != request_id:
                continue
            found.append(line)
            if len(found) >= limit:
                break
        return found

    def clear(self) -> None:
        with self._lock:
            self._lines.clear()


recent_logs = RecentLogs()
