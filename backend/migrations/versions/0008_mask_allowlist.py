"""Never-masked names per workspace (F-14, owner decision 5 Dec 2026; IMP-53 in
FOUNDATION_NOTES): words such as the product's own name that PII masking must not replace
with [NAME]. Set by an Owner, at most 50.

Revision ID: 0008
Revises: 0007
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE workspaces ADD COLUMN IF NOT EXISTS mask_allowlist text[] NOT NULL"
        " DEFAULT '{}'::text[]"
    )
    op.execute(
        "ALTER TABLE workspaces ADD CONSTRAINT ck_workspaces_mask_allowlist_size"
        " CHECK (cardinality(mask_allowlist) <= 50)"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE workspaces DROP CONSTRAINT IF EXISTS ck_workspaces_mask_allowlist_size")
    op.execute("ALTER TABLE workspaces DROP COLUMN IF EXISTS mask_allowlist")
