"""Deleting feedback deletes its human labels (IMP-89, proposed for D07).

* ``human_labels.record_id`` now cascades: an Owner who deletes a record (or an import) also
  deletes the review labels of it. The application roles still hold only SELECT and INSERT on
  ``human_labels`` (labels are never edited); the cascade runs as the table owner.

No other table changes: every other row that refers to a record is deleted or cleared by the
application in the same transaction, under row-level security.

The downgrade restores the plain foreign key. It deletes nothing.

Revision ID: 0021
Revises: 0020
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0021"
down_revision: str | None = "0020"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FK = "fk_human_labels_record_id"
TARGET = "FOREIGN KEY (workspace_id, record_id) REFERENCES feedback_records (workspace_id, id)"


def upgrade() -> None:
    op.execute(f"ALTER TABLE human_labels DROP CONSTRAINT {FK}")
    op.execute(f"ALTER TABLE human_labels ADD CONSTRAINT {FK} {TARGET} ON DELETE CASCADE")


def downgrade() -> None:
    op.execute(f"ALTER TABLE human_labels DROP CONSTRAINT {FK}")
    op.execute(f"ALTER TABLE human_labels ADD CONSTRAINT {FK} {TARGET}")
