#!/usr/bin/env python3
"""
Host-side mDNS announcer for Sage services running in containers.
This script bridges the gap between container networks and the LAN for discovery.
"""

import argparse
import asyncio
import logging
import signal
import socket
import sys
from pathlib import Path

# Add sage_server to path to reuse ServiceDiscovery if needed
# but for a standalone script it's safer to just implement what we need.
from zeroconf import ServiceInfo
from zeroconf.asyncio import AsyncZeroconf

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger("mdns-announcer")


async def announce(ip, port, name, service_type):
    zeroconf = AsyncZeroconf()

    info = ServiceInfo(
        service_type,
        f"{name}.{service_type}",
        addresses=[socket.inet_aton(ip)],
        port=port,
        properties={"version": "1.0"},
        server=f"{socket.gethostname()}.local.",
    )

    logger.info(f"Announcing {name} at {ip}:{port} ({service_type})")
    await zeroconf.async_register_service(info)

    try:
        while True:
            await asyncio.sleep(1)
    except asyncio.CancelledError:
        logger.info(f"Stopping announcement for {name}")
        await zeroconf.async_unregister_service(info)
        await zeroconf.async_close()


async def main():
    parser = argparse.ArgumentParser(description="Sage mDNS Announcer")
    parser.add_argument("--ip", required=True, help="IP address to announce")
    args = parser.parse_args()

    # We announce both Server and Store
    tasks = [
        announce(args.ip, 54321, "Sage Server", "_sage._tcp.local."),
        announce(args.ip, 54322, "Sage Store", "_sage-store._tcp.local."),
    ]

    loop = asyncio.get_running_loop()
    stop_event = asyncio.Event()

    def signal_handler():
        stop_event.set()

    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, signal_handler)

    try:
        await asyncio.gather(*tasks, return_exceptions=True)
    except Exception as e:
        logger.error(f"Announcer error: {e}")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
