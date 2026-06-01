"""
Prometheus-style metrics for Sagent.

Exposes system and task metrics in a format compatible with Prometheus scraping.
"""

import logging
import time
from dataclasses import dataclass, field

try:
    import psutil
except ImportError:
    psutil = None

logger = logging.getLogger(__name__)


@dataclass
class TaskMetrics:
    """Metrics for task execution."""

    started_total: int = 0
    completed_total: int = 0
    failed_total: int = 0
    cancelled_total: int = 0
    active_count: int = 0
    last_task_duration_seconds: float = 0.0
    task_durations: list = field(default_factory=list)

    def record_task_start(self):
        self.started_total += 1
        self.active_count += 1

    def record_task_end(self, status: str, duration_seconds: float):
        self.active_count = max(0, self.active_count - 1)
        self.last_task_duration_seconds = duration_seconds
        self.task_durations.append(duration_seconds)
        # Keep only last 100 durations for avg calculation
        if len(self.task_durations) > 100:
            self.task_durations = self.task_durations[-100:]

        if status.upper() == "COMPLETED":
            self.completed_total += 1
        elif status.upper() == "FAILED":
            self.failed_total += 1
        elif status.upper() == "CANCELLED":
            self.cancelled_total += 1

    @property
    def avg_task_duration_seconds(self) -> float:
        if not self.task_durations:
            return 0.0
        return sum(self.task_durations) / len(self.task_durations)


