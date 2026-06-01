"""Shared bearer-token auth + TLS-cert helpers for sage_server and sage_store.

Auth is opt-in: when `$SAGE_AUTH_TOKEN` is unset, the middleware passes
every request through (and logs a one-time warning at boot). When it is
set, every request must carry `Authorization: Bearer <token>`, except
for a small allow-list of bootstrap endpoints documented in
`BOOTSTRAP_PATHS`.

This keeps existing deployments working (no token → no behaviour change)
while making it a single env-var flip to harden a public-facing host.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import os
import re
from pathlib import Path
from typing import Iterable, Optional

from aiohttp import web

logger = logging.getLogger(__name__)

# Paths that must remain reachable without a token so a freshly-imaged node
# can bootstrap itself:
#   /health   — readiness checks, load balancers
#   /install  — curl-pipe sagent installer
#   /ca.pem   — TLS root cert handed out during install (added separately)
BOOTSTRAP_PATHS = frozenset({"/health", "/install", "/ca.pem"})

_TOKEN_ENV = "SAGE_AUTH_TOKEN"
_warned = False


def configured_token() -> str:
    """Return the configured token, or '' if auth is disabled."""
    return (os.environ.get(_TOKEN_ENV) or "").strip()


def log_boot_posture(service_name: str) -> None:
    """Log once at startup whether the service is running authenticated.

    Loud `WARNING` when unauthenticated so an operator running on a public
    network can't miss it; INFO when configured.
    """
    global _warned
    if _warned:
        return
    _warned = True
    if configured_token():
        logger.info("%s: auth ENABLED (SAGE_AUTH_TOKEN set)", service_name)
    else:
        logger.warning(
            "%s: auth DISABLED — SAGE_AUTH_TOKEN not set. Any LAN client can "
            "submit jobs, read secrets, and trigger upgrades. Set "
            "SAGE_AUTH_TOKEN to a random 32+ char value before exposing this "
            "host beyond a single trusted machine.",
            service_name,
        )


def _path_is_exempt(path: str, extra: Iterable[str]) -> bool:
    if path in BOOTSTRAP_PATHS:
        return True
    return any(path == p or path.startswith(p) for p in extra)


def build_auth_middleware(extra_bypass: Iterable[str] = ()):
    """Construct an aiohttp middleware that enforces bearer-token auth.

    Args:
        extra_bypass: additional path prefixes that should never require a
            token (e.g. UI static assets if the service ever serves them).
    """
    extra = tuple(extra_bypass)

    @web.middleware
    async def auth_middleware(request: web.Request, handler):
        token = configured_token()
        if not token:
            return await handler(request)

        if request.method == "OPTIONS":
            return await handler(request)

        if _path_is_exempt(request.path, extra):
            return await handler(request)

        header = request.headers.get("Authorization", "")
        # Use compare_digest to avoid the obvious timing oracle.
        if header.startswith("Bearer ") and hmac.compare_digest(header[7:], token):
            return await handler(request)

        logger.info(
            "auth: rejected %s %s from %s",
            request.method,
            request.path,
            request.remote,
        )
        return web.json_response(
            {"error": "Unauthorized: missing or invalid bearer token"}, status=401
        )

    return auth_middleware


# --------------------------------------------------------------------------
# TLS-bootstrap helpers — used to serve the cluster's CA cert to new clients
# and to publish a fingerprint via mDNS so agents can TOFU-pin it.
# --------------------------------------------------------------------------

_CA_PATH_ENV = "SAGE_TLS_CA_PATH"
_PEM_BLOCK_RE = re.compile(
    rb"-----BEGIN CERTIFICATE-----\s+(.+?)\s+-----END CERTIFICATE-----",
    re.DOTALL,
)


def configured_ca_path() -> Optional[Path]:
    raw = os.environ.get(_CA_PATH_ENV)
    if not raw:
        return None
    p = Path(raw).expanduser()
    return p if p.is_file() else None


def ca_fingerprint_sha256() -> Optional[str]:
    """Return `sha256:<hex>` of the configured CA's DER body, or None.

    Computes the fingerprint from the first PEM-encoded certificate block
    in $SAGE_TLS_CA_PATH so callers don't need cryptography/OpenSSL bindings
    just to publish a TXT record.
    """
    path = configured_ca_path()
    if path is None:
        return None
    try:
        pem = path.read_bytes()
    except OSError as e:
        logger.warning("Could not read SAGE_TLS_CA_PATH=%s: %s", path, e)
        return None
    match = _PEM_BLOCK_RE.search(pem)
    if not match:
        logger.warning("No PEM certificate block found in %s", path)
        return None
    try:
        der = base64.b64decode(b"".join(match.group(1).split()))
    except Exception as e:
        logger.warning("Could not base64-decode certificate body: %s", e)
        return None
    return "sha256:" + hashlib.sha256(der).hexdigest()


async def handle_ca_pem(request: web.Request) -> web.Response:
    """`GET /ca.pem`: hand out the cluster's CA cert for TLS bootstrap.

    Returns 404 when no CA is configured so a plain-HTTP deploy still
    behaves sanely.
    """
    path = configured_ca_path()
    if path is None:
        return web.Response(status=404, text="No CA configured")
    try:
        return web.Response(
            body=path.read_bytes(),
            content_type="application/x-pem-file",
        )
    except OSError as e:
        return web.Response(status=500, text=f"Could not read CA: {e}")


# --------------------------------------------------------------------------
# Package signing — Ed25519 signatures over uploaded sagent .tgz files so
# agents can verify what they pull on `upgrade` without trusting the server
# host's disk integrity.
# --------------------------------------------------------------------------

_SIGNING_KEY_ENV = "SAGE_SIGNING_KEY"  # path to PEM-encoded Ed25519 private key


def configured_signing_key_path() -> Optional[Path]:
    raw = os.environ.get(_SIGNING_KEY_ENV)
    if not raw:
        return None
    p = Path(raw).expanduser()
    return p if p.is_file() else None


def _load_signing_key():
    """Lazy import — cryptography is only needed when signing is enabled."""
    from cryptography.hazmat.primitives.serialization import load_pem_private_key

    path = configured_signing_key_path()
    if path is None:
        return None
    try:
        return load_pem_private_key(path.read_bytes(), password=None)
    except Exception as e:
        logger.warning("Could not load SAGE_SIGNING_KEY=%s: %s", path, e)
        return None


def signing_public_key_pem() -> Optional[bytes]:
    """Return the public half of the signing key as PEM, or None."""
    key = _load_signing_key()
    if key is None:
        return None
    from cryptography.hazmat.primitives import serialization

    return key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )


def signing_public_key_fingerprint() -> Optional[str]:
    """Return `sha256:<hex>` of the public key bytes, suitable for mDNS TXT."""
    pem = signing_public_key_pem()
    if pem is None:
        return None
    return "sha256:" + hashlib.sha256(pem).hexdigest()


def sign_bytes(payload: bytes) -> Optional[bytes]:
    """Sign `payload` with the configured Ed25519 key. None if unset."""
    key = _load_signing_key()
    if key is None:
        return None
    return key.sign(payload)


async def handle_signing_pubkey(request: web.Request) -> web.Response:
    """`GET /signing-pubkey`: hand out the public key for TOFU pinning."""
    pem = signing_public_key_pem()
    if pem is None:
        return web.Response(status=404, text="No signing key configured")
    return web.Response(body=pem, content_type="application/x-pem-file")
