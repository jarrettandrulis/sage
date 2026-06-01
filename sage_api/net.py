"""Shared networking helpers used by sage_server, sage_store, sagent, and the CLI.

Centralises the "which IPs am I reachable on?" question so that mDNS
announcements, fingerprint pinning, and the like behave consistently.
"""

from __future__ import annotations

import logging
import os
import socket
from typing import List, Optional

logger = logging.getLogger(__name__)


def _probe_default_ip() -> Optional[str]:
    """Return the IP the kernel would use to reach the public internet.

    Works on isolated networks too — the connect() is to a UDP socket so no
    packet is sent. Probe target is overridable via SAGE_LAN_PROBE_IP for
    air-gapped LANs where 8.8.8.8 isn't routable.
    """
    target = os.environ.get("SAGE_LAN_PROBE_IP", "8.8.8.8")
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect((target, 80))
            return s.getsockname()[0]
        finally:
            s.close()
    except OSError:
        return None


def get_advertise_ip() -> Optional[str]:
    """Return the single IP this host should advertise via mDNS.

    Precedence: ADVERTISE_IP > kernel default-route probe.
    Returns None on isolated hosts with no routable interface.
    """
    override = os.environ.get("ADVERTISE_IP")
    if override:
        return override.strip()
    return _probe_default_ip()


def get_local_ipv4s() -> List[str]:
    """Return every non-loopback, non-link-local IPv4 the host owns.

    Used so the mDNS announcement covers every interface a client might be
    on (VLANs, VPN tunnels, secondary NICs) rather than just the default
    gateway one. Falls back to a single probe IP if `netifaces` isn't
    importable.
    """
    try:
        import netifaces  # type: ignore
    except ImportError:
        ip = _probe_default_ip()
        return [ip] if ip else []

    addrs: List[str] = []
    for iface in netifaces.interfaces():
        try:
            entries = netifaces.ifaddresses(iface).get(netifaces.AF_INET, [])
        except (ValueError, OSError):
            continue
        for entry in entries:
            ip = entry.get("addr")
            if not ip:
                continue
            if ip.startswith("127.") or ip.startswith("169.254."):
                continue
            if ip not in addrs:
                addrs.append(ip)

    if not addrs:
        ip = _probe_default_ip()
        if ip:
            addrs.append(ip)
    return addrs


def get_cluster_id() -> str:
    """Stable identifier for this Sage cluster, surfaced in mDNS TXT records.

    Lets clients distinguish their cluster from a stranger's `_sage._tcp.local.`
    advertisement on the same LAN. Operators set $SAGE_CLUSTER_ID at server
    boot; if unset, derives a deterministic id from the hostname so multiple
    nodes of the same cluster agree.
    """
    explicit = os.environ.get("SAGE_CLUSTER_ID")
    if explicit:
        return explicit.strip()[:32]
    return f"host-{socket.gethostname()}"[:32]
