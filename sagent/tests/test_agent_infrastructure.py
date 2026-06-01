import asyncio
import os
import shutil
import tempfile
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch
import pytest
from sagent.cache_manager import evict_old_artifacts
from sagent.resource_monitor import ResourceMonitor, get_current_resource_usage
from sagent.container import cleanup_old_containers


def test_evict_old_artifacts(tmp_path):
    """Test artifact eviction logic."""
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir()

    # Create some "artifacts"
    f1 = cache_dir / "art1"
    f1.write_text("small")
    f2 = cache_dir / "art2"
    f2.write_text("x" * 1024 * 1024)  # 1MB

    # Set f1 to be older
    os.utime(f1, (0, 0))

    # Evict with very small threshold
    evict_old_artifacts(cache_dir, max_size_gb=0.0001)

    assert not f1.exists()


def test_get_current_resource_usage():
    """Test utility function for resource usage."""
    with (
        patch("psutil.cpu_percent", return_value=10.0),
        patch("psutil.virtual_memory") as mock_mem,
        patch("psutil.disk_usage") as mock_disk,
    ):

        mock_mem.return_value.percent = 50.0
        mock_mem.return_value.available = 8 * (1024**3)
        mock_mem.return_value.total = 16 * (1024**3)

        mock_disk.return_value.percent = 30.0
        mock_disk.return_value.free = 100 * (1024**3)

        usage = get_current_resource_usage()
        assert usage["cpu_percent"] == 10.0
        assert usage["memory_percent"] == 50.0
        assert usage["disk_percent"] == 30.0


@pytest.mark.asyncio
async def test_resource_monitor_loop(tmp_path):
    """Test that monitor loop triggers callback on threshold exceeded."""
    monitor = ResourceMonitor(memory_threshold_pct=10.0, check_interval=0.1)
    callback = AsyncMock()

    with (
        patch("psutil.virtual_memory") as mock_mem,
        patch("asyncio.sleep", side_effect=asyncio.CancelledError),
    ):

        mock_mem.return_value.percent = 20.0  # Exceeds 10.0

        try:
            await monitor._monitor_loop("t1", tmp_path, callback)
        except asyncio.CancelledError:
            pass

        assert callback.called
        assert "Memory pressure" in callback.call_args[0][1]


@pytest.mark.asyncio
async def test_cleanup_old_containers():
    """Test container cleanup wrapper."""
    mock_proc = MagicMock()
    mock_proc.wait = AsyncMock(return_value=0)
    mock_proc.returncode = 0
    # Mock ps -a result
    mock_proc.communicate = AsyncMock(return_value=(b"sagent-task-1|exited\n", b""))

    with patch("asyncio.create_subprocess_exec", return_value=mock_proc) as mock_exec:
        count = await cleanup_old_containers()
        assert mock_exec.called
        # Should have called ps -a and then rm
        assert mock_exec.call_count >= 2
        assert count == 1
