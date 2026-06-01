import asyncio
import socket
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from sagent.service_discovery import P2PDiscovery, ServiceAnnouncer, ServiceDiscovery
from sagent.service_discovery import _Collector


@pytest.mark.asyncio
async def test_collector_captures_service_info():
    """The collector should store every service it sees during a browse."""
    collector = _Collector()
    with patch("sagent.service_discovery.AsyncServiceInfo") as mock_info_class:
        info = mock_info_class.return_value
        info.async_request = AsyncMock(return_value=True)
        info.addresses = [socket.inet_aton("127.0.0.1")]
        info.port = 54321
        await collector._fetch(
            MagicMock(), "_sage._tcp.local.", "Sage._sage._tcp.local."
        )
    assert len(collector.results) == 1
    assert collector.results[0].port == 54321


@pytest.mark.asyncio
async def test_discover_service_returns_none_on_no_results():
    """When nobody answers the browse, return None instead of raising."""
    sd = ServiceDiscovery()
    with patch("sagent.service_discovery.AsyncZeroconf") as mock_zc_class, patch(
        "sagent.service_discovery.AsyncServiceBrowser"
    ):
        mock_zc = mock_zc_class.return_value
        mock_zc.async_close = AsyncMock()
        result = await sd.discover_service("_sage._tcp.local.", timeout=1)
    assert result is None


@pytest.mark.asyncio
async def test_discover_service_validates_health(monkeypatch):
    """A candidate that fails /health must be skipped, not returned."""
    sd = ServiceDiscovery()
    fake_info = MagicMock()
    fake_info.addresses = [socket.inet_aton("10.0.0.1")]
    fake_info.port = 54321
    fake_info.properties = {}

    async def fake_browse(self, *_args, **_kwargs):
        pass

    monkeypatch.setattr(
        "sagent.service_discovery._Collector",
        lambda: type("X", (), {"results": [fake_info]})(),
    )

    with patch("sagent.service_discovery.AsyncZeroconf") as mock_zc_class, patch(
        "sagent.service_discovery.AsyncServiceBrowser"
    ), patch(
        "sagent.service_discovery._validate_health", new=AsyncMock(return_value=False)
    ):
        mock_zc = mock_zc_class.return_value
        mock_zc.async_close = AsyncMock()
        result = await sd.discover_service("_sage._tcp.local.", timeout=1)
    assert result is None


@pytest.mark.asyncio
async def test_discover_service_respects_cluster_id(monkeypatch):
    """When SAGE_CLUSTER_ID is set, services with a different cluster_id are rejected."""
    monkeypatch.setenv("SAGE_CLUSTER_ID", "expected-cluster")

    sd = ServiceDiscovery()
    fake_info = MagicMock()
    fake_info.addresses = [socket.inet_aton("10.0.0.1")]
    fake_info.port = 54321
    fake_info.properties = {b"cluster_id": b"some-other-cluster"}

    monkeypatch.setattr(
        "sagent.service_discovery._Collector",
        lambda: type("X", (), {"results": [fake_info]})(),
    )

    with patch("sagent.service_discovery.AsyncZeroconf") as mock_zc_class, patch(
        "sagent.service_discovery.AsyncServiceBrowser"
    ), patch(
        "sagent.service_discovery._validate_health", new=AsyncMock(return_value=True)
    ):
        mock_zc = mock_zc_class.return_value
        mock_zc.async_close = AsyncMock()
        result = await sd.discover_service("_sage._tcp.local.", timeout=1)
    assert result is None


@pytest.mark.asyncio
async def test_service_announcer():
    with patch("sagent.service_discovery.AsyncZeroconf") as mock_zc_class, patch(
        "sagent.service_discovery.ServiceInfo"
    ), patch("sagent.service_discovery.get_ip_address", return_value="1.2.3.4"):
        mock_zc = mock_zc_class.return_value
        mock_zc.async_register_service = AsyncMock()
        mock_zc.async_unregister_service = AsyncMock()
        mock_zc.async_close = AsyncMock()

        announcer = ServiceAnnouncer(
            port=54324, service_type="_sage-p2p._tcp.local.", name="w1"
        )
        await announcer.register()
        assert mock_zc.async_register_service.called

        await announcer.unregister()
        assert mock_zc.async_unregister_service.called


@pytest.mark.asyncio
async def test_p2p_discovery():
    with patch("sagent.service_discovery.AsyncZeroconf") as mock_zc_class, patch(
        "sagent.service_discovery.AsyncServiceBrowser"
    ):
        mock_zc = mock_zc_class.return_value
        mock_zc.async_close = AsyncMock()

        discovery = P2PDiscovery()
        await discovery.start()

        mock_info = MagicMock()
        mock_info.addresses = [socket.inet_aton("10.0.0.5")]
        mock_info.port = 54324

        await discovery.update_peer(
            "worker-5._sage-p2p._tcp.local.", mock_info, active=True
        )
        peers = await discovery.get_peers()
        assert "worker-5" in peers
        assert peers["worker-5"]["ip"] == "10.0.0.5"

        await discovery.update_peer(
            "worker-5._sage-p2p._tcp.local.", None, active=False
        )
        peers = await discovery.get_peers()
        assert "worker-5" not in peers

        await discovery.stop()
