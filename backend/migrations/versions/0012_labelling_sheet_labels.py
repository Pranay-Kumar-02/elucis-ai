"""Labelling sheets imported as human labels (IMP-60, owner's brief of 5 Dec 2026).

A sheet row is a person's label like one saved on the Review page, but it may carry only some
fields (the team sheets hold theme and request groups only, and no sheet has a sentiment):

* ``category``, ``sentiment``, ``is_issue``, ``is_request`` and ``decision`` may be NULL, but
  only on sheet rows: a review row must still be complete.
* ``source``: ``review`` (the Review page) or ``labelling_sheet``.
* ``sheet_id``: the sheet's ID (``sheet-1``, ``sheet-2``, ...), never a person's name; set on
  sheet rows only.
* ``theme_group`` and ``request_group``: the labeller's group names (LABELLING_GUIDE.md).

The table stays insert-only and under forced RLS (0010).

Revision ID: 0012
Revises: 0011
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

LABEL_COLUMNS = ("category", "sentiment", "is_issue", "is_request", "decision")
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
    op.execute("ALTER TABLE human_labels ADD COLUMN source text NOT NULL DEFAULT 'review'")
    for column in ("sheet_id", "theme_group", "request_group"):
        op.execute(f"ALTER TABLE human_labels ADD COLUMN {column} text")
    for column in LABEL_COLUMNS:
        op.execute(f"ALTER TABLE human_labels ALTER COLUMN {column} DROP NOT NULL")
    for name, condition in CHECKS.items():
        op.execute(
            f"ALTER TABLE human_labels ADD CONSTRAINT ck_human_labels_{name} CHECK ({condition})"
        )


def downgrade() -> None:
    # Refuse rather than delete people's labels: sheet rows cannot fit the 0011 table.
    op.execute("""
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM human_labels WHERE source <> 'review') THEN
        RAISE EXCEPTION 'human_labels holds labelling-sheet rows; export them first';
    END IF;
END $$""")
    for name in CHECKS:
        op.execute(f"ALTER TABLE human_labels DROP CONSTRAINT IF EXISTS ck_human_labels_{name}")
    for column in LABEL_COLUMNS:
        op.execute(f"ALTER TABLE human_labels ALTER COLUMN {column} SET NOT NULL")
    for column in ("request_group", "theme_group", "sheet_id", "source"):
        op.execute(f"ALTER TABLE human_labels DROP COLUMN IF EXISTS {column}")
