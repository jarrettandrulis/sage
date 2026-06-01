"""
Main entry point for Sagent.
"""

import asyncio
import json
import logging
import os
import platform
import re
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import tarfile
import time
from datetime import datetime, timedelta
from logging.handlers import TimedRotatingFileHandler
from pathlib import Path
from typing import Dict, List, Optional

import aiofiles
import click
import requests

from . import __version__
from .artifacts import (
    cache_filename_for_artifact,
    strip_store_scheme,
    task_artifact_relative_path,
)
from .cache_manager import evict_old_artifacts
from .client import NeedRegistrationError, SageClient
from .config import (
    CHECKIN_INTERVAL,
    HEARTBEAT_INTERVAL,
    LOG_DIR,
    LOG_FILE,
    LOG_RETENTION_DAYS,
    MAX_ARTIFACT_CACHE_GB,
    MIN_DISK_PCT,
    PRESERVE_FAILED_TASKS,
    SAGE_SERVER_URL,
    SAGE_STORE_URL,
    SAGE_UTM_KEY,
    SAGE_UTM_TEMPLATE,
    SAGE_UTM_USER,
    SAGENT_DEBUG,
    SAGENT_DRY_RUN,
    TASK_DIR,
    TASK_INTERVAL,
    TASK_LOG_DIR,
    PID_DIR,
    WORKER_ID_FILE,
    get_config_summary,
)
from .container import (
    cleanup_old_containers,
    pause_container,
    run_hook_script,
    run_podman_task,
    stop_podman_task,
    unpause_container,
)
from .resource_monitor import ResourceMonitor
from .service_discovery import ServiceDiscovery
from .state_manager import OutboxManager, StateManager
from .system_info import gather_system_info
from .metrics import MetricsCollector
from .utm import UTMManager

# Configure logger
logger = logging.getLogger("sagent")


def _quote_command(cmd: List[str]) -> str:
    return " ".join(shlex.quote(str(part)) for part in cmd)


def _run_setup_command(cmd: List[str], dry_run: bool = False) -> None:
    click.echo(f"$ {_quote_command(cmd)}")
    if not dry_run:
        subprocess.run(cmd, check=True)


def _run_setup_script(label: str, script: str, dry_run: bool = False) -> None:
    click.echo(f"$ bash -lc # {label}")
    if dry_run:
        for line in script.strip().splitlines():
            click.echo(f"  {line}")
        return
    subprocess.run(["bash", "-lc", script], check=True)


def _read_linux_codename() -> str:
    release_file = Path("/etc/os-release")
    if release_file.exists():
        for line in release_file.read_text().splitlines():
            if line.startswith("VERSION_CODENAME="):
                return line.split("=", 1)[1].strip().strip('"')
            if line.startswith("UBUNTU_CODENAME="):
                return line.split("=", 1)[1].strip().strip('"')

    try:
        result = subprocess.run(
            ["lsb_release", "-cs"], capture_output=True, text=True, timeout=5
        )
        if result.returncode == 0 and result.stdout.strip():
            return result.stdout.strip()
    except Exception:
        pass

    return "noble"


def _detect_amd_gpu_host() -> bool:
    try:
        result = subprocess.run(["lspci"], capture_output=True, text=True, timeout=5)
        if result.returncode == 0:
            for line in result.stdout.splitlines():
                line_lower = line.lower()
                if (
                    "vga" in line_lower or "display" in line_lower or "3d" in line_lower
                ) and (
                    "advanced micro devices" in line_lower
                    or "amd/ati" in line_lower
                    or "radeon" in line_lower
                ):
                    return True
    except Exception:
        pass
    return Path("/dev/kfd").exists()


def _detect_rocm_gfx() -> Optional[str]:
    try:
        result = subprocess.run(["rocminfo"], capture_output=True, text=True, timeout=8)
        if result.returncode != 0:
            return None
        for line in result.stdout.splitlines():
            match = re.search(r"\bgfx([0-9a-fA-F]+)\b", line)
            if match:
                return match.group(1)
    except Exception:
        pass
    return None


def _write_sagent_env(values: Dict[str, str], dry_run: bool = False) -> None:
    env_path = Path("/etc/sage/sagent.env")
    content = "\n".join(f"{key}={value}" for key, value in sorted(values.items()))
    content += "\n"
    click.echo(f"$ install -m 0644 /dev/stdin {env_path}")
    if dry_run:
        for line in content.strip().splitlines():
            click.echo(f"  {line}")
        return
    env_path.parent.mkdir(parents=True, exist_ok=True)
    env_path.write_text(content)
    os.chmod(env_path, 0o644)