class MetricsCollector:
    """
    Collects and exposes metrics in Prometheus format.
    """

    def __init__(self, worker_id: str):
        self.worker_id = worker_id
        self.start_time = time.time()
        self.task_metrics = TaskMetrics()
        self.checkins_total = 0
        self.checkin_failures_total = 0

    def record_checkin(self, success: bool = True):
        self.checkins_total += 1
        if not success:
            self.checkin_failures_total += 1

    def get_system_metrics(self) -> dict:
        """Get current system resource metrics."""
        metrics = {}

        if psutil is None:
            return {"error": "psutil not available"}

        try:
            metrics["cpu_usage_percent"] = psutil.cpu_percent(interval=0.1)
            metrics["cpu_cores_percent"] = psutil.cpu_percent(
                interval=None, percpu=True
            )
        except Exception:
            metrics["cpu_usage_percent"] = None

        try:
            mem = psutil.virtual_memory()
            metrics["memory_usage_percent"] = mem.percent
            metrics["memory_available_bytes"] = mem.available
            metrics["memory_total_bytes"] = mem.total
        except Exception:
            pass

        try:
            disk = psutil.disk_usage("/etc/sage")
        except Exception:
            try:
                disk = psutil.disk_usage("/")
            except Exception:
                disk = None
        if disk:
            metrics["disk_usage_percent"] = disk.percent
            metrics["disk_free_bytes"] = disk.free
            metrics["disk_total_bytes"] = disk.total

        # Disk I/O
        try:
            io = psutil.disk_io_counters()
            if io:
                metrics["disk_read_bytes"] = io.read_bytes
                metrics["disk_write_bytes"] = io.write_bytes
                metrics["disk_read_count"] = io.read_count
                metrics["disk_write_count"] = io.write_count
        except Exception:
            pass

        # Network I/O
        try:
            net = psutil.net_io_counters()
            if net:
                metrics["network_bytes_sent"] = net.bytes_sent
                metrics["network_bytes_recv"] = net.bytes_recv
                metrics["network_packets_sent"] = net.packets_sent
                metrics["network_packets_recv"] = net.packets_recv
        except Exception:
            pass

        # GPU Metrics
        metrics["gpus"] = self._get_gpu_metrics()

        return metrics

    def _get_gpu_metrics(self) -> list:
        """Collect metrics for all detected GPUs."""
        gpu_metrics = []

        # 1. Try NVIDIA via GPUtil
        try:
            import GPUtil

            gpus = GPUtil.getGPUs()
            for gpu in gpus:
                gpu_metrics.append(
                    {
                        "name": gpu.name,
                        "load_percent": gpu.load * 100,
                        "memory_total_mb": gpu.memoryTotal,
                        "memory_used_mb": gpu.memoryUsed,
                        "memory_free_mb": gpu.memoryFree,
                        "temperature_c": gpu.temperature,
                    }
                )
            if gpu_metrics:
                return gpu_metrics
        except ImportError:
            pass
        except Exception as e:
            logger.debug(f"GPUtil metrics failed: {e}")

        # 2. Try NVIDIA via nvidia-smi fallback
        try:
            import subprocess

            result = subprocess.run(
                [
                    "nvidia-smi",
                    "--query-gpu=name,utilization.gpu,memory.total,memory.used,temperature.gpu",
                    "--format=csv,noheader,nounits",
                ],
                capture_output=True,
                text=True,
                timeout=2,
            )
            if result.returncode == 0:
                for line in result.stdout.strip().split("\n"):
                    parts = [p.strip() for p in line.split(",")]
                    if len(parts) >= 5:
                        gpu_metrics.append(
                            {
                                "name": parts[0],
                                "load_percent": float(parts[1]),
                                "memory_total_mb": float(parts[2]),
                                "memory_used_mb": float(parts[3]),
                                "temperature_c": float(parts[4]),
                            }
                        )
                if gpu_metrics:
                    return gpu_metrics
        except Exception:
            pass

        # 3. Try AMD via rocm-smi
        try:
            import subprocess

            result = subprocess.run(
                ["rocm-smi", "--showuse", "--showmeminfo", "vram", "--showtemp"],
                capture_output=True,
                text=True,
                timeout=2,
            )
            if result.returncode == 0:
                gpu_metrics.append({"name": "AMD GPU", "info": "rocm-smi detected"})
                return gpu_metrics
        except Exception:
            pass

        return gpu_metrics

    def to_prometheus(self) -> str:
        """
        Generate Prometheus-compatible metrics output.
        """
        lines = []
        labels = f'{{worker_id="{self.worker_id}"}}'

        # Uptime
        uptime = time.time() - self.start_time
        lines.append(f"# HELP sagent_uptime_seconds Time since sagent started")
        lines.append(f"# TYPE sagent_uptime_seconds gauge")
        lines.append(f"sagent_uptime_seconds{labels} {uptime:.2f}")

        # Task metrics
        lines.append(f"# HELP sagent_tasks_started_total Total tasks started")
        lines.append(f"# TYPE sagent_tasks_started_total counter")
        lines.append(
            f"sagent_tasks_started_total{labels} {self.task_metrics.started_total}"
        )

        lines.append(
            f"# HELP sagent_tasks_completed_total Total tasks completed successfully"
        )
        lines.append(f"# TYPE sagent_tasks_completed_total counter")
        lines.append(
            f"sagent_tasks_completed_total{labels} {self.task_metrics.completed_total}"
        )

        lines.append(f"# HELP sagent_tasks_failed_total Total tasks failed")
        lines.append(f"# TYPE sagent_tasks_failed_total counter")
        lines.append(
            f"sagent_tasks_failed_total{labels} {self.task_metrics.failed_total}"
        )

        lines.append(f"# HELP sagent_tasks_active Current active tasks")
        lines.append(f"# TYPE sagent_tasks_active gauge")
        lines.append(f"sagent_tasks_active{labels} {self.task_metrics.active_count}")

        lines.append(f"# HELP sagent_task_duration_seconds_avg Average task duration")
        lines.append(f"# TYPE sagent_task_duration_seconds_avg gauge")
        lines.append(
            f"sagent_task_duration_seconds_avg{labels} {self.task_metrics.avg_task_duration_seconds:.2f}"
        )

        # Checkin metrics
        lines.append(f"# HELP sagent_checkins_total Total server checkins")
        lines.append(f"# TYPE sagent_checkins_total counter")
        lines.append(f"sagent_checkins_total{labels} {self.checkins_total}")

        lines.append(f"# HELP sagent_checkin_failures_total Failed server checkins")
        lines.append(f"# TYPE sagent_checkin_failures_total counter")
        lines.append(
            f"sagent_checkin_failures_total{labels} {self.checkin_failures_total}"
        )

        # System metrics
        sys_metrics = self.get_system_metrics()
        if (
            "cpu_usage_percent" in sys_metrics
            and sys_metrics["cpu_usage_percent"] is not None
        ):
            lines.append(f"# HELP sagent_cpu_usage_percent Current CPU usage")
            lines.append(f"# TYPE sagent_cpu_usage_percent gauge")
            lines.append(
                f'sagent_cpu_usage_percent{labels} {sys_metrics["cpu_usage_percent"]:.2f}'
            )

        if "memory_usage_percent" in sys_metrics:
            lines.append(f"# HELP sagent_memory_usage_percent Current memory usage")
            lines.append(f"# TYPE sagent_memory_usage_percent gauge")
            lines.append(
                f'sagent_memory_usage_percent{labels} {sys_metrics["memory_usage_percent"]:.2f}'
            )

        if "disk_usage_percent" in sys_metrics:
            lines.append(f"# HELP sagent_disk_usage_percent Current disk usage")
            lines.append(f"# TYPE sagent_disk_usage_percent gauge")
            lines.append(
                f'sagent_disk_usage_percent{labels} {sys_metrics["disk_usage_percent"]:.2f}'
            )

        return "\n".join(lines) + "\n"

    def to_json(self) -> dict:
        """Return metrics as JSON dict."""
        return {
            "worker_id": self.worker_id,
            "uptime_seconds": time.time() - self.start_time,
            "tasks": {
                "started_total": self.task_metrics.started_total,
                "completed_total": self.task_metrics.completed_total,
                "failed_total": self.task_metrics.failed_total,
                "cancelled_total": self.task_metrics.cancelled_total,
                "active_count": self.task_metrics.active_count,
                "avg_duration_seconds": self.task_metrics.avg_task_duration_seconds,
            },
            "checkins": {
                "total": self.checkins_total,
                "failures": self.checkin_failures_total,
            },
            "system": self.get_system_metrics(),
        }
