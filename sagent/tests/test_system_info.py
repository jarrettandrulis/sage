import os
from unittest.mock import MagicMock, patch

import pytest
from sagent.system_info import get_cpu_info, get_ram_gb, get_worker_id


def test_get_worker_id_new(tmp_path):
    """Test generating a new worker ID."""
    id_file = tmp_path / "worker_id"
    worker_id = get_worker_id(str(id_file))
    assert worker_id is not None
    assert id_file.exists()
    assert id_file.read_text() == worker_id


def test_get_worker_id_existing(tmp_path):
    """Test loading an existing worker ID."""
    id_file = tmp_path / "worker_id"
    id_file.write_text("existing-id")
    worker_id = get_worker_id(str(id_file))
    assert worker_id == "existing-id"


@patch("psutil.virtual_memory")
def test_get_ram_gb(mock_vm):
    """Test RAM detection."""
    mock_vm.return_value.total = 8 * (1024**3)
    ram = get_ram_gb()
    assert ram == 8.0


@patch("psutil.cpu_count")
@patch("psutil.cpu_freq")
def test_get_cpu_info(mock_freq, mock_count):
    """Test CPU info detection."""
    mock_count.return_value = 8
    mock_freq.return_value.max = 3500.0

    cores, speed = get_cpu_info()
    assert cores == 8
    assert speed == 3.5


def test_get_nvidia_gpu_info_smi():
    """Test NVIDIA GPU detection via nvidia-smi fallback."""
    from sagent.system_info import get_nvidia_gpu_info

    mock_result = MagicMock()
    mock_result.returncode = 0
    mock_result.stdout = "NVIDIA GeForce RTX 3080, 10240\n"

    with patch("sagent.system_info.GPUtil", None), patch(
        "sagent.system_info.subprocess.run", return_value=mock_result
    ):
        vram, name, manuf, _, _ = get_nvidia_gpu_info()
        assert manuf == "NVIDIA"
        assert name == "NVIDIA GeForce RTX 3080"
        assert vram == 10.0


def test_get_amd_gpu_info_rocm():
    """Test AMD GPU detection via rocm-smi."""
    from sagent.system_info import get_amd_gpu_info

    mock_result = MagicMock()
    mock_result.returncode = 0
    mock_result.stdout = (
        "GPU[0] : Product Name: Radeon RX 6800 XT\nGPU[0] : VRAM: 16384 MB\n"
    )

    with patch("sagent.system_info.subprocess.run", return_value=mock_result):
        vram, name, manuf, _, _ = get_amd_gpu_info()
        assert manuf == "AMD"
        assert "Radeon RX 6800 XT" in name
        assert vram == 16.0


def test_gather_system_info_full(tmp_path):
    """Test gather_system_info with mocked GPU."""
    from sagent.system_info import gather_system_info

    worker_id_file = tmp_path / "worker_id"

    with patch(
        "sagent.system_info.get_gpu_info",
        return_value=(8.0, "Test GPU", "NVIDIA", None, None),
    ), patch("psutil.virtual_memory") as mock_vm:
        mock_vm.return_value.total = 16 * (1024**3)
        info = gather_system_info(str(worker_id_file))
        assert info["gpu_class"] == "Test GPU"
        assert info["vram_gb"] == 8.0
        assert info["ram_gb"] == 16.0
