import pytest
from aiohttp import web
from sage_sidecar.main import SidecarServer


@pytest.fixture
def mock_server():
    async def set_state(request):
        data = await request.json()
        return web.json_response({"status": "ok", "echo": data})

    async def get_state(request):
        # Simulate HTTPServer behavior which wraps data
        return web.json_response({"status": "ok", "data": {"key": "k1", "value": "v1"}})

    app = web.Application()
    app.router.add_post("/state/{project}/{key}", set_state)
    app.router.add_get("/state/{project}/{key}", get_state)

    async def publish(request):
        return web.json_response({"status": "ok"})

    async def subscribe(request):
        return web.json_response({"status": "ok", "messages": [{"payload": "hi"}]})

    app.router.add_post("/message/{project}/{channel}", publish)
    app.router.add_get("/message/{project}/{channel}", subscribe)

    return app


@pytest.mark.asyncio
async def test_sidecar_state_proxy(aiohttp_client, mock_server):
    # Start mock upstream server
    upstream = await aiohttp_client(mock_server)
    server_url = f"http://{upstream.host}:{upstream.port}"

    # Start sidecar pointing to upstream
    sidecar_server = SidecarServer(
        port=0, project_name="p1", task_id="t1", server_url=server_url
    )
    sidecar_client = await aiohttp_client(sidecar_server.app)

    # Test GET proxy
    resp = await sidecar_client.get("/state/k1")
    assert resp.status == 200
    data = await resp.json()
    assert data["data"]["value"] == "v1"

    # Test POST proxy
    resp = await sidecar_client.post("/state/k1", json={"value": "new-val"})
    assert resp.status == 200
    data = await resp.json()
    assert data["echo"]["value"] == "new-val"


@pytest.mark.asyncio
async def test_sidecar_message_proxy(aiohttp_client, mock_server):
    upstream = await aiohttp_client(mock_server)
    server_url = f"http://{upstream.host}:{upstream.port}"

    sidecar_server = SidecarServer(
        port=0, project_name="p1", task_id="t1", server_url=server_url
    )
    sidecar_client = await aiohttp_client(sidecar_server.app)

    # Test Publish
    resp = await sidecar_client.post("/message/c1", json={"payload": "hello"})
    assert resp.status == 200

    # Test Subscribe
    resp = await sidecar_client.get("/message/c1")
    assert resp.status == 200
    data = await resp.json()
    assert data["messages"][0]["payload"] == "hi"
