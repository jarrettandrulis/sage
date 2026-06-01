import pytest
import os
import hashlib
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch
from sagent.p2p import P2PClient


@pytest.fixture
def p2p_client():
    discovery = MagicMock()
    # Mock discovery to return one peer
    discovery.get_peers = AsyncMock(
        return_value={"peer-1": {"ip": "127.0.0.1", "port": 54324, "last_seen": 0}}
    )
    client = P2PClient(
        worker_id="me", discovery=discovery, server_url="http://fake-server"
    )
    return client


@pytest.mark.asyncio
async def test_p2p_download_artifact(aiohttp_client, p2p_client, tmp_path):
    # Mock a peer server that serves pieces
    async def get_piece(request):
        # Always return the same data
        return web.Response(
            body=b"DATA" * (1024 * 256), content_type="application/octet-stream"
        )  # 1MB

    from aiohttp import web

    app = web.Application()
    app.router.add_get("/p2p/piece/{artifact_id}/{piece_index}", get_piece)

    peer_server = await aiohttp_client(app)

    # Update peer info to use actual mock server port
    p2p_client.discovery.get_peers.return_value = {
        "peer-1": {"ip": peer_server.host, "port": peer_server.port, "last_seen": 0}
    }

    expected_hash = hashlib.sha256(b"DATA" * (1024 * 256)).hexdigest()
    manifest = {"chunk_count": 1, "chunk_size": 1024 * 1024, "chunks": [expected_hash]}

    dest_path = tmp_path / "downloaded.bin"

    # Mock server calls (announce)
    with patch("requests.get") as mock_get:
        mock_get.return_value.json.return_value = {"peers": []}

        success = await p2p_client.download_artifact("art-1", manifest, dest_path)

    assert success is True
    assert dest_path.exists()
    assert dest_path.read_bytes() == b"DATA" * (1024 * 256)

    await p2p_client.stop()
