"""The assistant's checked answer kept on its message (IMP-65, owner's decision 6 Dec 2026).

``chat_messages.answer`` (jsonb, assistant messages only) holds the answer exactly as it was
shown: the statements that passed the checks with their cited records and quotes, the
evidence cards, chart data taken from tool results, links, whether it was insufficient or
incomplete, how many statements were removed, and timings. PRDs keep their checked text the
same way (IMP-51). Tool calls stay in ``tool_call_records``.

Revision ID: 0014
Revises: 0013
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0014"
down_revision: str | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("ALTER TABLE chat_messages ADD COLUMN IF NOT EXISTS answer jsonb")
    op.execute(
        "ALTER TABLE chat_messages ADD CONSTRAINT ck_chat_messages_answer_role"
        " CHECK (answer IS NULL OR role = 'assistant')"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE chat_messages DROP CONSTRAINT IF EXISTS ck_chat_messages_answer_role")
    op.execute("ALTER TABLE chat_messages DROP COLUMN IF EXISTS answer")
