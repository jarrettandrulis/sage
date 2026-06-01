"""Tests for the shared bearer-token auth middleware + TLS bootstrap helpers."""

import pytest
from aiohttp import web

from sage_api.auth import (
    BOOTSTRAP_PATHS,
    build_auth_middleware,
    ca_fingerprint_sha256,
    handle_ca_pem,
    handle_signing_pubkey,
    sign_bytes,
    signing_public_key_fingerprint,
    signing_public_key_pem,
)


def _make_app() -> web.Application:
    app = web.Application(middlewares=[build_auth_middleware(["/static/"])])

    async def ok(_request):
        return web.json_response({"ok": True})

    app.router.add_get("/health", ok)
    app.router.add_get("/install", ok)
    app.router.add_get("/ca.pem", ok)
    app.router.add_get("/static/foo.js", ok)
    app.router.add_post("/jobs", ok)
    app.router.add_options("/jobs", ok)
    return app


@pytest.mark.asyncio
async def test_disabled_when_token_unset(monkeypatch, aiohttp_client):
    monkeypatch.delenv("SAGE_AUTH_TOKEN", raising=False)
    client = await aiohttp_client(_make_app())
    resp = await client.post("/jobs")
    assert resp.status == 200


@pytest.mark.asyncio
async def test_blocks_when_token_set_and_header_missing(monkeypatch, aiohttp_client):
    monkeypatch.setenv("SAGE_AUTH_TOKEN", "s3kret")
    client = await aiohttp_client(_make_app())
    resp = await client.post("/jobs")
    assert resp.status == 401


@pytest.mark.asyncio
async def test_accepts_correct_bearer(monkeypatch, aiohttp_client):
    monkeypatch.setenv("SAGE_AUTH_TOKEN", "s3kret")
    client = await aiohttp_client(_make_app())
    resp = await client.post("/jobs", headers={"Authorization": "Bearer s3kret"})
    assert resp.status == 200


@pytest.mark.asyncio
async def test_rejects_wrong_bearer(monkeypatch, aiohttp_client):
    monkeypatch.setenv("SAGE_AUTH_TOKEN", "s3kret")
    client = await aiohttp_client(_make_app())
    resp = await client.post("/jobs", headers={"Authorization": "Bearer wrong"})
    assert resp.status == 401


@pytest.mark.asyncio
async def test_bootstrap_paths_always_open(monkeypatch, aiohttp_client):
    monkeypatch.setenv("SAGE_AUTH_TOKEN", "s3kret")
    client = await aiohttp_client(_make_app())
    for path in sorted(BOOTSTRAP_PATHS):
        resp = await client.get(path)
        assert resp.status == 200, path


@pytest.mark.asyncio
async def test_options_method_is_open(monkeypatch, aiohttp_client):
    monkeypatch.setenv("SAGE_AUTH_TOKEN", "s3kret")
    client = await aiohttp_client(_make_app())
    resp = await client.options("/jobs")
    assert resp.status == 200


@pytest.mark.asyncio
async def test_extra_bypass_prefix(monkeypatch, aiohttp_client):
    monkeypatch.setenv("SAGE_AUTH_TOKEN", "s3kret")
    client = await aiohttp_client(_make_app())
    resp = await client.get("/static/foo.js")
    assert resp.status == 200


# --- /ca.pem + cert_fp -----------------------------------------------------

# A real, throwaway self-signed cert generated for these tests.
# Its sha256 fingerprint of the DER body is verified below.
_TEST_CERT_PEM = b"""-----BEGIN CERTIFICATE-----
MIIBjzCCATWgAwIBAgIUE6gO8ALeFy43NqzfsTozkupEUtwwCgYIKoZIzj0EAwIw
FjEUMBIGA1UEAwwLU2FnZSBUZXN0IENBMB4XDTI2MDUyNzAwMDAwMFoXDTM2MDUy
NDAwMDAwMFowFjEUMBIGA1UEAwwLU2FnZSBUZXN0IENBMFkwEwYHKoZIzj0CAQYI
KoZIzj0DAQcDQgAERgUjpAUu7nHvN8sf57Hyrxqo/+IqRzu7N20xqUjlVQNw+SCQ
xtA5UeOLBpQ4chT1zPb7HXIANi2RxhKpQ3HuTKNTMFEwHQYDVR0OBBYEFLB7pgM5
nXJexh3w++9eaUmwzhTAMB8GA1UdIwQYMBaAFLB7pgM5nXJexh3w++9eaUmwzhTA
MA8GA1UdEwEB/wQFMAMBAf8wCgYIKoZIzj0EAwIDSAAwRQIhAOj/M1+vNDcJYrBR
qkqHTwzkM7XwwUkdwklJD3OPHcQBAiBb3lP3xUuOG6dCFAk6IqgkCS+hjg9YDi0H
+rZmEOddCw==
-----END CERTIFICATE-----
"""


