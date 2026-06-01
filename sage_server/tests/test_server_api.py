import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import aiohttp
import pytest
from aiohttp import web

from sage_server.db.backend import DatabaseBackend
from sage_server.http_server import HTTPServer


@pytest.fixture
def mock_db():
    mdb = MagicMock(spec=DatabaseBackend)
    # Async methods must be AsyncMock
    mdb.get_all_hosts = AsyncMock(return_value=[])
    mdb.get_all_tasks = AsyncMock(return_value=[])
    mdb.get_best_host = AsyncMock(return_value=None)
    mdb.upsert_host = AsyncMock(return_value=True)
    mdb.get_worker_signals = AsyncMock(return_value={})
    mdb.get_job_metadata = AsyncMock(return_value=None)
    mdb.create_task = AsyncMock(return_value="t1")
    mdb.update_task_status = AsyncMock(return_value=True)
    mdb.is_worker_active = AsyncMock(return_value=True)
    mdb.get_next_task = AsyncMock(return_value=None)
    mdb.is_connected = AsyncMock(return_value=True)
    mdb.get_latest_project_task = AsyncMock(return_value=None)
    mdb.get_task = AsyncMock(return_value=None)
    mdb.update_job_metadata = AsyncMock(return_value=True)
    return mdb


@pytest.fixture
def app(mock_db):
    server = HTTPServer(mock_db)
    return server.app


@pytest.mark.asyncio
async def test_health_check(aiohttp_client, app):
    client = await aiohttp_client(app)
    resp = await client.get("/health")
    assert resp.status == 200
    data = await resp.json()
    assert data["status"] == "ok"


@pytest.mark.asyncio
async def test_register_host_success(aiohttp_client, app, mock_db):
    mock_db.upsert_host.return_value = True
    client = await aiohttp_client(app)
    payload = {
        "worker_id": "w1",
        "ip_address": "1.1.1.1",
        "ram_gb": 1.0,
        "storage_gb": 1.0,
        "cpu_cores": 1,
    }
    resp = await client.post("/register", json=payload)
    assert resp.status == 200
    assert (await resp.json())["status"] == "ok"


@pytest.mark.asyncio
async def test_register_host_invalid_json(aiohttp_client, app):
    client = await aiohttp_client(app)
    resp = await client.post("/register", data="not-json")
    assert resp.status == 400


@pytest.mark.asyncio
async def test_submit_job_no_nodes(aiohttp_client, app, mock_db):
    mock_db.get_best_host.return_value = None
    mock_db.get_all_hosts.return_value = []
    client = await aiohttp_client(app)
    payload = {"job_name": "j1", "project_name": "p1", "version_hash": "h1"}
    resp = await client.post("/submit", json=payload)
    assert resp.status == 503


@pytest.mark.asyncio
async def test_submit_job_invalid_payload(aiohttp_client, app, mock_db):
    mock_db.get_best_host.return_value = {"worker_id": "w1", "cpu_cores": 4}
    mock_db.get_all_hosts.return_value = [
        {"worker_id": "w1", "is_active": True, "cpu_cores": 4, "ram_gb": 8.0}
    ]
    client = await aiohttp_client(app)
    resp = await client.post("/submit", json={})
    assert resp.status == 400


@pytest.mark.asyncio
async def test_get_hosts(aiohttp_client, app, mock_db):
    mock_db.get_all_hosts.return_value = [{"worker_id": "w1"}]
    client = await aiohttp_client(app)
    resp = await client.get("/hosts")
    assert resp.status == 200


@pytest.mark.asyncio
async def test_update_task_status_not_found(aiohttp_client, app, mock_db):
    mock_db.update_task_status.return_value = False
    client = await aiohttp_client(app)
    resp = await client.post("/tasks/t1/status", json={"status": "DONE"})
    assert resp.status == 404


@pytest.mark.asyncio
async def test_get_next_task_missing_param(aiohttp_client, app):
    client = await aiohttp_client(app)
    resp = await client.get("/tasks/next")
    assert resp.status == 400


