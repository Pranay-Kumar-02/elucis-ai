"""Exact vector search within a workspace; drop the HNSW index (IMP-63, owner's decision 6 Dec 2026).

Every vector query is scoped to one workspace by row-level security, and most also to one
theme or request group. The shared HNSW index could still be chosen for them, and an
approximate graph can miss rows: vectors pointing away from every other workspace's data
were unreachable from the graph's entry point (F-17), so a search returned none of them.
Without the index, PostgreSQL scans the workspace's rows through the primary key
(``workspace_id`` first) and sorts by exact distance, so no row can be missed. Measured
times are in docs/evaluation/PERFORMANCE.md.

Revision ID: 0013
Revises: 0012
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CURRENT_EMBEDDING_MODEL = "qwen3-embedding:0.6b"  # as in 0002


def upgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_record_embeddings_embedding_hnsw")


def downgrade() -> None:
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_record_embeddings_embedding_hnsw ON record_embeddings"
        f" USING hnsw (embedding vector_cosine_ops) WHERE model_id = '{CURRENT_EMBEDDING_MODEL}'"
    )
