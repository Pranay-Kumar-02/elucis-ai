"""Remove the labelling-sheet import from human labels (IMP-60 withdrawn, owner's decision
7 Dec 2026).

Undoes 0012: ``human_labels`` goes back to the 0011 shape, where every label is saved on the
Review page and has every field. The columns ``source``, ``sheet_id``, ``theme_group`` and
``request_group`` and their checks are dropped, and the label columns are NOT NULL again.
The unused double-labelling columns of ``evaluation_items`` (``labeller_a``, ``labeller_b``,
``adjudicated``, from 0002; no code ever wrote them) are dropped too.

Sheet rows cannot fit that table, so the upgrade refuses, without deleting anything, when any
are stored (export them from the Review page first), or when any ``evaluation_items`` row has
a value in the labeller columns. The table stays insert-only and under
forced RLS (0010).

Revision ID: 0015
Revises: 0014
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0015"
down_revision: str | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

LABEL_COLUMNS = ("category", "sentiment", "is_issue", "is_request", "decision")
SHEET_COLUMNS = ("source", "sheet_id", "theme_group", "request_group")
EVALUATION_COLUMNS = ("labeller_a", "labeller_b", "adjudicated")
# The 0012 checks, so the downgrade can restore them exactly.
CHECKS = {
    "source": "source IN ('review', 'labelling_sheet')",
    "sheet_id": "(source = 'review' AND sheet_id IS NULL)"
    " OR (source = 'labelling_sheet' AND sheet_id ~ '^sheet-[0-9]{1,3}$')",
    "complete_review": "source <> 'review' OR (category IS NOT NULL AND sentiment IS NOT NULL"
    " AND is_issue IS NOT NULL AND is_request IS NOT NULL AND decision IS NOT NULL)",
    "sheet_has_label": "source <> 'labelling_sheet'"
    " OR num_nonnulls(category, is_issue, is_request, theme_group, request_group) > 0",
    "theme_group": "char_length(theme_group) BETWEEN 1 AND 80",
    "request_group": "char_length(request_group) BETWEEN 1 AND 80",
}


def upgrade() -> None:
    op.execute("""
DO $$ BEGIN
    IF EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = current_schema() AND table_name = 'human_labels'
          AND column_name = 'source'
    ) AND EXISTS (SELECT 1 FROM human_labels WHERE source <> 'review') THEN
        RAISE EXCEPTION 'human_labels holds labelling-sheet rows; export them first';
    END IF;
    IF EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = current_schema() AND table_name = 'evaluation_items'
          AND column_name = 'labeller_a'
    ) AND EXISTS (
        SELECT 1 FROM evaluation_items
        WHERE labeller_a IS NOT NULL OR labeller_b IS NOT NULL OR adjudicated
    ) THEN
        RAISE EXCEPTION 'evaluation_items holds labeller values; export them first';
    END IF;
END $$""")
    for name in CHECKS:
        op.execute(f"ALTER TABLE human_labels DROP CONSTRAINT IF EXISTS ck_human_labels_{name}")
    for column in LABEL_COLUMNS:
        op.execute(f"ALTER TABLE human_labels ALTER COLUMN {column} SET NOT NULL")
    for column in SHEET_COLUMNS:
        op.execute(f"ALTER TABLE human_labels DROP COLUMN IF EXISTS {column}")
    for column in EVALUATION_COLUMNS:
        op.execute(f"ALTER TABLE evaluation_items DROP COLUMN IF EXISTS {column}")


def downgrade() -> None:
    op.execute("ALTER TABLE evaluation_items ADD COLUMN labeller_a jsonb")
    op.execute("ALTER TABLE evaluation_items ADD COLUMN labeller_b jsonb")
    op.execute("ALTER TABLE evaluation_items ADD COLUMN adjudicated boolean NOT NULL DEFAULT false")
    op.execute("ALTER TABLE human_labels ADD COLUMN source text NOT NULL DEFAULT 'review'")
    for column in ("sheet_id", "theme_group", "request_group"):
        op.execute(f"ALTER TABLE human_labels ADD COLUMN {column} text")
    for column in LABEL_COLUMNS:
        op.execute(f"ALTER TABLE human_labels ALTER COLUMN {column} DROP NOT NULL")
    for name, condition in CHECKS.items():
        op.execute(
            f"ALTER TABLE human_labels ADD CONSTRAINT ck_human_labels_{name} CHECK ({condition})"
        )
