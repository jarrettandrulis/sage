from unittest.mock import MagicMock

import pytest
from aiohttp import web

from sage_server.http_server import HTTPServer


@pytest.fixture
def app():
    mock_db = MagicMock()
    server = HTTPServer(mock_db)
    return server.app


@pytest.mark.asyncio
async def test_install_script_permissions(aiohttp_client, app):
    client = await aiohttp_client(app)
    resp = await client.get("/install")
    assert resp.status == 200
    content = await resp.text()

    # Ensure macOS also has a chown check
    # We look for the part where it handles Darwin specifically
    assert 'if [ "$OS_TYPE" == "Darwin" ];' in content
    assert 'sudo chown "$USER" "$SAGENT_DIR"' in content
    assert 'SAGE_SERVER="${SAGE_SERVER_URL:-' in content
    assert 'SAGE_STORE="${SAGE_STORE_URL:-' in content
