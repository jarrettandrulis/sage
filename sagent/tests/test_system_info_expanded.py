import platform
from unittest.mock import MagicMock, patch

import pytest

from sagent.system_info import get_gpu_info, get_hostname, get_ip_address


def test_get_hostname():
    with patch("socket.gethostname", return_value="test-host"):
        assert get_hostname() == "test-host"


def test_get_ip_address():
    with patch("socket.socket") as mock_socket:
        mock_instance = mock_socket.return_value
        mock_instance.getsockname.return_value = ("192.168.1.100", 12345)
        assert get_ip_address() == "192.168.1.100"


def test_get_gpu_info_no_gputil():
    with patch("sagent.system_info.GPUtil", None), patch(
        "sagent.system_info.subprocess.run"
    ) as mock_run, patch("platform.system", return_value="Linux"):
        mock_run.return_value.returncode = 1
        gpus = get_gpu_info()
        assert gpus == (None, None, None, None, None)


def test_get_gpu_info_with_gpus():
    mock_gpu = MagicMock()
    mock_gpu.name = "NVIDIA RTX 3080"
    mock_gpu.memoryTotal = 10240

    with patch("sagent.system_info.GPUtil") as mock_gputil, patch(
        "platform.system", return_value="Linux"
    ):
        mock_gputil.getGPUs.return_value = [mock_gpu]
        gpus = get_gpu_info()
        assert gpus[1] == "NVIDIA RTX 3080"
        assert gpus[0] == 10.0
