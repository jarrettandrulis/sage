import platform
from unittest.mock import MagicMock, patch

import pytest
from sagent.main import Sagent


@pytest.fixture
def agent():
    with patch("sagent.main.Sagent.setup_logging"):
        a = Sagent()
        a.client = MagicMock()
        a.client.server_url = "http://fake-server"
        return a


@pytest.mark.asyncio
async def test_check_and_upgrade_no_version(agent):
    assert await agent.check_and_upgrade(None) is False
    assert await agent.check_and_upgrade("") is False


@pytest.mark.asyncio
async def test_check_and_upgrade_same_version(agent):
    from sagent.main import __version__

    assert await agent.check_and_upgrade(__version__) is False


@pytest.mark.asyncio
async def test_check_and_upgrade_older_version_skipped(agent):
    """Server reporting an older version should not trigger upgrade."""
    with patch("sagent.main.__version__", "2.0.0"):
        assert await agent.check_and_upgrade("1.9.0") is False


@pytest.mark.asyncio
async def test_check_and_upgrade_dedup_guard(agent):
    """Second upgrade call while one is in progress should be skipped."""
    agent._upgrade_in_progress = True
    with patch("sagent.main.__version__", "1.0.0"):
        assert await agent.check_and_upgrade("1.1.0") is False


@pytest.mark.asyncio
@patch("platform.system")
@patch("subprocess.run")
@patch("asyncio.create_task")
async def test_check_and_upgrade_linux(mock_task, mock_run, mock_system, agent):
    mock_system.return_value = "Linux"
    mock_run.return_value = MagicMock(returncode=0, stderr="", stdout="")
    with patch("sagent.main.__version__", "1.0.0"):
        # Should initiate upgrade
        assert await agent.check_and_upgrade("1.1.0") is True
        # Find the systemd-run call (skip reset-failed/stop calls)
        run_calls = [c for c in mock_run.call_args_list if "systemd-run" in str(c)]
        assert len(run_calls) == 1
        args = run_calls[0][0][0]
        assert "systemd-run" in args
        assert "curl -s http://fake-server/install | bash" in args[-1]
        mock_task.assert_called_once()  # Should signal stop on Linux too


@pytest.mark.asyncio
@patch("platform.system")
@patch("subprocess.Popen")
@patch("asyncio.create_task")
async def test_check_and_upgrade_macos(mock_task, mock_popen, mock_system, agent):
    mock_system.return_value = "Darwin"
    with patch("sagent.main.__version__", "1.0.0"):
        # Should initiate upgrade
        assert await agent.check_and_upgrade("1.1.0") is True
        mock_popen.assert_called_once()
        args = mock_popen.call_args[0][0]
        assert "/bin/bash" in args
        assert "curl -s http://fake-server/install | bash" in args[-1]
        mock_task.assert_called_once()  # Should signal stop
