"""Cited phrases: the exact words CP-03 relied on in each cited record (IMP-46, proposed).

CP-03 1.1.0 returns, for every cited record, the phrase that shows the theme. The job keeps a
phrase only when it is an exact substring of that record's masked text, and the Insights page
highlights it in the quote. Stored next to ``cited_record_ids`` (migration 0003), per run, as
a map from record ID to phrase; runs before 0006 simply have no phrases.

Revision ID: 0006
Revises: 0005
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE theme_run_stats"
        " ADD COLUMN IF NOT EXISTS cited_phrases jsonb NOT NULL DEFAULT '{}'::jsonb"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE theme_run_stats DROP COLUMN IF EXISTS cited_phrases")
