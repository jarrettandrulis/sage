"""Sage server/store discovery for the CLI.

Resolution order, for both server and store:
    1. SAGE_SERVER_URL / SAGE_STORE_URL env var (most explicit, never validated).
    2. `~/.sage/config` (written by `sage install-cli`).
    3. mDNS, validated against /health. If $SAGE_CLUSTER_ID is set or
       `~/.sage/config` contains a cluster_id, results from a different cluster
       are rejected.
    4. localhost on the default port (last-ditch fallback).

mDNS is intentionally retried twice with short browses (1.5s each) rather
than one long wait — multicast packets get dropped often, especially under
load. Each result is validated by calling /health so we never hand back a
URL the user can't actually talk to.
"""

import asyncio
import concurrent.futures
import logging
import os
import socket
from pathlib import Path
from typing import Iterable, Optional, Tuple

from zeroconf import ServiceListener as ZCServiceListener
from zeroconf.asyncio import AsyncServiceBrowser, AsyncServiceInfo, AsyncZeroconf

logger = logging.getLogger(__name__)

SERVER_TYPE = "_sage._tcp.local."
STORE_TYPE = "_sage-store._tcp.local."
CONFIG_PATH = Path.home() / ".sage" / "config"
HEALTH_TIMEOUT_SEC = 2.0


def _config_get(key: str) -> Optional[str]:
    if not CONFIG_PATH.exists():
        return None
    try:
        for line in CONFIG_PATH.read_text().splitlines():
            line = line.strip()
            if line.startswith(f"{key}="):
                return line.split("=", 1)[1].strip().strip('"').strip("'") or None
    except Exception:
        return None
    return None


def _expected_cluster_id() -> Optional[str]:
    return os.environ.get("SAGE_CLUSTER_ID") or _config_get("SAGE_CLUSTER_ID")


def _validate_health(url: str) -> bool:
    """Best-effort: confirm `url` answers /health within HEALTH_TIMEOUT_SEC.

    Uses the same CA bundle resolution as the rest of the CLI so https://
    services are validated against the pinned cluster CA when one exists.
    """
    try:
        from sage_cli._http import resolve_ca_bundle
        import requests

        return (
            requests.get(
                f"{url}/health",
                timeout=HEALTH_TIMEOUT_SEC,
                verify=resolve_ca_bundle(),
            ).status_code
            < 500
        )
    except Exception:
        return False


class _Collector(ZCServiceListener):
    """Collects every matching service info we see during a browse window."""

    def __init__(self) -> None:
        self.results: list = []

    def remove_service(self, zc, type_, name):  # noqa: D401
        pass

    def update_service(self, zc, type_, name):  # noqa: D401
        pass

    def add_service(self, zc, type_, name):  # noqa: D401
        asyncio.create_task(self._fetch(zc, type_, name))

    async def _fetch(self, zc, type_, name):
        info = AsyncServiceInfo(type_, name)
        if await info.async_request(zc, 2000) and info.addresses:
            self.results.append(info)


def _candidates_from_info(
    info: AsyncServiceInfo,
) -> Iterable[Tuple[str, Optional[str]]]:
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


async def _browse_once(service_type: str, timeout: float) -> list:
    zeroconf = AsyncZeroconf()
    collector = _Collector()
    try:
        AsyncServiceBrowser(zeroconf.zeroconf, service_type, collector)
        deadline = asyncio.get_event_loop().time() + timeout
        while asyncio.get_event_loop().time() < deadline:
            await asyncio.sleep(0.15)
        return list(collector.results)
    finally:
        await zeroconf.async_close()


async def _discover_async(
    service_type: str, total_timeout: float = 5.0
) -> Optional[str]:
    """Browse mDNS, retry on miss, validate each candidate."""
    expected_cluster = _expected_cluster_id()
    seen: set = set()

    attempts = 2 if total_timeout >= 3.0 else 1
    per_attempt = total_timeout / attempts

    for _ in range(attempts):
        infos = await _browse_once(service_type, per_attempt)
        for info in infos:
            for url, cluster_id in _candidates_from_info(info):
                if url in seen:
                    continue
                seen.add(url)
                if expected_cluster and cluster_id and cluster_id != expected_cluster:
                    logger.debug(
                        "Skipping %s: cluster_id %s != expected %s",
                        url,
                        cluster_id,
                        expected_cluster,
                    )
                    continue
                if _validate_health(url):
                    return url
                logger.debug("Discarding %s: /health did not respond", url)
    return None


def _discover_sync(service_type: str, timeout: float = 5.0) -> Optional[str]:
    """Run async discovery from sync code, even when an event loop is active."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(_discover_async(service_type, timeout))

    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
        return executor.submit(
            lambda: asyncio.run(_discover_async(service_type, timeout))
        ).result(timeout=timeout + 2)


def _resolve(
    env_var: str, config_key: str, service_type: str, default_port: int, timeout: float
) -> Optional[str]:
    explicit = os.environ.get(env_var)
    if explicit:
        return explicit
    cfg = _config_get(config_key)
    if cfg:
        return cfg
    try:
        url = _discover_sync(service_type, timeout)
        if url:
            return url
    except Exception as e:
        logger.debug(f"mDNS discovery failed for {service_type}: {e}")
    # Last-ditch: try localhost.
    fallback = f"http://localhost:{default_port}"
    if _validate_health(fallback):
        return fallback
    return None


def discover_server(timeout: int = 5) -> Optional[str]:
    """Locate the Sage server URL. See module docstring for resolution order."""
    return _resolve("SAGE_SERVER_URL", "SAGE_SERVER_URL", SERVER_TYPE, 54321, timeout)


def discover_store(timeout: int = 5) -> Optional[str]:
    """Locate the Sage store URL. See module docstring for resolution order."""
    return _resolve("SAGE_STORE_URL", "SAGE_STORE_URL", STORE_TYPE, 54322, timeout)


def discover_p2p(timeout: int = 5) -> Optional[str]:
    """Locate any peer in the Sage P2P swarm. No /health validation."""
    try:
        return _discover_sync("_sage-p2p._tcp.local.", timeout)
    except Exception:
        return None
