"""Review queue (IMP-59, owner's brief of 5 Dec 2026): human labels kept apart from model output,
and the classifier's agreement with each model label, used to put the least certain first.

* ``human_labels``: one row per saved review, versioned per record (1, 2, ...). Rows are only
  ever inserted (no UPDATE or DELETE grant), so earlier versions stay as history; the newest
  version is the record's human label. A snapshot of the model's labels at review time is
  kept with it. Model output in ``record_classifications`` is never changed by a review.
* ``record_classifications.classifier_agreement``: the calibrated fast classifier's probability
  for the record's current category and sentiment (the smaller of the two); NULL when it was
  not measured (runs made before this migration).

Revision ID: 0010
Revises: 0009
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

APP_ROLES = "app_api, app_worker"
WORKSPACE = "nullif(current_setting('app.workspace_id', true), '')::uuid"
CATEGORIES = (
    "'bug_report', 'feature_request', 'usability_issue', 'performance_issue', 'praise',"
    " 'question', 'other'"
)


def upgrade() -> None:
    op.execute(
        "ALTER TABLE record_classifications ADD COLUMN IF NOT EXISTS classifier_agreement real"
    )
    op.execute(
        "ALTER TABLE record_classifications ADD CONSTRAINT"
        " ck_record_classifications_classifier_agreement"
        " CHECK (classifier_agreement BETWEEN 0 AND 1)"
    )
    op.execute(f"""
CREATE TABLE human_labels (
    id           uuid        NOT NULL DEFAULT gen_random_uuid(),
    workspace_id uuid        NOT NULL,
    created_at   timestamptz NOT NULL DEFAULT now(),
    record_id    uuid        NOT NULL,
    version      integer     NOT NULL,
    category     text        NOT NULL,
    sentiment    text        NOT NULL,
    is_issue     boolean     NOT NULL,
    is_request   boolean     NOT NULL,
    decision     text        NOT NULL,
    model_label  jsonb,
    created_by   uuid        NOT NULL,
    CONSTRAINT pk_human_labels PRIMARY KEY (id),
    CONSTRAINT uq_human_labels_workspace_id_id UNIQUE (workspace_id, id),
    CONSTRAINT uq_human_labels_record_version UNIQUE (workspace_id, record_id, version),
    CONSTRAINT fk_human_labels_workspace_id FOREIGN KEY (workspace_id)
        REFERENCES workspaces (id) ON DELETE CASCADE,
    CONSTRAINT fk_human_labels_record_id FOREIGN KEY (workspace_id, record_id)
        REFERENCES feedback_records (workspace_id, id),
    CONSTRAINT fk_human_labels_created_by FOREIGN KEY (created_by) REFERENCES users (id),
    CONSTRAINT ck_human_labels_version CHECK (version >= 1),
    CONSTRAINT ck_human_labels_category CHECK (category IN ({CATEGORIES})),
    CONSTRAINT ck_human_labels_sentiment
        CHECK (sentiment IN ('positive', 'neutral', 'negative', 'mixed')),
    CONSTRAINT ck_human_labels_decision CHECK (decision IN ('accepted', 'corrected'))
)""")
    for statement in (
        "REVOKE ALL ON TABLE human_labels FROM PUBLIC, app_api, app_worker",
        # Versioned history: a review adds a row; nothing edits or removes one.
        f"GRANT SELECT, INSERT ON TABLE human_labels TO {APP_ROLES}",
        "ALTER TABLE human_labels ENABLE ROW LEVEL SECURITY",
        "ALTER TABLE human_labels FORCE ROW LEVEL SECURITY",
        f"CREATE POLICY tenant_isolation ON human_labels USING (workspace_id = {WORKSPACE})"
        f" WITH CHECK (workspace_id = {WORKSPACE})",
    ):
        op.execute(statement)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS human_labels")
    op.execute(
        "ALTER TABLE record_classifications"
        " DROP CONSTRAINT IF EXISTS ck_record_classifications_classifier_agreement"
    )
    op.execute("ALTER TABLE record_classifications DROP COLUMN IF EXISTS classifier_agreement")
