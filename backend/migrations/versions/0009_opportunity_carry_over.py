"""Carry-over between analysis runs (IMP-54, owner decision 5 Dec 2026): where an opportunity
was carried from, into which run, and how many records the two groups shared (Jaccard).

No foreign keys: ``carried_from_id`` names a theme or a request group of an earlier run,
kept as a plain record of lineage.

Revision ID: 0009
Revises: 0008
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE opportunities"
        " ADD COLUMN IF NOT EXISTS carried_from_id uuid,"
        " ADD COLUMN IF NOT EXISTS carried_into_run_id uuid,"
        " ADD COLUMN IF NOT EXISTS carry_overlap real"
    )
    op.execute(
        "ALTER TABLE opportunities ADD CONSTRAINT ck_opportunities_carry_overlap"
        " CHECK (carry_overlap IS NULL OR carry_overlap BETWEEN 0 AND 1)"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE opportunities DROP CONSTRAINT IF EXISTS ck_opportunities_carry_overlap")
    op.execute(
        "ALTER TABLE opportunities DROP COLUMN IF EXISTS carry_overlap,"
        " DROP COLUMN IF EXISTS carried_into_run_id, DROP COLUMN IF EXISTS carried_from_id"
    )
