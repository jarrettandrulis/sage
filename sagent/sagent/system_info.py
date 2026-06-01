"""
System information gathering for Sagent.
"""

import logging
import os
import platform
import plistlib
import re
import shutil
import socket
import subprocess
import uuid
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

try:
    import psutil
except ImportError:
    psutil = None

try:
    import GPUtil
except ImportError:
    GPUtil = None

logger = logging.getLogger(__name__)


def get_worker_id(worker_id_file: str) -> str:
    """
    Get or create a persistent, deterministic worker ID.

    Args:
        worker_id_file: Path to file storing the worker ID

    Returns:
        Worker ID string
    """
    # Create directory if it doesn't exist
    os.makedirs(os.path.dirname(worker_id_file), exist_ok=True)

    # Try to read existing worker ID
    if os.path.exists(worker_id_file):
        try:
            with open(worker_id_file, "r") as f:
                worker_id = f.read().strip()
                if worker_id:
                    logger.info(f"Loaded existing worker ID: {worker_id}")
                    return worker_id
        except Exception as e:
            logger.warning(f"Failed to read worker ID file: {e}")

    # Generate new deterministic worker ID based on MAC address
    try:
        mac_address = str(uuid.getnode())
        worker_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, mac_address))
        logger.info(
            f"Generated new deterministic worker ID based on MAC address: {worker_id}"
        )
    except Exception as e:
        logger.error(
            f"Failed to generate deterministic ID, falling back to random. Error: {e}"
        )
        worker_id = str(uuid.uuid4())

    # Save it
    try:
        with open(worker_id_file, "w") as f:
            f.write(worker_id)
        logger.info(f"Saved new worker ID to {worker_id_file}")
    except Exception as e:
        logger.error(f"Failed to save worker ID: {e}")

    return worker_id


def get_ip_address() -> str:
    """
    Get the primary IP address of this machine.

    Returns:
        IP address string
    """
    try:
        # Create a socket to determine the primary IP
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception as e:
        logger.error(f"Failed to get IP address: {e}")
        return "unknown"


def get_hostname() -> str:
    """
    Get the system hostname.
    Tries /etc/hostname first, then socket.gethostname().
    """
    try:
        # Try reading /etc/hostname which is common on Linux devices
        if os.path.exists("/etc/hostname"):
            with open("/etc/hostname", "r") as f:
                name = f.read().strip()
                if name:
                    return name
    except Exception:
        pass

    # Fallback to python socket
    try:
        return socket.gethostname()
    except:
        return "unknown"


def get_ram_gb() -> float:
    """
    Get total RAM in GB.

    Returns:
        Total RAM in GB (rounded to 2 decimal places)
    """
    if psutil:
        try:
            ram_bytes = psutil.virtual_memory().total
            ram_gb = ram_bytes / (1024**3)
            logger.debug(f"RAM detected: {ram_gb:.2f} GB ({ram_bytes} bytes)")
            return round(ram_gb, 2)
        except Exception as e:
            logger.error(f"Failed to get RAM: {e}")
    else:
        logger.warning("psutil not available, cannot detect RAM")
    return 0.0


def get_storage_gb() -> float:
    """
    Get available storage in GB (root partition).

    Returns:
        Available storage in GB
    """
    if psutil:
        try:
            return psutil.disk_usage("/").free / (1024**3)
        except Exception as e:
            logger.error(f"Failed to get storage: {e}")
    return 0.0


def get_cpu_info() -> tuple:
    """
    Get CPU information.

    Returns:
        Tuple of (cpu_cores, cpu_speed_ghz)
    """
    cpu_cores = 0
    cpu_speed_ghz = 0.0

    if psutil:
        try:
            cpu_cores = psutil.cpu_count(logical=False) or psutil.cpu_count(
                logical=True
            )

            # Try to get CPU frequency
            freq = psutil.cpu_freq()
            if freq:
                cpu_speed_ghz = freq.max / 1000.0 if freq.max else freq.current / 1000.0
        except Exception as e:
            logger.error(f"Failed to get CPU info: {e}")

    return cpu_cores, cpu_speed_ghz


