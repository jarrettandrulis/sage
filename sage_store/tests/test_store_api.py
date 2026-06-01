import io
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
async def test_health(aiohttp_client, app, mock_storage):
    from unittest.mock import patch

    with patch("shutil.disk_usage") as mock_disk:
        mock_disk.return_value = MagicMock(total=1000, free=500, used=500)
        client = await aiohttp_client(app)
        resp = await client.get("/health")
        assert resp.status == 200
        data = await resp.json()
        assert data["status"] == "ok"
        assert data["artifacts"] is None
        assert data["artifacts_counted"] is False
        mock_storage.list_artifacts.assert_not_called()


@pytest.mark.asyncio
async def test_upload_artifact(aiohttp_client, app, mock_storage):
    from pathlib import Path

    mock_storage.prepare_save_path.return_value = (Path("/tmp/test.txt"), "test.txt")
    client = await aiohttp_client(app)

    data = aiohttp.FormData()
    data.add_field("file", b"test content", filename="test.txt")
    data.add_field("sub_dir", "tasks/t1")

    resp = await client.post("/artifacts/upload", data=data)
    assert resp.status == 200
    res_json = await resp.json()
    assert res_json["status"] == "ok"
    assert res_json["path"] == "test.txt"


@pytest.mark.asyncio
async def test_list_artifacts(aiohttp_client, app, mock_storage):
    mock_storage.list_artifacts.return_value = ["f1.txt", "f2.txt"]
    client = await aiohttp_client(app)

    resp = await client.get("/artifacts/list")
    assert resp.status == 200
    data = await resp.json()
    assert len(data["files"]) == 2
    assert "f1.txt" in data["files"]


@pytest.mark.asyncio
async def test_append_log(aiohttp_client, app, mock_storage):
    client = await aiohttp_client(app)

    resp = await client.post("/logs/task-123/append", data="log line")
    assert resp.status == 200
    mock_storage.append_log.assert_called_once_with("task-123", "log line")


@pytest.mark.asyncio
async def test_upload_artifact_missing_file(aiohttp_client, app):
    client = await aiohttp_client(app)
    resp = await client.post("/artifacts/upload", data={})
    assert resp.status == 400
    data = await resp.json()
    assert data["status"] == "error"


@pytest.mark.asyncio
async def test_get_logs(aiohttp_client, app, mock_storage, tmp_path):
    log_file = tmp_path / "test.log"
    log_file.write_text("log content")
    mock_storage.get_log_path.return_value = log_file
    client = await aiohttp_client(app)
    resp = await client.get("/logs/task-123")
    assert resp.status == 200
    text = await resp.text()
    assert text == "log content"


@pytest.mark.asyncio
async def test_download_artifact(aiohttp_client, app, mock_storage, tmp_path):
    # Setup a fake file
    fake_file = tmp_path / "test.txt"
    fake_file.write_text("hello")
    mock_storage.get_artifact_path.return_value = fake_file

    client = await aiohttp_client(app)
    resp = await client.get("/artifacts/download/test.txt")
    assert resp.status == 200
    text = await resp.text()
    assert text == "hello"
