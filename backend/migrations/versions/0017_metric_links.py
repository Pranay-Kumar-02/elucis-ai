"""Metric links by dimension and the optional usage reach (IMP-74, proposed for D07).

* ``theme_metric_links.dimension`` (text, default ''): a link names the metric and the
  dimension it is about (for example active_users for the Export area). '' means the rows
  without a dimension. One link per subject, metric and dimension (two partial unique
  indexes, one per subject kind).
* ``scoring_configs.usage_reach_metric_id``: the metric whose linked values count users for
  Reach, or NULL (the default) to count records as before. Tenant FK to
  ``metric_definitions``.

The downgrade refuses, without deleting anything, while a link has a dimension or a
configuration uses usage reach.

Revision ID: 0017
Revises: 0016
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0017"
down_revision: str | None = "0016"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("ALTER TABLE theme_metric_links ADD COLUMN dimension text NOT NULL DEFAULT ''")
    op.execute(
        "CREATE UNIQUE INDEX uq_theme_metric_links_theme ON theme_metric_links"
        " (workspace_id, theme_id, metric_id, dimension) WHERE theme_id IS NOT NULL"
    )
    op.execute(
        "CREATE UNIQUE INDEX uq_theme_metric_links_request ON theme_metric_links"
        " (workspace_id, request_id, metric_id, dimension) WHERE request_id IS NOT NULL"
    )
    op.execute("ALTER TABLE scoring_configs ADD COLUMN usage_reach_metric_id uuid")
    op.execute(
        "ALTER TABLE scoring_configs ADD CONSTRAINT fk_scoring_configs_usage_reach_metric_id"
        " FOREIGN KEY (workspace_id, usage_reach_metric_id)"
        " REFERENCES metric_definitions (workspace_id, id)"
    )


def downgrade() -> None:
    # Row-level security is forced on both tables, so the owner's check would see no rows
    # without a workspace setting (F-19). Lifting it inside this transaction lets the check
    # see every workspace; a refusal rolls the whole downgrade back, so it is restored
    # either way.
    op.execute("ALTER TABLE theme_metric_links NO FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE scoring_configs NO FORCE ROW LEVEL SECURITY")
    op.execute("""
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM theme_metric_links WHERE dimension <> '')
       OR EXISTS (SELECT 1 FROM scoring_configs WHERE usage_reach_metric_id IS NOT NULL) THEN
        RAISE EXCEPTION 'metric links use dimensions or usage reach (0017); remove them first';
    END IF;
END $$""")
    op.execute("ALTER TABLE theme_metric_links FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE scoring_configs FORCE ROW LEVEL SECURITY")
    op.execute(
        "ALTER TABLE scoring_configs"
        " DROP CONSTRAINT IF EXISTS fk_scoring_configs_usage_reach_metric_id"
    )
    op.execute("ALTER TABLE scoring_configs DROP COLUMN IF EXISTS usage_reach_metric_id")
    op.execute("DROP INDEX IF EXISTS uq_theme_metric_links_request")
    op.execute("DROP INDEX IF EXISTS uq_theme_metric_links_theme")
    op.execute("ALTER TABLE theme_metric_links DROP COLUMN IF EXISTS dimension")
