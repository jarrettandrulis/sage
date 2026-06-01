import socket
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from sage_cli.discovery import (
    _Collector,
    _discover_async,
    discover_server,
    discover_store,
)


@pytest.mark.asyncio
async def test_discover_async_returns_first_validated_url(monkeypatch):
    """A candidate that passes /health is returned; nothing else is checked."""
    fake_info = MagicMock()
    fake_info.addresses = [socket.inet_aton("192.168.1.100")]
    fake_info.port = 8000
    fake_info.properties = {}

    async def fake_browse(_type, _timeout):
        return [fake_info]

    monkeypatch.setattr("sage_cli.discovery._browse_once", fake_browse)
    monkeypatch.setattr("sage_cli.discovery._validate_health", lambda url: True)

    url = await _discover_async("_sage._tcp.local.", total_timeout=1.0)
    assert url == "http://192.168.1.100:8000"


@pytest.mark.asyncio
async def test_discover_async_returns_none_when_health_fails(monkeypatch):
    fake_info = MagicMock()
    fake_info.addresses = [socket.inet_aton("192.168.1.100")]
    fake_info.port = 8000
    fake_info.properties = {}

    async def fake_browse(_type, _timeout):
        return [fake_info]

    monkeypatch.setattr("sage_cli.discovery._browse_once", fake_browse)
    monkeypatch.setattr("sage_cli.discovery._validate_health", lambda url: False)

    url = await _discover_async("_sage._tcp.local.", total_timeout=1.0)
    assert url is None


@pytest.mark.asyncio
async def test_discover_async_rejects_mismatched_cluster(monkeypatch):
    monkeypatch.setenv("SAGE_CLUSTER_ID", "mine")

    fake_info = MagicMock()
    fake_info.addresses = [socket.inet_aton("192.168.1.100")]
    fake_info.port = 8000
    fake_info.properties = {b"cluster_id": b"someone-elses"}

    async def fake_browse(_type, _timeout):
        return [fake_info]

    monkeypatch.setattr("sage_cli.discovery._browse_once", fake_browse)
    monkeypatch.setattr("sage_cli.discovery._validate_health", lambda url: True)

    url = await _discover_async("_sage._tcp.local.", total_timeout=1.0)
    assert url is None


def test_discover_server_wrapper(monkeypatch):
    monkeypatch.delenv("SAGE_SERVER_URL", raising=False)
    # Don't let the real config file interfere with the test.
    monkeypatch.setattr("sage_cli.discovery._config_get", lambda _: None)
    monkeypatch.setattr("sage_cli.discovery._validate_health", lambda _: False)
    with patch("sage_cli.discovery._discover_sync", return_value="http://1.2.3.4:5000"):
        assert discover_server() == "http://1.2.3.4:5000"


def test_discover_store_wrapper(monkeypatch):
    monkeypatch.delenv("SAGE_STORE_URL", raising=False)
    monkeypatch.setattr("sage_cli.discovery._config_get", lambda _: None)
    monkeypatch.setattr("sage_cli.discovery._validate_health", lambda _: False)
    with patch("sage_cli.discovery._discover_sync", return_value="http://1.2.3.4:9000"):
        assert discover_store() == "http://1.2.3.4:9000"


def test_discover_server_prefers_env_var(monkeypatch):
    monkeypatch.setenv("SAGE_SERVER_URL", "http://explicit:54321")
    # Even if discovery would otherwise be invoked, env wins first.
    with patch(
        "sage_cli.discovery._discover_sync",
        side_effect=AssertionError("should not run"),
    ):
        assert discover_server() == "http://explicit:54321"
