"""Tests for sage_cli._http: auth header + CA bundle plumbing."""

import pytest

from sage_cli import _http


@pytest.fixture(autouse=True)
def _reset():
    """Drop the cached session between tests so env tweaks take effect."""
    _http.reset_session()
    yield
    _http.reset_session()


def test_load_auth_token_prefers_env(monkeypatch, tmp_path):
    monkeypatch.setenv("SAGE_AUTH_TOKEN", "from-env")
    monkeypatch.setattr(_http, "AUTH_TOKEN_PATH", tmp_path / "auth.token")
    (tmp_path / "auth.token").write_text("from-disk")
    assert _http.load_auth_token() == "from-env"


def test_load_auth_token_reads_file_when_env_unset(monkeypatch, tmp_path):
    monkeypatch.delenv("SAGE_AUTH_TOKEN", raising=False)
    path = tmp_path / "auth.token"
    path.write_text("on-disk\n")
    monkeypatch.setattr(_http, "AUTH_TOKEN_PATH", path)
    assert _http.load_auth_token() == "on-disk"


def test_resolve_ca_bundle_prefers_env(monkeypatch):
    monkeypatch.setenv("SAGE_CA_BUNDLE", "/somewhere/ca.pem")
    assert _http.resolve_ca_bundle() == "/somewhere/ca.pem"


def test_resolve_ca_bundle_uses_user_ca(monkeypatch, tmp_path):
    monkeypatch.delenv("SAGE_CA_BUNDLE", raising=False)
    ca = tmp_path / "ca.pem"
    ca.write_text("dummy")
    monkeypatch.setattr(_http, "CA_BUNDLE_PATH", ca)
    assert _http.resolve_ca_bundle() == str(ca)


def test_resolve_ca_bundle_falls_back_to_system_trust(monkeypatch, tmp_path):
    monkeypatch.delenv("SAGE_CA_BUNDLE", raising=False)
    monkeypatch.setattr(_http, "CA_BUNDLE_PATH", tmp_path / "missing")
    assert _http.resolve_ca_bundle() is True


def test_session_caches_and_attaches_auth(monkeypatch, tmp_path):
    monkeypatch.setenv("SAGE_AUTH_TOKEN", "tok")
    monkeypatch.setattr(_http, "CA_BUNDLE_PATH", tmp_path / "missing")
    s1 = _http.session()
    s2 = _http.session()
    assert s1 is s2  # cached
    assert s1.headers["Authorization"] == "Bearer tok"


def test_session_omits_auth_when_no_token(monkeypatch, tmp_path):
    monkeypatch.delenv("SAGE_AUTH_TOKEN", raising=False)
    monkeypatch.setattr(_http, "AUTH_TOKEN_PATH", tmp_path / "missing")
    monkeypatch.setattr(_http, "CA_BUNDLE_PATH", tmp_path / "missing")
    s = _http.session()
    assert "Authorization" not in s.headers


def test_httpx_kwargs_includes_auth_and_verify(monkeypatch, tmp_path):
    monkeypatch.setenv("SAGE_AUTH_TOKEN", "tok")
    ca = tmp_path / "ca.pem"
    ca.write_text("dummy")
    monkeypatch.setattr(_http, "CA_BUNDLE_PATH", ca)
    kwargs = _http.httpx_kwargs()
    assert kwargs["verify"] == str(ca)
    assert kwargs["headers"]["Authorization"] == "Bearer tok"


def test_httpx_kwargs_omits_headers_when_no_token(monkeypatch, tmp_path):
    monkeypatch.delenv("SAGE_AUTH_TOKEN", raising=False)
    monkeypatch.setattr(_http, "AUTH_TOKEN_PATH", tmp_path / "missing")
    monkeypatch.setattr(_http, "CA_BUNDLE_PATH", tmp_path / "missing")
    kwargs = _http.httpx_kwargs()
    assert "headers" not in kwargs
    assert kwargs["verify"] is True
