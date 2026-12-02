"""JSON Lines uploads: allow ``detected_format = 'jsonl'`` on stored files (IMP-47, proposed).

The file adapter reads ``.jsonl`` and ``.ndjson`` (one JSON object per line) and records the
format on the stored file like CSV, JSON and TXT. D07 lists those three; this widens the
check constraint by one value and changes nothing else.

Revision ID: 0007
Revises: 0006
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NAME = "ck_source_files_detected_format"


def upgrade() -> None:
    op.execute(f"ALTER TABLE source_files DROP CONSTRAINT IF EXISTS {NAME}")
    op.execute(
        f"ALTER TABLE source_files ADD CONSTRAINT {NAME}"
        " CHECK (detected_format IN ('csv', 'json', 'jsonl', 'txt'))"
    )


def downgrade() -> None:
    # Refuses to run while JSON Lines files are stored, rather than deleting them.
    op.execute(f"ALTER TABLE source_files DROP CONSTRAINT IF EXISTS {NAME}")
    op.execute(
        f"ALTER TABLE source_files ADD CONSTRAINT {NAME}"
        " CHECK (detected_format IN ('csv', 'json', 'txt'))"
    )
