"""
Sage Sidecar - Local companion for compute tasks.
Provides local API for shared state and inter-task communication.
"""

import asyncio
import argparse
import logging
import signal
import sys
from typing import Optional
from aiohttp import web, ClientSession

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger("sage_sidecar")


class SidecarServer:
    """
    Local HTTP server providing API for the compute task.
    """

    def __init__(self, port: int, project_name: str, task_id: str, server_url: str):
        self.port = port
        self.project_name = project_name
        self.task_id = task_id
        self.server_url = server_url.rstrip("/")
        self.app = web.Application()
        self._setup_routes()
        self.runner = None
        self.session: Optional[ClientSession] = None

    def _setup_routes(self):
        self.app.router.add_get("/health", self.handle_health)
        self.app.router.add_get("/info", self.handle_info)

        # Progress / Log / Status API (task → sidecar → server)
        self.app.router.add_post("/progress", self.handle_progress)
        self.app.router.add_post("/status", self.handle_status)
        self.app.router.add_post("/log", self.handle_log)

        # State API (Local Proxy)
        self.app.router.add_get("/state/{key}", self.handle_get_state)
        self.app.router.add_post("/state/{key}", self.handle_set_state)
        self.app.router.add_get("/state", self.handle_list_state)

        # Messaging API (Local Proxy)
        self.app.router.add_post("/message/{channel}", self.handle_publish)
        self.app.router.add_get("/message/{channel}", self.handle_subscribe)

    async def _get_session(self) -> ClientSession:
        if self.session is None or self.session.closed:
            self.session = ClientSession()
        return self.session

    async def handle_health(self, request):
        return web.json_response({"status": "ok"})

    async def handle_info(self, request):
        return web.json_response(
            {
                "project_name": self.project_name,
                "task_id": self.task_id,
                "server_url": self.server_url,
                "version": "0.1.0",
            }
        )

    async def handle_get_state(self, request):
        key = request.match_info.get("key")
        session = await self._get_session()
        url = f"{self.server_url}/state/{self.project_name}/{key}"
        headers = {"X-Sage-Task-ID": self.task_id}
        try:
            async with session.get(url, headers=headers) as resp:
                data = await resp.json()
                return web.json_response(data, status=resp.status)
        except Exception as e:
            return web.json_response({"status": "error", "message": str(e)}, status=500)

    async def handle_set_state(self, request):
        key = request.match_info.get("key")
        try:
            body = await request.json()
        except Exception:
            return web.json_response(
                {"status": "error", "message": "Invalid JSON"}, status=400
            )

        session = await self._get_session()
        url = f"{self.server_url}/state/{self.project_name}/{key}"
        headers = {"X-Sage-Task-ID": self.task_id}
        try:
            async with session.post(url, json=body, headers=headers) as resp:
                data = await resp.json()
                return web.json_response(data, status=resp.status)
        except Exception as e:
            return web.json_response({"status": "error", "message": str(e)}, status=500)

    async def handle_list_state(self, request):
        session = await self._get_session()
        url = f"{self.server_url}/state/{self.project_name}"
        headers = {"X-Sage-Task-ID": self.task_id}
        try:
            async with session.get(url, headers=headers) as resp:
                data = await resp.json()
                return web.json_response(data, status=resp.status)
        except Exception as e:
            return web.json_response({"status": "error", "message": str(e)}, status=500)

    async def handle_publish(self, request):
        channel = request.match_info.get("channel")
        try:
            body = await request.json()
        except Exception:
            return web.json_response(
                {"status": "error", "message": "Invalid JSON"}, status=400
            )

        session = await self._get_session()
        url = f"{self.server_url}/message/{self.project_name}/{channel}"
        headers = {"X-Sage-Task-ID": self.task_id}
        try:
            async with session.post(url, json=body, headers=headers) as resp:
                data = await resp.json()
                return web.json_response(data, status=resp.status)
        except Exception as e:
            return web.json_response({"status": "error", "message": str(e)}, status=500)

    async def handle_progress(self, request):
        try:
            body = await request.json()
        except Exception:
            return web.json_response(
                {"status": "error", "message": "Invalid JSON"}, status=400
            )

        progress_pct = body.get("progress_pct", 0.0)
        # Server expects progress in 0.0–1.0 scale
        progress = max(0.0, min(1.0, float(progress_pct) / 100.0))

        session = await self._get_session()
        url = f"{self.server_url}/task/{self.task_id}/progress"
        try:
            async with session.post(url, json={"progress": progress}) as resp:
                data = await resp.json()
                return web.json_response(data, status=resp.status)
        except Exception as e:
            logger.warning(f"Failed to forward progress to server: {e}")
            return web.json_response({"status": "error", "message": str(e)}, status=500)

    async def handle_status(self, request):
        try:
            body = await request.json()
        except Exception:
            return web.json_response(
                {"status": "error", "message": "Invalid JSON"}, status=400
            )

        completion_status = body.get("completion_status", "")
        session = await self._get_session()
        url = f"{self.server_url}/task/{self.task_id}/sidecar/status"
        try:
            async with session.post(
                url, json={"completion_status": completion_status}
            ) as resp:
                data = await resp.json()
                return web.json_response(data, status=resp.status)
        except Exception as e:
            logger.warning(f"Failed to forward status to server: {e}")
            return web.json_response({"status": "error", "message": str(e)}, status=500)

    async def handle_log(self, request):
        try:
            body = await request.json()
        except Exception:
            return web.json_response(
                {"status": "error", "message": "Invalid JSON"}, status=400
            )

        line = body.get("line", "")
        logger.info(f"[task-log] {line}")
        return web.json_response({"status": "ok"})

    async def handle_subscribe(self, request):
        channel = request.match_info.get("channel")
        session = await self._get_session()
        url = f"{self.server_url}/message/{self.project_name}/{channel}"
        headers = {"X-Sage-Task-ID": self.task_id}
        try:
            # Long-polling request to upstream
            async with session.get(url, headers=headers, timeout=35.0) as resp:
                data = await resp.json()
                return web.json_response(data, status=resp.status)
        except asyncio.TimeoutError:
            return web.json_response({"status": "ok", "messages": []})
        except Exception as e:
            return web.json_response({"status": "error", "message": str(e)}, status=500)

    async def start(self):
        self.runner = web.AppRunner(self.app)
        await self.runner.setup()
        site = web.TCPSite(self.runner, "127.0.0.1", self.port)
        await site.start()
        logger.info(
            f"Sage Sidecar listening on 127.0.0.1:{self.port} (Project: {self.project_name})"
        )

    async def stop(self):
        if self.session:
            await self.session.close()
        if self.runner:
            await self.runner.cleanup()
            logger.info("Sage Sidecar stopped")


async def main():
    parser = argparse.ArgumentParser(description="Sage Sidecar")
    parser.add_argument(
        "--port", type=int, default=54323, help="Local port to listen on"
    )
    parser.add_argument("--project", type=str, required=True, help="Project name")
    parser.add_argument("--task-id", type=str, required=True, help="Task ID")
    parser.add_argument("--server", type=str, required=True, help="Sage Server URL")

    args = parser.parse_args()

    server = SidecarServer(args.port, args.project, args.task_id, args.server)

    # Signal handling
    loop = asyncio.get_event_loop()
    stop_event = asyncio.Event()

    def shutdown():
        stop_event.set()

    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, shutdown)

    try:
        await server.start()
        await stop_event.wait()
    finally:
        await server.stop()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