@pytest.mark.asyncio
async def test_upload_job_missing_fields(aiohttp_client, app):
    client = await aiohttp_client(app)
    resp = await client.post("/jobs/upload", data="not-multipart")
    assert resp.status == 400


@pytest.mark.asyncio
async def test_upload_job_success(aiohttp_client, mock_db, tmp_path):
    mock_db.update_job_metadata.return_value = True
    server = HTTPServer(mock_db)
    server.jobs_dir = tmp_path / "jobs"
    server.jobs_dir.mkdir(parents=True, exist_ok=True)
    client = await aiohttp_client(server.app)
    data = aiohttp.FormData()
    data.add_field("project_name", "p1")
    data.add_field("version_hash", "h1")
    data.add_field("package", b"data", filename="pkg.tar.gz")
    resp = await client.post("/jobs/upload", data=data)
    assert resp.status == 200
    payload = await resp.json()
    assert payload["package_url"] == "/jobs/p1/h1/pkg.tar.gz"
    mock_db.update_job_metadata.assert_awaited_once_with(
        "p1", "h1", "/jobs/p1/h1/pkg.tar.gz"
    )


@pytest.mark.asyncio
async def test_update_job_metadata(aiohttp_client, app, mock_db):
    mock_db.get_job_metadata.return_value = {
        "project_name": "proj",
        "latest_hash": "abc123",
        "package_url": "/jobs/proj/abc123/pkg.tgz",
        "version": 2,
    }
    client = await aiohttp_client(app)
    resp = await client.post(
        "/jobs/proj/metadata",
        json={"latest_hash": "abc123", "package_location": "/jobs/proj/abc123/pkg.tgz"},
    )
    assert resp.status == 200
    mock_db.update_job_metadata.assert_awaited_once_with(
        "proj", "abc123", "/jobs/proj/abc123/pkg.tgz"
    )


@pytest.mark.asyncio
async def test_project_state_api(aiohttp_client, app, mock_db):
    mock_db.set_project_state.return_value = True
    mock_db.get_project_state.return_value = {"key": "k1", "value": "v1"}
    mock_db.list_project_state.return_value = {"k1": "v1"}
    mock_db.get_task.return_value = {"task_id": "t1", "project_name": "p1"}

    client = await aiohttp_client(app)
    headers = {"X-Sage-Task-ID": "t1"}

    # Set
    resp = await client.post("/state/p1/k1", json={"value": "v1"}, headers=headers)
    assert resp.status == 200

    # Get
    resp = await client.get("/state/p1/k1", headers=headers)
    assert resp.status == 200
    data = await resp.json()
    assert data["data"]["value"] == "v1"

    # List
    resp = await client.get("/state/p1", headers=headers)
    assert resp.status == 200


@pytest.mark.asyncio
async def test_delete_host_api(aiohttp_client, app, mock_db):
    mock_db.delete_host.return_value = True
    client = await aiohttp_client(app)

    resp = await client.delete("/hosts/w1")
    assert resp.status == 200
    data = await resp.json()
    assert data["status"] == "ok"
    mock_db.delete_host.assert_called_with("w1")


@pytest.mark.asyncio
async def test_delete_host_not_found(aiohttp_client, app, mock_db):
    mock_db.delete_host.return_value = False
    client = await aiohttp_client(app)

    resp = await client.delete("/hosts/w_missing")
    assert resp.status == 404
    data = await resp.json()
    assert data["status"] == "error"


@pytest.mark.asyncio
async def test_heartbeat_on_terminal_task_returns_200(aiohttp_client, app, mock_db):
    """Heartbeat on a reaped/terminal task should return 200 (stale), not 404."""
    mock_db.update_task_status.return_value = False  # task already FAILED
    client = await aiohttp_client(app)

    resp = await client.post(
        "/task/t-reaped/status",
        json={"status": "RUNNING", "heartbeat": True},
    )
    assert resp.status == 200
    data = await resp.json()
    assert data["status"] == "ok"
    assert data.get("stale") is True


