import asyncio
import os
import shutil
import tempfile
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch
import pytest
from sagent.main import Sagent


@pytest.fixture
def mock_sagent(tmp_path):
    os.environ["SAGENT_TEST_MODE"] = "true"
    with (
        patch("sagent.main.LOG_DIR", str(tmp_path)),
        patch("sagent.main.WORKER_ID_FILE", str(tmp_path / "worker_id")),
        patch("sagent.main.TASK_DIR", str(tmp_path / "tasks")),
        patch("sagent.main.TASK_LOG_DIR", str(tmp_path / "task_logs")),
        patch("sagent.main.gather_system_info", return_value={"worker_id": "w1"}),
    ):
        with patch("sagent.main.Sagent.setup_logging"):
            agent = Sagent()
            agent.client = MagicMock()
            agent.logger = MagicMock()
            agent.worker_id = "w1"
            yield agent


@pytest.mark.asyncio
async def test_cleanup_old_logs(mock_sagent, tmp_path):
    """Test that old log files are removed based on retention policy."""
    log_dir = Path(tmp_path)
    old_file = log_dir / "sagent.log.2020-01-01"
    new_file = log_dir / "sagent.log.2099-01-01"

    old_file.touch()
    new_file.touch()

    # Set old_file mtime to long ago
    os.utime(old_file, (0, 0))

    with patch("sagent.main.LOG_RETENTION_DAYS", 7):
        mock_sagent.cleanup_old_logs()

    assert not old_file.exists()
    assert new_file.exists()


@pytest.mark.asyncio
async def test_discover_and_initialize_client_static(mock_sagent):
    """Test discovery with static URLs configured."""
    with (
        patch("sagent.main.SAGE_SERVER_URL", "http://static-server"),
        patch("sagent.main.SAGE_STORE_URL", "http://static-store"),
    ):

        success = await mock_sagent.discover_and_initialize_client()

        assert success is True
        assert mock_sagent.client.server_url == "http://static-server"
        assert mock_sagent.store_url == "http://static-store"


@pytest.mark.asyncio
async def test_discover_and_initialize_client_dynamic(mock_sagent):
    """Test discovery with mDNS."""
    with (
        patch("sagent.main.SAGE_SERVER_URL", None),
        patch("sagent.main.SAGE_STORE_URL", None),
        patch("sagent.main.ServiceDiscovery") as mock_disc_class,
    ):

        mock_disc = mock_disc_class.return_value
        mock_disc.discover_server = AsyncMock(return_value="http://dyn-server")
        mock_disc.discover_store = AsyncMock(return_value="http://dyn-store")

        success = await mock_sagent.discover_and_initialize_client()

        assert success is True
        assert mock_sagent.client.server_url == "http://dyn-server"
        assert mock_sagent.store_url == "http://dyn-store"


@pytest.mark.asyncio
async def test_sidecar_lifecycle(mock_sagent):
    """Test starting and stopping the sidecar companion."""
    with patch("subprocess.Popen") as mock_popen, patch("requests.get") as mock_get:

        mock_get.return_value.status_code = 200

        url = await mock_sagent._start_sidecar("t1", "p1")
        assert url.startswith("http://127.0.0.1:")
        assert "t1" in mock_sagent.sidecar_processes

        mock_sagent._stop_sidecar("t1")
        assert "t1" not in mock_sagent.sidecar_processes
        assert mock_popen.return_value.terminate.called


@pytest.mark.asyncio
async def test_initial_registration_retries_on_failure(mock_sagent):
    """Test registration retries indefinitely when server is unreachable,
    then succeeds once server comes back."""
    # Fail 3 times, then succeed
    mock_sagent.client.check_server_health.side_effect = [False, False, False, True]
    mock_sagent.client.register.return_value = {"status": "ok", "worker_id": "test"}

    with patch("asyncio.sleep", AsyncMock()):
        success = await mock_sagent.initial_registration()
        assert success is True
        assert mock_sagent.client.check_server_health.call_count == 4


@pytest.mark.asyncio
async def test_checkin_loop_delta_logic(mock_sagent):
    """Test that checkin is skipped when resource changes are minimal."""
    mock_sagent.running = True
    mock_sagent.last_reported_info = {
        "cpu_usage_percent": 10.0,
        "ram_gb": 8.0,
        "active_tasks_count": 0,
    }
    mock_sagent.last_full_report_time = asyncio.get_event_loop().time()

    # New info with minor changes
    new_info = {
        "cpu_usage_percent": 12.0,  # delta 2.0 < 5.0
        "ram_gb": 8.1,  # delta 0.1 < 0.5
        "active_tasks_count": 0,
    }

    with (
        patch("sagent.main.gather_system_info", return_value=new_info),
        patch("asyncio.sleep", side_effect=asyncio.CancelledError),
        patch("sagent.main.Sagent.cleanup_old_logs"),
        patch("sagent.main.Sagent.check_for_cancellations", new_callable=AsyncMock),
    ):

        try:
            await mock_sagent.checkin_loop()
        except asyncio.CancelledError:
            pass

    # Checkin should NOT have been called
    assert not mock_sagent.client.checkin.called
