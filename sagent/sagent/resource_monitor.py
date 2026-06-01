"""
Resource monitoring for Sagent.

Provides real-time monitoring of system resources during task execution,
with the ability to preemptively stop tasks before system-level OOM occurs.
"""

import asyncio
import logging
from pathlib import Path
from typing import Awaitable, Callable

try:
    import psutil
except ImportError:
    psutil = None

logger = logging.getLogger(__name__)


class ResourceMonitor:
    """
    Monitors system resources and can stop tasks when thresholds are exceeded.
    """

    def __init__(
        self,
        memory_threshold_pct: float = 90.0,
        disk_threshold_pct: float = 95.0,
        check_interval: float = 5.0,
    ):
        """
        Initialize the resource monitor.

        Args:
            memory_threshold_pct: Stop task if memory usage exceeds this %
            disk_threshold_pct: Stop task if disk usage exceeds this %
            check_interval: Seconds between resource checks
        """
        self.memory_threshold_pct = memory_threshold_pct
        self.disk_threshold_pct = disk_threshold_pct
        self.check_interval = check_interval
        self._running = False
        self._task_monitors: dict[str, asyncio.Task] = {}

    async def start_monitoring(
        self,
        task_id: str,
        work_dir: Path,
        on_threshold_exceeded: Callable[[str, str], Awaitable[None]],
    ) -> None:
        """
        Start monitoring resources for a specific task.

        Args:
            task_id: The task ID being monitored
            work_dir: Task working directory (for disk monitoring)
            on_threshold_exceeded: Callback when threshold is exceeded.
                                   Receives (task_id, reason).
        """
        if task_id in self._task_monitors:
            logger.warning(f"Already monitoring task {task_id}")
            return

        monitor_task = asyncio.create_task(
            self._monitor_loop(task_id, work_dir, on_threshold_exceeded)
        )
        self._task_monitors[task_id] = monitor_task
        logger.info(f"Started resource monitoring for task {task_id}")

    async def stop_monitoring(self, task_id: str) -> None:
        """Stop monitoring a specific task."""
        if task_id in self._task_monitors:
            self._task_monitors[task_id].cancel()
            try:
                await self._task_monitors[task_id]
            except asyncio.CancelledError:
                pass
            del self._task_monitors[task_id]
            logger.info(f"Stopped resource monitoring for task {task_id}")

    async def stop_all(self) -> None:
        """Stop all active monitors."""
        for task_id in list(self._task_monitors.keys()):
            await self.stop_monitoring(task_id)

    async def _monitor_loop(
        self,
        task_id: str,
        work_dir: Path,
        on_threshold_exceeded: Callable[[str, str], Awaitable[None]],
    ) -> None:
        """Main monitoring loop for a task."""
        if psutil is None:
            logger.warning("psutil not available, resource monitoring disabled")
            return

        try:
            while True:
                # Check memory
                mem = psutil.virtual_memory()
                if mem.percent > self.memory_threshold_pct:
                    reason = f"Memory pressure: {mem.percent:.1f}% used (threshold: {self.memory_threshold_pct}%)"
                    logger.warning(f"Task {task_id}: {reason}")
                    await on_threshold_exceeded(task_id, reason)
                    return

                # Check disk
                try:
                    disk = psutil.disk_usage(str(work_dir))
                    if disk.percent > self.disk_threshold_pct:
                        reason = f"Disk pressure: {disk.percent:.1f}% used (threshold: {self.disk_threshold_pct}%)"
                        logger.warning(f"Task {task_id}: {reason}")
                        await on_threshold_exceeded(task_id, reason)
                        return
                except Exception as e:
                    logger.debug(f"Could not check disk for {work_dir}: {e}")

                await asyncio.sleep(self.check_interval)

        except asyncio.CancelledError:
            logger.debug(f"Resource monitor for task {task_id} cancelled")
            raise
        except Exception as e:
            logger.error(f"Resource monitor error for task {task_id}: {e}")
        finally:
            # Prevent memory leak by removing ourselves from the tracking dict
            self._task_monitors.pop(task_id, None)


def get_current_resource_usage() -> dict:
    """
    Get current system resource usage.

    Returns:
        Dictionary with cpu_percent, memory_percent, disk_percent, etc.
    """
    if psutil is None:
        return {"error": "psutil not available"}

    result = {}

    try:
        result["cpu_percent"] = psutil.cpu_percent(interval=0.1)
    except Exception:
        result["cpu_percent"] = None

    try:
        mem = psutil.virtual_memory()
        result["memory_percent"] = mem.percent
        result["memory_available_gb"] = mem.available / (1024**3)
        result["memory_total_gb"] = mem.total / (1024**3)
    except Exception:
        result["memory_percent"] = None

    try:
        disk = psutil.disk_usage("/")
        result["disk_percent"] = disk.percent
        result["disk_free_gb"] = disk.free / (1024**3)
    except Exception:
        result["disk_percent"] = None

    return result
