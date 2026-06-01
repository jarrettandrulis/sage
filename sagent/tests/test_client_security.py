"""Tests for sagent.client security wiring: token + CA bundle."""

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from sagent import client as client_mod
from sagent.client import (
    SageClient,
    bootstrap_tls,
    load_auth_token,
    resolve_ca_bundle,
)


def test_load_auth_token_prefers_env(monkeypatch, tmp_path):
    monkeypatch.setenv("SAGE_AUTH_TOKEN", "from-env")
    monkeypatch.setattr(client_mod, "AUTH_TOKEN_PATH", tmp_path / "auth.token")
    (tmp_path / "auth.token").write_text("from-disk")
    assert load_auth_token() == "from-env"


def test_load_auth_token_reads_file_when_env_unset(monkeypatch, tmp_path):
    monkeypatch.delenv("SAGE_AUTH_TOKEN", raising=False)
    token_path = tmp_path / "auth.token"
    token_path.write_text("from-disk\n")  # trailing whitespace must be trimmed
    monkeypatch.setattr(client_mod, "AUTH_TOKEN_PATH", token_path)
    assert load_auth_token() == "from-disk"


def test_load_auth_token_returns_none_when_nothing_configured(monkeypatch, tmp_path):
    monkeypatch.delenv("SAGE_AUTH_TOKEN", raising=False)
    monkeypatch.setattr(client_mod, "AUTH_TOKEN_PATH", tmp_path / "missing")
    assert load_auth_token() is None


def test_resolve_ca_bundle_prefers_env(monkeypatch, tmp_path):
    monkeypatch.setenv("SAGE_CA_BUNDLE", "/etc/ssl/myroot.pem")
    assert resolve_ca_bundle() == "/etc/ssl/myroot.pem"


def test_resolve_ca_bundle_uses_user_ca(monkeypatch, tmp_path):
    monkeypatch.delenv("SAGE_CA_BUNDLE", raising=False)
    ca = tmp_path / "ca.pem"
    ca.write_text("dummy")
    monkeypatch.setattr(client_mod, "CA_BUNDLE_PATH", ca)
    assert resolve_ca_bundle() == str(ca)


def test_resolve_ca_bundle_falls_back_to_system_trust(monkeypatch, tmp_path):
    monkeypatch.delenv("SAGE_CA_BUNDLE", raising=False)
    monkeypatch.setattr(client_mod, "CA_BUNDLE_PATH", tmp_path / "missing")
    assert resolve_ca_bundle() is True


def test_session_attaches_auth_header_when_token_present(monkeypatch, tmp_path):
    monkeypatch.setenv("SAGE_AUTH_TOKEN", "tok")
    monkeypatch.delenv("SAGE_CA_BUNDLE", raising=False)
    monkeypatch.setattr(client_mod, "CA_BUNDLE_PATH", tmp_path / "missing")
    client = SageClient("http://localhost:54321")
    assert client.session.headers["Authorization"] == "Bearer tok"


def test_session_has_no_auth_header_when_token_absent(monkeypatch, tmp_path):
    monkeypatch.delenv("SAGE_AUTH_TOKEN", raising=False)
    monkeypatch.setattr(client_mod, "AUTH_TOKEN_PATH", tmp_path / "missing")
    monkeypatch.setattr(client_mod, "CA_BUNDLE_PATH", tmp_path / "missing")
    client = SageClient("http://localhost:54321")
    assert "Authorization" not in client.session.headers


def test_bootstrap_tls_noop_if_bundle_exists(monkeypatch, tmp_path):
    ca = tmp_path / "ca.pem"
    ca.write_text("already there")
    monkeypatch.setattr(client_mod, "CA_BUNDLE_PATH", ca)
    monkeypatch.setattr(client_mod, "SAGE_CONFIG_DIR", tmp_path)
    # Must NOT call the network when the bundle is already present.
    with patch("sagent.client.requests.get", side_effect=AssertionError("no network")):
        assert bootstrap_tls("http://example", expected_fp=None) is True


def test_bootstrap_tls_writes_bundle(monkeypatch, tmp_path):
    ca = tmp_path / "ca.pem"
    monkeypatch.setattr(client_mod, "CA_BUNDLE_PATH", ca)
    monkeypatch.setattr(client_mod, "SAGE_CONFIG_DIR", tmp_path)
    resp = MagicMock(status_code=200, content=b"-----BEGIN CERT-----")
    with patch("sagent.client.requests.get", return_value=resp):
        assert bootstrap_tls("http://example") is True
    assert ca.read_bytes() == b"-----BEGIN CERT-----"


def test_bootstrap_tls_rejects_fingerprint_mismatch(monkeypatch, tmp_path):
    ca = tmp_path / "ca.pem"
    monkeypatch.setattr(client_mod, "CA_BUNDLE_PATH", ca)
    monkeypatch.setattr(client_mod, "SAGE_CONFIG_DIR", tmp_path)
    resp = MagicMock(status_code=200, content=b"-----BEGIN CERT-----")
    # Patch the imported sage_api.auth.ca_fingerprint_sha256 to return a
    # known-bad fingerprint so the mismatch branch fires.
    with patch("sagent.client.requests.get", return_value=resp), patch(
        "sage_api.auth.ca_fingerprint_sha256", return_value="sha256:deadbeef"
    ):
        assert bootstrap_tls("http://example", expected_fp="sha256:1234") is False
    # Tempfile must be cleaned up; final CA must not be written.
    assert not ca.exists()


# Package-signing pin + verify -------------------------------------------------


from sagent.client import (
    bootstrap_signing_pubkey,
    verify_package_signature,
)  # noqa: E402


