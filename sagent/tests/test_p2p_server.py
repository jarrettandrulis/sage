import pytest
import os
from pathlib import Path
from sagent.p2p import P2PServer


@pytest.fixture
def p2p_app(tmp_path):
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir()
    # Create a test file with 2MB of data
    test_file = cache_dir / "test-artifact"
    test_file.write_bytes(b"A" * (1024 * 1024) + b"B" * (1024 * 1024))

    server = P2PServer(port=0, cache_dir=cache_dir)
    return server.app


@pytest.mark.asyncio
async def test_p2p_get_piece(aiohttp_client, p2p_app):
    client = await aiohttp_client(p2p_app)

    # Get first piece (1MB of 'A')
    resp = await client.get("/p2p/piece/test-artifact/0")
    assert resp.status == 200
    data = await resp.read()
    assert len(data) == 1024 * 1024
    assert data == b"A" * (1024 * 1024)

    # Get second piece (1MB of 'B')
    resp = await client.get("/p2p/piece/test-artifact/1")
    assert resp.status == 200
    data = await resp.read()
    assert data == b"B" * (1024 * 1024)

    # Get non-existent piece
    resp = await client.get("/p2p/piece/test-artifact/2")
    assert resp.status == 404


@pytest.mark.asyncio
async def test_p2p_health(aiohttp_client, p2p_app):
    client = await aiohttp_client(p2p_app)
    resp = await client.get("/health")
    assert resp.status == 200
    data = await resp.json()
    assert data["service"] == "sage-p2p"
