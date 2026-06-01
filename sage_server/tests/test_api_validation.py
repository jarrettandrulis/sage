from unittest.mock import AsyncMock, MagicMock

import pytest
from aiohttp import web

from sage_server.db.backend import DatabaseBackend
from sage_server.http_server import HTTPServer


@pytest.fixture
def mock_db():
    mdb = MagicMock(spec=DatabaseBackend)
    mdb.upsert_host = AsyncMock(return_value=True)
    mdb.get_worker_signals = AsyncMock(return_value={})
    return mdb


@pytest.fixture
def app(mock_db):
    server = HTTPServer(mock_db)
    return server.app


@pytest.mark.asyncio
async def test_register_validation_failure(aiohttp_client, app):
    """
    Test that /register fails if required fields (from sage_api specs) are missing.
    In node.yaml, 'worker_id', 'hostname', 'ip_address' are required.
    """
    client = await aiohttp_client(app)
    # Missing 'hostname' and 'ip_address'
    payload = {"worker_id": "w1"}
    resp = await client.post("/node/register", json=payload)

    # This should fail with 400 if validation is integrated
    assert resp.status == 400
    data = await resp.json()
    assert "error" in data
    assert "validation" in data["error"].lower()


@pytest.mark.asyncio
async def test_register_validation_success(aiohttp_client, app, mock_db):
    """Test that /register succeeds if all required fields are present."""
    client = await aiohttp_client(app)
    payload = {
        "worker_id": "w1",
        "hostname": "test-host",
        "ip_address": "127.0.0.1",
        "ram_gb": 8.0,
        "storage_gb": 100.0,
        "cpu_cores": 4,
    }
    resp = await client.post("/node/register", json=payload)

    assert resp.status == 200
    data = await resp.json()
    assert data["status"] == "ok"
