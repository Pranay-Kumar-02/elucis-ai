"""Worker health from job heartbeats (D09 API-87, IMP-41, proposed for D07).

``GET /health`` runs as ``app_api``, which sees jobs only inside a bound workspace (RLS).
Rather than give the API a cross-workspace read of ``jobs``, this adds one
``SECURITY DEFINER`` function that returns three counts and never a row: how many running
jobs have a fresh heartbeat, how many have a stale one, and how many runnable jobs have
waited too long. Only ``app_api`` may call it.

The function runs as its owner, the migration role, which gets a read-only policy on
``jobs`` for this purpose (it owns the table, so this adds no real privilege). Table names
are schema-qualified and ``search_path`` is pinned, so a caller cannot redirect it.

Revision ID: 0005
Revises: 0004
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op
from sqlalchemy import text

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FUNCTION = "worker_health(double precision, double precision)"


def upgrade() -> None:
    schema = op.get_bind().execute(text("SELECT current_schema()")).scalar_one()
    jobs = f'"{schema}".jobs'
    op.execute(
        "DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = current_schema()"
        " AND tablename = 'jobs' AND policyname = 'owner_health_read') THEN"
        " CREATE POLICY owner_health_read ON jobs FOR SELECT TO CURRENT_USER USING (true);"
        " END IF; END $$"
    )
    op.execute(
        f"""
        CREATE OR REPLACE FUNCTION worker_health(stale_after_s double precision,
                                                 wait_after_s double precision)
        RETURNS TABLE (running_fresh integer, running_stale integer, waiting_overdue integer)
        LANGUAGE sql STABLE SECURITY DEFINER
        SET search_path = "{schema}", pg_temp
        AS $fn$
            SELECT
                count(*) FILTER (WHERE status = 'running'
                    AND heartbeat_at >= now() - make_interval(secs => stale_after_s))::integer,
                count(*) FILTER (WHERE status = 'running'
                    AND (heartbeat_at IS NULL
                         OR heartbeat_at < now() - make_interval(secs => stale_after_s)))::integer,
                count(*) FILTER (WHERE status IN ('queued', 'retry_wait')
                    AND run_after < now() - make_interval(secs => wait_after_s))::integer
            FROM {jobs}
        $fn$
        """
    )
    op.execute(f"REVOKE ALL ON FUNCTION {FUNCTION} FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION {FUNCTION} TO app_api")


def downgrade() -> None:
    op.execute(f"DROP FUNCTION IF EXISTS {FUNCTION}")
    op.execute("DROP POLICY IF EXISTS owner_health_read ON jobs")
