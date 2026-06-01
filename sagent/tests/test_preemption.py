import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sagent.container import pause_container, unpause_container


@pytest.mark.asyncio
async def test_pause_container_success():
    """Test successful container pause."""
    task_id = "test-task"
    mock_process = AsyncMock()
    mock_process.returncode = 0
    mock_process.communicate.return_value = (b"", b"")

    with patch(
        "asyncio.create_subprocess_exec", return_value=mock_process
    ) as mock_exec:
        success = await pause_container(task_id)
        assert success is True
        mock_exec.assert_called_once_with(
            "podman",
            "pause",
            f"sagent-task-{task_id}",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )


@pytest.mark.asyncio
async def test_unpause_container_success():
    """Test successful container unpause."""
    task_id = "test-task"
    mock_process = AsyncMock()
    mock_process.returncode = 0
    mock_process.communicate.return_value = (b"", b"")

    with patch(
        "asyncio.create_subprocess_exec", return_value=mock_process
    ) as mock_exec:
        success = await unpause_container(task_id)
        assert success is True
        mock_exec.assert_called_once_with(
            "podman",
            "unpause",
            f"sagent-task-{task_id}",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )


@pytest.mark.asyncio
async def test_pause_container_failure():
    """Test failed container pause."""
    task_id = "test-task"
    mock_process = AsyncMock()
    mock_process.returncode = 1
    mock_process.communicate.return_value = (b"", b"error message")

    with patch("asyncio.create_subprocess_exec", return_value=mock_process):
        success = await pause_container(task_id)
        assert success is False
