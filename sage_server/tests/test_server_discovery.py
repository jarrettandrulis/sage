import socket
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from sage_server.service_discovery import ServiceDiscovery, get_ip_address


@pytest.mark.asyncio
async def test_service_discovery_registration():
    with patch("sage_server.service_discovery.AsyncZeroconf") as mock_zc_class, patch(
        "sage_server.service_discovery.ServiceInfo"
    ):

        mock_zc = mock_zc_class.return_value
        mock_zc.async_register_service = AsyncMock()
        mock_zc.async_unregister_service = AsyncMock()
        mock_zc.async_close = AsyncMock()

        sd = ServiceDiscovery(port=54321)
        with patch(
            "sage_server.service_discovery.get_ip_address", return_value="127.0.0.1"
        ):
            await sd.register_service()
            assert sd.zeroconf is not None
            assert sd.service_info is not None

            await sd.unregister_service()
            assert sd.zeroconf is None


def test_get_ip_address_uses_advertise_override(monkeypatch):
    monkeypatch.setenv("ADVERTISE_IP", "203.0.113.7")
    assert get_ip_address() == "203.0.113.7"


def test_get_ip_address_falls_back_to_udp_probe(monkeypatch):
    monkeypatch.delenv("ADVERTISE_IP", raising=False)
    with patch("socket.socket") as mock_socket:
        mock_inst = mock_socket.return_value
        mock_inst.getsockname.return_value = ["10.0.0.1", 12345]
        ip = get_ip_address()
    assert ip == "10.0.0.1"
