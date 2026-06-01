from unittest.mock import MagicMock, patch
import pytest
from sagent.metrics import MetricsCollector


def test_metrics_collector_init():
    collector = MetricsCollector("test-worker")
    assert collector.worker_id == "test-worker"
    assert collector.task_metrics.started_total == 0


@patch("psutil.cpu_percent")
@patch("psutil.virtual_memory")
@patch("psutil.disk_usage")
@patch("psutil.disk_io_counters")
@patch("psutil.net_io_counters")
def test_get_system_metrics(mock_net, mock_disk_io, mock_disk, mock_mem, mock_cpu):
    mock_cpu.side_effect = [50.0, [40.0, 60.0]]
    mock_mem.return_value.percent = 60.0
    mock_mem.return_value.available = 4000
    mock_mem.return_value.total = 8000
    mock_disk.return_value.percent = 70.0
    mock_disk.return_value.free = 3000
    mock_disk.return_value.total = 10000

    mock_disk_io.return_value.read_bytes = 100
    mock_disk_io.return_value.write_bytes = 200
    mock_disk_io.return_value.read_count = 10
    mock_disk_io.return_value.write_count = 20

    mock_net.return_value.bytes_sent = 300
    mock_net.return_value.bytes_recv = 400
    mock_net.return_value.packets_sent = 30
    mock_net.return_value.packets_recv = 40

    collector = MetricsCollector("test-worker")
    metrics = collector.get_system_metrics()

    assert metrics["cpu_usage_percent"] == 50.0
    assert metrics["cpu_cores_percent"] == [40.0, 60.0]
    assert metrics["memory_usage_percent"] == 60.0
    assert metrics["disk_usage_percent"] == 70.0
    assert metrics["disk_read_bytes"] == 100
    assert metrics["disk_write_bytes"] == 200
    assert metrics["network_bytes_sent"] == 300
    assert metrics["network_bytes_recv"] == 400
    assert "gpus" in metrics


def test_to_json():
    collector = MetricsCollector("test-worker")
    collector.task_metrics.record_task_start()
    collector.task_metrics.record_task_end("COMPLETED", 1.5)

    data = collector.to_json()
    assert data["worker_id"] == "test-worker"
    assert data["tasks"]["completed_total"] == 1
    assert data["tasks"]["avg_duration_seconds"] == 1.5
    assert "system" in data
