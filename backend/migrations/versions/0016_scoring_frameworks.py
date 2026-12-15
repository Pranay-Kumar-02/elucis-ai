"""Configurable prioritisation frameworks per workspace (IMP-72, proposed for D07).

An Owner picks the framework that ranks the workspace's priorities: RICE (the default when no
configuration is stored), ICE, Value vs Effort, or Weighted scoring with adjustable weights.
``scoring_configs`` (0002, unused until now) keeps every choice as a new version; only the
latest is active (partial unique index, 0002).

* ``framework`` also accepts ``value_effort`` and ``weighted``.
* ``weights`` (jsonb) holds the Weighted scoring weights, and is set for that framework only.

The downgrade refuses, without deleting anything, while a stored configuration uses a
framework this revision added.

Revision ID: 0016
Revises: 0015
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0016"
down_revision: str | None = "0015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("ALTER TABLE scoring_configs DROP CONSTRAINT ck_scoring_configs_framework")
    op.execute(
        "ALTER TABLE scoring_configs ADD CONSTRAINT ck_scoring_configs_framework"
        " CHECK (framework IN ('rice', 'ice', 'value_effort', 'weighted'))"
    )
    op.execute("ALTER TABLE scoring_configs ADD COLUMN weights jsonb")
    op.execute(
        "ALTER TABLE scoring_configs ADD CONSTRAINT ck_scoring_configs_weights"
        " CHECK ((framework = 'weighted') = (weights IS NOT NULL))"
    )


def downgrade() -> None:
    # Row-level security is forced on the table, so the owner's check would see no rows
    # without a workspace setting (F-19). Lifting it inside this transaction lets the check
    # see every workspace; a refusal rolls the whole downgrade back, so it is restored
    # either way.
    op.execute("ALTER TABLE scoring_configs NO FORCE ROW LEVEL SECURITY")
    op.execute("""
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM scoring_configs WHERE framework NOT IN ('rice', 'ice')) THEN
        RAISE EXCEPTION 'scoring_configs uses a framework added in 0016; switch it back first';
    END IF;
END $$""")
    op.execute("ALTER TABLE scoring_configs FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE scoring_configs DROP CONSTRAINT IF EXISTS ck_scoring_configs_weights")
    op.execute("ALTER TABLE scoring_configs DROP COLUMN IF EXISTS weights")
    op.execute("ALTER TABLE scoring_configs DROP CONSTRAINT ck_scoring_configs_framework")
    op.execute(
        "ALTER TABLE scoring_configs ADD CONSTRAINT ck_scoring_configs_framework"
        " CHECK (framework IN ('rice', 'ice'))"
    )
