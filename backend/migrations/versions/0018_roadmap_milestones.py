"""Milestone suggestions on a roadmap (IMP-75, proposed for D07).

* ``roadmap_milestones``: suggested releases on one roadmap. The grouping is computed (items
  in one lane that share records, a dependency or a linked metric, then the rest in rank
  order); CP-11 writes the title, goal and rationale with citations. An Editor accepts, edits
  or dismisses each one; a new suggestion run marks the open ones ``superseded``.
* ``jobs.job_type`` also accepts ``suggest_milestones``.

The downgrade refuses, without deleting anything, while a stored milestone or a
``suggest_milestones`` job exists.

Revision ID: 0018
Revises: 0017
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0018"
down_revision: str | None = "0017"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

APP_ROLES = "app_api, app_worker"
WORKSPACE = "nullif(current_setting('app.workspace_id', true), '')::uuid"
JOB_TYPES = (
    "'ingest', 'analysis', 'generate_document', 'suggest_inputs', 'source_sync', 'reembed',"
    " 'reprocess', 'jira_batch', 'delete_import', 'delete_workspace', 'evaluation'"
)


def upgrade() -> None:
    op.execute("ALTER TABLE jobs DROP CONSTRAINT ck_jobs_job_type")
    op.execute(
        "ALTER TABLE jobs ADD CONSTRAINT ck_jobs_job_type"
        f" CHECK (job_type IN ({JOB_TYPES}, 'suggest_milestones'))"
    )
    op.execute("""
CREATE TABLE roadmap_milestones (
    id              uuid        NOT NULL DEFAULT gen_random_uuid(),
    workspace_id    uuid        NOT NULL,
    created_at      timestamptz NOT NULL DEFAULT now(),
    roadmap_id      uuid        NOT NULL,
    job_id          uuid,
    position        integer     NOT NULL,
    lane            text        NOT NULL,
    status          text        NOT NULL DEFAULT 'suggested',
    item_ids        uuid[]      NOT NULL,
    title           text        NOT NULL,
    content         jsonb       NOT NULL,
    evidence_pack   jsonb       NOT NULL,
    prompt_versions jsonb       NOT NULL,
    model           text,
    edited          boolean     NOT NULL DEFAULT false,
    updated_at      timestamptz NOT NULL DEFAULT now(),
    decided_by      uuid,
    decided_at      timestamptz,
    CONSTRAINT pk_roadmap_milestones PRIMARY KEY (id),
    CONSTRAINT uq_roadmap_milestones_workspace_id_id UNIQUE (workspace_id, id),
    CONSTRAINT fk_roadmap_milestones_workspace_id FOREIGN KEY (workspace_id)
        REFERENCES workspaces (id) ON DELETE CASCADE,
    CONSTRAINT fk_roadmap_milestones_roadmap_id FOREIGN KEY (workspace_id, roadmap_id)
        REFERENCES roadmaps (workspace_id, id) ON DELETE CASCADE,
    CONSTRAINT fk_roadmap_milestones_job_id FOREIGN KEY (workspace_id, job_id)
        REFERENCES jobs (workspace_id, id),
    CONSTRAINT fk_roadmap_milestones_decided_by FOREIGN KEY (decided_by) REFERENCES users (id),
    CONSTRAINT ck_roadmap_milestones_lane CHECK (lane IN ('now', 'next', 'later')),
    CONSTRAINT ck_roadmap_milestones_status
        CHECK (status IN ('suggested', 'accepted', 'dismissed', 'superseded')),
    CONSTRAINT ck_roadmap_milestones_item_ids CHECK (cardinality(item_ids) >= 1)
)""")
    for statement in (
        "CREATE INDEX ix_roadmap_milestones_roadmap"
        " ON roadmap_milestones (workspace_id, roadmap_id, status)",
        "REVOKE ALL ON TABLE roadmap_milestones FROM PUBLIC, app_api, app_worker",
        f"GRANT SELECT, INSERT, UPDATE ON TABLE roadmap_milestones TO {APP_ROLES}",
        "ALTER TABLE roadmap_milestones ENABLE ROW LEVEL SECURITY",
        "ALTER TABLE roadmap_milestones FORCE ROW LEVEL SECURITY",
        f"CREATE POLICY tenant_isolation ON roadmap_milestones USING (workspace_id = {WORKSPACE})"
        f" WITH CHECK (workspace_id = {WORKSPACE})",
    ):
        op.execute(statement)


def downgrade() -> None:
    # Row-level security is forced on both tables, so the owner's check would see no rows
    # without a workspace setting. Lifting it inside this transaction lets the check see
    # every workspace; a refusal rolls the whole downgrade back, so it is restored either way.
    op.execute("ALTER TABLE roadmap_milestones NO FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE jobs NO FORCE ROW LEVEL SECURITY")
    op.execute("""
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM roadmap_milestones)
       OR EXISTS (SELECT 1 FROM jobs WHERE job_type = 'suggest_milestones') THEN
        RAISE EXCEPTION 'milestones or suggest_milestones jobs exist; remove them first';
    END IF;
END $$""")
    op.execute("ALTER TABLE jobs FORCE ROW LEVEL SECURITY")
    op.execute("DROP TABLE roadmap_milestones")
    op.execute("ALTER TABLE jobs DROP CONSTRAINT ck_jobs_job_type")
    op.execute(
        f"ALTER TABLE jobs ADD CONSTRAINT ck_jobs_job_type CHECK (job_type IN ({JOB_TYPES}))"
    )
