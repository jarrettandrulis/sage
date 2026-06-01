import asyncio
import json
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sagent.main import Sagent


@pytest.fixture
def sagent():
    s = Sagent()
    s.client = MagicMock()
    s.client.server_url = "http://fake-server"
    s.store_url = "http://fake-store"
    s.worker_id = "w1"
    s.state_manager = MagicMock()
    return s


@pytest.mark.asyncio
async def test_process_task_selection_macos(sagent, tmp_path):
    """Test spawn_task_subprocess passes macos task config to subprocess."""
    pid_dir = tmp_path / "pids"
    pid_dir.mkdir()

    task = {
        "task_id": "task-macos",
        "job_name": "test-macos",
        "package_location": "/pkg.tar.gz",
        "project_name": "test-project",
        "resources": {"os": "macos"},
    }

    mock_proc = MagicMock()
    mock_proc.pid = 55555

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

    config_path = pid_dir / "task-macos.config.json"
    assert config_path.exists()
    config = json.loads(config_path.read_text())
    assert config["resources"]["os"] == "macos"
    assert config["task_id"] == "task-macos"
    assert "task-macos" in sagent.active_tasks


@pytest.mark.asyncio
async def test_process_task_selection_linux_default(sagent, tmp_path):
    """Test spawn_task_subprocess passes linux task config to subprocess."""
    pid_dir = tmp_path / "pids"
    pid_dir.mkdir()

    task = {
        "task_id": "task-linux",
        "job_name": "test-linux",
        "package_location": "/pkg.tar.gz",
        "project_name": "test-project",
        "resources": {},
    }

    mock_proc = MagicMock()
    mock_proc.pid = 66666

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

    config_path = pid_dir / "task-linux.config.json"
    assert config_path.exists()
    config = json.loads(config_path.read_text())
    assert config["resources"] == {}
    assert "task-linux" in sagent.active_tasks
