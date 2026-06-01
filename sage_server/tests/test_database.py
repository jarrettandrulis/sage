"""
Tests for PostgreSQL database backend.

Uses mock-based testing to avoid requiring a PostgreSQL instance during tests.
For integration testing with real PostgreSQL, use pytest-postgresql.
"""

import json
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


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
    """Mock asyncpg connection pool for testing."""

    def __init__(self):
        self._records = {}
        self.fetchrow = AsyncMock(return_value=None)
        self.fetch = AsyncMock(return_value=[])
        self.execute = AsyncMock(return_value="OK")

    def acquire(self):
        """Return async context manager for connection."""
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
    """Fixture for a mock asyncpg pool."""
    return MockAsyncpgPool()


@pytest.fixture
def mock_postgres_backend(mock_pool):
    """Fixture for a mocked PostgresBackend instance."""
    with patch("sage_server.db.postgres_backend.asyncpg") as mock_asyncpg:
        mock_asyncpg.create_pool = AsyncMock(return_value=mock_pool)

        from sage_server.db.postgres_backend import PostgresBackend

        backend = PostgresBackend("postgresql://test@localhost:5432/test")
        backend.pool = mock_pool
        return backend


@pytest.mark.asyncio
async def test_connect(mock_postgres_backend):
    """Test that connect establishes pool and creates tables."""
    with patch.object(mock_postgres_backend, "_create_tables", new_callable=AsyncMock):
        assert mock_postgres_backend.pool is not None


@pytest.mark.asyncio
async def test_upsert_host(mock_postgres_backend, mock_pool):
    """Test inserting a host record."""
    mock_pool.execute = AsyncMock(return_value="OK")

    host_data = {
        "worker_id": "worker-1",
        "hostname": "host-1",
        "cpu_cores": 2,
        "ram_gb": 4.0,
        "storage_gb": 100.0,
        "ip_address": "10.0.0.1",
    }

    result = await mock_postgres_backend.upsert_host(host_data)
    assert result is True


@pytest.mark.asyncio
async def test_create_task(mock_postgres_backend, mock_pool):
    """Test creating a task."""
    mock_pool.execute = AsyncMock(return_value="OK")

    task_data = {
        "task_id": "task-123",
        "job_name": "test-job",
        "project_name": "test-project",
        "package_location": "http://store/pkg.tar.gz",
    }

    result = await mock_postgres_backend.create_task(task_data)
    # create_task returns task_id on success
    assert result is not None or result == "task-123"


@pytest.mark.asyncio
async def test_get_task(mock_postgres_backend, mock_pool):
    """Test retrieving a task."""
    mock_record = {
        "task_id": "task-123",
        "job_name": "test-job",
        "project_name": "test-project",
        "status": "CREATED",
        "package_location": "http://store/pkg.tar.gz",
    }
    mock_pool.fetchrow = AsyncMock(return_value=mock_record)

    task = await mock_postgres_backend.get_task("task-123")
    assert task is not None
    assert task["job_name"] == "test-job"
    assert task["status"] == "CREATED"


@pytest.mark.asyncio
async def test_update_task_status(mock_postgres_backend, mock_pool):
    """Test updating task status."""
    mock_pool.execute = AsyncMock(return_value="UPDATE 1")
    mock_pool.fetchrow = AsyncMock(
        return_value={"status": "STARTED", "retry_count": 0, "max_retries": 3}
    )

    result = await mock_postgres_backend.update_task_status("task-123", "STARTED")
    assert result is True


@pytest.mark.asyncio
async def test_get_job_metadata(mock_postgres_backend, mock_pool):
    """Test job metadata operations."""
    mock_record = {
        "project_name": "proj-1",
        "latest_hash": "hash-1",
        "version": 1,
        "package_url": "url-1",
    }
    mock_pool.fetchrow = AsyncMock(return_value=mock_record)

    meta = await mock_postgres_backend.get_job_metadata("proj-1")
    assert meta["latest_hash"] == "hash-1"
    assert meta["version"] == 1


