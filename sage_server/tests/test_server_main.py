import asyncio
import signal
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from sage_server.main import SageServer


@pytest.fixture
def server():
    with patch("sage_server.main.create_database_backend") as mock_create_db, patch(
        "sage_server.main.HTTPServer"
    ) as mock_http_class, patch("sage_server.main.ServiceDiscovery") as mock_sd_class:

        mock_db = MagicMock()
        mock_db.connect = AsyncMock()
        mock_db.close = AsyncMock()
        mock_create_db.return_value = mock_db

        mock_http = mock_http_class.return_value
        mock_http.start = AsyncMock()
        mock_http.stop = AsyncMock()

        mock_sd = mock_sd_class.return_value
        mock_sd.register_service = AsyncMock()
        mock_sd.unregister_service = AsyncMock()

        srv = SageServer(
            database_url="postgresql://test@localhost:5432/test", http_port=12345
        )
        yield srv


@pytest.mark.asyncio
async def test_server_start_stop(server):
    # Mock background tasks to avoid them running during start/stop test
    server.mark_inactive_hosts_periodically = AsyncMock()

    server.reconcile_workflows_periodically = AsyncMock()

    # Start server in a background task
    start_task = asyncio.create_task(server.start())

    # Give it a moment to initialize and enter the loop
    await asyncio.sleep(0.1)

    # Trigger shutdown
    await server.stop()

    # The start_task should now finish because self.running is False
    await asyncio.wait_for(start_task, timeout=2.0)

    assert server.running is False


@pytest.mark.asyncio
async def test_server_background_tasks(server):
    mock_db = MagicMock()
    mock_db.mark_inactive_hosts = AsyncMock()

    mock_db.reconcile_workflows = AsyncMock()
    server.database = mock_db
    server.running = True

    iteration = 0

    async def mock_sleep_stop(seconds):
        nonlocal iteration
        iteration += 1
        if iteration == 1:
            return
        server.running = False
        raise asyncio.CancelledError()

    with patch("asyncio.sleep", side_effect=mock_sleep_stop):
        iteration = 0
        server.running = True
        try:
            await server.mark_inactive_hosts_periodically()
        except asyncio.CancelledError:
            pass
        assert mock_db.mark_inactive_hosts.called

        iteration = 0
        server.running = True
        try:
            await server.reconcile_workflows_periodically()
        except asyncio.CancelledError:
            pass
        assert mock_db.reconcile_workflows.called
