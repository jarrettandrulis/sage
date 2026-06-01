"""
Integration tests for the full scheduling flow.
"""

import uuid
import json
from datetime import datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from aiohttp import web

from sage_server.db.postgres_backend import PostgresBackend
from sage_server.http_server import HTTPServer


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
def mock_db(mock_pool):
    with patch("sage_server.db.postgres_backend.asyncpg") as mock_asyncpg:
        mock_asyncpg.create_pool = AsyncMock(return_value=mock_pool)
        backend = PostgresBackend("postgresql://test@localhost:5432/test")
        backend.pool = mock_pool
        return backend


@pytest.fixture
def app(mock_db):
    server = HTTPServer(mock_db)
    return server.app


@pytest.mark.asyncio
async def test_full_scheduling_flow(aiohttp_client, app, mock_pool):
    """Test full flow: Submit job -> Poll for task -> Verify assignment."""
    client = await aiohttp_client(app)

    # 2. Submit a job
    submit_payload = {
        "job_name": "test-job",
        "project_name": "test-project",
        "version_hash": "h1",
        "package_location": "http://store/pkg.tar.gz",
        "required_cpu_cores": 2,
        "required_ram_gb": 4.0,
        "priority": 10,
    }

    # Mock task creation in DB
    mock_pool.execute.return_value = "INSERT 1"

    # 1. feasibility check (in handle_submit_job)
    mock_pool.fetch.return_value = [
        {
            "worker_id": "w1",
            "cpu_cores": 8,
            "ram_gb": 16.0,
            "vram_gb": 0.0,
            "gpu_manufacturer": None,
            "is_active": True,
        }
    ]

    resp = await client.post("/submit", json=submit_payload)
    assert resp.status == 200
    data = await resp.json()
    assert data["status"] == "ok"
    task_id = data["task_ids"][0]

    # Now mock the calls in handle_get_next_task:
    # 1. is_worker_active check: SELECT is_active FROM hosts
    # 2. get_next_task atomic query: WITH ... UPDATE ... RETURNING *
    mock_pool.fetchrow.side_effect = [
        {"is_active": True},  # For is_worker_active
        {
            "task_id": task_id,
            "job_name": "test-job",
            "project_name": "test-project",
            "required_cpu_cores": 2,
            "required_ram_gb": 4.0,
            "required_gpu_type": None,
            "required_vram_gb": 0.0,
            "required_cuda_version": None,
            "required_rocm_version": None,
            "priority": 10,
            "affinity": None,
            "volumes": None,
            "artifacts": None,
            "depends_on": None,
            "input_artifacts": None,
            "output_artifacts": None,
            "metrics": None,
            "max_parallel_tasks": None,
        },  # For get_next_task
    ]

    resp = await client.get(f"/tasks/next?worker_id=w1")
    assert resp.status == 200
    data = await resp.json()
    assert data["status"] == "ok"
    assert data["data"]["task_id"] == task_id

    # Verify both calls were made
    assert mock_pool.fetchrow.call_count >= 2
