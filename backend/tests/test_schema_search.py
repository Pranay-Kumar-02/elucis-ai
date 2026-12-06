"""Vector search is an exact scan within the workspace (IMP-63); keyword search under RLS
(F-06). Marker ``db``."""

from __future__ import annotations

import math
from collections.abc import Iterator

import pytest
from sqlalchemy import Connection, Engine, text

from tests.schema_seed import (
    DATA_EXCEPTION,
    Tenant,
    add_record,
    bind,
    expect_sqlstate,
    new_tenant,
    vector,
)

pytestmark = pytest.mark.db

EMBED = (
    "INSERT INTO record_embeddings (workspace_id, record_id, model_id, embedding)"
    " VALUES (:ws, :r, :m, CAST(:v AS vector))"
)


@pytest.fixture
def conn(owner_engine: Engine) -> Iterator[tuple[Connection, Tenant]]:
    with owner_engine.connect() as connection:
        transaction = connection.begin()
        tenant = new_tenant(connection)
        bind(connection, tenant.workspace_id)
        yield connection, tenant
        transaction.rollback()


def _sparse(parts: dict[int, float]) -> tuple[str, list[float]]:
    """A 1024-dimension vector that is zero except in ``parts``, as text and as floats."""
    values = [parts.get(d, 0.0) for d in range(1024)]
    return "[" + ",".join(str(v) for v in values) + "]", values


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    return dot / (math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b)))


def test_embeddings_must_have_1024_dimensions(conn: tuple[Connection, Tenant]) -> None:
    c, t = conn
    params = {"ws": t.workspace_id, "r": t.record_id, "m": "qwen3-embedding:0.6b"}
    c.execute(text(EMBED), {**params, "v": vector(0.2)})
    with expect_sqlstate(DATA_EXCEPTION), c.begin_nested():
        c.execute(text(EMBED), {**params, "m": "other-model", "v": vector(0.2, dims=768)})


def test_vector_search_is_an_exact_complete_scan_within_the_workspace(
    conn: tuple[Connection, Tenant],
) -> None:
    """IMP-63: a workspace's nearest vectors come from an exact scan, never an approximate
    index, so the top k is complete and in exact distance order, even when another
    workspace's vectors are nearer to the query (F-16) and this workspace's vectors point
    away from all other data, the case an HNSW graph could not reach (F-17)."""
    c, t = conn
    other = new_tenant(c, "Other")
    for i in range(300):  # nearer to the query than any of the workspace's own vectors
        record = add_record(c, other.workspace_id, other.import_job_id, 100 + i, f"Other {i}")
        near, _ = _sparse({600: 1.0, i % 7: 0.001 * (1 + i)})
        c.execute(
            text(EMBED),
            {"ws": other.workspace_id, "r": record, "m": "qwen3-embedding:0.6b", "v": near},
        )
    bind(c, t.workspace_id)
    own: list[tuple[object, list[float]]] = []
    for i in range(20):  # each in a dimension no other vector uses
        record = add_record(c, t.workspace_id, t.import_job_id, 100 + i, f"Feedback {i}")
        away, values = _sparse({500 + i: 1.0, 600: 0.2 + 0.04 * i})
        c.execute(
            text(EMBED),
            {"ws": t.workspace_id, "r": record, "m": "qwen3-embedding:0.6b", "v": away},
        )
        own.append((record, values))
    q, q_values = _sparse({600: 1.0})
    query = (
        "SELECT record_id FROM record_embeddings"
        " WHERE workspace_id = :ws AND model_id = 'qwen3-embedding:0.6b'"
        " ORDER BY embedding <=> CAST(:q AS vector) LIMIT 5"
    )
    params = {"ws": t.workspace_id, "q": q}
    plan = "\n".join(c.execute(text(f"EXPLAIN {query}"), params).scalars())
    assert "hnsw" not in plan.lower()
    assert "Sort" in plan  # every candidate row is sorted by its exact distance
    expected = [r for r, v in sorted(own, key=lambda rv: -_cosine(rv[1], q_values))[:5]]
    assert c.execute(text(query), params).scalars().all() == expected
    vector_indexes = c.execute(
        text(
            "SELECT indexname FROM pg_indexes WHERE schemaname = current_schema()"
            " AND tablename = 'record_embeddings'"
            " AND (indexdef LIKE '%USING hnsw%' OR indexdef LIKE '%USING ivfflat%')"
        )
    ).all()
    assert vector_indexes == []  # 0013 dropped the approximate index (IMP-63)


def test_keyword_search_under_rls_is_correct_but_cannot_use_the_gin_index(
    conn: tuple[Connection, Tenant],
) -> None:
    """Finding F-06 (FOUNDATION_NOTES), measured rather than assumed.

    With row-level security forced, PostgreSQL only uses a predicate as an index condition
    ahead of the policy when its operator is LEAKPROOF. ``tsvector @@ tsquery``
    (``ts_match_vq``) is not, so the D07 GIN index is not used and each workspace's rows
    are filtered one by one. Results stay correct. When F-06 is decided (for example by
    marking ``ts_match_vq`` LEAKPROOF in the bootstrap), this test must change to assert
    the index is used.
    """
    c, t = conn
    leakproof = c.execute(
        text(
            "SELECT p.proleakproof FROM pg_operator o JOIN pg_proc p ON p.oid = o.oprcode"
            " WHERE o.oprname = '@@' AND o.oprleft = 'tsvector'::regtype"
            " AND o.oprright = 'tsquery'::regtype"
        )
    ).scalar_one()
    assert leakproof is False
    c.execute(
        text(
            "INSERT INTO feedback_records (workspace_id, import_job_id, row_number, source_type,"
            " raw_text, processed_text)"
            " SELECT :ws, :ij, n, 'review', 'Dark mode please ' || n, 'Dark mode please ' || n"
            " FROM generate_series(1000, 4999) AS n"
        ),
        {"ws": t.workspace_id, "ij": t.import_job_id},
    )
    add_record(c, t.workspace_id, t.import_job_id, 5000, "Checkout freezes on Pay")
    c.execute(text("ANALYZE feedback_records"))
    query = (
        "SELECT id FROM feedback_records"
        " WHERE search_tsv @@ websearch_to_tsquery('english', 'checkout')"
    )
    plan = "\n".join(c.execute(text(f"EXPLAIN {query}")).scalars())
    assert "ix_feedback_records_search_tsv" not in plan  # F-06: see the docstring
    assert len(c.execute(text(query)).all()) == 2  # the seeded record and "Checkout freezes"
    index = c.execute(
        text(
            "SELECT indexdef FROM pg_indexes WHERE schemaname = current_schema()"
            " AND indexname = 'ix_feedback_records_search_tsv'"
        )
    ).scalar_one()
    assert "USING gin (search_tsv)" in index
