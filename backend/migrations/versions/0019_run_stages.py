"""Stage timeline of an analysis run (IMP-80, proposed for D07).

* ``analysis_runs.stages``: one entry per pipeline stage (``screen``, ``embed``, ``classify``,
  ``cluster``, ``stats``, ``name``, ``requests``, ``activate``) with its status, first start,
  finish, attempt and the counts measured from the database when it finished. Written by the
  worker as each stage starts, finishes or fails, so a resumed run keeps its earlier stages.

The table already has row-level security; the new column falls under it. The downgrade drops
the column: it holds timings only, nothing a result depends on.

Revision ID: 0019
Revises: 0018
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0019"
down_revision: str | None = "0018"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("ALTER TABLE analysis_runs ADD COLUMN stages jsonb NOT NULL DEFAULT '{}'::jsonb")


def downgrade() -> None:
    op.execute("ALTER TABLE analysis_runs DROP COLUMN stages")