def _generate_ed25519():
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    priv = Ed25519PrivateKey.generate()
    pem = priv.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    return priv, pem


def test_bootstrap_signing_pubkey_pins_and_is_idempotent(monkeypatch, tmp_path):
    pub_path = tmp_path / "signing.pub"
    monkeypatch.setattr(client_mod, "SIGNING_PUBKEY_PATH", pub_path)
    monkeypatch.setattr(client_mod, "SAGE_CONFIG_DIR", tmp_path)
    _, pem = _generate_ed25519()
    resp = MagicMock(status_code=200, content=pem)
    with patch("sagent.client.requests.get", return_value=resp):
        assert bootstrap_signing_pubkey("http://x") is True
    assert pub_path.read_bytes() == pem
    # Second call must not hit the network.
    with patch("sagent.client.requests.get", side_effect=AssertionError("no net")):
        assert bootstrap_signing_pubkey("http://x") is True


def test_bootstrap_signing_pubkey_rejects_fp_mismatch(monkeypatch, tmp_path):
    pub_path = tmp_path / "signing.pub"
    monkeypatch.setattr(client_mod, "SIGNING_PUBKEY_PATH", pub_path)
    _, pem = _generate_ed25519()
    resp = MagicMock(status_code=200, content=pem)
    with patch("sagent.client.requests.get", return_value=resp):
        assert bootstrap_signing_pubkey("http://x", expected_fp="sha256:wrong") is False
    assert not pub_path.exists()


def test_verify_package_signature_accepts_good_sig(monkeypatch, tmp_path):
    priv, pem = _generate_ed25519()
    pub_path = tmp_path / "signing.pub"
    pub_path.write_bytes(pem)
    monkeypatch.setattr(client_mod, "SIGNING_PUBKEY_PATH", pub_path)
    payload = b"sagent-v1.0.0.tgz bytes"
    sig = priv.sign(payload)
    assert verify_package_signature(payload, sig) is True


def test_verify_package_signature_rejects_bad_sig(monkeypatch, tmp_path):
    priv, pem = _generate_ed25519()
    pub_path = tmp_path / "signing.pub"
    pub_path.write_bytes(pem)
    monkeypatch.setattr(client_mod, "SIGNING_PUBKEY_PATH", pub_path)
    payload = b"sagent-v1.0.0.tgz bytes"
    sig = priv.sign(b"some other payload")
    assert verify_package_signature(payload, sig) is False


def test_verify_returns_false_when_no_key_pinned(monkeypatch, tmp_path):
    monkeypatch.setattr(client_mod, "SIGNING_PUBKEY_PATH", tmp_path / "missing")
    assert verify_package_signature(b"payload", b"sig") is False


# Upgrade pre-flight ----------------------------------------------------------


import asyncio  # noqa: E402

from sagent.main import Sagent  # noqa: E402


def _build_agent_for_preflight():
    """Construct a minimal Sagent for testing _verify_upgrade_package."""
    agent = Sagent.__new__(Sagent)
    agent.client = MagicMock()
    agent.client.server_url = "http://server"
    agent.client.session = MagicMock()
    agent.logger = MagicMock()
    return agent


def test_preflight_passes_when_no_key_pinned(monkeypatch, tmp_path):
    """With no pinned key, signing isn't enforced — pre-flight is a no-op pass."""
    monkeypatch.setattr(client_mod, "SIGNING_PUBKEY_PATH", tmp_path / "missing")
    agent = _build_agent_for_preflight()
    # Must NOT touch the network at all when key isn't pinned.
    agent.client.session.get = MagicMock(side_effect=AssertionError("no net"))
    assert asyncio.run(agent._verify_upgrade_package()) is True


def test_preflight_aborts_when_sig_missing(monkeypatch, tmp_path):
    """Pinned key but server didn't sign → refuse the upgrade."""
    priv, pem = _generate_ed25519()
    pub = tmp_path / "signing.pub"
    pub.write_bytes(pem)
    monkeypatch.setattr(client_mod, "SIGNING_PUBKEY_PATH", pub)
    agent = _build_agent_for_preflight()
    pkg = MagicMock(status_code=200, content=b"tar bytes")
    sig = MagicMock(status_code=404, content=b"")
    agent.client.session.get = MagicMock(side_effect=[pkg, sig])
    assert asyncio.run(agent._verify_upgrade_package()) is False


def test_preflight_passes_with_valid_signature(monkeypatch, tmp_path):
    priv, pem = _generate_ed25519()
    pub = tmp_path / "signing.pub"
    pub.write_bytes(pem)
    monkeypatch.setattr(client_mod, "SIGNING_PUBKEY_PATH", pub)
    agent = _build_agent_for_preflight()
    payload = b"sagent-v9.9.9.tgz bytes"
    pkg = MagicMock(status_code=200, content=payload)
    sig = MagicMock(status_code=200, content=priv.sign(payload))
    agent.client.session.get = MagicMock(side_effect=[pkg, sig])
    assert asyncio.run(agent._verify_upgrade_package()) is True


def test_preflight_aborts_on_tampered_payload(monkeypatch, tmp_path):
    priv, pem = _generate_ed25519()
    pub = tmp_path / "signing.pub"
    pub.write_bytes(pem)
    monkeypatch.setattr(client_mod, "SIGNING_PUBKEY_PATH", pub)
    agent = _build_agent_for_preflight()
    pkg = MagicMock(status_code=200, content=b"tampered tarball")
    sig = MagicMock(status_code=200, content=priv.sign(b"original tarball"))
    agent.client.session.get = MagicMock(side_effect=[pkg, sig])
    assert asyncio.run(agent._verify_upgrade_package()) is False
