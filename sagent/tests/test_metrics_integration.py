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
        "sagent.main.gather_system_info",
        return_value={"worker_id": "w1", "hostname": "h1", "ip_address": "1.2.3.4"},
    ):

        with patch("sagent.main.Sagent.setup_logging"):
            agent = Sagent()
            agent.client = MagicMock()
            agent.logger = MagicMock()
            agent.worker_id = "w1"
            yield agent


@pytest.mark.asyncio
async def test_metrics_included_in_checkin(mock_sagent):
    """Test that detailed metrics are included in the checkin payload."""
    mock_sagent.running = True
    mock_sagent.client.checkin.return_value = {"status": "ok"}

    # Mock MetricsCollector.get_system_metrics to return known values
    fake_metrics = {"cpu_usage_percent": 42.0, "memory_usage_percent": 50.0, "gpus": []}

    iteration = 0

    async def mock_sleep(seconds):
        nonlocal iteration
        iteration += 1
        if iteration == 1:
            return
        raise asyncio.CancelledError()

    with patch.object(
        mock_sagent.metrics_collector, "get_system_metrics", return_value=fake_metrics
    ), patch(
        "sagent.main.asyncio.to_thread", side_effect=lambda f, *args: f(*args)
    ), patch(
        "asyncio.sleep", side_effect=mock_sleep
    ):

        try:
            await mock_sagent.checkin_loop()
        except asyncio.CancelledError:
            pass

    # Verify client.checkin was called with the metrics
    assert mock_sagent.client.checkin.called
    call_args = mock_sagent.client.checkin.call_args[0][0]
    assert "metrics" in call_args
    assert call_args["metrics"] == fake_metrics
    assert call_args["worker_id"] == "w1"


@pytest.mark.asyncio
async def test_metrics_included_in_registration(mock_sagent):
    """Test that detailed metrics are included in the initial registration."""
    mock_sagent.client.register.return_value = {"status": "ok", "worker_id": "w1"}

    fake_metrics = {"cpu_usage_percent": 10.0}

    with patch.object(
        mock_sagent.metrics_collector, "get_system_metrics", return_value=fake_metrics
    ), patch("sagent.main.asyncio.to_thread", side_effect=lambda f, *args: f(*args)):

        await mock_sagent.initial_registration()

    # Verify client.register was called with metrics
    assert mock_sagent.client.register.called
    call_args = mock_sagent.client.register.call_args[0][0]
    assert "metrics" in call_args
    assert call_args["metrics"] == fake_metrics
