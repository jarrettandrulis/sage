from unittest.mock import AsyncMock, MagicMock, patch

import aiohttp
import pytest
from aiohttp import web

from sage_server.http_server import HTTPServer


@pytest.fixture
def mock_db():
    return AsyncMock()


@pytest.fixture
def app(mock_db):
    server = HTTPServer(mock_db)
    return server.app


@pytest.mark.asyncio
async def test_extra_server_endpoints(aiohttp_client, app, mock_db):
    client = await aiohttp_client(app)

    # 1. Install script
    with patch.dict("os.environ", {"ADVERTISE_IP": "192.168.1.100"}):
        resp = await client.get("/install")
        assert resp.status == 200
        text = await resp.text()
        assert "#!/bin/bash" in text
        assert "192.168.1.100" in text

    # 2. Get sagent
    with patch(
        "sage_server.http_server.HTTPServer._get_latest_sagent_version",
        return_value="1.0.0",
    ), patch("sage_server.http_server.Path.exists", return_value=True), patch(
        "sage_server.http_server.Path.read_bytes", return_value=b"file-content"
    ):
        resp = await client.get("/get-sagent")
        assert resp.status == 200
        assert await resp.read() == b"file-content"

    # 3. Get task status by project
    mock_db.get_latest_project_task.return_value = {
        "task_id": "t1",
        "status": "PENDING",
    }
    resp = await client.get("/tasks/status?project_name=p1")
    assert resp.status == 200
    assert (await resp.json())["data"]["task_id"] == "t1"
