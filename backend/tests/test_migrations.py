"""Alembic migrations on the test database (marker ``db``).

Every test works in its own throwaway schema, so real migration state is never touched.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Iterator

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, Engine, create_engine, text
from sqlalchemy.pool import NullPool

from elucis.core.config import BACKEND_ROOT, REPO_ROOT, get_settings
from elucis.db.engine import normalise_url
from tests.conftest import schema_url, upgrade_schema

pytestmark = pytest.mark.db

D07 = REPO_ROOT / "docs" / "design" / "07_DATABASE_SCHEMA.md"


def d07_table_names() -> set[str]:
    """Table names as written in the D07 data dictionary (bold headings such as **users**)."""
    return set(re.findall(r"^\*\*([a-z_]+)\*\*", D07.read_text(encoding="utf-8"), re.MULTILINE))


@pytest.fixture
def scratch_schema(database_url: str) -> Iterator[tuple[str, Engine]]:
    schema = f"mig_{uuid.uuid4().hex[:12]}"
    engine = create_engine(normalise_url(database_url), poolclass=NullPool)
    with engine.begin() as conn:
        conn.execute(text(f'CREATE SCHEMA "{schema}"'))
    try:
        yield schema, engine
    finally:
        with engine.begin() as conn:
            conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        engine.dispose()


def _tables(engine: Engine, schema: str) -> set[str]:
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT table_name FROM information_schema.tables"
                " WHERE table_schema = :s AND table_type = 'BASE TABLE'"
            ),
            {"s": schema},
        )
        return {r[0] for r in rows} - {"alembic_version"}


def _version(engine: Engine, schema: str) -> str:
    with engine.connect() as conn:
        return str(
            conn.execute(text(f'SELECT version_num FROM "{schema}".alembic_version')).scalar_one()
        )


def test_d07_defines_55_tables() -> None:
    assert len(d07_table_names()) == 57  # + human_labels, roadmap_milestones, workspace_invitations


def test_upgrade_head_is_idempotent_and_creates_the_d07_tables(
    database_url: str, scratch_schema: tuple[str, Engine]
) -> None:
    schema, engine = scratch_schema
    upgrade_schema(database_url, schema)
    upgrade_schema(database_url, schema)  # second run is a no-op
    assert _version(engine, schema) == "0021"
    assert _tables(engine, schema) == d07_table_names()
    with engine.connect() as conn:
        ext = conn.execute(text("SELECT extversion FROM pg_extension WHERE extname='vector'"))
        assert ext.scalar_one() == "0.8.7"


def test_upgrade_downgrade_upgrade_is_clean(
    database_url: str, scratch_schema: tuple[str, Engine], monkeypatch: pytest.MonkeyPatch
) -> None:
    schema, engine = scratch_schema
    upgrade_schema(database_url, schema)
    assert len(_tables(engine, schema)) == 57

    monkeypatch.setenv("DATABASE_MIGRATION_URL", schema_url(database_url, schema))
    get_settings.cache_clear()
    try:
        command.downgrade(Config(str(BACKEND_ROOT / "alembic.ini")), "0001")
    finally:
        get_settings.cache_clear()
    assert _tables(engine, schema) == set()
    assert _version(engine, schema) == "0001"
    with engine.connect() as conn:
        leftovers = conn.execute(
            text(
                "SELECT count(*) FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace"
                " WHERE n.nspname = :s"
            ),
            {"s": schema},
        ).scalar_one()
    assert leftovers == 0

    monkeypatch.delenv("DATABASE_MIGRATION_URL")
    upgrade_schema(database_url, schema)
    assert _tables(engine, schema) == d07_table_names()


def test_the_milestones_downgrade_refuses_while_milestone_work_exists(
    database_url: str, scratch_schema: tuple[str, Engine], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Row-level security is forced, so the guard must see rows without a workspace set."""
    schema, engine = scratch_schema
    upgrade_schema(database_url, schema)
    with engine.begin() as conn:
        conn.execute(text(f'SET LOCAL search_path TO "{schema}"'))
        user = conn.execute(
            text(
                "INSERT INTO users (email, password_hash) VALUES ('m@example.test', 'x')"
                " RETURNING id"
            )
        ).scalar_one()
        ws = conn.execute(
            text(
                "INSERT INTO workspaces (name, customer_key_secret, created_by)"
                " VALUES ('W', '\\x00', :u) RETURNING id"
            ),
            {"u": user},
        ).scalar_one()
        conn.execute(text("SELECT set_config('app.workspace_id', :w, true)"), {"w": str(ws)})
        conn.execute(
            text(
                "INSERT INTO jobs (workspace_id, job_type, payload)"
                " VALUES (:w, 'suggest_milestones', '{}')"
            ),
            {"w": ws},
        )
    monkeypatch.setenv("DATABASE_MIGRATION_URL", schema_url(database_url, schema))
    get_settings.cache_clear()
    try:
        with pytest.raises(Exception, match="suggest_milestones jobs exist"):
            command.downgrade(Config(str(BACKEND_ROOT / "alembic.ini")), "0017")
    finally:
        get_settings.cache_clear()
    assert _version(engine, schema) == "0018"  # 0019 went down first; 0018 refused


