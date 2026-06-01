"""Regression tests for the database backend layer.

Mocks the asyncpg pool so we can verify SQL shapes (and the security
whitelist) without a live Postgres.
"""

from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, MagicMock

import pytest

from sage_server.db.postgres_backend import PostgresBackend


def _backend_with_mock_pool(executed_queries):
    """Build a PostgresBackend whose pool.acquire() yields a mock connection.

    Every conn.execute() call appends (query, args) to executed_queries.
    """
    backend = PostgresBackend.__new__(PostgresBackend)

    async def fake_execute(query, *args):
        executed_queries.append((query, args))
        return "UPDATE 1"

    conn = MagicMock()
    conn.execute = AsyncMock(side_effect=fake_execute)

    @asynccontextmanager
    async def acquire():
        yield conn

    pool = MagicMock()
    pool.acquire = acquire
    backend.pool = pool
    return backend


@pytest.mark.asyncio
async def test_update_schedule_drops_non_whitelisted_keys():
    """A malicious payload with arbitrary keys must not reach the SQL string."""
    queries: list = []
    backend = _backend_with_mock_pool(queries)

    injected_key = "x = (SELECT pg_sleep(10)) WHERE 'a'='a' --"
    result = await backend.update_schedule(
        "sched-1",
        {
            injected_key: "y",
            "DROP TABLE schedules;": "y",
            "is_active": False,
        },
    )

    assert result is True
    assert len(queries) == 1
    query, _args = queries[0]
    assert injected_key not in query
    assert "DROP TABLE" not in query
    assert "is_active = $1" in query
    assert "updated_at = $2" in query


@pytest.mark.asyncio
async def test_update_schedule_returns_false_when_only_unknown_keys():
    """If every supplied key is rejected, no SQL should run."""
    queries: list = []
    backend = _backend_with_mock_pool(queries)

    result = await backend.update_schedule(
        "sched-1",
        {"not_a_real_column": 1, "another_bogus": "x"},
    )

    assert result is False
    assert queries == []


@pytest.mark.asyncio
async def test_update_schedule_allows_every_whitelisted_column():
    """Sanity: every entry in the whitelist is actually accepted."""
    for column in PostgresBackend._SCHEDULE_UPDATABLE_COLUMNS:
        queries: list = []
        backend = _backend_with_mock_pool(queries)
        await backend.update_schedule("sched-1", {column: "v"})
        assert len(queries) == 1, f"column {column} did not produce a query"
        assert f"{column} = $1" in queries[0][0]


# DAG walk SQL — make sure we issue ONE recursive CTE per call instead of
# the old O(W × depth) Python loop with per-dep fetchrow.


@pytest.mark.asyncio
async def test_propagate_failure_issues_single_recursive_cte():
    """One fetch with the recursive CTE per call — no per-row UPDATE loop."""
    fetches: list = []
    conn = MagicMock()

    async def fake_fetch(query, *args):
        fetches.append((query, args))
        return [{"task_id": "t-down-1"}, {"task_id": "t-down-2"}]

    conn.fetch = AsyncMock(side_effect=fake_fetch)
    conn.execute = AsyncMock(side_effect=AssertionError("UPDATE loop should be gone"))

    backend = PostgresBackend.__new__(PostgresBackend)
    cancelled = await backend._propagate_task_failure("t-failed", conn)

    assert cancelled == 2
    assert len(fetches) == 1
    query, args = fetches[0]
    assert "WITH RECURSIVE" in query
    assert "downstream" in query
    assert "CANCELLED" in query
    assert args[0] == "t-failed"


@pytest.mark.asyncio
async def test_unblock_waiting_tasks_uses_single_query():
    """One fetch with the candidates CTE — no N+1 status lookups."""
    fetches: list = []
    conn = MagicMock()

    async def fake_fetch(query, *args):
        fetches.append((query, args))
        return [{"task_id": "t-ready"}]

    conn.fetch = AsyncMock(side_effect=fake_fetch)
    conn.fetchrow = AsyncMock(
        side_effect=AssertionError("per-dep fetchrow should be gone")
    )

    backend = PostgresBackend.__new__(PostgresBackend)
    unblocked = await backend._unblock_waiting_tasks("t-completed", conn)

    assert unblocked == 1
    assert len(fetches) == 1
    query, args = fetches[0]
    assert "candidates" in query
    assert "jsonb_array_elements_text" in query
    assert args[0] == "t-completed"


@pytest.mark.asyncio
async def test_propagate_failure_returns_zero_on_error():
    """SQL failure must not propagate — caller treats 0 as no-op."""
    conn = MagicMock()
    conn.fetch = AsyncMock(side_effect=Exception("db down"))

    backend = PostgresBackend.__new__(PostgresBackend)
    assert await backend._propagate_task_failure("any", conn) == 0


@pytest.mark.asyncio
async def test_unblock_returns_zero_on_error():
    conn = MagicMock()
    conn.fetch = AsyncMock(side_effect=Exception("db down"))

    backend = PostgresBackend.__new__(PostgresBackend)
    assert await backend._unblock_waiting_tasks("any", conn) == 0