def get_config_labels(config_path: str) -> Dict[str, str]:
    """
    Read custom labels from agent CONFIG file.
    Format in CONFIG: SAGE_LABELS=key1=value1,key2=value2
    """
    labels: Dict[str, str] = {}
    if not os.path.exists(config_path):
        return labels

    try:
        with open(config_path, "r") as f:
            for line in f:
                line = line.strip()
                if line.startswith("SAGE_LABELS="):
                    _, label_str = line.split("=", 1)
                    # Parse comma-separated key=value pairs
                    for item in label_str.split(","):
                        if "=" in item:
                            k, v = item.split("=", 1)
                            labels[k.strip()] = v.strip()
                    break
    except Exception as e:
        logger.warning(f"Failed to parse labels from {config_path}: {e}")

    return labels


def get_nvidia_gpu_info() -> (
    Tuple[
        Optional[float], Optional[str], Optional[str], Optional[float], Optional[float]
    ]
):
    """
    Get NVIDIA GPU information using GPUtil or nvidia-smi fallback.

    Returns:
        Tuple of (vram_gb, gpu_class, gpu_manufacturer, gpu_speed_mhz, memory_bandwidth_gbps)
    """
    # Try GPUtil first
    if GPUtil:
        try:
            gpus = GPUtil.getGPUs()
            if gpus:
                gpu = gpus[0]  # Use first GPU
                vram_gb = gpu.memoryTotal / 1024.0  # Convert MB to GB
                gpu_class = gpu.name
                gpu_manufacturer = "NVIDIA"
                logger.info(
                    f"Detected NVIDIA GPU via GPUtil: {gpu_class} with {vram_gb:.1f}GB VRAM"
                )
                return vram_gb, gpu_class, gpu_manufacturer, None, None
        except Exception as e:
            logger.debug(f"GPUtil failed: {e}")

    # Fallback to nvidia-smi
    try:
        result = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=name,memory.total",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if result.returncode == 0 and result.stdout.strip():
            # Parse output: "NVIDIA GeForce RTX 3080, 10240"
            line = result.stdout.strip().split("\n")[0]
            parts = line.split(",")
            if len(parts) >= 2:
                gpu_class = parts[0].strip()
                vram_mb = float(parts[1].strip())
                vram_gb = vram_mb / 1024.0
                gpu_manufacturer = "NVIDIA"
                logger.info(
                    f"Detected NVIDIA GPU via nvidia-smi: {gpu_class} with {vram_gb:.1f}GB VRAM"
                )
                return vram_gb, gpu_class, gpu_manufacturer, None, None
    except (subprocess.TimeoutExpired, FileNotFoundError, Exception) as e:
        logger.debug(f"nvidia-smi fallback failed: {e}")

    return None, None, None, None, None


