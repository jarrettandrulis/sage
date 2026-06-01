import io
from pathlib import Path
from unittest.mock import MagicMock

import aiohttp
import pytest
from aiohttp import web

from sage_store.http_server import StoreHTTPServer
from sage_store.storage import StorageManager


@pytest.fixture
def mock_storage():
    mock = MagicMock(spec=StorageManager)
    mock.base_path = "/tmp"
    return mock


@pytest.fixture
def app(mock_storage):
    server = StoreHTTPServer(mock_storage)
    return server.app


@pytest.mark.asyncio
async def test_new_upload_artifact(aiohttp_client, app, mock_storage):
    mock_storage.prepare_save_path.return_value = (Path("/tmp/test.txt"), "test.txt")
    client = await aiohttp_client(app)

    data = aiohttp.FormData()
    data.add_field("file", b"test content", filename="test.txt")

    # Using new route /artifact/upload
    resp = await client.post("/artifact/upload", data=data)
    assert resp.status == 200
    res_json = await resp.json()
    assert res_json["status"] == "ok"


@pytest.mark.asyncio
async def test_new_append_log(aiohttp_client, app, mock_storage):
    client = await aiohttp_client(app)

    # Using new route /log/{task_id}/append
    resp = await client.post("/log/task-123/append", data="log line")
    assert resp.status == 200
    mock_storage.append_log.assert_called_once_with("task-123", "log line")
