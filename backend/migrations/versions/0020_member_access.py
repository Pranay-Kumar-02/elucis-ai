"""Members: deactivation and invitations (IMP-84, proposed for D07).

* ``workspace_memberships.deactivated_at`` and ``deactivated_by``: a deactivated member keeps
  the row (role, history) but has no access until an Owner reactivates them. Like the rest of
  the table, it is read only by the identity service (D07 §5).
* ``workspace_invitations``: an Owner's invitation for an email that has no account yet. Only
  the SHA-256 of the link's token is stored; the link is single-use, expires, and can be
  revoked. A global identity table like ``workspace_memberships``: the invitee is not a member
  of the workspace when the link is opened, so there is no workspace setting to check against.
  The API role may read, insert and update rows; nothing deletes them except the workspace's
  own deletion (cascade).

The downgrade refuses while a member is deactivated: dropping the column would give that
person their access back.

Revision ID: 0020
Revises: 0019
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0020"
down_revision: str | None = "0019"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

APP_ROLES = "app_api, app_worker"


def upgrade() -> None:
    op.execute("""
ALTER TABLE workspace_memberships
    ADD COLUMN deactivated_at timestamptz,
    ADD COLUMN deactivated_by uuid,
    ADD CONSTRAINT fk_workspace_memberships_deactivated_by FOREIGN KEY (deactivated_by)
        REFERENCES users (id)
""")
    op.execute("""
CREATE TABLE workspace_invitations (
    id            uuid        NOT NULL DEFAULT gen_random_uuid(),
    workspace_id  uuid        NOT NULL,
    email_lower   text        NOT NULL,
    role          text        NOT NULL,
    token_hash    bytea       NOT NULL,
    created_by    uuid,
    created_at    timestamptz NOT NULL DEFAULT now(),
    expires_at    timestamptz NOT NULL,
    accepted_at   timestamptz,
    accepted_by   uuid,
    revoked_at    timestamptz,
    CONSTRAINT pk_workspace_invitations PRIMARY KEY (id),
    CONSTRAINT uq_workspace_invitations_token_hash UNIQUE (token_hash),
    CONSTRAINT ck_workspace_invitations_role CHECK (role IN ('owner', 'editor', 'viewer')),
    CONSTRAINT ck_workspace_invitations_email_lower CHECK (email_lower = lower(email_lower)),
    CONSTRAINT ck_workspace_invitations_one_outcome
        CHECK (accepted_at IS NULL OR revoked_at IS NULL),
    CONSTRAINT fk_workspace_invitations_workspace_id FOREIGN KEY (workspace_id)
        REFERENCES workspaces (id) ON DELETE CASCADE,
    CONSTRAINT fk_workspace_invitations_created_by FOREIGN KEY (created_by) REFERENCES users (id),
    CONSTRAINT fk_workspace_invitations_accepted_by FOREIGN KEY (accepted_by)
        REFERENCES users (id)
)""")
    op.execute(
        "CREATE UNIQUE INDEX ux_workspace_invitations_open ON workspace_invitations"
        " (workspace_id, email_lower) WHERE accepted_at IS NULL AND revoked_at IS NULL"
    )
    op.execute(f"REVOKE ALL ON TABLE workspace_invitations FROM PUBLIC, {APP_ROLES}")
    op.execute("GRANT SELECT, INSERT, UPDATE ON TABLE workspace_invitations TO app_api")


def downgrade() -> None:
    op.execute("""
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM workspace_memberships WHERE deactivated_at IS NOT NULL) THEN
        RAISE EXCEPTION 'deactivated members exist; reactivate or remove them first';
    END IF;
END $$""")
    op.execute("DROP TABLE workspace_invitations")
    op.execute(
        "ALTER TABLE workspace_memberships DROP CONSTRAINT fk_workspace_memberships_deactivated_by,"
        " DROP COLUMN deactivated_by, DROP COLUMN deactivated_at"
    )