def get_cuda_version() -> Optional[str]:
    """
    Get CUDA toolkit version.

    Returns:
        CUDA version string (e.g., '12.1') or None
    """
    # Try nvcc first
    try:
        result = subprocess.run(
            ["nvcc", "--version"], capture_output=True, text=True, timeout=5
        )
        if result.returncode == 0:
            # Parse "Cuda compilation tools, release 12.1, V12.1.105"
            match = re.search(r"release\s+([\d.]+)", result.stdout)
            if match:
                version = match.group(1)
                logger.info(f"Detected CUDA version via nvcc: {version}")
                return version
    except (subprocess.TimeoutExpired, FileNotFoundError):
        pass

    # Fallback to nvidia-smi
    try:
        result = subprocess.run(
            ["nvidia-smi", "--query-gpu=driver_version", "--format=csv,noheader"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if result.returncode == 0:
            driver_version = result.stdout.strip().split("\n")[0]
            logger.info(f"Detected NVIDIA driver version: {driver_version}")
            return driver_version
    except (subprocess.TimeoutExpired, FileNotFoundError):
        pass

    return None


def get_rocm_version() -> Optional[str]:
    """
    Get ROCm version for AMD GPUs.

    Returns:
        ROCm version string (e.g., '5.7.0') or None
    """
    # Try rocminfo
    try:
        result = subprocess.run(["rocminfo"], capture_output=True, text=True, timeout=5)
        if result.returncode == 0:
            match = re.search(r"ROCm-.*?([\d.]+)", result.stdout)
            if match:
                version = match.group(1)
                logger.info(f"Detected ROCm version: {version}")
                return version
    except (subprocess.TimeoutExpired, FileNotFoundError):
        pass

    # Check /opt/rocm/.info/version
    try:
        version_file = Path("/opt/rocm/.info/version")
        if version_file.exists():
            version = version_file.read_text().strip()
            if version:
                logger.info(f"Detected ROCm version from file: {version}")
                return version
    except Exception:
        pass

    return None


def get_amd_gpu_info() -> (
    Tuple[
        Optional[float], Optional[str], Optional[str], Optional[float], Optional[float]
    ]
):
    """
    Get AMD GPU information using rocm-smi or sysfs.

    Returns:
        Tuple of (vram_gb, gpu_class, gpu_manufacturer, gpu_speed_mhz, memory_bandwidth_gbps)
    """
    vram_gb = None
    gpu_class = None
    gpu_manufacturer = "AMD"

    # Try rocm-smi first (most reliable for AMD)
    try:
        result = subprocess.run(
            ["rocm-smi", "--showproductname", "--showmeminfo", "vram"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if result.returncode == 0:
            output = result.stdout

            # Extract GPU name
            name_match = re.search(
                r"GPU\[0\].*?(?:Product Name|Card series):\s*(.+)", output, re.I
            )
            if name_match:
                gpu_class = name_match.group(1).strip()

            # Extract VRAM (handle MB, GB, and Bytes)
            vram_match = re.search(
                r"GPU\[0\].*?(\d+(?:\.\d+)?)\s*(MB|GB)", output, re.I
            )
            if vram_match:
                value = float(vram_match.group(1))
                unit = vram_match.group(2).upper()
                vram_gb = value if unit == "GB" else value / 1024.0
            else:
                # Try Bytes format: "VRAM Total Memory (B): 17163091968"
                vram_match = re.search(r"GPU\[0\].*?\(B\):\s*(\d+)", output, re.I)
                if vram_match:
                    vram_gb = float(vram_match.group(1)) / (1024**3)

            if gpu_class:
                logger.info(
                    f"Detected AMD GPU via rocm-smi: {gpu_class} with {vram_gb:.1f}GB VRAM"
                    if vram_gb
                    else f"Detected AMD GPU via rocm-smi: {gpu_class}"
                )
                return vram_gb, gpu_class, gpu_manufacturer, None, None
    except (subprocess.TimeoutExpired, FileNotFoundError, Exception) as e:
        logger.debug(f"rocm-smi not available or failed: {e}")

    # Try reading from sysfs
    try:
        drm_path = Path("/sys/class/drm")
        if drm_path.exists():
            for card_dir in sorted(drm_path.glob("card[0-9]")):
                device_dir = card_dir / "device"

                # Check vendor ID (AMD is 0x1002)
                vendor_file = device_dir / "vendor"
                if vendor_file.exists():
                    vendor_id = vendor_file.read_text().strip().lower()
                    if vendor_id != "0x1002":
                        continue

                # Read GPU name from various possible locations
                name_files = [
                    device_dir / "product_name",
                    device_dir / "name",
                ]

                for name_file in name_files:
                    if name_file.exists():
                        try:
                            gpu_class = name_file.read_text().strip()
                            if gpu_class:
                                break
                        except:
                            pass

                # Try to read VRAM size from mem_info_vram_total (in bytes)
                vram_file = device_dir / "mem_info_vram_total"
                if vram_file.exists():
                    try:
                        vram_bytes = int(vram_file.read_text().strip())
                        vram_gb = vram_bytes / (1024**3)
                    except:
                        pass

                if gpu_class:
                    logger.info(
                        f"Detected AMD GPU via sysfs: {gpu_class} with {vram_gb:.1f}GB VRAM"
                        if vram_gb
                        else f"Detected AMD GPU via sysfs: {gpu_class}"
                    )
                    return vram_gb, gpu_class, gpu_manufacturer, None, None
    except Exception as e:
        logger.debug(f"sysfs GPU detection failed: {e}")

    # Fallback to lspci
    try:
        result = subprocess.run(["lspci"], capture_output=True, text=True, timeout=5)
        if result.returncode == 0:
            for line in result.stdout.split("\n"):
                if "VGA" in line or "Display" in line or "3D" in line:
                    if "AMD" in line or "ATI" in line or "Radeon" in line:
                        # Match after the device class label to avoid capturing the PCI address
                        match = re.search(
                            r"(?:VGA compatible controller|Display controller|3D controller):\s*(.+)$",
                            line,
                        )
                        if match:
                            gpu_class = match.group(1).strip()
                            # Simplify "Advanced Micro Devices, Inc. [AMD/ATI] Foo" -> "AMD Foo"
                            gpu_class = re.sub(
                                r"Advanced Micro Devices,\s*Inc\.\s*\[AMD/ATI\]\s*",
                                "AMD ",
                                gpu_class,
                            ).strip()
                            logger.info(f"Detected AMD GPU via lspci: {gpu_class}")
                            return vram_gb, gpu_class, gpu_manufacturer, None, None
    except (subprocess.TimeoutExpired, FileNotFoundError, Exception) as e:
        logger.debug(f"lspci failed: {e}")

    return None, None, None, None, None


def get_intel_gpu_info() -> (
    Tuple[
        Optional[float], Optional[str], Optional[str], Optional[float], Optional[float]
    ]
):
    """
    Get Intel GPU information (Arc, Iris, etc.) using lspci or sysfs.

    Returns:
        Tuple of (vram_gb, gpu_class, gpu_manufacturer, gpu_speed_mhz, memory_bandwidth_gbps)
    """
    vram_gb = None
    gpu_class = None
    gpu_manufacturer = "Intel"

    if platform.system() != "Linux":
        return None, None, None, None, None

    # Try reading from sysfs
    try:
        drm_path = Path("/sys/class/drm")
        if drm_path.exists():
            for card_dir in sorted(drm_path.glob("card[0-9]")):
                device_dir = card_dir / "device"
                # Intel vendor ID is 0x8086
                vendor_file = device_dir / "vendor"
                if vendor_file.exists() and vendor_file.read_text().strip() == "0x8086":
                    # Read product name if available
                    name_file = device_dir / "product_name"
                    if name_file.exists():
                        gpu_class = name_file.read_text().strip()

                    if not gpu_class:
                        # Fallback: Check if it's an Arc card
                        try:
                            # Intel usually doesn't expose human name in sysfs cleanly without extra drivers
                            # But we can check device ID or use lspci
                            pass
                        except:
                            pass

                    # Try to read VRAM size
                    for vram_file in [
                        device_dir / "mem_info_vram_total",
                        device_dir / "lmem_total_bytes",
                    ]:
                        if vram_file.exists():
                            try:
                                vram_bytes = int(vram_file.read_text().strip())
                                vram_gb = vram_bytes / (1024**3)
                                break
                            except:
                                pass

                    if gpu_class:
                        logger.info(
                            f"Detected Intel GPU via sysfs: {gpu_class} with {vram_gb:.1f}GB VRAM"
                            if vram_gb
                            else f"Detected Intel GPU via sysfs: {gpu_class}"
                        )
                        return vram_gb, gpu_class, gpu_manufacturer, None, None
    except Exception as e:
        logger.debug(f"Intel sysfs GPU detection failed: {e}")

    # Fallback to lspci
    try:
        result = subprocess.run(["lspci"], capture_output=True, text=True, timeout=5)
        if result.returncode == 0:
            for line in result.stdout.split("\n"):
                if "VGA" in line or "Display" in line or "3D" in line:
                    if "Intel Corporation" in line:
                        # Extract GPU name
                        match = re.search(r":\s*Intel Corporation\s+(.+)$", line)
                        if match:
                            gpu_class = match.group(1).strip()
                            # Clean up common suffixes
                            gpu_class = re.sub(r"\(rev \w+\)", "", gpu_class).strip()
                            logger.info(f"Detected Intel GPU via lspci: {gpu_class}")
                            return vram_gb, gpu_class, gpu_manufacturer, None, None
    except Exception as e:
        logger.debug(f"Intel lspci detection failed: {e}")

    return None, None, None, None, None


def get_macos_gpu_info() -> (
    Tuple[
        Optional[float], Optional[str], Optional[str], Optional[float], Optional[float]
    ]
):
    """
    Get macOS GPU information using system_profiler.

    Returns:
        Tuple of (vram_gb, gpu_class, gpu_manufacturer, gpu_speed_mhz, memory_bandwidth_gbps)
    """
    if platform.system() != "Darwin":
        return None, None, None, None, None

    try:
        result = subprocess.run(
            ["system_profiler", "SPDisplaysDataType", "-xml"],
            capture_output=True,
            timeout=10,
        )
        if result.returncode == 0:
            data = plistlib.loads(result.stdout)
            if data and len(data) > 0 and "_items" in data[0]:
                gpu_items = data[0]["_items"]
                if gpu_items:
                    # Sort by VRAM (if available) to pick the most powerful GPU
                    def get_vram_val(item):
                        v_str = item.get("spdisplays_vram", "")
                        m = re.search(r"(\d+)\s*(GB|MB)", v_str)
                        if m:
                            val = float(m.group(1))
                            return val if m.group(2) == "GB" else val / 1024.0
                        return 0.0

                    gpu = sorted(gpu_items, key=get_vram_val, reverse=True)[0]

                    gpu_class = gpu.get("sppci_model", gpu.get("_name"))

                    # Manufacturer
                    vendor_str = gpu.get("spdisplays_vendor", "")
                    if "Apple" in vendor_str or "sppci_vendor_Apple" in vendor_str:
                        gpu_manufacturer = "Apple"
                    elif "Intel" in vendor_str:
                        gpu_manufacturer = "Intel"
                    elif "AMD" in vendor_str or "ATI" in vendor_str:
                        gpu_manufacturer = "AMD"
                    elif "NVIDIA" in vendor_str:
                        gpu_manufacturer = "NVIDIA"
                    else:
                        gpu_manufacturer = "Other"

                    # VRAM
                    vram_gb = None
                    vram_str = gpu.get("spdisplays_vram")
                    if vram_str:
                        # Format is often "8 GB" or "1536 MB"
                        match = re.search(r"(\d+)\s*(GB|MB)", vram_str)
                        if match:
                            value = float(match.group(1))
                            unit = match.group(2)
                            vram_gb = value if unit == "GB" else value / 1024.0

                    # If Apple Silicon and no VRAM reported, it's unified memory.
                    # We'll use system RAM as total potential VRAM.
                    if gpu_manufacturer == "Apple" and vram_gb is None:
                        vram_gb = get_ram_gb()

                    logger.info(
                        f"Detected macOS GPU: {gpu_class} ({gpu_manufacturer}) with {vram_gb if vram_gb else 'unknown'}GB VRAM"
                    )
                    return vram_gb, gpu_class, gpu_manufacturer, None, None
    except Exception as e:
        logger.debug(f"macOS GPU detection failed: {e}")

    return None, None, None, None, None


def get_gpu_info() -> (
    Tuple[
        Optional[float], Optional[str], Optional[str], Optional[float], Optional[float]
    ]
):
    """
    Get GPU information for NVIDIA, AMD, Intel, and macOS GPUs.

    Returns:
        Tuple of (vram_gb, gpu_class, gpu_manufacturer, gpu_speed_mhz, memory_bandwidth_gbps)
    """
    # 1. Try macOS (Darwin)
    if platform.system() == "Darwin":
        return get_macos_gpu_info()

    # 2. Try NVIDIA
    vram_gb, gpu_class, gpu_manufacturer, gpu_speed_mhz, memory_bandwidth_gbps = (
        get_nvidia_gpu_info()
    )
    if gpu_class:
        return (
            vram_gb,
            gpu_class,
            gpu_manufacturer,
            gpu_speed_mhz,
            memory_bandwidth_gbps,
        )

    # 3. Try AMD
    vram_gb, gpu_class, gpu_manufacturer, gpu_speed_mhz, memory_bandwidth_gbps = (
        get_amd_gpu_info()
    )
    if gpu_class:
        return (
            vram_gb,
            gpu_class,
            gpu_manufacturer,
            gpu_speed_mhz,
            memory_bandwidth_gbps,
        )

    # 4. Try Intel
    vram_gb, gpu_class, gpu_manufacturer, gpu_speed_mhz, memory_bandwidth_gbps = (
        get_intel_gpu_info()
    )
    if gpu_class:
        return (
            vram_gb,
            gpu_class,
            gpu_manufacturer,
            gpu_speed_mhz,
            memory_bandwidth_gbps,
        )

    logger.info("No GPU detected")
    return None, None, None, None, None


def gather_system_info(
    worker_id_file: str, dynamic_only: bool = False
) -> Dict[str, Any]:
    """
    Gather system information.

    Args:
        worker_id_file: Path to worker ID file
        dynamic_only: If True, only gather frequently changing metrics (RAM, Storage, CPU usage).

    Returns:
        Dictionary of system information
    """
    if dynamic_only:
        ram_gb = get_ram_gb()
        storage_gb = get_storage_gb()

        cpu_usage = 0.0
        if psutil:
            try:
                cpu_usage = psutil.cpu_percent(interval=0.1)
            except:
                pass

        dynamic_info = {
            "ram_gb": ram_gb,
            "storage_gb": storage_gb,
            "cpu_usage_percent": cpu_usage,
        }

        vram_gb, _, _, _, _ = get_gpu_info()
        if vram_gb is not None:
            dynamic_info["vram_gb"] = vram_gb
            dynamic_info["available_vram_gb"] = vram_gb

        return dynamic_info

    logger.info("Gathering system information...")

    # Get sagent version
    try:
        from . import __version__

        sagent_version = __version__
    except:
        sagent_version = "unknown"

    worker_id = get_worker_id(worker_id_file)
    ip_address = get_ip_address()
    hostname = get_hostname()
    ram_gb = get_ram_gb()
    storage_gb = get_storage_gb()
    cpu_cores, cpu_speed_ghz = get_cpu_info()
    vram_gb, gpu_class, gpu_manufacturer, gpu_speed_mhz, memory_bandwidth_gbps = (
        get_gpu_info()
    )

    # Get labels from local CONFIG
    base_dir = os.path.dirname(worker_id_file)
    config_path = os.path.join(base_dir, "CONFIG")
    labels = get_config_labels(config_path)

    # Capability Detection
    capabilities = []
    if shutil.which("podman"):
        capabilities.append("podman")
    if shutil.which("docker"):
        capabilities.append("docker")

    utmctl_path = (
        shutil.which("utmctl") or "/Applications/UTM.app/Contents/MacOS/utmctl"
    )
    if platform.system() == "Darwin" and os.path.exists(utmctl_path):
        capabilities.append("macos_vms")

    info: Dict[str, Any] = {
        "worker_id": worker_id,
        "ip_address": ip_address,
        "hostname": hostname,
        "ram_gb": ram_gb,
        "storage_gb": storage_gb,
        "cpu_cores": cpu_cores,
        "sagent_version": sagent_version,
        "labels": labels,
        "capabilities": capabilities,
    }

    # Add optional fields only if they have values
    if cpu_speed_ghz:
        info["cpu_speed_ghz"] = cpu_speed_ghz

    if vram_gb is not None:
        info["vram_gb"] = vram_gb
        info["available_vram_gb"] = vram_gb

    if gpu_class:
        info["gpu_class"] = gpu_class

    if gpu_manufacturer:
        info["gpu_manufacturer"] = gpu_manufacturer

    if gpu_speed_mhz:
        info["gpu_speed_mhz"] = gpu_speed_mhz

    if memory_bandwidth_gbps:
        info["memory_bandwidth_gbps"] = memory_bandwidth_gbps

    # Unified memory detection (AMD APU / shared VRAM+RAM pool)
    # If VRAM + RAM is within 5 GB of a standard pool size, the node has a
    # single shared memory bank partitioned between GPU and system in BIOS.
    if vram_gb is not None and ram_gb:
        total = vram_gb + ram_gb
        for pool_size in [32, 48, 64, 96, 128, 192, 256]:
            if abs(total - pool_size) < 6:
                info["unified_memory"] = True
                info["memory_pool_gb"] = pool_size
                logger.info(
                    f"Unified memory detected: {vram_gb:.0f}GB VRAM + {ram_gb:.0f}GB RAM "
                    f"≈ {pool_size}GB shared pool"
                )
                break

    logger.info(
        f"System info gathered: worker_id={worker_id}, ip={ip_address}, "
        f"ram={ram_gb:.1f}GB, cpu_cores={cpu_cores}, sagent_version={sagent_version}"
    )

    # Add GPU driver/toolkit versions
    if gpu_manufacturer == "NVIDIA":
        cuda_version = get_cuda_version()
        if cuda_version:
            info["cuda_version"] = cuda_version
    elif gpu_manufacturer == "AMD":
        rocm_version = get_rocm_version()
        if rocm_version:
            info["rocm_version"] = rocm_version

    return info
