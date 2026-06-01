import platform
import plistlib
from unittest.mock import MagicMock, patch

import pytest
from sagent.system_info import get_gpu_info, get_intel_gpu_info, get_macos_gpu_info


def test_get_macos_gpu_info_apple_silicon():
    """Test macOS GPU detection for Apple Silicon."""
    # Mock XML output from system_profiler
    mock_data = [
        {
            "_items": [
                {
                    "_name": "Apple M2 Pro",
                    "spdisplays_vendor": "sppci_vendor_Apple",
                    "sppci_model": "Apple M2 Pro",
                    "sppci_cores": "19",
                    # Apple Silicon often doesn't show VRAM here
                }
            ]
        }
    ]

    mock_result = MagicMock()
    mock_result.returncode = 0
    mock_result.stdout = plistlib.dumps(mock_data)

    with (
        patch("platform.system", return_value="Darwin"),
        patch("sagent.system_info.subprocess.run", return_value=mock_result),
        patch("sagent.system_info.get_ram_gb", return_value=16.0),
    ):

        vram, name, manuf, _, _ = get_macos_gpu_info()
        assert manuf == "Apple"
        assert name == "Apple M2 Pro"
        assert vram == 16.0  # Unified memory fallback


def test_get_macos_gpu_info_intel():
    """Test macOS GPU detection for Intel Mac."""
    mock_data = [
        {
            "_items": [
                {
                    "_name": "Intel UHD Graphics 630",
                    "spdisplays_vendor": "Intel",
                    "spdisplays_vram": "1536 MB",
                }
            ]
        }
    ]

    mock_result = MagicMock()
    mock_result.returncode = 0
    mock_result.stdout = plistlib.dumps(mock_data)

    with (
        patch("platform.system", return_value="Darwin"),
        patch("sagent.system_info.subprocess.run", return_value=mock_result),
    ):

        vram, name, manuf, _, _ = get_macos_gpu_info()
        assert manuf == "Intel"
        assert name == "Intel UHD Graphics 630"
        assert vram == 1.5


def test_get_macos_gpu_info_multiple():
    """Test macOS GPU detection with multiple GPUs (picking dedicated)."""
    mock_data = [
        {
            "_items": [
                {
                    "_name": "Intel UHD Graphics 630",
                    "spdisplays_vendor": "Intel",
                    "spdisplays_vram": "1536 MB",
                },
                {
                    "_name": "AMD Radeon Pro 5500M",
                    "spdisplays_vendor": "AMD",
                    "spdisplays_vram": "4 GB",
                },
            ]
        }
    ]

    mock_result = MagicMock()
    mock_result.returncode = 0
    mock_result.stdout = plistlib.dumps(mock_data)

    with (
        patch("platform.system", return_value="Darwin"),
        patch("sagent.system_info.subprocess.run", return_value=mock_result),
    ):

        vram, name, manuf, _, _ = get_macos_gpu_info()
        assert manuf == "AMD"  # 4GB > 1.5GB
        assert name == "AMD Radeon Pro 5500M"
        assert vram == 4.0


def test_get_intel_gpu_info_linux_lspci():
    """Test Intel Arc detection on Linux via lspci."""
    mock_result = MagicMock()
    mock_result.returncode = 0
    mock_result.stdout = (
        "03:00.0 VGA compatible controller: Intel Corporation Device 56a0 (rev 08)\n"
    )

    with (
        patch("platform.system", return_value="Linux"),
        patch("sagent.system_info.subprocess.run", return_value=mock_result),
        patch("sagent.system_info.Path.exists", return_value=False),
    ):  # Skip sysfs

        vram, name, manuf, _, _ = get_intel_gpu_info()
        assert manuf == "Intel"
        assert "Device 56a0" in name


def test_gpu_info_priority():
    """Test priority order in get_gpu_info."""
    with (
        patch("platform.system", return_value="Linux"),
        patch(
            "sagent.system_info.get_nvidia_gpu_info",
            return_value=(None, None, None, None, None),
        ),
        patch(
            "sagent.system_info.get_amd_gpu_info",
            return_value=(8.0, "RX 580", "AMD", None, None),
        ),
        patch(
            "sagent.system_info.get_intel_gpu_info",
            return_value=(16.0, "Arc A770", "Intel", None, None),
        ),
    ):

        vram, name, manuf, _, _ = get_gpu_info()
        assert manuf == "AMD"  # AMD takes precedence over Intel in current impl
        assert name == "RX 580"
