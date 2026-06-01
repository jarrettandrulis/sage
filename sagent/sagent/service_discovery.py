"""
Handles service discovery for Sagent using mDNS (zeroconf).
"""

import asyncio
import logging
import os
import socket
from typing import Optional

from zeroconf import ServiceInfo, ServiceListener as ZCServiceListener
from zeroconf.asyncio import AsyncServiceBrowser, AsyncServiceInfo, AsyncZeroconf

logger = logging.getLogger(__name__)


def get_ip_address() -> str:
    """Get primary IP address. SAGE_LAN_PROBE_IP overrides the probe target."""
    target = os.environ.get("SAGE_LAN_PROBE_IP", "8.8.8.8")
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect((target, 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


def _expected_cluster_id() -> Optional[str]:
    return os.environ.get("SAGE_CLUSTER_ID") or None


async def _validate_health(url: str, timeout: float = 2.0) -> bool:
    """Confirm a candidate URL answers /health quickly."""

    def _do() -> bool:
        try:
            import requests

            return requests.get(f"{url}/health", timeout=timeout).status_code < 500
        except Exception:
            return False

    return await asyncio.to_thread(_do)


class ServiceAnnouncer:
    """
    Registers services on the local network.
    """

    def __init__(self, port: int, service_type: str, name: str):
        self.port = port
        self.service_type = service_type
        self.name = name
        self.zeroconf: Optional[AsyncZeroconf] = None
        self.info: Optional[ServiceInfo] = None

    async def register(self):
        """Register the service."""
        ip = get_ip_address()
        self.zeroconf = AsyncZeroconf()
        self.info = ServiceInfo(
            self.service_type,
            f"{self.name}.{self.service_type}",
            addresses=[socket.inet_aton(ip)],
            port=self.port,
            server=f"{socket.gethostname()}.local.",
        )
        await self.zeroconf.async_register_service(self.info)
        logger.info(f"Registered service {self.name} at {ip}:{self.port}")

    async def unregister(self):
        """Unregister the service."""
        if self.zeroconf and self.info:
            await self.zeroconf.async_unregister_service(self.info)
            await self.zeroconf.async_close()
            self.zeroconf = None
            self.info = None
            logger.info(f"Unregistered service {self.name}")


class P2PDiscovery:
    """
    Browses for other P2P nodes on the local network.
    """

    def __init__(self):
        self.zeroconf: Optional[AsyncZeroconf] = None
        self.browser = None
        self.peers = {}  # worker_id -> {"ip": ip, "port": port, "last_seen": timestamp}
        self.lock = asyncio.Lock()

    async def start(self):
        """Start browsing for P2P peers."""
        self.zeroconf = AsyncZeroconf()
        listener = P2PListener(self)
        self.browser = AsyncServiceBrowser(
            self.zeroconf.zeroconf, "_sage-p2p._tcp.local.", listener
        )
        logger.info("Started browsing for P2P peers")

    async def stop(self):
        """Stop browsing."""
        if self.zeroconf:
            await self.zeroconf.async_close()
            self.zeroconf = None
            self.browser = None
            logger.info("Stopped browsing for P2P peers")

    async def update_peer(self, name: str, info: AsyncServiceInfo, active: bool = True):
        """Update the local peer list."""
        async with self.lock:
            worker_id = name.split(".")[0]
            if active and info.addresses:
                ip = socket.inet_ntoa(info.addresses[0])
                self.peers[worker_id] = {
                    "ip": ip,
                    "port": info.port,
                    "last_seen": asyncio.get_event_loop().time(),
                }
                logger.debug(f"P2P Peer updated: {worker_id} at {ip}:{info.port}")
            else:
                self.peers.pop(worker_id, None)
                logger.debug(f"P2P Peer removed: {worker_id}")

    async def get_peers(self):
        """Return a copy of the current peer list."""
        async with self.lock:
            # Filter out stale peers (if any)
            now = asyncio.get_event_loop().time()
            self.peers = {
                wid: p for wid, p in self.peers.items() if now - p["last_seen"] < 3600
            }
            return self.peers.copy()


class P2PListener(ZCServiceListener):
    """
    Listener for P2P services.
    """

    def __init__(self, discovery: P2PDiscovery):
        self.discovery = discovery

    def add_service(self, zc, type_, name):
        asyncio.create_task(self._async_add(zc, type_, name))

    async def _async_add(self, zc, type_, name):
        info = AsyncServiceInfo(type_, name)
        if await info.async_request(zc, 3000):
            await self.discovery.update_peer(name, info, active=True)

    def remove_service(self, zc, type_, name):
        asyncio.create_task(self.discovery.update_peer(name, None, active=False))

    def update_service(self, zc, type_, name):
        pass


class _Collector(ZCServiceListener):
    """Buffers every matching service info we see during a browse window."""

    def __init__(self) -> None:
        self.results: list = []

    def remove_service(self, zeroconf, type, name):  # noqa: D401
        pass

    def update_service(self, zeroconf, type, name):  # noqa: D401
        pass

    def add_service(self, zeroconf, type, name):  # noqa: D401
        asyncio.create_task(self._fetch(zeroconf, type, name))

    async def _fetch(self, zeroconf, type, name):
        info = AsyncServiceInfo(type, name)
        if await info.async_request(zeroconf, 2000) and info.addresses:
            self.results.append(info)


def _candidates(info: AsyncServiceInfo):
    """Yield (url, cluster_id) for every address attached to a ServiceInfo."""
    props = info.properties or {}
    raw_cluster = props.get(b"cluster_id") if isinstance(props, dict) else None
    cluster_id = raw_cluster.decode("utf-8", "replace") if raw_cluster else None
    for addr in info.addresses or []:
        try:
            ip = socket.inet_ntoa(addr)
        except OSError:
            continue
        yield f"http://{ip}:{info.port}", cluster_id


class ServiceDiscovery:
    """Discovers Sage services on the local network with cluster_id pinning."""

    def __init__(self):
        self.zeroconf: Optional[AsyncZeroconf] = None

    async def discover_service(
        self, service_type: str, timeout: int = 10
    ) -> Optional[str]:
        """Browse mDNS in two short passes, filter by cluster_id, validate /health."""
        expected_cluster = _expected_cluster_id()
        # Two attempts beat one long wait — multicast packet loss is common.
        attempts = 2 if timeout >= 4 else 1
        per_attempt = max(1.0, timeout / attempts)
        seen: set = set()

        for attempt in range(attempts):
            zeroconf = AsyncZeroconf()
            collector = _Collector()
            try:
                AsyncServiceBrowser(zeroconf.zeroconf, service_type, collector)
                logger.info(
                    "Browsing for %s (%.1fs, attempt %d/%d)",
                    service_type,
                    per_attempt,
                    attempt + 1,
                    attempts,
                )
                deadline = asyncio.get_event_loop().time() + per_attempt
                while asyncio.get_event_loop().time() < deadline:
                    await asyncio.sleep(0.15)

                for info in collector.results:
                    for url, cluster_id in _candidates(info):
                        if url in seen:
                            continue
                        seen.add(url)
                        if (
                            expected_cluster
                            and cluster_id
                            and cluster_id != expected_cluster
                        ):
                            logger.debug(
                                "Skipping %s: cluster_id %s != %s",
                                url,
                                cluster_id,
                                expected_cluster,
                            )
                            continue
                        if await _validate_health(url):
                            logger.info("Discovered %s at %s", service_type, url)
                            return url
                        logger.debug("Discarding %s: /health did not respond", url)
            finally:
                await zeroconf.async_close()

        logger.warning("No usable %s found after %d attempts", service_type, attempts)
        return None

    async def discover_server(self, timeout: int = 10) -> Optional[str]:
        return await self.discover_service("_sage._tcp.local.", timeout)

    async def discover_store(self, timeout: int = 10) -> Optional[str]:
        return await self.discover_service("_sage-store._tcp.local.", timeout)