def _workspace(conn: Connection, schema: str) -> uuid.UUID:
    """One user and workspace in the scratch schema, with the workspace set for RLS."""
    conn.execute(text(f'SET LOCAL search_path TO "{schema}"'))
    user = conn.execute(
        text("INSERT INTO users (email, password_hash) VALUES ('g@example.test', 'x') RETURNING id")
    ).scalar_one()
    ws: uuid.UUID = conn.execute(
        text(
            "INSERT INTO workspaces (name, customer_key_secret, created_by)"
            " VALUES ('W', '\\x00', :u) RETURNING id"
        ),
        {"u": user},
    ).scalar_one()
    conn.execute(text("SELECT set_config('app.workspace_id', :w, true)"), {"w": str(ws)})
    return ws


def _column(engine: Engine, schema: str, table: str, column: str) -> bool:
    with engine.connect() as conn:
        return bool(
            conn.execute(
                text(
                    "SELECT 1 FROM information_schema.columns"
                    " WHERE table_schema = :s AND table_name = :t AND column_name = :c"
                ),
                {"s": schema, "t": table, "c": column},
            ).first()
        )


@pytest.mark.parametrize(
    ("target", "seed", "refusal", "kept"),
    [
        (
            "0016",
            "INSERT INTO metric_definitions (workspace_id, name) VALUES (:w, 'active_users')"
            " RETURNING id",
            "usage reach",
            ("scoring_configs", "usage_reach_metric_id"),
        ),
        ("0015", None, "framework added in 0016", ("scoring_configs", "weights")),
    ],
    ids=["0017-usage-reach", "0016-framework"],
)
def test_the_scoring_downgrades_refuse_while_their_rows_exist(  # noqa: PLR0917
    database_url: str,
    scratch_schema: tuple[str, Engine],
    monkeypatch: pytest.MonkeyPatch,
    target: str,
    seed: str | None,
    refusal: str,
    kept: tuple[str, str],
) -> None:
    """F-19: forced row-level security hid these rows from the 0016 and 0017 guards, so a
    downgrade dropped the columns holding them instead of refusing."""
    schema, engine = scratch_schema
    upgrade_schema(database_url, schema)
    with engine.begin() as conn:
        ws = _workspace(conn, schema)
        metric = conn.execute(text(seed), {"w": ws}).scalar_one() if seed else None
        conn.execute(
            text(
                "INSERT INTO scoring_configs (workspace_id, framework, impact_scale,"
                " confidence_rules, usage_reach_metric_id, is_active)"
                " VALUES (:w, :f, '{}', '{}', :m, true)"
            ),
            {"w": ws, "f": "rice" if metric else "value_effort", "m": metric},
        )
    monkeypatch.setenv("DATABASE_MIGRATION_URL", schema_url(database_url, schema))
    get_settings.cache_clear()
    try:
        with pytest.raises(Exception, match=refusal):
            command.downgrade(Config(str(BACKEND_ROOT / "alembic.ini")), target)
    finally:
        get_settings.cache_clear()
    assert _column(engine, schema, *kept)  # nothing dropped
    with engine.begin() as conn:
        conn.execute(text(f'SET LOCAL search_path TO "{schema}"'))
        forced = conn.execute(
            text(
                "SELECT relforcerowsecurity FROM pg_class c JOIN pg_namespace n"
                " ON n.oid = c.relnamespace WHERE n.nspname = :s AND c.relname = :t"
            ),
            {"s": schema, "t": kept[0]},
        ).scalar_one()
    assert forced  # the guard put forced row-level security back
