import asyncio
import os
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sagent.main import Sagent


@pytest.fixture
def mock_sagent(tmp_path):
    # Set SAGENT_TEST_MODE environment variable
    os.environ["SAGENT_TEST_MODE"] = "true"

    with patch("sagent.main.LOG_DIR", str(tmp_path)), patch(
        "sagent.main.WORKER_ID_FILE", str(tmp_path / "worker_id")
    ), patch("sagent.main.TASK_DIR", str(tmp_path / "tasks")), patch(
        "sagent.main.TASK_LOG_DIR", str(tmp_path / "task_logs")
    ), patch(
        "sagent.main.gather_system_info", return_value={"worker_id": "w1"}
    ):

        with patch("sagent.main.Sagent.setup_logging"):
            agent = Sagent()
            agent.client = MagicMock()
            agent.logger = MagicMock()
            agent.worker_id = "w1"
            yield agent


@pytest.mark.asyncio
async def test_sagent_discover_and_initialize(mock_sagent):
    with patch("sagent.main.ServiceDiscovery") as mock_discovery_class:
        instance = mock_discovery_class.return_value
        instance.discover_server = AsyncMock(return_value="http://server")
        instance.discover_store = AsyncMock(return_value="http://store")

        with patch.object(mock_sagent.client, "health_check", new_callable=AsyncMock):
            success = await mock_sagent.discover_and_initialize_client()
            assert success is True
            assert mock_sagent.client.server_url == "http://server"
            assert mock_sagent.store_url == "http://store"


@pytest.mark.asyncio
async def test_sagent_checkin_loop(mock_sagent):
    mock_sagent.running = True
    mock_sagent.client.checkin.return_value = {"status": "ok"}
    mock_sagent.cleanup_old_logs = MagicMock()

    iteration = 0

    async def mock_sleep(seconds):
        nonlocal iteration
        iteration += 1
        if iteration == 1:
            return
        mock_sagent.running = False
        raise asyncio.CancelledError()

    with patch("asyncio.sleep", side_effect=mock_sleep), patch(
        "sagent.main.asyncio.to_thread", side_effect=lambda f, *args: f(*args)
    ):
        try:
            await asyncio.wait_for(mock_sagent.checkin_loop(), timeout=1)
        except (asyncio.CancelledError, asyncio.TimeoutError):
            pass

    assert mock_sagent.client.checkin.called


@pytest.mark.asyncio
async def test_sagent_task_loop(mock_sagent):
    """Test that task_loop correctly acquires and starts tasks."""
    mock_sagent.running = True
    # Return a task on the first call
    mock_sagent.client.get_next_task.return_value = {
        "status": "ok",
        "data": {"task_id": "t1", "job_name": "j1"},
    }

    mock_sagent.spawn_task_subprocess = AsyncMock()

    call_count = 0

    async def mock_wait_for(coro, timeout=None):
        return await coro

    async def mock_to_thread(func, *args):
        nonlocal call_count
        call_count += 1
        result = func(*args)
        # Stop loop after task has been processed (second to_thread call)
        if call_count >= 2:
            mock_sagent.running = False
        return result

    with patch("sagent.main.asyncio.to_thread", side_effect=mock_to_thread), patch(
        "sagent.main.asyncio.wait_for", side_effect=mock_wait_for
    ):

        # Trigger the event so wait() returns immediately
        mock_sagent.task_ready_event.set()

        await mock_sagent.task_loop()

    assert mock_sagent.spawn_task_subprocess.called
    assert mock_sagent.client.get_next_task.called


@pytest.mark.asyncio
async def test_sagent_run_failure(mock_sagent):
    with patch("sagent.main.ServiceDiscovery") as mock_discovery_class, patch(
        "sys.exit", side_effect=SystemExit
    ) as mock_exit:
        instance = mock_discovery_class.return_value
        instance.discover_server = AsyncMock(return_value=None)

        with pytest.raises(SystemExit):
            await mock_sagent.run()
        mock_exit.assert_called_with(1)


def test_sagent_setup_directories(mock_sagent):
    with patch("os.makedirs") as mock_makedirs:
        mock_sagent.setup_directories()
        assert mock_makedirs.called


def test_sagent_cleanup_logs(mock_sagent):
    with patch("pathlib.Path.glob") as mock_glob:
        mock_file = MagicMock()
        mock_file.stat.return_value.st_mtime = 0  # old
        mock_glob.return_value = [mock_file]

        mock_sagent.cleanup_old_logs()
        mock_file.unlink.assert_called_once()