class Sagent:
    """
    Main Sagent application.
    """

    def __init__(self):
        """Initialize Sagent."""
        self.running = False
        self.client = None
        self.worker_id = None
        self.logger = logger
        self.service_discovery = None
        self.active_tasks = (
            {}
        )  # task_id -> {"status": status, "project_name": project_name}
        self.sidecar_processes = {}  # task_id -> subprocess.Popen for sidecar (legacy)
        self.p2p_announcer = None
        self.p2p_server = None
        self.checkin_task = None
        self.task_polling_task = None
        self.outbox_processor_task = None
        self.subprocess_monitor_task = None
        self.container_metrics_task = None
        self.store_url = None
        self.state_manager = StateManager(os.path.join(LOG_DIR, "state"))
        self.resource_monitor = ResourceMonitor(
            memory_threshold_pct=90.0, disk_threshold_pct=95.0, check_interval=5.0
        )
        self.utm_manager = UTMManager()
        self.task_ready_event = asyncio.Event()
        self.outbox_manager = OutboxManager(os.path.join(LOG_DIR, "state"))
        self.metrics_collector = MetricsCollector("unknown")
        # Track last reported system info for delta-based reporting
        self.last_reported_info = {}
        self.last_full_report_time = 0
        self.static_info = {}

        # Check if we are running as a zipapp (.pyz)
        # sys.argv[0] will be the .pyz file if executed directly
        self.running_as_pyz = sys.argv[0].endswith(".pyz")
        if self.running_as_pyz:
            self.logger.info(f"Running as standalone executable: {sys.argv[0]}")

    def setup_logging(self):
        """
        Setup logging with daily rotation and cleanup.
        """
        # Create log directory if it doesn't exist
        os.makedirs(LOG_DIR, exist_ok=True)

        # Get the base 'sagent' logger to capture logs from all modules
        base_logger = logging.getLogger("sagent")
        base_logger.setLevel(logging.INFO)

        # Remove existing handlers
        base_logger.handlers.clear()

        # Console handler
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setLevel(logging.INFO)
        console_formatter = logging.Formatter(
            "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
        )
        console_handler.setFormatter(console_formatter)
        base_logger.addHandler(console_handler)

        # File handler with daily rotation
        try:
            file_handler = TimedRotatingFileHandler(
                LOG_FILE, when="midnight", interval=1, backupCount=LOG_RETENTION_DAYS
            )
            file_handler.setLevel(logging.INFO)
            file_formatter = logging.Formatter(
                "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
            )
            file_handler.setFormatter(file_formatter)

            # Set the suffix for rotated files
            file_handler.suffix = "%Y-%m-%d"

            base_logger.addHandler(file_handler)
            base_logger.info("--- Sagent Log Started ---")
            base_logger.info(f"Logging to {LOG_FILE}")
        except Exception as e:
            # Fallback to console if file logging fails
            base_logger.error(
                f"CRITICAL: Failed to setup file logging at {LOG_FILE}: {e}"
            )
            base_logger.error(
                "Ensure you are running as root or have write permissions to the log directory."
            )

    def cleanup_old_logs(self):
        """
        Remove log files older than LOG_RETENTION_DAYS.
        """
        try:
            log_dir_path = Path(LOG_DIR)
            cutoff_date = datetime.now() - timedelta(days=LOG_RETENTION_DAYS)

            for log_file in log_dir_path.glob("sagent.log.*"):
                # Check if file is older than retention period
                file_time = datetime.fromtimestamp(log_file.stat().st_mtime)
                if file_time < cutoff_date:
                    log_file.unlink()
                    self.logger.info(f"Deleted old log file: {log_file}")

        except Exception as e:
            self.logger.error(f"Failed to cleanup old logs: {e}")

    def setup_directories(self):
        """
        Create necessary directories on startup.
        """
        directories = [
            LOG_DIR,
            os.path.dirname(WORKER_ID_FILE),
            TASK_DIR,
            TASK_LOG_DIR,
            os.path.join(LOG_DIR, "cache", "artifacts"),
        ]

        for directory in directories:
            try:
                os.makedirs(directory, exist_ok=True)
                self.logger.info(f"Ensured directory exists: {directory}")
            except Exception as e:
                self.logger.error(f"Failed to create directory {directory}: {e}")
                sys.exit(1)

    async def discover_and_initialize_client(self) -> bool:
        """
        Discover the Sage Server and Sage Store, and initialize the client.

        Returns:
            True if successful, False otherwise.
        """
        self.logger.info("Attempting to discover services on the network...")
        discovery = ServiceDiscovery()

        # Discover Server
        server_url = None
        if SAGE_SERVER_URL:
            self.logger.info(f"Using static server URL from config: {SAGE_SERVER_URL}")
            server_url = SAGE_SERVER_URL
        else:
            server_url = await discovery.discover_server()

        if server_url:
            self.client = SageClient(server_url, outbox_manager=self.outbox_manager)
            self.logger.info(
                f"Successfully initialized client for server at {server_url}"
            )
        else:
            self.logger.error(
                "Failed to discover Sage Server via mDNS and no SAGE_SERVER_URL configured."
            )
            return False

        # Discover Store
        if SAGE_STORE_URL:
            self.logger.info(f"Using static store URL from config: {SAGE_STORE_URL}")
            self.store_url = SAGE_STORE_URL
        else:
            self.store_url = await discovery.discover_store()

        if self.store_url:
            self.logger.info(f"Discovered Sage Store at {self.store_url}")
        else:
            self.logger.warning(
                "Failed to discover Sage Store. Task artifact uploading might be unavailable."
            )

        return True

    async def _start_sidecar(self, task_id: str, project_name: str) -> Optional[str]:
        """
        Launch a Sage Sidecar companion process for a task.
        Returns the Sidecar URL.
        """
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
                sock.bind(("127.0.0.1", 0))
                port = sock.getsockname()[1]

            sidecar_cmd = [
                sys.executable,
                "-m",
                "sage_sidecar.main",
                "--port",
                str(port),
                "--project",
                project_name or "unknown",
                "--task-id",
                task_id,
                "--server",
                self.client.server_url,
            ]

            self.logger.info(
                f"Launching Sage Sidecar for task {task_id} on port {port}"
            )
            process = subprocess.Popen(
                sidecar_cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                start_new_session=True,
            )
            self.sidecar_processes[task_id] = process

            # Wait for sidecar to be ready
            url = f"http://127.0.0.1:{port}"
            for _ in range(5):
                try:
                    import requests

                    if requests.get(f"{url}/health", timeout=1).status_code == 200:
                        return url
                except Exception:
                    await asyncio.sleep(1)

            # Log stderr to help diagnose startup failures (e.g. missing sage_sidecar module)
            if process.poll() is not None:
                stderr_output = process.stderr.read().decode(errors="replace").strip()  # type: ignore[union-attr]
                self.logger.error(
                    f"Sidecar for task {task_id} exited early (rc={process.returncode}): {stderr_output}"
                )
            else:
                self.logger.warning(
                    f"Sidecar for task {task_id} failed to respond to health check"
                )

            # Fall back to server-side sidecar endpoints — the container has guaranteed
            # outbound connectivity to the Sage server (used for artifact upload),
            # so this always works regardless of host network configuration.
            fallback_url = f"{self.client.server_url}/task/{task_id}/sidecar"
            self.logger.info(f"Using server-side sidecar fallback: {fallback_url}")
            return fallback_url
        except Exception as e:
            self.logger.error(f"Failed to launch sidecar for task {task_id}: {e}")
            return None

    def _stop_sidecar(self, task_id: str):
        """
        Terminate the sidecar companion for a task.
        """
        process = self.sidecar_processes.pop(task_id, None)
        if process:
            self.logger.info(f"Stopping sidecar for task {task_id}")
            try:
                process.terminate()
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
            except Exception as e:
                self.logger.error(f"Error stopping sidecar: {e}")

    async def initial_registration(self):
        """
        Perform initial registration with Sage Server.
        """
        self.logger.info("=" * 60)
        self.logger.info("Starting Sagent - Initial Registration")
        self.logger.info("=" * 60)

        # Wait for server to be available — retry indefinitely with backoff.
        # The server may be restarting, deploying, or temporarily unreachable.
        attempt = 0
        retry_delay = 5

        while True:
            attempt += 1
            self.logger.info(f"Checking server health (attempt {attempt})...")

            if await asyncio.to_thread(self.client.check_server_health):
                break

            self.logger.warning(f"Server not available, retrying in {retry_delay}s...")
            await asyncio.sleep(retry_delay)
            # Exponential backoff: 5 → 10 → 20 → 40 → 60 (cap)
            retry_delay = min(retry_delay * 2, 60)

        # Gather system information
        system_info = gather_system_info(WORKER_ID_FILE)
        system_info["metrics"] = self.metrics_collector.get_system_metrics()

        # Cache static info for later check-ins
        self.static_info = {
            "worker_id": system_info.get("worker_id"),
            "ip_address": system_info.get("ip_address"),
            "hostname": system_info.get("hostname"),
            "cpu_cores": system_info.get("cpu_cores"),
            "cpu_speed_ghz": system_info.get("cpu_speed_ghz"),
            "gpu_class": system_info.get("gpu_class"),
            "gpu_manufacturer": system_info.get("gpu_manufacturer"),
            "cuda_version": system_info.get("cuda_version"),
            "rocm_version": system_info.get("rocm_version"),
            "sagent_version": system_info.get("sagent_version"),
        }

        # Register with server
        response_data = await asyncio.to_thread(self.client.register, system_info)

        if response_data is not None:
            self.worker_id = system_info.get("worker_id")
            self.metrics_collector.worker_id = self.worker_id
            self.logger.info(
                f"Initial registration completed successfully (Worker ID: {self.worker_id})"
            )

            # Check for version updates
            if response_data and "latest_sagent_version" in response_data:
                latest_version = response_data["latest_sagent_version"]
                self.logger.info(
                    f"Server reports latest sagent version: {latest_version}"
                )
                await self.check_and_upgrade(latest_version)

            return True
        else:
            self.logger.error("Initial registration failed")
            return False

    async def checkin_loop(self):
        """
        Main check-in loop - runs every CHECKIN_INTERVAL seconds.
        Implements delta-based reporting to reduce server load.
        """
        self.logger.info(f"Starting check-in loop (interval: {CHECKIN_INTERVAL}s)")

        # 15 minute full refresh interval
        FULL_REFRESH_INTERVAL = 900

        while self.running:
            try:
                await asyncio.sleep(CHECKIN_INTERVAL)

                now = asyncio.get_event_loop().time()
                force_full = (now - self.last_full_report_time) > FULL_REFRESH_INTERVAL

                # Gather dynamic info
                current_info = gather_system_info(WORKER_ID_FILE, dynamic_only=True)
                current_info["active_tasks_count"] = len(self.active_tasks)

                # Determine if we should push
                should_push = force_full or not self.last_reported_info

                if not should_push:
                    # Check deltas
                    cpu_delta = abs(
                        current_info.get("cpu_usage_percent", 0)
                        - self.last_reported_info.get("cpu_usage_percent", 0)
                    )
                    ram_delta = abs(
                        current_info.get("ram_gb", 0)
                        - self.last_reported_info.get("ram_gb", 0)
                    )
                    tasks_changed = current_info[
                        "active_tasks_count"
                    ] != self.last_reported_info.get("active_tasks_count")

                    if cpu_delta > 5.0 or ram_delta > 0.5 or tasks_changed:
                        should_push = True

                if should_push:
                    self.logger.info(
                        f"Performing check-in (Reason: {'Full Refresh' if force_full else 'Delta Change'})"
                    )

                    # If it's time for a full refresh, gather everything
                    if force_full or not self.last_reported_info:
                        system_info = gather_system_info(WORKER_ID_FILE)
                        self.last_full_report_time = now
                        # Update static info cache
                        for k in self.static_info:
                            if k in system_info:
                                self.static_info[k] = system_info[k]
                    else:
                        # Merge dynamic metrics with cached static info to pass server validation
                        system_info = self.static_info.copy()
                        system_info.update(current_info)

                    # Add detailed metrics
                    system_info["metrics"] = self.metrics_collector.get_system_metrics()

                    # Check in with server
                    response_data = await asyncio.to_thread(
                        self.client.checkin, system_info
                    )

                    if response_data is not None:
                        self.last_reported_info = current_info
                        self.logger.info("Check-in successful.")

                        # Handle signals from server (suspend, resume, cancel)
                        if "signals" in response_data:
                            await self.handle_signals(response_data["signals"])

                        # Check for version updates
                        if response_data and "latest_sagent_version" in response_data:
                            latest_version = response_data["latest_sagent_version"]
                            await self.check_and_upgrade(latest_version)

                    else:
                        self.logger.warning("Check-in failed, will retry next interval")
                else:
                    self.logger.debug(
                        "Skipping check-in: No significant resource changes."
                    )

                # Cleanup old logs after each check-in
                self.cleanup_old_logs()

                # Always check for task cancellations, even if we skipped check-in
                await self.check_for_cancellations()

            except asyncio.CancelledError:
                self.logger.info("Check-in loop cancelled.")
                break
            except Exception as e:
                self.logger.error(f"Error in check-in loop: {e}")
                # Wait a bit before retrying to avoid spamming logs on persistent errors
                await asyncio.sleep(60)

    async def download_and_cache_artifacts(self, artifacts: list, task_work_dir: Path):
        """
        Download required artifacts from the Sage Store, caching them locally.
        Uses parallel downloads for improved performance.
        """
        cache_base = Path(LOG_DIR) / "cache" / "artifacts"
        task_artifacts_dir = task_work_dir / "artifacts"
        os.makedirs(task_artifacts_dir, exist_ok=True)
        os.makedirs(cache_base, exist_ok=True)

        # Use new cache_manager for LRU eviction
        evict_old_artifacts(cache_base, MAX_ARTIFACT_CACHE_GB)

        # Download helper for a single artifact
        async def download_one(artifact) -> bool:
            # Handle both string URLs and dict-based artifact definitions
            if isinstance(artifact, dict):
                artifact_url = artifact.get("store_path") or artifact.get("url")
                name = artifact.get("name") or artifact.get("mount_path")
                if not artifact_url:
                    self.logger.error(f"Invalid artifact dict: {artifact}")
                    return False
            else:
                artifact_url = artifact
                name = None

            artifact_url = strip_store_scheme(artifact_url)
            cache_name = cache_filename_for_artifact(artifact_url, name)
            cached_path = cache_base / cache_name
            relative_dest = task_artifact_relative_path(artifact_url, name)

            if not cached_path.exists():
                self.logger.info(
                    f"Downloading artifact: {relative_dest} from {artifact_url}"
                )
                success = await asyncio.to_thread(
                    self.client.download_artifact, artifact_url, str(cached_path)
                )
                if not success:
                    self.logger.error(f"Failed to download artifact {relative_dest}")
                    return False
            else:
                self.logger.debug(f"Artifact {relative_dest} found in cache")

            # Copy to task directory
            try:
                dest = task_artifacts_dir / relative_dest
                dest.parent.mkdir(parents=True, exist_ok=True)
                if not dest.exists():
                    shutil.copy2(cached_path, dest)
            except Exception as e:
                self.logger.error(f"Failed to copy artifact {relative_dest}: {e}")
                return False

            return True

        # Download up to 4 artifacts in parallel
        if artifacts:
            self.logger.info(f"Downloading {len(artifacts)} artifacts (parallel)...")

            # Process in batches of 4 for controlled parallelism
            batch_size = 4
            for i in range(0, len(artifacts), batch_size):
                batch = artifacts[i : i + batch_size]
                await asyncio.gather(*[download_one(url) for url in batch])

    async def task_heartbeat_loop(self, task_id: str):
        """
        Periodically update task status to serve as a heartbeat.
        """
        self.logger.info(
            f"Starting heartbeat loop for task {task_id} (interval: {HEARTBEAT_INTERVAL}s)"
        )
        consecutive_failures = 0
        max_consecutive_failures = 5
        try:
            # Send immediately so the server transitions STARTED → RUNNING before
            # the reaper (which only reaps STARTED tasks) can fire.
            await asyncio.to_thread(
                self.client.update_task_status, task_id, "RUNNING", heartbeat=True
            )
            while task_id in self.active_tasks:
                await asyncio.sleep(HEARTBEAT_INTERVAL)
                if task_id not in self.active_tasks:
                    break

                # Use current local status (e.g. might be SUSPENDED)
                status = self.active_tasks[task_id].get("status", "RUNNING")
                if status == "STARTED":
                    status = (
                        "RUNNING"  # On server, we map STARTED to RUNNING for heartbeats
                    )

                try:
                    await asyncio.to_thread(
                        self.client.update_task_status, task_id, status, heartbeat=True
                    )
                    consecutive_failures = 0
                except Exception as e:
                    consecutive_failures += 1
                    self.logger.warning(
                        f"Heartbeat send failed for task {task_id} "
                        f"({consecutive_failures}/{max_consecutive_failures}): {e}"
                    )
                    if consecutive_failures >= max_consecutive_failures:
                        self.logger.error(
                            f"Heartbeat loop giving up for task {task_id} after "
                            f"{max_consecutive_failures} consecutive failures"
                        )
                        break
        except asyncio.CancelledError:
            self.logger.debug(f"Heartbeat loop cancelled for task {task_id}")
        except Exception as e:
            self.logger.error(f"Error in heartbeat loop for task {task_id}: {e}")

    def classify_exit_code(self, exit_code: int) -> str:
        """Classify a process exit code into a human-readable failure reason."""
        EXIT_CODE_MAP = {
            -1: "Unknown error",
            1: "General error",
            2: "Misuse of shell command",
            100: "Retry requested",
            101: "Fatal error (no retry)",
            125: "Podman run failed (image or configuration issue)",
            126: "Command cannot be invoked (permission denied)",
            127: "Command not found",
            134: "Aborted (SIGABRT)",  # 128 + 6
            137: "OOM killed (SIGKILL)",  # 128 + 9
            139: "Segmentation fault (SIGSEGV)",  # 128 + 11
            143: "Terminated (SIGTERM)",  # 128 + 15
            245: "Container runtime error (GPU device, cgroup, or namespace failure)",
        }
        if exit_code in EXIT_CODE_MAP:
            return EXIT_CODE_MAP[exit_code]
        if exit_code > 128:
            signal_num = exit_code - 128
            return f"Killed by signal {signal_num}"
        return f"Exit code {exit_code}"

    async def capture_dmesg(self, task_id: str, log_file: Path) -> Optional[str]:
        """Grab recent kernel messages (OOM kills, segfaults) relevant to a failed task."""
        if platform.system() != "Linux":
            return None
        try:
            proc = await asyncio.create_subprocess_exec(
                "dmesg",
                "--time-format",
                "reltime",
                "--level",
                "err,warn",
                "--since",
                "-60s",
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
            )
            stdout, _ = await proc.communicate()
            if proc.returncode != 0 or not stdout:
                return None
            text = stdout.decode(errors="replace").strip()
            # Filter to lines mentioning OOM, killed, segfault, or GPU/DRI
            keywords = (
                "oom",
                "killed",
                "segfault",
                "gpu",
                "drm",
                "amdgpu",
                "radeon",
                "nvidia",
                "out of memory",
                "memory cgroup",
            )
            relevant = [
                line
                for line in text.splitlines()
                if any(kw in line.lower() for kw in keywords)
            ]
            return "\n".join(relevant) if relevant else None
        except Exception as e:
            self.logger.debug(f"dmesg capture failed for task {task_id}: {e}")
            return None

    def extract_failure_from_log(
        self, log_file: Path, max_chars: int = 1024
    ) -> Optional[str]:
        """Extract the last traceback or error lines from a task log file."""
        try:
            if not log_file.exists():
                return None
            text = log_file.read_text(errors="replace")
            if not text.strip():
                return None

            # 1. Check for diagnostics blocks (most informative)
            # Find the earliest diagnostics section to include all of them
            diag_markers = (
                "--- Container Runtime Diagnostics ---",
                "--- Kernel Diagnostics ---",
            )
            pm_idx = -1
            for marker in diag_markers:
                idx = text.find(marker)
                if idx != -1 and (pm_idx == -1 or idx < pm_idx):
                    pm_idx = idx

            # 2. Find the last traceback block
            tb_marker = "Traceback (most recent call last):"
            last_tb = text.rfind(tb_marker)

            if last_tb != -1:
                # Include traceback and any post-mortem that follows
                snippet = text[last_tb:]
                if len(snippet) > max_chars:
                    snippet = snippet[:max_chars]
                return snippet.strip()

            if pm_idx != -1:
                # No traceback but we have post-mortem — include context
                # before it (last few output lines) plus the post-mortem
                pre_text = text[:pm_idx]
                pre_lines = [ln for ln in pre_text.strip().splitlines() if ln.strip()]
                context_lines = pre_lines[-5:] if pre_lines else []
                pm_text = text[pm_idx:]
                snippet = "\n".join(context_lines) + "\n" + pm_text
                if len(snippet) > max_chars:
                    snippet = snippet[-max_chars:]
                return snippet.strip()

            # 3. No traceback or post-mortem — grab the last non-empty lines
            lines = [ln for ln in text.strip().splitlines() if ln.strip()]
            tail = "\n".join(lines[-10:])
            if len(tail) > max_chars:
                tail = tail[-max_chars:]
            return tail.strip() or None
        except Exception:
            return None

    async def spawn_task_subprocess(self, task: dict):
        """
        Write task config JSON and spawn task_runner as a detached subprocess.
        The subprocess owns the full task lifecycle and survives sagent restarts.
        """
        task_id = task["task_id"]
        job_name = task["job_name"]
        self.logger.info(f"Spawning task runner for {task_id} ({job_name})")

        # Persist task state for reconciliation
        self.state_manager.save_task(task)

        # Write config JSON for the subprocess
        pid_dir = Path(PID_DIR)
        os.makedirs(pid_dir, exist_ok=True)
        config = {
            **task,
            "server_url": self.client.server_url,
            "store_url": self.store_url,
            "worker_id": self.worker_id,
            "task_dir": TASK_DIR,
            "task_log_dir": TASK_LOG_DIR,
            "pid_dir": PID_DIR,
            "cache_dir": os.path.join(LOG_DIR, "cache", "artifacts"),
            "heartbeat_interval": HEARTBEAT_INTERVAL,
            "preserve_failed": PRESERVE_FAILED_TASKS,
            "min_disk_pct": MIN_DISK_PCT,
        }
        config_path = pid_dir / f"{task_id}.config.json"
        with open(config_path, "w") as f:
            json.dump(config, f)

        # Spawn detached subprocess
        proc = subprocess.Popen(
            [sys.executable, "-m", "sagent.task_runner", "--config", str(config_path)],
            start_new_session=True,  # detach from parent process group
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

        self.active_tasks[task_id] = {
            "status": "STARTED",
            "project_name": task.get("project_name", "unknown"),
            "pid": proc.pid,
        }
        self.logger.info(f"Task runner spawned for {task_id} (pid={proc.pid})")

    async def monitor_subprocesses_loop(self):
        """Periodically check PID files to detect completed/crashed task subprocesses."""
        while self.running:
            await asyncio.sleep(15)
            pid_dir = Path(PID_DIR)
            if not pid_dir.exists():
                continue

            for pid_file in pid_dir.glob("*.pid"):
                task_id = pid_file.stem
                try:
                    data = json.loads(pid_file.read_text())
                    pid = data["pid"]

                    # Check if process is still alive
                    try:
                        os.kill(pid, 0)  # signal 0 = existence check
                    except OSError:
                        # Process is dead — check if it cleaned up properly
                        self.logger.warning(
                            f"Task runner for {task_id} (pid {pid}) died unexpectedly"
                        )
                        pid_file.unlink(missing_ok=True)
                        config_file = pid_dir / f"{task_id}.config.json"
                        config_file.unlink(missing_ok=True)
                        self.active_tasks.pop(task_id, None)
                        self.state_manager.remove_task(task_id)

                        # Report FAILED since the runner didn't get to
                        try:
                            await asyncio.to_thread(
                                self.client.update_task_status,
                                task_id,
                                "FAILED",
                                failure_reason="Task runner process crashed",
                            )
                        except Exception as e:
                            self.logger.error(
                                f"Failed to report crash for {task_id}: {e}"
                            )
                except Exception as e:
                    self.logger.error(f"Error monitoring PID file {pid_file}: {e}")

            # Also clean up active_tasks for tasks whose PID files are gone
            # (meaning the task_runner cleaned up successfully)
            for task_id in list(self.active_tasks.keys()):
                pid_file = pid_dir / f"{task_id}.pid"
                if not pid_file.exists():
                    self.active_tasks.pop(task_id, None)
                    self.state_manager.remove_task(task_id)

            self.task_ready_event.set()

    async def upload_artifacts(
        self, task_id: str, project_name: str, artifacts_dir: Path
    ):
        """
        Upload all files from the artifacts directory to the Sage Store.
        """
        if not artifacts_dir.exists():
            return

        for artifact_path in artifacts_dir.glob("**/*"):
            if artifact_path.is_file():
                relative_path = artifact_path.relative_to(artifacts_dir)
                self.logger.info(
                    f"Uploading artifact {relative_path} for task {task_id}..."
                )

                url = f"{self.store_url}/artifacts/upload"
                try:

                    def push():
                        with open(artifact_path, "rb") as f:
                            files = {"file": (artifact_path.name, f)}
                            data = {"sub_dir": f"tasks/{task_id}"}
                            return requests.post(
                                url, files=files, data=data, timeout=30
                            )

                    r = await asyncio.to_thread(push)
                    if r.status_code == 200:
                        self.logger.info(
                            f"Successfully uploaded artifact {relative_path}"
                        )
                    else:
                        self.logger.warning(
                            f"Failed to upload artifact {relative_path}: {r.status_code}"
                        )
                except Exception as e:
                    self.logger.error(f"Error uploading artifact {relative_path}: {e}")

    async def check_for_cancellations(self):
        """
        Check if any active tasks have been cancelled or failed on the server
        and kill the task runner subprocess via SIGTERM.
        """
        if not self.active_tasks:
            return

        self.logger.debug(
            f"Checking {len(self.active_tasks)} active tasks for cancellation..."
        )
        for task_id in list(self.active_tasks.keys()):
            try:
                task_data = await asyncio.to_thread(
                    self.client.get_task_status, task_id
                )
                if not task_data:
                    continue

                server_status = task_data.get("status")
                if server_status not in ("CANCELLED", "FAILED"):
                    continue

                self.logger.info(
                    f"Task {task_id} is {server_status} on server. Killing task runner..."
                )

                pid = self.active_tasks[task_id].get("pid")
                if pid:
                    try:
                        os.kill(pid, signal.SIGTERM)
                    except OSError:
                        pass  # Already dead
                self.active_tasks.pop(task_id, None)
            except Exception as e:
                self.logger.error(
                    f"Error checking cancellation for task {task_id}: {e}"
                )

    async def reconcile_state(self):
        """
        Recover state on startup by checking PID files for running task subprocesses.
        """
        self.logger.info("Reconciling local state...")
        pid_dir = Path(PID_DIR)
        if not pid_dir.exists():
            return

        for pid_file in pid_dir.glob("*.pid"):
            task_id = pid_file.stem
            try:
                data = json.loads(pid_file.read_text())
                pid = data["pid"]

                try:
                    os.kill(pid, 0)  # Check if alive
                    self.logger.info(
                        f"Task runner for {task_id} (pid {pid}) still running. Re-adopting."
                    )
                    self.active_tasks[task_id] = {
                        "status": "RUNNING",
                        "project_name": data.get("project_name", "unknown"),
                        "pid": pid,
                    }
                except OSError:
                    # Dead process, stale PID file
                    self.logger.warning(
                        f"Stale PID file for {task_id} (pid {pid}). Cleaning up."
                    )
                    pid_file.unlink(missing_ok=True)
                    config_file = pid_dir / f"{task_id}.config.json"
                    config_file.unlink(missing_ok=True)
                    self.state_manager.remove_task(task_id)

                    try:
                        await asyncio.to_thread(
                            self.client.update_task_status,
                            task_id,
                            "FAILED",
                            failure_reason="Task runner died during agent restart",
                        )
                    except Exception as e:
                        self.logger.error(f"Failed to report dead task {task_id}: {e}")
            except Exception as e:
                self.logger.error(f"Error reconciling PID file {pid_file}: {e}")

    async def task_loop(self):
        """
        Main task loop - polls for new tasks every TASK_INTERVAL seconds.
        Uses self.task_ready_event for immediate reactive polling when tasks complete.
        """
        self.logger.info(f"Starting task loop (interval: {TASK_INTERVAL}s)")

        while self.running:
            try:
                # Wait for either the interval to pass or a manual trigger (task completion)
                try:
                    await asyncio.wait_for(
                        self.task_ready_event.wait(), timeout=TASK_INTERVAL
                    )
                    self.task_ready_event.clear()
                    self.logger.info(
                        "Triggering immediate task poll due to completion."
                    )
                except asyncio.TimeoutError:
                    self.logger.debug("Polling for new tasks (regular interval)...")

                # Get next task from the server
                if self.worker_id:
                    response_data = await asyncio.to_thread(
                        self.client.get_next_task, self.worker_id
                    )
                else:
                    response_data = None

                if response_data:
                    # Check for version updates proactively
                    if response_data and "latest_sagent_version" in response_data:
                        latest_version = response_data["latest_sagent_version"]
                        await self.check_and_upgrade(latest_version)

                    # Skip task processing if upgrade was triggered
                    if not self.running:
                        break

                    task = response_data.get("data")
                else:
                    task = None

                if task and "task_id" in task:
                    self.logger.info(
                        f"Received new task: {task['task_id']} ({task['job_name']})"
                    )
                    # Spawn task runner as independent subprocess
                    await self.spawn_task_subprocess(task)

                    # If we got a task, trigger another poll immediately to see if there are more
                    # This ensures maximum throughput if the server has a queue.
                    self.task_ready_event.set()
                elif response_data is not None:
                    self.logger.info("No new tasks available.")
                else:
                    self.logger.warning("Task poll failed (no response from server).")

            except NeedRegistrationError:
                self.logger.warning(
                    "Server indicated we are not registered/active. Re-registering..."
                )
                await self.initial_registration()
                await asyncio.sleep(5)  # Delay to prevent tight loop on fail

            except asyncio.CancelledError:
                self.logger.info("Task loop cancelled.")
                break
            except Exception as e:
                self.logger.error(f"Error in task loop: {e}")
                await asyncio.sleep(60)

    async def check_and_upgrade(self, latest_version: str) -> bool:
        """
        Check if upgrade is needed and perform it via the server's install script.

        Args:
            latest_version: Latest version from server

        Returns:
            True if upgrade was initiated, False otherwise
        """
        # Guard against duplicate upgrades (e.g. multiple check-ins before upgrade completes)
        if getattr(self, "_upgrade_in_progress", False):
            self.logger.debug("Upgrade already in progress, skipping")
            return False

        current_version = __version__

        if not latest_version or latest_version == current_version:
            self.logger.debug(f"Already running latest version: {current_version}")
            return False

        # Only upgrade if server version is actually newer (semver comparison)
        try:
            current_parts = [int(x) for x in current_version.split(".")]
            latest_parts = [int(x) for x in latest_version.split(".")]
            if latest_parts <= current_parts:
                self.logger.debug(
                    f"Server version {latest_version} is not newer than {current_version}, skipping"
                )
                return False
        except (ValueError, AttributeError):
            pass  # Fall through to upgrade on unparseable versions

        self._upgrade_in_progress = True

        self.logger.info(
            f"Version mismatch detected: current={current_version}, latest={latest_version}"
        )
        self.logger.info(
            f"Initiating auto-upgrade via install script from {self.client.server_url}"
        )

        if platform.system() == "Linux":
            return await self._upgrade_linux()
        elif platform.system() == "Darwin":
            return await self._upgrade_macos()
        else:
            self._upgrade_in_progress = False
            self.logger.error(f"Auto-upgrade not supported on {platform.system()}")
            return False

    async def _verify_upgrade_package(self) -> bool:
        """Pre-flight: verify the pending tarball's Ed25519 signature.

        Returns True when verification passes, or when no signing key is
        pinned on this host (opt-in posture — back-compat with existing
        deployments). Returns False only when a pinned key exists and the
        downloaded signature is missing or doesn't verify; the upgrade is
        then aborted by the caller.
        """
        from .client import SIGNING_PUBKEY_PATH, verify_package_signature

        if not SIGNING_PUBKEY_PATH.is_file():
            # No key pinned → signing isn't being enforced on this host.
            return True

        base = self.client.server_url.rstrip("/")
        try:
            pkg_resp = await asyncio.to_thread(
                self.client.session.get, f"{base}/get-sagent", timeout=30
            )
            sig_resp = await asyncio.to_thread(
                self.client.session.get,
                f"{base}/get-sagent.sig",
                timeout=10,
            )
        except Exception as e:
            self.logger.error("Upgrade pre-flight fetch failed: %s", e)
            return False

        if pkg_resp.status_code != 200 or sig_resp.status_code != 200:
            self.logger.error(
                "Upgrade pre-flight: missing tarball or sig (pkg=%d sig=%d). "
                "Aborting — signing is pinned but the server didn't sign.",
                pkg_resp.status_code,
                sig_resp.status_code,
            )
            return False

        ok = verify_package_signature(pkg_resp.content, sig_resp.content)
        if not ok:
            self.logger.error(
                "Upgrade pre-flight: signature did not verify against the "
                "pinned key at %s — aborting upgrade.",
                SIGNING_PUBKEY_PATH,
            )
        return ok

    async def _upgrade_linux(self) -> bool:
        """Perform Linux-specific upgrade using systemd-run."""
        try:
            if not await self._verify_upgrade_package():
                self._upgrade_in_progress = False
                return False
            # Execute one-liner: curl -s <url>/install | bash
            install_url = f"{self.client.server_url}/install"
            cmd = f"curl -s {install_url} | bash"

            # Reset stale upgrade unit from a previous run (if any)
            try:
                subprocess.run(
                    ["systemctl", "reset-failed", "sagent-upgrade.service"],
                    capture_output=True,
                    timeout=5,
                )
                subprocess.run(
                    ["systemctl", "stop", "sagent-upgrade.service"],
                    capture_output=True,
                    timeout=5,
                )
            except Exception:
                pass

            # Transient unit for the upgrade
            upgrade_cmd = [
                "systemd-run",
                "--unit=sagent-upgrade",
                "--description=Sage Sagent Auto-Upgrade",
                "/bin/bash",
                "-c",
                cmd,
            ]

            self.logger.info(
                f"Executing Linux upgrade command: {' '.join(upgrade_cmd)}"
            )
            result = subprocess.run(
                upgrade_cmd, capture_output=True, text=True, timeout=10
            )
            if result.returncode != 0:
                self.logger.error(f"systemd-run failed: {result.stderr.strip()}")
                self._upgrade_in_progress = False
                return False
            self.logger.info(
                "Upgrade command sent via systemd-run. Stopping agent to avoid conflicts during upgrade."
            )

            # Stop the agent gracefully so it doesn't pick up new tasks or
            # spawn duplicate upgrade units while the installer runs.
            # The install script will restart the systemd service.
            asyncio.create_task(self.stop())
            return True
        except Exception as e:
            self._upgrade_in_progress = False
            self.logger.error(f"Failed to initiate Linux auto-upgrade: {e}")
            return False

    async def _upgrade_macos(self) -> bool:
        """Perform macOS-specific upgrade using launchctl and a background wrapper."""
        try:
            if not await self._verify_upgrade_package():
                self._upgrade_in_progress = False
                return False
            install_url = f"{self.client.server_url}/install"

            # Create a small detached background script
            # 1. Wait for parent to die
            # 2. Run the install script (which updates files and restarts via launchctl)
            parent_pid = os.getpid()

            # If we are a PYZ, the install script will handle replacing us
            upgrade_cmd = f"(while kill -0 {parent_pid} 2>/dev/null; do sleep 1; done; curl -s {install_url} | bash) &"

            self.logger.info(f"Executing macOS upgrade background wrapper")
            subprocess.Popen(["/bin/bash", "-c", upgrade_cmd], start_new_session=True)

            # Signal the agent to stop gracefully
            asyncio.create_task(self.stop())
            return True
        except Exception as e:
            self._upgrade_in_progress = False
            self.logger.error(f"Failed to initiate macOS auto-upgrade: {e}")
            return False

    async def handle_signals(self, signals: Dict[str, List[str]]):
        """
        Handle control signals from the server (suspend, resume, cancel).
        """
        # Suspend tasks
        for task_id in signals.get("suspend", []):
            if task_id in self.active_tasks:
                self.logger.info(f"Suspending task {task_id}...")
                success = await pause_container(task_id)
                if success:
                    self.active_tasks[task_id]["status"] = "SUSPENDED"
                    # We might want to notify server immediately, but check-in loop will handle it next time
                    # or we can do a one-off update.
                    await asyncio.to_thread(
                        self.client.update_task_status, task_id, "SUSPENDED"
                    )

        # Resume tasks
        for task_id in signals.get("resume", []):
            if task_id in self.active_tasks:
                self.logger.info(f"Resuming task {task_id}...")
                success = await unpause_container(task_id)
                if success:
                    self.active_tasks[task_id]["status"] = "STARTED"
                    await asyncio.to_thread(
                        self.client.update_task_status, task_id, "STARTED"
                    )

        # Cancel tasks
        for task_id in signals.get("cancel", []):
            if task_id in self.active_tasks:
                self.logger.info(f"Stopping task {task_id} due to cancel signal...")
                self.active_tasks[task_id]["status"] = "CANCELLED"

                vm_uuid = self.active_tasks[task_id].get("utm_vm_uuid")
                if vm_uuid:
                    self.logger.info(f"Stopping UTM VM {vm_uuid} for task {task_id}")
                    await self.utm_manager.stop_vm(vm_uuid, force=True)
                else:
                    await stop_podman_task(task_id)

        # Reboot host
        if signals.get("reboot"):
            self.logger.warning("Reboot signal received from server. Rebooting...")
            # Stop all active tasks gracefully first
            for task_id, task_info in list(self.active_tasks.items()):
                self.logger.info(f"Stopping task {task_id} before reboot...")
                vm_uuid = task_info.get("utm_vm_uuid")
                if vm_uuid:
                    await self.utm_manager.stop_vm(vm_uuid, force=True)
                else:
                    await stop_podman_task(task_id)
            import subprocess
            import platform

            if platform.system() == "Darwin":
                subprocess.Popen(["sudo", "shutdown", "-r", "now"])
            else:
                subprocess.Popen(["sudo", "reboot"])

    async def stream_logs(self, task_id: str, log_file: Path, once: bool = False):
        """
        Stream logs from a local file to the Sage Store.

        Args:
            task_id: The task ID to associate with the logs
            log_file: Path to the local log file
            once: If True, do a single sync and return
        """
        offset = 0
        consecutive_failures = 0
        max_failures_before_rediscover = 5

        while self.running:
            try:
                if not log_file.exists():
                    if once:
                        break
                    await asyncio.sleep(1)
                    continue

                async with aiofiles.open(log_file, "r") as f:
                    await f.seek(offset)
                    new_data = await f.read()

                    if new_data:
                        # Push to Store
                        url = f"{self.store_url}/logs/{task_id}/append"
                        try:
                            # Run in thread to avoid blocking event loop
                            def push():
                                return requests.post(url, data=new_data, timeout=5)

                            r = await asyncio.to_thread(push)
                            if r.status_code == 200:
                                offset = await f.tell()
                                consecutive_failures = 0
                            else:
                                self.logger.warning(
                                    f"Failed to push logs for task {task_id}: {r.status_code}"
                                )
                                consecutive_failures += 1
                        except Exception as e:
                            self.logger.warning(
                                f"Error pushing logs for task {task_id}: {e}"
                            )
                            consecutive_failures += 1

                            # Attempt Store rediscovery after repeated failures
                            if consecutive_failures >= max_failures_before_rediscover:
                                self.logger.info(
                                    "Too many log push failures. Attempting Store rediscovery..."
                                )
                                discovery = ServiceDiscovery()
                                new_store_url = await discovery.discover_store(
                                    timeout=5
                                )
                                if new_store_url:
                                    self.logger.info(
                                        f"Rediscovered Store at {new_store_url}"
                                    )
                                    self.store_url = new_store_url
                                    consecutive_failures = 0

                if once:
                    break

                await asyncio.sleep(2)  # Stream every 2 seconds

            except asyncio.CancelledError:
                break
            except Exception as e:
                self.logger.error(f"Error in log streamer for task {task_id}: {e}")
                if once:
                    break
                await asyncio.sleep(5)

    def signal_handler(self, signum, frame):
        """
        Handle shutdown signals.
        """
        self.logger.info(f"Received signal {signum}, shutting down...")
        self.running = False

    async def reload_config(self):
        """Reload configuration on SIGHUP."""
        self.logger.info("Reloading configuration (SIGHUP received)...")
        # Log current config summary
        config_summary = get_config_summary()
        self.logger.info(f"Config: {config_summary}")
        # Could extend this to actually reimport config module

    def check_dependencies(self) -> bool:
        """
        Check if required external tools are available.
        At least one valid backend (Podman or UTM) must be present.
        """
        missing = []

        has_podman = bool(shutil.which("podman"))
        has_utm = False

        # Check for UTM on macOS
        if platform.system() == "Darwin":
            # Check for utmctl or standard app path
            if shutil.which("utmctl") or os.path.exists(
                "/Applications/UTM.app/Contents/MacOS/utmctl"
            ):
                has_utm = True

        # Check for curl (Critical for all)
        if not shutil.which("curl"):
            missing.append("curl (Required for healthchecks/upgrades)")

        # Ensure at least one runtime is available
        if not has_podman and not has_utm:
            if platform.system() == "Darwin":
                missing.append(
                    "podman OR UTM (At least one runtime required for task execution)"
                )
            else:
                missing.append("podman (Required for task execution)")

        if missing:
            self.logger.error("CRITICAL: Missing required dependencies:")
            for m in missing:
                self.logger.error(f"  - {m}")
            return False

        # Log available runtimes
        runtimes = []
        if has_podman:
            runtimes.append("Podman (Containers)")
        if has_utm:
            runtimes.append("UTM (Virtualization)")
        self.logger.info(f"Available runtimes: {', '.join(runtimes)}")

        return True

    async def container_metrics_loop(self):
        """
        Periodically sample CPU/memory/GPU usage of active task containers
        via podman stats and ship to the server for per-task resource tracking.
        """
        self.logger.info("Started container metrics collector (10s interval)")

        while self.running:
            try:
                await asyncio.sleep(10)
                if not self.running or not self.active_tasks:
                    continue

                # Collect podman stats for all running task containers in one call
                samples_by_task = await self._collect_container_stats()

                # Collect GPU metrics if available
                gpu_metrics = await self._collect_gpu_metrics()

                if not samples_by_task:
                    self.logger.debug(
                        f"No container stats collected "
                        f"(active_tasks: {list(self.active_tasks.keys())})"
                    )
                    continue

                # Ship to server per task
                for task_id, samples in samples_by_task.items():
                    # Merge GPU data if available
                    if gpu_metrics:
                        for sample in samples:
                            if task_id in gpu_metrics:
                                sample["gpu_memory_mb"] = gpu_metrics[task_id].get(
                                    "gpu_memory_mb"
                                )
                                sample["gpu_util_percent"] = gpu_metrics[task_id].get(
                                    "gpu_util_percent"
                                )

                    try:
                        ok = await asyncio.to_thread(
                            self.client.post_task_metrics, task_id, samples
                        )
                        if not ok:
                            self.logger.warning(
                                f"Server rejected metrics for {task_id}"
                            )
                    except Exception as e:
                        self.logger.warning(
                            f"Failed to ship metrics for {task_id}: {e}"
                        )

            except asyncio.CancelledError:
                self.logger.info("Container metrics collector cancelled")
                break
            except Exception as e:
                self.logger.error(f"Error in container metrics collector: {e}")
                await asyncio.sleep(10)

    async def _collect_container_stats(self) -> dict:
        """
        Run podman stats --no-stream --format json and parse per-container metrics.
        Returns {task_id: [{"cpu_percent": ..., "memory_mb": ..., ...}]}
        """
        import subprocess as sp
        from datetime import datetime

        try:
            result = await asyncio.to_thread(
                sp.run,
                ["podman", "stats", "--no-stream", "--format", "json"],
                capture_output=True,
                text=True,
                timeout=8,
            )
            if result.returncode != 0:
                self.logger.warning(
                    f"podman stats exited {result.returncode}: {result.stderr[:200]}"
                )
                return {}

            import json

            stats = json.loads(result.stdout)
            if not stats:
                return {}

            now = datetime.now().isoformat()
            samples_by_task = {}

            for container in stats:
                # Podman uses varying key names across versions — try all known variants
                name = (
                    container.get("Name")
                    or container.get("name")
                    or container.get("Names")
                    or ""
                )
                if not name.startswith("sagent-task-"):
                    continue

                task_id = name.replace("sagent-task-", "")

                # CPU: podman uses "CPU" or "CPUPerc" or "cpu" — all as "12.34%"
                cpu_raw = (
                    container.get("CPU")
                    or container.get("CPUPerc")
                    or container.get("cpu")
                    or container.get("avg_cpu")
                    or "0"
                )
                try:
                    cpu_pct = float(str(cpu_raw).rstrip("% "))
                except (ValueError, TypeError):
                    cpu_pct = 0.0

                # Memory: podman uses "MemUsage" or "mem_usage" — "1.5GiB / 16GiB"
                mem_raw = (
                    container.get("MemUsage")
                    or container.get("mem_usage")
                    or container.get("MemUsageBytes")
                    or ""
                )
                mem_mb, mem_limit_mb = self._parse_mem_usage(str(mem_raw))

                samples_by_task[task_id] = [
                    {
                        "timestamp": now,
                        "cpu_percent": round(cpu_pct, 1),
                        "memory_mb": round(mem_mb, 1),
                        "memory_limit_mb": (
                            round(mem_limit_mb, 1) if mem_limit_mb else None
                        ),
                    }
                ]

            if samples_by_task:
                self.logger.info(
                    f"Collected container metrics for {len(samples_by_task)} task(s)"
                )
            return samples_by_task
        except FileNotFoundError:
            self.logger.debug("podman not found, skipping container metrics")
            return {}
        except Exception as e:
            self.logger.warning(f"podman stats failed: {e}")
            return {}

    def _parse_mem_usage(self, mem_str: str):
        """Parse podman stats memory string like '1.5GiB / 16GiB' into (usage_mb, limit_mb)."""
        if not mem_str or "/" not in str(mem_str):
            return 0, 0

        def to_mb(s):
            s = s.strip()
            try:
                if s.endswith("GiB"):
                    return float(s[:-3]) * 1024
                elif s.endswith("MiB"):
                    return float(s[:-3])
                elif s.endswith("KiB"):
                    return float(s[:-3]) / 1024
                elif s.endswith("GB"):
                    return float(s[:-2]) * 1000
                elif s.endswith("MB"):
                    return float(s[:-2])
                elif s.endswith("kB"):
                    return float(s[:-2]) / 1000
                elif s.endswith("B"):
                    return float(s[:-1]) / (1024 * 1024)
                else:
                    return float(s)
            except (ValueError, TypeError):
                return 0

        parts = str(mem_str).split("/")
        usage = to_mb(parts[0])
        limit = to_mb(parts[1]) if len(parts) > 1 else 0
        return usage, limit

    async def _collect_gpu_metrics(self) -> dict:
        """
        Query GPU usage per process via nvidia-smi or amd-smi.
        Returns {task_id: {"gpu_memory_mb": ..., "gpu_util_percent": ...}}
        """
        import subprocess as sp

        pid_to_task = None  # lazy — only build if we find GPU processes

        # ── NVIDIA (nvidia-smi) ──────────────────────────────────────────
        try:
            result = await asyncio.to_thread(
                sp.run,
                [
                    "nvidia-smi",
                    "--query-compute-apps=pid,used_memory",
                    "--format=csv,noheader,nounits",
                ],
                capture_output=True,
                text=True,
                timeout=5,
            )
            if result.returncode == 0 and result.stdout.strip():
                # Overall GPU utilization
                util_result = await asyncio.to_thread(
                    sp.run,
                    [
                        "nvidia-smi",
                        "--query-gpu=utilization.gpu",
                        "--format=csv,noheader,nounits",
                    ],
                    capture_output=True,
                    text=True,
                    timeout=5,
                )
                gpu_util = 0.0
                if util_result.returncode == 0 and util_result.stdout.strip():
                    try:
                        gpu_util = float(util_result.stdout.strip().split("\n")[0])
                    except ValueError:
                        pass

                pid_to_task = await self._map_pids_to_tasks()
                gpu_by_task: dict = {}
                for line in result.stdout.strip().split("\n"):
                    parts = line.split(",")
                    if len(parts) >= 2:
                        try:
                            pid = int(parts[0].strip())
                            gpu_mem_mb = float(parts[1].strip())
                            task_id = pid_to_task.get(pid)
                            if task_id:
                                if task_id not in gpu_by_task:
                                    gpu_by_task[task_id] = {
                                        "gpu_memory_mb": 0,
                                        "gpu_util_percent": gpu_util,
                                    }
                                gpu_by_task[task_id]["gpu_memory_mb"] += gpu_mem_mb
                        except (ValueError, IndexError):
                            continue
                return gpu_by_task
        except FileNotFoundError:
            pass
        except Exception as e:
            self.logger.debug(f"nvidia-smi failed: {e}")

        # ── AMD (amd-smi → rocm-smi fallback) ───────────────────────────
        gpu_by_task = {}

        # amd-smi (ROCm 6+): per-process VRAM + per-GPU utilization
        try:
            # Per-process VRAM: amd-smi process -g all --json
            proc_result = await asyncio.to_thread(
                sp.run,
                ["amd-smi", "process", "-g", "all", "--json"],
                capture_output=True,
                text=True,
                timeout=5,
            )
            # Per-GPU utilization: amd-smi monitor -t 1 -e 1 --json
            # or: amd-smi static --json for total VRAM, metric --json for util
            util_result = await asyncio.to_thread(
                sp.run,
                ["amd-smi", "metric", "-g", "all", "--json"],
                capture_output=True,
                text=True,
                timeout=5,
            )

            gpu_util = 0.0
            if util_result.returncode == 0 and util_result.stdout.strip():
                import json

                try:
                    metric_data = json.loads(util_result.stdout)
                    # amd-smi metric --json returns a list of GPU dicts
                    # Each has "gpu_activity" or "usage" with "gfx_activity"
                    for gpu in (
                        metric_data if isinstance(metric_data, list) else [metric_data]
                    ):
                        usage = gpu.get("usage", gpu.get("gpu_activity", {}))
                        if isinstance(usage, dict):
                            gfx = usage.get(
                                "gfx_activity", usage.get("gpu_use_percent", 0)
                            )
                            try:
                                gpu_util = max(gpu_util, float(str(gfx).rstrip("% ")))
                            except (ValueError, TypeError):
                                pass
                except (json.JSONDecodeError, TypeError):
                    pass

            if proc_result.returncode == 0 and proc_result.stdout.strip():
                import json

                try:
                    proc_data = json.loads(proc_result.stdout)
                    pid_to_task = pid_to_task or await self._map_pids_to_tasks()

                    # amd-smi process --json returns a list of GPU objects,
                    # each containing a "process_list" array with pid + vram entries
                    for gpu_entry in (
                        proc_data if isinstance(proc_data, list) else [proc_data]
                    ):
                        processes = gpu_entry.get("process_list", [])
                        if isinstance(processes, dict):
                            processes = [processes]
                        for proc in processes:
                            try:
                                pid = int(proc.get("pid", 0))
                                # VRAM can be in bytes or KB depending on amd-smi version
                                vram_raw = proc.get("vram", proc.get("mem", 0))
                                vram_val = int(vram_raw)
                                # Heuristic: if > 1M, it's bytes; if < 1M, it's KB
                                if vram_val > 1_000_000:
                                    vram_mb = vram_val / (1024 * 1024)
                                else:
                                    vram_mb = vram_val / 1024

                                task_id = pid_to_task.get(pid)
                                if task_id:
                                    if task_id not in gpu_by_task:
                                        gpu_by_task[task_id] = {
                                            "gpu_memory_mb": 0,
                                            "gpu_util_percent": gpu_util,
                                        }
                                    gpu_by_task[task_id]["gpu_memory_mb"] += round(
                                        vram_mb, 1
                                    )
                            except (ValueError, TypeError, KeyError):
                                continue
                except (json.JSONDecodeError, TypeError) as e:
                    self.logger.debug(f"amd-smi process parse error: {e}")

            if gpu_by_task:
                return gpu_by_task

        except FileNotFoundError:
            pass
        except Exception as e:
            self.logger.debug(f"amd-smi failed: {e}")

        # Legacy rocm-smi fallback (ROCm 5.x and older)
        try:
            result = await asyncio.to_thread(
                sp.run,
                ["rocm-smi", "--showmemuse", "--showuse", "--json"],
                capture_output=True,
                text=True,
                timeout=5,
            )
            if result.returncode == 0 and result.stdout.strip():
                import json

                data = json.loads(result.stdout)
                total_vram_used = 0.0
                gpu_util = 0.0
                for gpu_key, gpu_data in data.items():
                    if isinstance(gpu_data, dict):
                        vram_used = gpu_data.get(
                            "VRAM Total Used Memory (B)",
                            gpu_data.get("vram_used", 0),
                        )
                        if vram_used:
                            total_vram_used += int(vram_used) / (1024 * 1024)
                        util = gpu_data.get(
                            "GPU use (%)",
                            gpu_data.get("gpu_use_percent", 0),
                        )
                        if util:
                            gpu_util = max(gpu_util, float(str(util).rstrip("% ")))

                # rocm-smi doesn't have per-process — distribute across GPU tasks
                gpu_tasks = [
                    tid
                    for tid, info in self.active_tasks.items()
                    if info.get("status") in ("STARTED", "RUNNING")
                ]
                if gpu_tasks and total_vram_used > 0:
                    per_task = total_vram_used / len(gpu_tasks)
                    for tid in gpu_tasks:
                        gpu_by_task[tid] = {
                            "gpu_memory_mb": round(per_task, 1),
                            "gpu_util_percent": round(gpu_util, 1),
                        }
        except FileNotFoundError:
            pass
        except Exception as e:
            self.logger.debug(f"rocm-smi failed: {e}")

        return gpu_by_task

    async def _map_pids_to_tasks(self) -> dict:
        """Map host PIDs to task IDs by inspecting container top processes."""
        import subprocess as sp

        pid_to_task = {}
        for task_id in list(self.active_tasks.keys()):
            container_name = f"sagent-task-{task_id}"
            try:
                result = await asyncio.to_thread(
                    sp.run,
                    ["podman", "top", container_name, "-o", "pid"],
                    capture_output=True,
                    text=True,
                    timeout=3,
                )
                if result.returncode == 0:
                    for line in result.stdout.strip().split("\n")[1:]:
                        try:
                            pid = int(line.strip())
                            pid_to_task[pid] = task_id
                        except ValueError:
                            continue
            except Exception:
                continue
        return pid_to_task

    async def outbox_processor_loop(self):
        """
        Periodically checks the outbox for pending status updates and attempts to send them.
        Uses exponential backoff on failure.
        """
        self.logger.info("Starting outbox processor loop")
        base_delay = 1
        max_delay = 60
        delay = base_delay

        while self.running:
            try:
                pending_updates = self.outbox_manager.get_pending_updates()
                if not pending_updates:
                    delay = base_delay
                    await asyncio.sleep(5)
                    continue

                self.logger.info(
                    f"Processing {len(pending_updates)} pending status updates"
                )

                any_failure = False
                for update_id, content in pending_updates:
                    task_id = content.get("task_id")
                    status = content.get("status")
                    payload = content.get("payload", {})
                    age = time.time() - content.get("timestamp", 0)

                    success = False
                    if status == "PROGRESS":
                        success = await asyncio.to_thread(
                            self.client._send_task_progress,
                            task_id,
                            payload.get("progress", 0.0),
                            payload.get("message"),
                        )
                    else:
                        success = await asyncio.to_thread(
                            self.client._send_task_status,
                            task_id,
                            status,
                            exit_code=payload.get("exit_code"),
                            heartbeat=payload.get("heartbeat", False),
                            failure_reason=payload.get("failure_reason"),
                        )

                    if success:
                        self.outbox_manager.clear_update(update_id)
                        delay = base_delay  # Reset delay on success
                    else:
                        self.logger.warning(
                            f"Failed to send update {update_id} for task {task_id} "
                            f"(status={status}, age={age:.0f}s), will retry"
                        )
                        any_failure = True
                        # Drop stale updates that have been failing for >1 hour
                        # to prevent head-of-line blocking of newer updates
                        if age > 3600:
                            self.logger.error(
                                f"Dropping stale outbox update {update_id} for task {task_id} "
                                f"(status={status}, age={age:.0f}s) — stuck for >1h"
                            )
                            self.outbox_manager.clear_update(update_id)

                if not any_failure:
                    await asyncio.sleep(1)
                else:
                    # Exponential backoff
                    await asyncio.sleep(delay)
                    delay = min(delay * 2, max_delay)

            except asyncio.CancelledError:
                self.logger.info("Outbox processor loop cancelled")
                break
            except Exception as e:
                self.logger.error(f"Error in outbox processor loop: {e}")
                await asyncio.sleep(delay)
                delay = min(delay * 2, max_delay)

    async def run(self):
        """
        Main run method.
        """
        self.running = True

        # Setup logging first
        self.setup_logging()

        # Debug mode: log config summary at startup
        if SAGENT_DEBUG:
            self.logger.info("=== DEBUG MODE ENABLED ===")
            self.logger.info(f"Config: {get_config_summary()}")

        # Dry run mode warning
        if SAGENT_DRY_RUN:
            self.logger.warning(
                "=== DRY RUN MODE - Tasks will NOT actually execute ==="
            )

        # Check dependencies
        if not self.check_dependencies():
            self.logger.error("Dependency check failed. Exiting.")
            sys.exit(1)

        # Setup directories
        self.setup_directories()

        # Discover server and initialize client
        if not await self.discover_and_initialize_client():
            sys.exit(1)

        # Setup signal handlers
        self._stop_task = None
        loop = asyncio.get_event_loop()
        for sig in (signal.SIGTERM, signal.SIGINT):
            loop.add_signal_handler(
                sig,
                lambda: setattr(
                    self,
                    "_stop_task",
                    self._stop_task or asyncio.create_task(self.stop()),
                ),
            )

        # SIGHUP for config reload
        loop.add_signal_handler(
            signal.SIGHUP, lambda: asyncio.create_task(self.reload_config())
        )

        # Cleanup old containers on startup (skip deployment containers)
        removed = await cleanup_old_containers(max_age_hours=24)
        if removed > 0:
            self.logger.info(f"Cleaned up {removed} old containers on startup")

        # Start local deployments BEFORE server registration.
        # This bootstraps infrastructure (postgres, sage-server, etc.)
        # so the server is available when we try to register.
        from .deployment_manager import DeploymentManager

        self.deployment_manager = DeploymentManager()
        if self.deployment_manager.load_manifest():
            self.logger.info("Starting local deployments...")
            await self.deployment_manager.start_all()
            self.logger.info("Local deployments started")
        else:
            self.logger.debug("No local deployments configured")

        # Perform initial registration — retry until successful
        while not await self.initial_registration():
            self.logger.warning("Initial registration failed, retrying in 15s...")
            await asyncio.sleep(15)

        # Start P2P Announcer
        try:
            from .service_discovery import ServiceAnnouncer
            from .p2p import P2PServer

            p2p_port = 54324
            self.p2p_server = P2PServer(
                port=p2p_port, cache_dir=Path(TASK_DIR) / "cache"
            )
            await self.p2p_server.start()

            self.p2p_announcer = ServiceAnnouncer(
                port=p2p_port,
                service_type="_sage-p2p._tcp.local.",
                name=str(self.worker_id),
            )
            await self.p2p_announcer.register()
        except Exception as e:
            self.logger.warning(f"Failed to start P2P components: {e}")

        # Reconcile state (Recovery)
        await self.reconcile_state()

        # Initial trigger to poll for tasks immediately
        self.task_ready_event.set()

        # Start background loops
        self.checkin_task = asyncio.create_task(self.checkin_loop())
        self.task_polling_task = asyncio.create_task(self.task_loop())
        self.outbox_processor_task = asyncio.create_task(self.outbox_processor_loop())
        self.subprocess_monitor_task = asyncio.create_task(
            self.monitor_subprocesses_loop()
        )
        self.container_metrics_task = asyncio.create_task(self.container_metrics_loop())

        try:
            await asyncio.gather(
                self.checkin_task,
                self.task_polling_task,
                self.outbox_processor_task,
                self.subprocess_monitor_task,
                self.container_metrics_task,
            )
        except asyncio.CancelledError:
            self.logger.info("Main tasks cancelled")

        # Wait for the shutdown sequence to complete before returning.
        # Without this, run() returns, the event loop tears down, and
        # stop() gets cancelled mid-flight — killing process_task
        # coroutines before they can report status to the server.
        if self._stop_task and not self._stop_task.done():
            try:
                await self._stop_task
            except Exception as e:
                self.logger.warning(f"Error during shutdown: {e}")

        self.logger.info("Sagent stopped")

    async def stop(self):
        """Gracefully stop the agent. Task subprocesses continue independently."""
        if not self.running:
            return
        self.logger.info("Shutting down sagent...")
        self.running = False

        # Task subprocesses are independent — do NOT kill them.
        # They handle their own lifecycle (heartbeat, status, cleanup).
        if self.active_tasks:
            self.logger.info(
                f"{len(self.active_tasks)} task subprocess(es) will continue running independently."
            )

        # Cancel background loops
        for task in [
            self.checkin_task,
            self.task_polling_task,
            self.outbox_processor_task,
            self.subprocess_monitor_task,
            self.container_metrics_task,
        ]:
            if task:
                task.cancel()

        try:
            tasks_to_await = [
                t
                for t in [
                    self.checkin_task,
                    self.task_polling_task,
                    self.outbox_processor_task,
                    self.subprocess_monitor_task,
                    self.container_metrics_task,
                ]
                if t
            ]
            if tasks_to_await:
                await asyncio.gather(*tasks_to_await, return_exceptions=True)
        except asyncio.CancelledError:
            pass

        # Stop resource monitors
        if hasattr(self, "resource_monitor"):
            await self.resource_monitor.stop_all()

        # Stop deployment monitor (but leave deployment containers running)
        if hasattr(self, "deployment_manager") and self.deployment_manager.deployments:
            self.deployment_manager.running = False
            if self.deployment_manager._monitor_task:
                self.deployment_manager._monitor_task.cancel()
                try:
                    await self.deployment_manager._monitor_task
                except (asyncio.CancelledError, Exception):
                    pass
            self.logger.info(
                f"{len(self.deployment_manager.deployments)} deployment(s) "
                f"will continue running independently."
            )

        # Stop P2P Components
        if self.p2p_announcer:
            await self.p2p_announcer.unregister()
        if self.p2p_server:
            await self.p2p_server.stop()

        self.logger.info("Shutdown complete. Task subprocesses continue independently.")


@click.group(invoke_without_command=True)
@click.pass_context
def cli(ctx):
    """
    Sage Sagent - The distributed compute worker.
    """
    if ctx.invoked_subcommand is None:
        sagent = Sagent()
        try:
            asyncio.run(sagent.run())
        except (KeyboardInterrupt, SystemExit):
            logger.info("Sagent is shutting down.")


@cli.command(name="setup")
@click.option("--amd", is_flag=True, help="Force AMD/ROCm host preparation.")
@click.option(
    "--install-rocm/--skip-rocm",
    default=None,
    help="Install/update ROCm packages with AMD's amdgpu installer.",
)
@click.option(
    "--rocm-release",
    default="latest",
    show_default=True,
    help="ROCm installer release path, such as latest or 7.2.3.",
)
@click.option(
    "--rocm-usecase",
    default="graphics,rocm",
    show_default=True,
    help="amdgpu-install usecase list.",
)
@click.option(
    "--dkms/--no-dkms",
    default=False,
    show_default=True,
    help="Allow amdgpu-install to install DKMS kernel modules.",
)
@click.option(
    "--hsa-override",
    default="auto",
    type=click.Choice(["auto", "11.0.0", "none"], case_sensitive=False),
    show_default=True,
    help="Set HSA_OVERRIDE_GFX_VERSION for AMD containers.",
)
@click.option(
    "--user", "target_user", default=None, help="User to add to render/video."
)
@click.option(
    "--build-llm-base/--skip-llm-base",
    default=True,
    show_default=True,
    help="Build/pull sage-base-gpu and llm-base images after host setup.",
)
@click.option("--restart/--no-restart", default=True, show_default=True)
@click.option(
    "--yes", "-y", is_flag=True, help="Do not prompt before package installs."
)
@click.option("--dry-run", is_flag=True, help="Print commands without running them.")
def setup_host(
    amd,
    install_rocm,
    rocm_release,
    rocm_usecase,
    dkms,
    hsa_override,
    target_user,
    build_llm_base,
    restart,
    yes,
    dry_run,
):
    """Prepare this Linux host for sagent, Podman, and GPU workloads."""
    if platform.system() != "Linux":
        raise click.ClickException("sagent setup currently prepares Linux hosts only.")

    if not dry_run and hasattr(os, "geteuid") and os.geteuid() != 0:
        raise click.ClickException("Run with sudo, or pass --dry-run to preview.")

    if not shutil.which("apt-get"):
        raise click.ClickException(
            "Automatic setup currently supports apt-based hosts."
        )

    amd_detected = _detect_amd_gpu_host()
    amd_enabled = amd or amd_detected
    if install_rocm is None:
        if amd_enabled and (yes or dry_run):
            install_rocm = True
        elif amd_enabled:
            install_rocm = click.confirm(
                "Install or update ROCm packages with amdgpu-install?",
                default=False,
            )
        else:
            install_rocm = False

    target_user = target_user or os.environ.get("SUDO_USER") or os.environ.get("USER")
    if target_user == "root":
        target_user = None

    click.echo("Sagent host setup")
    click.echo(f"  AMD GPU detected: {'yes' if amd_detected else 'no'}")
    click.echo(f"  AMD setup:        {'enabled' if amd_enabled else 'skipped'}")
    click.echo(f"  ROCm install:     {'enabled' if install_rocm else 'skipped'}")
    click.echo(f"  Dry run:          {'yes' if dry_run else 'no'}")
    click.echo("")

    _run_setup_command(["apt-get", "update", "-qq"], dry_run)
    _run_setup_command(
        [
            "apt-get",
            "install",
            "-y",
            "ca-certificates",
            "curl",
            "gnupg",
            "lsb-release",
            "make",
            "pciutils",
            "podman",
            "wget",
        ],
        dry_run,
    )

    if amd_enabled:
        group_script = """
set -e
modprobe amdgpu 2>/dev/null || true
groupadd -f render
groupadd -f video
if [ -e /dev/kfd ]; then
    chgrp render /dev/kfd 2>/dev/null || true
    chmod 660 /dev/kfd 2>/dev/null || true
fi
if [ -d /dev/dri ]; then
    chgrp render /dev/dri/renderD* 2>/dev/null || true
    chmod 660 /dev/dri/renderD* 2>/dev/null || true
fi
"""
        if target_user:
            group_script += f"\nusermod -aG render,video {shlex.quote(target_user)}\n"
        _run_setup_script("configure AMD device permissions", group_script, dry_run)

        if install_rocm:
            codename = _read_linux_codename()
            release_path = rocm_release.strip("/") or "latest"
            installer_index = f"https://repo.radeon.com/amdgpu-install/{release_path}/ubuntu/{codename}"
            no_dkms = "" if dkms else " --no-dkms"
            rocm_script = f"""
set -euo pipefail
tmpdir="$(mktemp -d)"
trap 'rm -rf "$tmpdir"' EXIT
cd "$tmpdir"
index="{installer_index}"
deb="$(curl -fsSL "$index/" | grep -oE 'amdgpu-install_[^"]+_all\\.deb' | head -n 1)"
if [ -z "$deb" ]; then
    echo "No amdgpu-install package found at $index/" >&2
    exit 1
fi
curl -fL "$index/$deb" -o "$deb"
apt-get install -y "./$deb"
amdgpu-install -y --usecase={shlex.quote(rocm_usecase)}{no_dkms}
"""
            _run_setup_script("install ROCm", rocm_script, dry_run)

        env_values = {"GPU_BACKEND": "rocm", "SAGE_GPU_VENDOR": "AMD"}
        if hsa_override.lower() == "11.0.0":
            env_values["HSA_OVERRIDE_GFX_VERSION"] = "11.0.0"
        elif hsa_override.lower() == "auto":
            gfx = _detect_rocm_gfx()
            if gfx and gfx.startswith("11"):
                env_values["HSA_OVERRIDE_GFX_VERSION"] = "11.0.0"
        _write_sagent_env(env_values, dry_run)

    if build_llm_base:
        install_root = Path(__file__).resolve().parents[1]
        makefile = install_root / "Makefile"
        if makefile.exists():
            _run_setup_command(
                ["make", "-C", str(install_root), "ensure-podman", "ensure-llm-base"],
                dry_run,
            )
        else:
            click.echo("Skipping llm-base build: no Makefile found beside sagent.")

    if restart:
        restart_script = """
set -e
if systemctl list-unit-files sagent.service >/dev/null 2>&1; then
    systemctl daemon-reload
    systemctl restart sagent
fi
"""
        _run_setup_script(
            "restart sagent service if installed", restart_script, dry_run
        )

    click.echo("")
    click.echo("Sagent setup complete.")
    if target_user:
        click.echo(
            f"User '{target_user}' may need to log out and back in for group changes."
        )


@cli.group()
def scripts():
    """Helper scripts for agent management."""
    pass


@scripts.command(name="install-mac")
@click.option("--server-url", required=True, help="Sage Server URL")
@click.option("--store-url", required=True, help="Sage Store URL")
@click.option("--install-dir", required=True, help="Installation directory")
def scripts_install_mac(server_url, store_url, install_dir):
    """Install Sagent as a LaunchAgent on macOS."""
    # Add parent to path to find scripts
    project_root = Path(__file__).parent.parent
    sys.path.insert(0, str(project_root))

    try:
        from scripts.install_sagent_mac import install_mac_service

        install_mac_service(server_url, store_url, install_dir)
    except ImportError as e:
        click.echo(f"Error: Installation script not found or dependencies missing: {e}")
        sys.exit(1)
    except Exception as e:
        click.echo(f"Installation failed: {e}")
        sys.exit(1)


def main():
    """
    Entry point for Sagent.
    """
    cli()


if __name__ == "__main__":
    main()
