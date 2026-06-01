import asyncio
import pytest
from aiohttp import web, ClientSession
from sage_sidecar.main import SidecarServer


# Mock Sage Server with Pub/Sub hub logic
class MockServer:
    def __init__(self):
        self.message_hubs = {}
        self.app = web.Application()
        self.app.router.add_post("/message/{project}/{channel}", self.handle_publish)
        self.app.router.add_get("/message/{project}/{channel}", self.handle_subscribe)
        self.app.router.add_get(
            "/health", lambda r: web.json_response({"status": "ok"})
        )

    async def handle_publish(self, request):
        project = request.match_info.get("project")
        channel = request.match_info.get("channel")
        data = await request.json()

        key = (project, channel)
        if key in self.message_hubs:
            for q in self.message_hubs[key]:
                await q.put(data["payload"])
        return web.json_response({"status": "ok"})

    async def handle_subscribe(self, request):
        project = request.match_info.get("project")
        channel = request.match_info.get("channel")

        q = asyncio.Queue()
        key = (project, channel)
        if key not in self.message_hubs:
            self.message_hubs[key] = []
        self.message_hubs[key].append(q)

        try:
            msg = await asyncio.wait_for(q.get(), timeout=5.0)
            return web.json_response({"status": "ok", "messages": [{"payload": msg}]})
        except asyncio.TimeoutError:
            return web.json_response({"status": "ok", "messages": []})
        finally:
            self.message_hubs[key].remove(q)


@pytest.mark.asyncio
async def test_sidecar_e2e_communication(aiohttp_client):
    # 1. Start Mock Server
    mock_srv = MockServer()
    server = await aiohttp_client(mock_srv.app)
    server_url = f"http://{server.host}:{server.port}"

    # 2. Start two Sidecars for the same project
    sc1 = SidecarServer(port=0, project_name="p1", task_id="t1", server_url=server_url)
    sc2 = SidecarServer(port=0, project_name="p1", task_id="t2", server_url=server_url)

    client1 = await aiohttp_client(sc1.app)
    client2 = await aiohttp_client(sc2.app)

    # 3. Task B (SC2) subscribes
    async def task_b_logic():
        resp = await client2.get("/message/chat")
        assert resp.status == 200
        data = await resp.json()
        return data["messages"][0]["payload"]

    sub_task = asyncio.create_task(task_b_logic())
    await asyncio.sleep(0.1)

    # 4. Task A (SC1) publishes
    resp = await client1.post("/message/chat", json={"payload": "ping"})
    assert resp.status == 200

    # 5. Verify Task B received it
    received_msg = await sub_task
    assert received_msg == "ping"
