"""
Tests for priority-based and resource-aware scheduling logic in PostgresBackend.
"""

import json
from unittest.mock import AsyncMock, patch

import pytest

from sage_server.db.postgres_backend import PostgresBackend


class MockConnection:
    """Mock asyncpg connection."""

    def __init__(self, pool):
        self._pool = pool

    async def fetchrow(self, query, *args):
        return await self._pool.fetchrow(query, *args)

    async def fetch(self, query, *args):
        return await self._pool.fetch(query, *args)

    async def execute(self, query, *args):
        return await self._pool.execute(query, *args)


class MockAsyncpgPool:
    """Mock asyncpg connection pool."""

    def __init__(self):
        self.fetchrow = AsyncMock()
        self.fetch = AsyncMock()
        self.execute = AsyncMock()

    def acquire(self):
        return MockAcquireContext(self)

    async def close(self):
        pass


class MockAcquireContext:
    """Async context manager for pool.acquire()."""

    def __init__(self, pool):
        self._pool = pool
        self._conn = MockConnection(pool)

    async def __aenter__(self):
        return self._conn

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        pass


@pytest.fixture
def mock_pool():
    return MockAsyncpgPool()


@pytest.fixture
def backend(mock_pool):
    with patch("sage_server.db.postgres_backend.asyncpg") as mock_asyncpg:
        mock_asyncpg.create_pool = AsyncMock(return_value=mock_pool)
        b = PostgresBackend("postgresql://test@localhost:5432/test")
        b.pool = mock_pool
        return b


@pytest.mark.asyncio
async def test_get_next_task_success(backend, mock_pool):
    """Test that a task is successfully returned when the query finds one."""
    worker_id = "worker-1"
    task_data = {
        "task_id": "task-123",
        "project_name": "test-project",
        "status": "STARTED",
        "priority": 10,
        "volumes": json.dumps([{"name": "vol1"}]),
        "artifacts": None,
        "depends_on": None,
        "input_artifacts": None,
        "output_artifacts": None,
        "metrics": None,
        "affinity": None,
    }
    mock_pool.fetchrow.return_value = task_data

    next_task = await backend.get_next_task(worker_id)

    assert next_task is not None
    assert next_task["task_id"] == "task-123"
    assert next_task["volumes"] == [{"name": "vol1"}]
    mock_pool.fetchrow.assert_called_once()


@pytest.mark.asyncio
async def test_get_next_task_none_available(backend, mock_pool):
    """Test that None is returned when no task matches the criteria."""
    worker_id = "worker-1"
    mock_pool.fetchrow.return_value = None

    next_task = await backend.get_next_task(worker_id)

    assert next_task is None
    mock_pool.fetchrow.assert_called_once()


@pytest.mark.asyncio
async def test_get_next_task_json_parsing(backend, mock_pool):
    """Test that JSON fields are correctly parsed."""
    worker_id = "worker-1"
    task_data = {
        "task_id": "task-json",
        "volumes": '[{"mount": "/data"}]',
        "artifacts": '{"results": "s3://bucket/res"}',
        "affinity": '{"gpu": "a100"}',
    }
    mock_pool.fetchrow.return_value = task_data

    next_task = await backend.get_next_task(worker_id)

    assert next_task["volumes"] == [{"mount": "/data"}]
    assert next_task["artifacts"] == {"results": "s3://bucket/res"}
    assert next_task["affinity"] == {"gpu": "a100"}


@pytest.mark.asyncio
async def test_get_next_task_exception_handling(backend, mock_pool):
    """Test that exceptions during query are handled gracefully."""
    worker_id = "worker-1"
    mock_pool.fetchrow.side_effect = Exception("DB Error")

    next_task = await backend.get_next_task(worker_id)

    assert next_task is None