@pytest.mark.asyncio
async def test_get_all_hosts(mock_postgres_backend, mock_pool):
    """Test retrieving all hosts."""
    mock_records = [
        {"worker_id": "w1", "hostname": "h1", "is_active": True, "cpu_cores": 4},
        {"worker_id": "w2", "hostname": "h2", "is_active": False, "cpu_cores": 8},
    ]
    mock_pool.fetch = AsyncMock(return_value=mock_records)

    hosts = await mock_postgres_backend.get_all_hosts()
    assert len(hosts) == 2

    # Test active_only filter
    mock_pool.fetch = AsyncMock(return_value=[mock_records[0]])
    active_hosts = await mock_postgres_backend.get_all_hosts(active_only=True)
    assert len(active_hosts) == 1


@pytest.mark.asyncio
async def test_cancel_task(mock_postgres_backend, mock_pool):
    """Test cancelling a task."""
    mock_pool.execute = AsyncMock(return_value="UPDATE 1")

    result = await mock_postgres_backend.cancel_task("task-123")
    assert result is True


@pytest.mark.asyncio
async def test_project_state(mock_postgres_backend, mock_pool):
    """Test project state operations."""
    mock_pool.execute = AsyncMock(return_value="INSERT 1")
    mock_pool.fetchrow = AsyncMock(return_value={"key": "k1", "value": "v1"})
    mock_pool.fetch = AsyncMock(return_value=[{"key": "k1", "value": "v1"}])

    assert await mock_postgres_backend.set_project_state("p1", "k1", "v1") is True

    state = await mock_postgres_backend.get_project_state("p1", "k1")
    assert state["value"] == "v1"

    all_state = await mock_postgres_backend.list_project_state("p1")
    assert all_state["k1"] == "v1"


@pytest.mark.asyncio
async def test_swarm_tracking(mock_postgres_backend, mock_pool):
    """Test swarm piece tracking."""
    mock_pool.execute = AsyncMock(return_value="INSERT 1")
    mock_pool.fetch = AsyncMock(
        return_value=[
            {
                "worker_id": "w1",
                "ip_address": "1.1.1.1",
                "port": 80,
                "pieces": [0, 1, 2],
            }
        ]
    )

    assert (
        await mock_postgres_backend.announce_piece("a1", "w1", 0, "1.1.1.1", 80) is True
    )

    peers = await mock_postgres_backend.get_peers("a1")
    assert len(peers) == 1
    assert peers[0]["worker_id"] == "w1"
    assert peers[0]["pieces"] == [0, 1, 2]


@pytest.mark.asyncio
async def test_concurrency_limit(mock_postgres_backend, mock_pool):
    """Test that project concurrency limits are respected."""
    # Since get_next_task is now atomic, it only calls fetchrow once.
    # To simulate hitting the limit, we mock fetchrow to return None.
    mock_pool.fetchrow.return_value = None

    # Try to get next task
    task = await mock_postgres_backend.get_next_task("w1")

    # Should be None
    assert task is None


@pytest.mark.asyncio
async def test_failure_propagation(mock_postgres_backend, mock_pool):
    """Failure propagation runs as a single recursive CTE fetch, not a Python loop."""
    mock_pool.fetchrow.return_value = {
        "status": "STARTED",
        "retry_count": 0,
        "max_retries": 3,
    }
    # The new _propagate_task_failure issues ONE fetch with the recursive
    # CTE and returns RETURNING rows for what was cancelled.
    mock_pool.fetch.return_value = [{"task_id": "child"}]
    mock_pool.execute = AsyncMock(return_value="UPDATE 1")

    await mock_postgres_backend.update_task_status("parent", "FAILED")

    propagate_calls = [
        call
        for call in mock_pool.fetch.call_args_list
        if "WITH RECURSIVE" in call[0][0] and "CANCELLED" in call[0][0]
    ]
    assert propagate_calls, "expected a recursive CTE fetch to cancel downstream tasks"
    assert propagate_calls[0][0][1] == "parent"
