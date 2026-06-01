import pytest
from aiohttp import web
from sage_sidecar.main import SidecarServer


@pytest.fixture
def app():
    server = SidecarServer(
        port=0,
        project_name="test-project",
        task_id="test-task",
        server_url="http://fake-server",
    )
    return server.app


@pytest.mark.asyncio
async def test_sidecar_health(aiohttp_client, app):
    client = await aiohttp_client(app)
    resp = await client.get("/health")
    assert resp.status == 200
    data = await resp.json()
    assert data["status"] == "ok"


@pytest.mark.asyncio
async def test_sidecar_info(aiohttp_client, app):
    client = await aiohttp_client(app)
    resp = await client.get("/info")
    assert resp.status == 200
    data = await resp.json()
    assert data["project_name"] == "test-project"
    assert data["task_id"] == "test-task"