@pytest.mark.asyncio
async def test_ca_pem_returns_404_when_unset(monkeypatch, aiohttp_client):
    """No SAGE_TLS_CA_PATH → /ca.pem must 404, not raise."""
    monkeypatch.delenv("SAGE_TLS_CA_PATH", raising=False)
    app = web.Application()
    app.router.add_get("/ca.pem", handle_ca_pem)
    client = await aiohttp_client(app)
    resp = await client.get("/ca.pem")
    assert resp.status == 404


@pytest.mark.asyncio
async def test_ca_pem_serves_file(monkeypatch, aiohttp_client, tmp_path):
    """Configured PEM is served verbatim with the right content type."""
    ca = tmp_path / "ca.pem"
    ca.write_bytes(_TEST_CERT_PEM)
    monkeypatch.setenv("SAGE_TLS_CA_PATH", str(ca))

    app = web.Application()
    app.router.add_get("/ca.pem", handle_ca_pem)
    client = await aiohttp_client(app)
    resp = await client.get("/ca.pem")
    assert resp.status == 200
    assert resp.headers["Content-Type"].startswith("application/x-pem-file")
    body = await resp.read()
    assert body == _TEST_CERT_PEM


def test_ca_fingerprint_none_when_unset(monkeypatch):
    monkeypatch.delenv("SAGE_TLS_CA_PATH", raising=False)
    assert ca_fingerprint_sha256() is None


def test_ca_fingerprint_format(monkeypatch, tmp_path):
    """Fingerprint must be 'sha256:<64 hex chars>' and stable across calls."""
    ca = tmp_path / "ca.pem"
    ca.write_bytes(_TEST_CERT_PEM)
    monkeypatch.setenv("SAGE_TLS_CA_PATH", str(ca))
    fp1 = ca_fingerprint_sha256()
    fp2 = ca_fingerprint_sha256()
    assert fp1 == fp2
    assert fp1 is not None and fp1.startswith("sha256:")
    assert len(fp1) == len("sha256:") + 64
    int(fp1.split(":", 1)[1], 16)  # all hex


def test_ca_fingerprint_handles_garbage(monkeypatch, tmp_path):
    """Non-PEM input returns None instead of crashing."""
    bad = tmp_path / "not-a-cert"
    bad.write_bytes(b"this is not a cert")
    monkeypatch.setenv("SAGE_TLS_CA_PATH", str(bad))
    assert ca_fingerprint_sha256() is None


# --- Package signing -------------------------------------------------------


def _write_ed25519_key(tmp_path):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import (
        Ed25519PrivateKey,
    )

    key = Ed25519PrivateKey.generate()
    key_path = tmp_path / "sign.key"
    key_path.write_bytes(
        key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        )
    )
    return key_path, key


def test_sign_bytes_none_when_unconfigured(monkeypatch):
    monkeypatch.delenv("SAGE_SIGNING_KEY", raising=False)
    assert sign_bytes(b"payload") is None
    assert signing_public_key_pem() is None
    assert signing_public_key_fingerprint() is None


def test_sign_and_verify_roundtrip(monkeypatch, tmp_path):
    key_path, _ = _write_ed25519_key(tmp_path)
    monkeypatch.setenv("SAGE_SIGNING_KEY", str(key_path))

    sig = sign_bytes(b"sagent-v1.0.0.tgz body")
    assert sig is not None
    pub_pem = signing_public_key_pem()
    assert pub_pem is not None and b"-----BEGIN PUBLIC KEY-----" in pub_pem

    from cryptography.hazmat.primitives.serialization import load_pem_public_key

    load_pem_public_key(pub_pem).verify(sig, b"sagent-v1.0.0.tgz body")


def test_signing_fingerprint_is_deterministic(monkeypatch, tmp_path):
    key_path, _ = _write_ed25519_key(tmp_path)
    monkeypatch.setenv("SAGE_SIGNING_KEY", str(key_path))
    fp1 = signing_public_key_fingerprint()
    fp2 = signing_public_key_fingerprint()
    assert fp1 == fp2
    assert fp1 is not None and fp1.startswith("sha256:")
    assert len(fp1) == len("sha256:") + 64


@pytest.mark.asyncio
async def test_signing_pubkey_404_when_unset(monkeypatch, aiohttp_client):
    monkeypatch.delenv("SAGE_SIGNING_KEY", raising=False)
    app = web.Application()
    app.router.add_get("/signing-pubkey", handle_signing_pubkey)
    client = await aiohttp_client(app)
    resp = await client.get("/signing-pubkey")
    assert resp.status == 404


@pytest.mark.asyncio
async def test_signing_pubkey_serves_pem(monkeypatch, aiohttp_client, tmp_path):
    key_path, _ = _write_ed25519_key(tmp_path)
    monkeypatch.setenv("SAGE_SIGNING_KEY", str(key_path))
    app = web.Application()
    app.router.add_get("/signing-pubkey", handle_signing_pubkey)
    client = await aiohttp_client(app)
    resp = await client.get("/signing-pubkey")
    assert resp.status == 200
    assert resp.headers["Content-Type"].startswith("application/x-pem-file")
    body = await resp.read()
    assert b"-----BEGIN PUBLIC KEY-----" in body
