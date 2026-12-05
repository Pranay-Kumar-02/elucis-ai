"""Review order from the signal we trust (IMP-59, owner's decision of 5 Dec 2026).

* ``classifier_disagreement``: how strongly the calibrated classifier contradicts the row's
  label on issue or feature request (the larger of |P(issue) - label is issue| and
  |P(request) - label is a request|, from the classifier's category probabilities). Above 0.5
  the two disagree; those rows come first in the review queue.
* ``classifier_sentiment_agreement``: the classifier's probability for the row's sentiment,
  kept apart because that model has only seen generated text; it only feeds the
  "sentiment only" filter, never the order.

``classifier_agreement`` (0010) now holds the probability for the category alone.

Revision ID: 0011
Revises: 0010
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

COLUMNS = ("classifier_disagreement", "classifier_sentiment_agreement")


def upgrade() -> None:
    for column in COLUMNS:
        op.execute(f"ALTER TABLE record_classifications ADD COLUMN IF NOT EXISTS {column} real")
        op.execute(
            f"ALTER TABLE record_classifications ADD CONSTRAINT ck_record_classifications_{column}"
            f" CHECK ({column} BETWEEN 0 AND 1)"
        )


def downgrade() -> None:
    for column in COLUMNS:
        op.execute(
            "ALTER TABLE record_classifications"
            f" DROP CONSTRAINT IF EXISTS ck_record_classifications_{column}"
        )
        op.execute(f"ALTER TABLE record_classifications DROP COLUMN IF EXISTS {column}")
