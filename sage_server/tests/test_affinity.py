"""
Tests for affinity-based scheduling logic.
"""

import json
from datetime import datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from sage_server.db.postgres_backend import PostgresBackend


class MockConnection:
    def __init__(self, pool):
        self._pool = pool

    async def fetchrow(self, query, *args):
        return await self._pool.fetchrow(query, *args)

    async def fetch(self, query, *args):
        return await self._pool.fetch(query, *args)

    async def execute(self, query, *args):
        return await self._pool.execute(query, *args)


class MockAsyncpgPool:
    def __init__(self):
        self.fetchrow = AsyncMock()
        self.fetch = AsyncMock()
        self.execute = AsyncMock()

    def acquire(self):
        return MockAcquireContext(self)

    async def close(self):
        pass


class MockAcquireContext:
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
async def test_get_next_task_affinity_match(backend, mock_pool):
    """Test that a task with affinity requirements is matched to a labeled node."""
    worker_id = "worker-labeled"

    # The new get_next_task uses a single atomic query and returns the task record
    mock_pool.fetchrow.return_value = {
        "task_id": "needs-us-east",
        "job_name": "test-job",
        "project_name": "p1",
        "status": "STARTED",
        "priority": 10,
        "required_cpu_cores": 1,
        "required_ram_gb": 1.0,
        "required_gpu_type": None,
        "required_vram_gb": 0.0,
        "required_cuda_version": None,
        "required_rocm_version": None,
        "affinity": json.dumps({"region": "us-east"}),
        "volumes": None,
        "artifacts": None,
        "depends_on": None,
        "input_artifacts": None,
        "output_artifacts": None,
        "metrics": None,
    }

    next_task = await backend.get_next_task(worker_id)
    assert next_task is not None
    assert next_task["task_id"] == "needs-us-east"
    assert next_task["affinity"] == {"region": "us-east"}


@pytest.mark.asyncio
async def test_get_next_task_affinity_mismatch(backend, mock_pool):
    """Test that a task is skipped if affinity labels don't match node labels."""
    worker_id = "worker-wrong-label"

    # In a real database, the SQL would filter this out.
    # In this mock test, we just simulate no match found.
    mock_pool.fetchrow.return_value = None

    next_task = await backend.get_next_task(worker_id)
    assert next_task is None


@pytest.mark.asyncio
async def test_get_next_task_unlabeled_on_labeled_node(backend, mock_pool):
    """Test that a task without affinity requirements can run on a labeled node."""
    worker_id = "worker-labeled"

    mock_pool.fetchrow.return_value = {
        "task_id": "no-affinity",
        "job_name": "test-job",
        "project_name": "p1",
        "status": "STARTED",
        "priority": 5,
        "required_cpu_cores": 1,
        "required_ram_gb": 1.0,
        "required_gpu_type": None,
        "required_vram_gb": 0.0,
        "required_cuda_version": None,
        "required_rocm_version": None,
        "affinity": None,  # No affinity
        "volumes": None,
        "artifacts": None,
        "depends_on": None,
        "input_artifacts": None,
        "output_artifacts": None,
        "metrics": None,
    }

    next_task = await backend.get_next_task(worker_id)
    assert next_task is not None
    assert next_task["task_id"] == "no-affinity"