@pytest.mark.asyncio
async def test_non_heartbeat_on_missing_task_returns_404(aiohttp_client, app, mock_db):
    """Non-heartbeat update on missing task should still return 404."""
    mock_db.update_task_status.return_value = False
    client = await aiohttp_client(app)

    resp = await client.post(
        "/task/t-missing/status",
        json={"status": "COMPLETED", "exit_code": 0},
    )
    assert resp.status == 404


@pytest.mark.asyncio
async def test_swarm_api(aiohttp_client, app, mock_db):
    mock_db.announce_piece.return_value = True
    mock_db.get_peers.return_value = [{"worker_id": "w1", "pieces": [0]}]

    client = await aiohttp_client(app)

    # Announce
    payload = {
        "artifact_id": "a1",
        "worker_id": "w1",
        "piece_index": 0,
        "ip_address": "1.1.1.1",
        "port": 80,
    }
    resp = await client.post("/swarm/announce", json=payload)
    assert resp.status == 200

    # Peers
    resp = await client.get("/swarm/a1/peers")
    assert resp.status == 200
    data = await resp.json()
    assert len(data["peers"]) == 1


@pytest.mark.asyncio
async def test_project_state_access_control(aiohttp_client, app, mock_db):
    client = await aiohttp_client(app)

    # Mock task doesn't exist
    mock_db.get_task.return_value = None
    resp = await client.get("/state/p1/k1", headers={"X-Sage-Task-ID": "invalid"})
    assert resp.status == 403

    # Mock task exists but belongs to different project
    mock_db.get_task.return_value = {"task_id": "t1", "project_name": "other-project"}
    resp = await client.get("/state/p1/k1", headers={"X-Sage-Task-ID": "t1"})
    assert resp.status == 403

    # Mock valid access
    mock_db.get_task.return_value = {"task_id": "t1", "project_name": "p1"}
    mock_db.get_project_state.return_value = {"value": "v1"}
    resp = await client.get("/state/p1/k1", headers={"X-Sage-Task-ID": "t1"})
    assert resp.status == 200


@pytest.mark.asyncio
async def test_messaging_api(aiohttp_client, app, mock_db):
    mock_db.get_task.return_value = {"task_id": "t1", "project_name": "p1"}
    client = await aiohttp_client(app)
    headers = {"X-Sage-Task-ID": "t1"}

    # Subscribe in background
    async def subscribe():
        resp = await client.get("/message/p1/chan1", headers=headers)
        assert resp.status == 200
        return await resp.json()

    sub_task = asyncio.create_task(subscribe())
    await asyncio.sleep(0.1)  # Ensure subscriber is ready

    # Publish
    resp = await client.post(
        "/message/p1/chan1", json={"payload": {"msg": "hello"}}, headers=headers
    )
    assert resp.status == 200

    data = await sub_task
    assert len(data["messages"]) == 1
    assert data["messages"][0]["payload"]["msg"] == "hello"


@pytest.mark.asyncio
async def test_submit_workflow(aiohttp_client, app, mock_db):
    mock_db.get_best_host.return_value = {"worker_id": "w1", "cpu_cores": 4}
    mock_db.get_all_hosts.return_value = [
        {"worker_id": "w1", "is_active": True, "cpu_cores": 4, "ram_gb": 8.0}
    ]
    client = await aiohttp_client(app)

    payload = {
        "project_name": "wf-proj",
        "package_location": "/pkg.tgz",
        "tasks": [
            {"job_name": "t1", "type": "JOB"},
            {"job_name": "t2", "type": "JOB", "depends_on": ["t1"]},
        ],
    }

    resp = await client.post("/submit", json=payload)
    assert resp.status == 200
    data = await resp.json()
    assert len(data["task_ids"]) == 2
    assert mock_db.create_task.call_count == 2

    # Verify status of second task (should be WAITING)
    args = mock_db.create_task.call_args_list[1][0][0]
    assert args["status"] == "WAITING"
    assert args["depends_on"] == ["t1"]
