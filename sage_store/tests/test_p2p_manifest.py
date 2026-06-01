import pytest
import os
from pathlib import Path
from sage_store.http_server import StoreHTTPServer
from sage_store.storage import StorageManager


@pytest.fixture
def store_app(tmp_path):
    storage = StorageManager(base_path=str(tmp_path))
    # Create a test file
    test_file = tmp_path / "test.bin"
    test_file.write_bytes(os.urandom(1024 * 512))  # 0.5MB

    server = StoreHTTPServer(storage, port=0)
    return server.app


@pytest.mark.asyncio
async def test_get_manifest(aiohttp_client, store_app):
    client = await aiohttp_client(store_app)
    resp = await client.get("/artifact/manifest/test.bin")
    assert resp.status == 200
    data = await resp.json()
    assert data["status"] == "ok"
    assert "manifest" in data
    assert data["manifest"]["filename"] == "test.bin"
    assert data["manifest"]["chunk_count"] == 1  # Since it's < 1MB
