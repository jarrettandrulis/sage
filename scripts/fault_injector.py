#!/usr/bin/env python3
"""
Fault Injector for Sage Network reliability testing.
Provides HTTP request dropping/delaying (via proxy) and random process killing.
"""

import argparse
import asyncio
import logging
import os
import random
import signal
import sys
import time
from typing import Optional

import aiohttp
from aiohttp import web
import psutil

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] fault_injector: %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger(__name__)


class FaultInjectorProxy:
    def __init__(self, target_url: str, drop_rate: float = 0.0, delay_ms: int = 0):
        self.target_url = target_url.rstrip("/")
        self.drop_rate = drop_rate
        self.delay_ms = delay_ms
        self.session: Optional[aiohttp.ClientSession] = None

    async def start(self):
        self.session = aiohttp.ClientSession()

    async def stop(self):
        if self.session:
            await self.session.close()

    async def handle_request(self, request: web.Request):
        # 1. Simulate drop
        if random.random() < self.drop_rate:
            logger.warning(f"Dropping request: {request.method} {request.path}")
            return web.Response(status=503, text="Fault Injected: Service Unavailable")

        # 2. Simulate delay
        if self.delay_ms > 0:
            logger.debug(
                f"Delaying request: {request.method} {request.path} by {self.delay_ms}ms"
            )
            await asyncio.sleep(self.delay_ms / 1000.0)

        # 3. Forward request
        url = f"{self.target_url}{request.path}"
        if request.query_string:
            url += f"?{request.query_string}"

        method = request.method
        data = await request.read()
        headers = {
            k: v
            for k, v in request.headers.items()
            if k.lower() not in ("host", "content-length")
        }

        try:
            async with self.session.request(
                method, url, data=data, headers=headers, allow_redirects=False
            ) as resp:
                resp_headers = {
                    k: v
                    for k, v in resp.headers.items()
                    if k.lower()
                    not in ("transfer-encoding", "content-encoding", "content-length")
                }
                body = await resp.read()
                return web.Response(body=body, status=resp.status, headers=resp_headers)
        except Exception as e:
            logger.error(f"Error forwarding request to {url}: {e}")
            return web.Response(status=502, text=f"Fault Injected: Bad Gateway - {e}")


async def process_killer_loop(
    process_name_pattern: str, interval: float, kill_probability: float
):
    """Periodically kills processes matching the pattern."""
    while True:
        await asyncio.sleep(interval)

        # Find matching processes
        targets = []
        for proc in psutil.process_iter(["pid", "name", "cmdline"]):
            try:
                # Check name or cmdline
                name = proc.info["name"] or ""
                cmdline = " ".join(proc.info["cmdline"] or [])
                if process_name_pattern in name or process_name_pattern in cmdline:
                    # Don't kill ourselves
                    if proc.pid != os.getpid():
                        targets.append(proc)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue

        if targets and random.random() < kill_probability:
            target = random.choice(targets)
            try:
                logger.warning(f"Killing process: {target.pid} ({target.name()})")
                target.kill()
            except (psutil.NoSuchProcess, psutil.AccessDenied) as e:
                logger.error(f"Failed to kill process {target.pid}: {e}")


async def run_fault_injector(args):
    # Initialize Proxy
    proxy = FaultInjectorProxy(args.target_url, args.drop_rate, args.delay_ms)
    await proxy.start()

    app = web.Application()
    app.router.add_route("*", "/{path:.*}", proxy.handle_request)

    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", args.port)

    logger.info(
        f"Fault Injector Proxy started on port {args.port} forwarding to {args.target_url}"
    )
    logger.info(f"Settings: drop_rate={args.drop_rate}, delay_ms={args.delay_ms}")

    await site.start()

    # Initialize Process Killer
    killer_task = None
    if args.kill_pattern:
        logger.info(
            f"Process killer active for pattern '{args.kill_pattern}' every {args.kill_interval}s with prob {args.kill_probability}"
        )
        killer_task = asyncio.create_task(
            process_killer_loop(
                args.kill_pattern, args.kill_interval, args.kill_probability
            )
        )

    try:
        # Keep running until interrupted
        while True:
            await asyncio.sleep(1)
    except asyncio.CancelledError:
        pass
    finally:
        if killer_task:
            killer_task.cancel()
        await runner.cleanup()
        await proxy.stop()


def main():
    parser = argparse.ArgumentParser(description="Sage Fault Injector")
    parser.add_argument("--port", type=int, default=8888, help="Proxy listen port")
    parser.add_argument(
        "--target-url", default="http://localhost:54321", help="Target Sage Server URL"
    )
    parser.add_argument(
        "--drop-rate",
        type=float,
        default=0.0,
        help="Probability of dropping requests (0.0-1.0)",
    )
    parser.add_argument(
        "--delay-ms",
        type=int,
        default=0,
        help="Delay in milliseconds to add to each request",
    )
    parser.add_argument(
        "--kill-pattern",
        help="Process name or cmdline pattern to kill (e.g., 'sagent')",
    )
    parser.add_argument(
        "--kill-interval",
        type=float,
        default=10.0,
        help="Interval between kill checks in seconds",
    )
    parser.add_argument(
        "--kill-probability",
        type=float,
        default=0.5,
        help="Probability of killing a process during a check",
    )

    args = parser.parse_args()

    try:
        asyncio.run(run_fault_injector(args))
    except KeyboardInterrupt:
        logger.info("Fault Injector stopped by user")


if __name__ == "__main__":
    main()
