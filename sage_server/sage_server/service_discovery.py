"""mDNS announcement for the Sage Server.

The server advertises itself on every routable IPv4 address it owns so
multi-VLAN / multi-NIC clients can reach it without an ADVERTISE_IP hint.
The TXT record carries `cluster_id` so clients can pin to one cluster on
a LAN that hosts more than one.
"""

import logging
import socket
from typing import Optional

from zeroconf import ServiceInfo
from zeroconf.asyncio import AsyncZeroconf

from sage_api.auth import ca_fingerprint_sha256, signing_public_key_fingerprint
from sage_api.net import get_advertise_ip, get_cluster_id, get_local_ipv4s

logger = logging.getLogger(__name__)


def get_ip_address() -> Optional[str]:
    """Backwards-compatible shim — single primary IP."""
    return get_advertise_ip()


class ServiceDiscovery:
    """Manages the `_sage._tcp.local.` advertisement for the server."""

    def __init__(
        self,
        port: int,
        service_type: str = "_sage._tcp.local.",
        service_name: str = "Sage Server",
    ):
        self.port = port
        self.service_type = service_type
        self.service_name = service_name
        self.zeroconf: Optional[AsyncZeroconf] = None
        self.service_info: Optional[ServiceInfo] = None

    async def register_service(self):
        # Prefer ADVERTISE_IP when set (one explicit address); otherwise
        # announce on every local IPv4 so we are reachable on every NIC.
        explicit = get_advertise_ip()
        all_local = get_local_ipv4s()
        addresses = [explicit] if explicit else all_local
        if not addresses:
            logger.error("No usable IPv4 found — service not registered.")
            return

        properties: dict = {
            "version": "1.0",
            "cluster_id": get_cluster_id(),
        }
        # Publish the cluster CA fingerprint so clients can pin via TOFU.
        cert_fp = ca_fingerprint_sha256()
        if cert_fp:
            properties["cert_fp"] = cert_fp
        # Publish the package-signing public key fingerprint so sagent
        # can verify what it fetches on `upgrade`.
        signing_fp = signing_public_key_fingerprint()
        if signing_fp:
            properties["signing_fp"] = signing_fp

        try:
            self.zeroconf = AsyncZeroconf()
            self.service_info = ServiceInfo(
                self.service_type,
                f"{self.service_name}.{self.service_type}",
                addresses=[socket.inet_aton(ip) for ip in addresses],
                port=self.port,
                properties=properties,
                server=f"{socket.gethostname()}.local.",
            )
            logger.info(
                "Registering %s on %s (port %d, cluster=%s)",
                self.service_name,
                ", ".join(addresses),
                self.port,
                get_cluster_id(),
            )
            await self.zeroconf.async_register_service(self.service_info)
            logger.info("Service registered.")
        except Exception as e:
            logger.error(f"Error registering service: {e}")
            if self.zeroconf:
                await self.zeroconf.async_close()
            self.zeroconf = None

    async def unregister_service(self):
        if self.zeroconf and self.service_info:
            logger.info("Unregistering service.")
            await self.zeroconf.async_unregister_service(self.service_info)
            await self.zeroconf.async_close()
            self.zeroconf = None
