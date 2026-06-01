import asyncio
import json
import os
import sys
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, mock_open, patch

import pytest
from sagent.main import Sagent


@pytest.fixture
def sagent():
    s = Sagent()
    s.client = MagicMock()
    s.client.server_url = "http://fake-server"
    s.store_url = "http://fake-store"
    s.worker_id = "w1"
    s._start_sidecar = AsyncMock(return_value="http://fake-sidecar")
    s._stop_sidecar = MagicMock()
    s.state_manager = MagicMock()
    return s


@pytest.mark.asyncio
async def test_process_task_success(sagent, tmp_path):
    """Test spawn_task_subprocess writes config and spawns Popen."""
    pid_dir = tmp_path / "pids"
    pid_dir.mkdir()

    task = {
        "task_id": "task-123",
        "job_name": "test-job",
        "package_location": "/pkg.tar.gz",
        "project_name": "test-project",
    }

    mock_proc = MagicMock()
    mock_proc.pid = 12345

    with patch("sagent.main.PID_DIR", str(pid_dir)), patch(
        "sagent.main.subprocess.Popen", return_value=mock_proc
    ) as mock_popen, patch("sagent.main.TASK_DIR", "/fake/tasks"), patch(
        "sagent.main.TASK_LOG_DIR", "/fake/logs"
    ), patch(
        "sagent.main.HEARTBEAT_INTERVAL", 30
    ), patch(
        "sagent.main.PRESERVE_FAILED_TASKS", False
    ), patch(
        "sagent.main.MIN_DISK_PCT", 5.0
    ), patch(
        "sagent.main.LOG_DIR", str(tmp_path)
    ):
        await sagent.spawn_task_subprocess(task)

    # Config JSON should have been written
    config_path = pid_dir / "task-123.config.json"
    assert config_path.exists()
    config = json.loads(config_path.read_text())
    assert config["task_id"] == "task-123"
    assert config["server_url"] == "http://fake-server"
    assert config["store_url"] == "http://fake-store"
    assert config["worker_id"] == "w1"

    # Popen should have been called
    mock_popen.assert_called_once()
    args = mock_popen.call_args
    assert "sagent.task_runner" in args[0][0]
    assert "--config" in args[0][0]

    # Task should be tracked
    assert "task-123" in sagent.active_tasks
    assert sagent.active_tasks["task-123"]["pid"] == 12345
    assert sagent.active_tasks["task-123"]["status"] == "STARTED"

    # State manager should persist task
    sagent.state_manager.save_task.assert_called_once_with(task)


@pytest.mark.asyncio
async def test_process_task_success_pyz(sagent, tmp_path):
    """Test spawn_task_subprocess with .pyz package."""
    pid_dir = tmp_path / "pids"
    pid_dir.mkdir()

    task = {
        "task_id": "task-pyz",
        "job_name": "test-pyz",
        "package_location": "/pkg.pyz",
        "project_name": "test-project",
    }

    mock_proc = MagicMock()
    mock_proc.pid = 99999

    with patch("sagent.main.PID_DIR", str(pid_dir)), patch(
        "sagent.main.subprocess.Popen", return_value=mock_proc
    ), patch("sagent.main.TASK_DIR", "/fake/tasks"), patch(
        "sagent.main.TASK_LOG_DIR", "/fake/logs"
    ), patch(
        "sagent.main.HEARTBEAT_INTERVAL", 30
    ), patch(
        "sagent.main.PRESERVE_FAILED_TASKS", False
    ), patch(
        "sagent.main.MIN_DISK_PCT", 5.0
    ), patch(
        "sagent.main.LOG_DIR", str(tmp_path)
    ):
        await sagent.spawn_task_subprocess(task)

    config_path = pid_dir / "task-pyz.config.json"
    assert config_path.exists()
    config = json.loads(config_path.read_text())
    assert config["package_location"] == "/pkg.pyz"
    assert "task-pyz" in sagent.active_tasks


@pytest.mark.asyncio
async def test_process_task_download_failure(sagent, tmp_path):
    """Test spawn_task_subprocess stores config even for tasks that may fail later."""
    pid_dir = tmp_path / "pids"
    pid_dir.mkdir()

    task = {
        "task_id": "task-fail",
        "job_name": "fail",
        "package_location": "x",
    }

    mock_proc = MagicMock()
    mock_proc.pid = 11111

    with patch("sagent.main.PID_DIR", str(pid_dir)), patch(
        "sagent.main.subprocess.Popen", return_value=mock_proc
    ), patch("sagent.main.TASK_DIR", "/fake/tasks"), patch(
        "sagent.main.TASK_LOG_DIR", "/fake/logs"
    ), patch(
        "sagent.main.HEARTBEAT_INTERVAL", 30
    ), patch(
        "sagent.main.PRESERVE_FAILED_TASKS", False
    ), patch(
        "sagent.main.MIN_DISK_PCT", 5.0
    ), patch(
        "sagent.main.LOG_DIR", str(tmp_path)
    ):
        await sagent.spawn_task_subprocess(task)

    # The subprocess is spawned regardless — task_runner handles download
    config_path = pid_dir / "task-fail.config.json"
    assert config_path.exists()
    assert "task-fail" in sagent.active_tasks


@pytest.mark.asyncio
async def test_process_task_execution_failure(sagent, tmp_path):
    """Test that spawn_task_subprocess handles Popen failure gracefully."""
    pid_dir = tmp_path / "pids"
    pid_dir.mkdir()

    task = {
        "task_id": "t-exec-fail",
        "job_name": "j",
        "package_location": "p",
    }

    with patch("sagent.main.PID_DIR", str(pid_dir)), patch(
        "sagent.main.subprocess.Popen", side_effect=OSError("spawn failed")
    ), patch("sagent.main.TASK_DIR", "/fake/tasks"), patch(
        "sagent.main.TASK_LOG_DIR", "/fake/logs"
    ), patch(
        "sagent.main.HEARTBEAT_INTERVAL", 30
    ), patch(
        "sagent.main.PRESERVE_FAILED_TASKS", False
    ), patch(
        "sagent.main.MIN_DISK_PCT", 5.0
    ), patch(
        "sagent.main.LOG_DIR", str(tmp_path)
    ):
        # Should raise since Popen failed
        with pytest.raises(OSError):
            await sagent.spawn_task_subprocess(task)
