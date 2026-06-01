import json
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch
import pytest
from sage_server.db.postgres_backend import PostgresBackend


class MockAsyncpgPool:
    def __init__(self):
        self.fetchrow = AsyncMock(return_value=None)
        self.fetch = AsyncMock(return_value=[])
        self.execute = AsyncMock(return_value="OK")

    def acquire(self):
        return MockAcquireContext(self)

    async def close(self):
        pass


class MockAcquireContext:
    def __init__(self, pool):
        self._pool = pool

    async def __aenter__(self):
        return self._pool

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        pass


@pytest.fixture
def mock_db():
    pool = MockAsyncpgPool()
    with patch("sage_server.db.postgres_backend.asyncpg"):
        backend = PostgresBackend("postgresql://test")
        backend.pool = pool
        return backend


@pytest.mark.asyncio
async def test_mark_inactive_hosts(mock_db):
    """Test marking hosts as inactive."""
    mock_db.pool.execute.return_value = "UPDATE 5"
    count = await mock_db.mark_inactive_hosts(inactive_threshold_minutes=30)
    assert count == 5
    assert mock_db.pool.execute.called


@pytest.mark.asyncio
async def test_historical_metrics_ops(mock_db):
    """Test storing and retrieving historical metrics."""
    # 1. get_historical_metrics
    mock_db.pool.fetch.return_value = [
        {"timestamp": datetime.now(), "cpu_percent": 10.0, "ram_percent": 20.0}
    ]
    history = await mock_db.get_historical_metrics("w1", minutes=60)
    assert len(history) == 1
    assert history[0]["cpu_percent"] == 10.0

    # 2. prune_historical_metrics
    mock_db.pool.execute.return_value = "DELETE 10"
    pruned = await mock_db.prune_historical_metrics(older_than_minutes=60)
    assert pruned == 10


@pytest.mark.asyncio
async def test_get_node_topology(mock_db):
    """Test node topology derivation."""
    with patch.object(mock_db, "get_all_hosts", new_callable=AsyncMock) as mock_hosts:
        mock_hosts.return_value = [
            {
                "worker_id": "w1",
                "hostname": "h1",
                "ip_address": "192.168.1.10",
                "is_active": True,
                "labels": None,
            },
            {
                "worker_id": "w2",
                "hostname": "h2",
                "ip_address": "192.168.1.20",
                "is_active": True,
                "labels": None,
            },
            {
                "worker_id": "w3",
                "hostname": "h3",
                "ip_address": "10.0.0.1",
                "is_active": True,
                "labels": None,
            },
        ]

        topology = await mock_db.get_node_topology()
        assert len(topology["nodes"]) == 3
        # w1 and w2 should have an edge because they are in the same /24
        assert len(topology["edges"]) >= 1

        found_edge = False
        for edge in topology["edges"]:
            if (edge["source"] == "w1" and edge["target"] == "w2") or (
                edge["source"] == "w2" and edge["target"] == "w1"
            ):
                found_edge = True
                break
        assert found_edge


@pytest.mark.asyncio
async def test_get_task_topology(mock_db):
    """Test task topology retrieval."""
    mock_db.pool.fetch.return_value = [
        {
            "task_id": "t1",
            "job_name": "j1",
            "project_name": "p1",
            "status": "STARTED",
            "assigned_node_id": "w1",
            "depends_on": json.dumps(["parent-task"]),
        }
    ]

    topology = await mock_db.get_task_topology()
    assert len(topology) == 1
    assert topology[0]["depends_on"] == ["parent-task"]
