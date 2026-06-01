"""
Standalone task runner process for Sagent.

Runs as an independent subprocess that owns the full task lifecycle:
package download, container execution, log streaming, artifact upload,
heartbeat, and status reporting.

Survives main sagent restarts/upgrades.

Usage:
    python -m sagent.task_runner --config /path/to/task_config.json
"""

import argparse
import asyncio
import json
import logging
import os
import platform
import shutil
import signal
import subprocess
import sys
import tarfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

import aiofiles
import requests

from .artifacts import (
    cache_filename_for_artifact,
    strip_store_scheme,
    task_artifact_relative_path,
)
from .client import SageClient
from .container import run_hook_script, run_podman_task, stop_podman_task
from .native import run_native_hook, run_native_task, stop_native_task

logger = logging.getLogger("sagent.task_runner")

# PID file directory
PID_DIR = None  # Set from config


def _merge_task_resources(task_config: dict, manifest: dict) -> dict:
    """Combine scheduler resource config with packaged MANIFEST resources."""
    resources = dict(task_config.get("resources") or {})
    for k, v in manifest.get("resources", {}).items():
        if v is not None:
            resources.setdefault(k, v)
    if manifest.get("image") is not None:
        resources.setdefault("image", manifest["image"])

    resources.setdefault("gpu_type", task_config.get("required_gpu_type"))
    resources.setdefault("cpu_cores", task_config.get("required_cpu_cores"))
    resources.setdefault("ram_gb", task_config.get("required_ram_gb"))
    resources.setdefault("gpu_vram_gb", task_config.get("required_vram_gb"))
    return resources


class TaskRunner:
    """Runs a single task lifecycle as a standalone process."""

    def __init__(self, config: dict):
        self.config = config
        self.task_id = config["task_id"]
        self.job_name = config["job_name"]
        self.package_location = config["package_location"]
        self.project_name = config.get("project_name", "unknown")

        # Paths
        self.task_dir = Path(config["task_dir"])
        self.task_log_dir = Path(config["task_log_dir"])
        self.pid_dir = Path(config["pid_dir"])
        self.cache_dir = Path(config.get("cache_dir", "/tmp/sagent_cache"))
        self.task_work_dir = self.task_dir / self.task_id
        self.task_log_path = self.task_log_dir / self.task_id
        self.task_artifacts_dir = self.task_work_dir / "artifacts"
        self.log_file: Optional[Path] = None

        # Server connection
        self.server_url = config["server_url"]
        self.store_url = config.get("store_url")
        self.worker_id = config.get("worker_id")

        # Client (no outbox manager — we retry directly)
        self.client = SageClient(
            self.server_url,
            store_url=self.store_url,
        )

        # Runtime state
        self.running = True
        self.sidecar_process: Optional[subprocess.Popen] = None
        self.log_stream_offset = 0

        # Intervals from config or defaults
        self.heartbeat_interval = int(config.get("heartbeat_interval", 30))
        self.preserve_failed = config.get("preserve_failed", False)

        # Deployment-specific config
        self.is_deployment = config.get("type") == "DEPLOYMENT"
        self.image = config.get("image")
        self.restart_policy = config.get("restart_policy", "never")
        self.health_check_config = config.get("health_check")

    def write_pid_file(self):
        """Write PID file so main sagent can track us."""
        os.makedirs(self.pid_dir, exist_ok=True)
        pid_data = {
            "pid": os.getpid(),
            "task_id": self.task_id,
            "project_name": self.project_name,
            "started_at": datetime.now(timezone.utc).isoformat(),
        }
        pid_path = self.pid_dir / f"{self.task_id}.pid"
        tmp_path = pid_path.with_suffix(".tmp")
        with open(tmp_path, "w") as f:
            json.dump(pid_data, f)
        os.replace(tmp_path, pid_path)
        logger.info(f"Wrote PID file: {pid_path} (pid={os.getpid()})")

    def remove_pid_file(self):
        """Remove PID file on clean exit."""
        pid_path = self.pid_dir / f"{self.task_id}.pid"
        try:
            pid_path.unlink(missing_ok=True)
        except Exception:
            pass
        # Also remove config JSON
        config_path = self.pid_dir / f"{self.task_id}.config.json"
        try:
            config_path.unlink(missing_ok=True)
        except Exception:
            pass

    async def heartbeat_loop(self):
        """Send periodic heartbeats to the server."""
        try:
            # Send immediately so server transitions STARTED → RUNNING
            await asyncio.to_thread(
                self.client.update_task_status, self.task_id, "RUNNING", heartbeat=True
            )
            consecutive_failures = 0
            while self.running:
                await asyncio.sleep(self.heartbeat_interval)
                if not self.running:
                    break
                try:
                    await asyncio.to_thread(
                        self.client.update_task_status,
                        self.task_id,
                        "RUNNING",
                        heartbeat=True,
                    )
                    consecutive_failures = 0
                except Exception as e:
                    consecutive_failures += 1
                    logger.warning(f"Heartbeat failed ({consecutive_failures}/5): {e}")
                    if consecutive_failures >= 5:
                        logger.error("Heartbeat loop giving up after 5 failures")
                        break
        except asyncio.CancelledError:
            pass

    async def health_probe_loop(self):
        """Periodically probe the task's liveness endpoint and report readiness.

        Builds a URL from the task's first declared host port and the
        `health_endpoint` path from the task config. A 2xx response flips
        `ready=True`; three consecutive failures flip `ready=False`.

        Sagent uses host networking, so `127.0.0.1:<port>` on this machine
        reaches the container. If `health_endpoint` is already an absolute URL
        (http:// or https://) it is used verbatim.
        """
        import json as _json
        from urllib.parse import urlparse

        import requests

        endpoint = self.config.get("health_endpoint")
        if not endpoint:
            return

        # Resolve URL: either absolute or path relative to first declared port
        parsed = urlparse(endpoint)
        if parsed.scheme in ("http", "https") and parsed.netloc:
            probe_url = endpoint
        else:
            ports = self.config.get("ports") or []
            if isinstance(ports, str):
                try:
                    ports = _json.loads(ports)
                except Exception:
                    ports = []
            if not ports:
                logger.warning(
                    f"Task {self.task_id[:8]} has health_endpoint but no ports; "
                    f"skipping probe"
                )
                return
            first = ports[0]
            host_port = first.get("host") if isinstance(first, dict) else first
            if not host_port:
                logger.warning(
                    f"Task {self.task_id[:8]} ports[0] has no host port; "
                    f"skipping probe"
                )
                return
            path = endpoint if endpoint.startswith("/") else f"/{endpoint}"
            probe_url = f"http://127.0.0.1:{host_port}{path}"

        interval = float(self.config.get("health_interval_seconds", 10.0))
        timeout = float(self.config.get("health_timeout_seconds", 5.0))
        failure_threshold = int(self.config.get("health_failure_threshold", 3))

        logger.info(
            f"Starting health probe for {self.task_id[:8]}: {probe_url} "
            f"every {interval}s (timeout={timeout}s, fail_threshold={failure_threshold})"
        )

        current_ready: Optional[bool] = None
        consecutive_failures = 0

        try:
            while self.running:
                await asyncio.sleep(interval)
                if not self.running:
                    break
                try:
                    resp = await asyncio.to_thread(
                        requests.get, probe_url, timeout=timeout
                    )
                    ok = 200 <= resp.status_code < 300
                except Exception as e:
                    logger.debug(f"Health probe error for {self.task_id[:8]}: {e}")
                    ok = False

                if ok:
                    consecutive_failures = 0
                    if current_ready is not True:
                        current_ready = True
                        await asyncio.to_thread(
                            self.client.update_task_ready, self.task_id, True
                        )
                        logger.info(
                            f"Task {self.task_id[:8]} reported READY via {probe_url}"
                        )
                else:
                    consecutive_failures += 1
                    if (
                        consecutive_failures >= failure_threshold
                        and current_ready is not False
                    ):
                        current_ready = False
                        await asyncio.to_thread(
                            self.client.update_task_ready, self.task_id, False
                        )
                        logger.warning(
                            f"Task {self.task_id[:8]} reported NOT READY after "
                            f"{consecutive_failures} failed probes"
                        )
        except asyncio.CancelledError:
            pass

    async def stream_logs(self):
        """Stream task logs to the Sage Store."""
        if not self.store_url or not self.log_file:
            return
        consecutive_failures = 0
        while self.running:
            try:
                if not self.log_file.exists():
                    await asyncio.sleep(1)
                    continue
                async with aiofiles.open(self.log_file, "r") as f:
                    await f.seek(self.log_stream_offset)
                    new_data = await f.read()
                    if new_data:
                        url = f"{self.store_url}/logs/{self.task_id}/append"
                        try:
                            r = await asyncio.to_thread(
                                lambda: requests.post(url, data=new_data, timeout=5)
                            )
                            if r.status_code == 200:
                                self.log_stream_offset = await f.tell()
                                consecutive_failures = 0
                            else:
                                consecutive_failures += 1
                        except Exception:
                            consecutive_failures += 1
                await asyncio.sleep(2)
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Log streamer error: {e}")
                await asyncio.sleep(5)
        # Final sync
        if self.log_file and self.log_file.exists() and self.store_url:
            try:
                async with aiofiles.open(self.log_file, "r") as f:
                    await f.seek(self.log_stream_offset)
                    remaining = await f.read()
                    if remaining:
                        url = f"{self.store_url}/logs/{self.task_id}/append"
                        r = await asyncio.to_thread(
                            lambda: requests.post(url, data=remaining, timeout=5)
                        )
                        if r.status_code == 200:
                            self.log_stream_offset = await f.tell()
            except Exception:
                pass

    async def upload_artifacts(self):
        """Upload all artifacts to the Sage Store."""
        if not self.store_url or not self.task_artifacts_dir.exists():
            return
        for artifact_path in self.task_artifacts_dir.glob("**/*"):
            if artifact_path.is_file():
                relative_path = artifact_path.relative_to(self.task_artifacts_dir)
                logger.info(f"Uploading artifact {relative_path}")
                url = f"{self.store_url}/artifacts/upload"
                try:

                    def push():
                        with open(artifact_path, "rb") as f:
                            files = {"file": (artifact_path.name, f)}
                            data = {"sub_dir": f"tasks/{self.task_id}"}
                            return requests.post(
                                url, files=files, data=data, timeout=30
                            )

                    r = await asyncio.to_thread(push)
                    if r.status_code == 200:
                        logger.info(f"Uploaded artifact {relative_path}")
                    else:
                        logger.warning(
                            f"Failed to upload artifact {relative_path}: {r.status_code}"
                        )
                except Exception as e:
                    logger.error(f"Error uploading artifact {relative_path}: {e}")

    @staticmethod
    def _safe_extract_archive(archive_path: Path, destination: Path) -> None:
        destination = destination.resolve()
        with tarfile.open(archive_path, "r:gz") as tar:
            for member in tar.getmembers():
                if member.issym() or member.islnk():
                    raise RuntimeError("Package archive may not contain symlinks")

                member_path = (destination / member.name).resolve()
                if member_path != destination and not str(member_path).startswith(
                    f"{destination}{os.sep}"
                ):
                    raise RuntimeError(
                        f"Package archive contains an unsafe path: {member.name}"
                    )

            tar.extractall(path=destination)

    async def download_artifacts(self, artifacts: list):
        """Download required artifacts from the Sage Store."""
        if not artifacts or not self.store_url:
            return
        cache_base = self.cache_dir
        os.makedirs(self.task_artifacts_dir, exist_ok=True)
        os.makedirs(cache_base, exist_ok=True)

        for artifact in artifacts:
            if isinstance(artifact, dict):
                artifact_url = artifact.get("store_path") or artifact.get("url")
                name = artifact.get("name") or artifact.get("mount_path")
                if not artifact_url:
                    continue
            else:
                artifact_url = artifact
                name = None

            artifact_url = strip_store_scheme(artifact_url)
            cache_name = cache_filename_for_artifact(artifact_url, name)
            cached_path = cache_base / cache_name
            relative_dest = task_artifact_relative_path(artifact_url, name)

            if not cached_path.exists():
                logger.info(f"Downloading artifact: {relative_dest}")
                success = await asyncio.to_thread(
                    self.client.download_artifact, artifact_url, str(cached_path)
                )
                if not success:
                    logger.error(f"Failed to download artifact {relative_dest}")
                    continue

            try:
                dest = self.task_artifacts_dir / relative_dest
                dest.parent.mkdir(parents=True, exist_ok=True)
                if not dest.exists():
                    shutil.copy2(cached_path, dest)
            except Exception as e:
                logger.error(f"Failed to copy artifact {relative_dest}: {e}")

    def start_sidecar(self) -> Optional[str]:
        """Launch a Sage Sidecar for the task. Returns URL or None."""
        try:
            port = 54323
            sidecar_cmd = [
                sys.executable,
                "-m",
                "sage_sidecar.main",
                "--port",
                str(port),
                "--project",
                self.project_name or "unknown",
                "--task-id",
                self.task_id,
                "--server",
                self.server_url,
            ]
            logger.info(f"Launching Sage Sidecar on port {port}")
            self.sidecar_process = subprocess.Popen(
                sidecar_cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                start_new_session=True,
            )
            # Wait for sidecar to be ready
            url = f"http://127.0.0.1:{port}"
            import time

            for _ in range(5):
                try:
                    if requests.get(f"{url}/health", timeout=1).status_code == 200:
                        return url
                except Exception:
                    time.sleep(1)

            # Fallback to server-side sidecar
            fallback_url = f"{self.server_url}/task/{self.task_id}/sidecar"
            logger.info(f"Using server-side sidecar fallback: {fallback_url}")
            return fallback_url
        except Exception as e:
            logger.error(f"Failed to launch sidecar: {e}")
            return None

    def stop_sidecar(self):
        """Terminate the sidecar process."""
        if self.sidecar_process:
            logger.info("Stopping sidecar")
            try:
                self.sidecar_process.terminate()
                self.sidecar_process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.sidecar_process.kill()
            self.sidecar_process = None

    def classify_exit_code(self, exit_code: int) -> str:
        """Classify exit code into a human-readable failure reason."""
        EXIT_CODE_MAP = {
            -1: "Unknown error",
            1: "General error",
            2: "Misuse of shell command",
            100: "Retry requested",
            101: "Fatal error (no retry)",
            125: "Podman run failed (image or configuration issue)",
            126: "Command cannot be invoked (permission denied)",
            127: "Command not found",
            134: "Aborted (SIGABRT)",
            137: "OOM killed (SIGKILL)",
            139: "Segmentation fault (SIGSEGV)",
            143: "Terminated (SIGTERM)",
            245: "Container runtime error (GPU device, cgroup, or namespace failure)",
        }
        if exit_code in EXIT_CODE_MAP:
            return EXIT_CODE_MAP[exit_code]
        if exit_code > 128:
            signal_num = exit_code - 128
            return f"Killed by signal {signal_num}"
        return f"Exit code {exit_code}"

    def extract_failure_from_log(self, max_chars: int = 1024) -> Optional[str]:
        """Extract the last traceback or error lines from the task log."""
        try:
            if not self.log_file or not self.log_file.exists():
                return None
            text = self.log_file.read_text(errors="replace")
            if not text.strip():
                return None

            # Check for diagnostics blocks
            diag_markers = (
                "--- Container Runtime Diagnostics ---",
                "--- Kernel Diagnostics ---",
            )
            pm_idx = -1
            for marker in diag_markers:
                idx = text.find(marker)
                if idx != -1 and (pm_idx == -1 or idx < pm_idx):
                    pm_idx = idx

            # Find the last traceback
            tb_marker = "Traceback (most recent call last):"
            last_tb = text.rfind(tb_marker)

            if last_tb != -1:
                snippet = text[last_tb:]
                if len(snippet) > max_chars:
                    snippet = snippet[:max_chars]
                return snippet.strip()

            if pm_idx != -1:
                pre_text = text[:pm_idx]
                pre_lines = [l for l in pre_text.strip().splitlines() if l.strip()]
                context_lines = pre_lines[-5:] if pre_lines else []
                pm_text = text[pm_idx:]
                snippet = "\n".join(context_lines) + "\n" + pm_text
                if len(snippet) > max_chars:
                    snippet = snippet[-max_chars:]
                return snippet.strip()

            lines = [l for l in text.strip().splitlines() if l.strip()]
            tail = "\n".join(lines[-10:])
            if len(tail) > max_chars:
                tail = tail[-max_chars:]
            return tail.strip() or None
        except Exception:
            return None

    async def capture_dmesg(self) -> Optional[str]:
        """Grab recent kernel messages relevant to a failed task."""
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
        except Exception:
            return None

    def _inject_overview(self):
        """Copy SAGE_OVERVIEW.md into the task work directory."""
        try:
            # Look for the overview file relative to the sagent package
            candidates = [
                Path(__file__).parent.parent.parent / "USING_SAGE_OVERVIEW.md",
                Path(__file__).parent.parent / "USING_SAGE_OVERVIEW.md",
                Path(__file__).parent / "SAGE_OVERVIEW.md",
            ]
            for src in candidates:
                if src.exists():
                    dest = self.task_work_dir / "SAGE_OVERVIEW.md"
                    if not dest.exists():
                        shutil.copy2(src, dest)
                        logger.debug(f"Injected SAGE_OVERVIEW.md from {src}")
                    return
        except Exception as e:
            logger.debug(f"Could not inject SAGE_OVERVIEW.md: {e}")

    async def run(self) -> int:
        """Full task lifecycle. Routes to deployment, inline, or standard task."""
        if self.is_deployment:
            return await self._run_deployment()
        if self.package_location.startswith("inline://"):
            return await self._run_inline()
        return await self._run_task()

    async def _run_inline(self) -> int:
        """Run an inline command task (e.g. upgrade-deployment).

        The command is derived from the package_location scheme and
        environment variables. No package download needed.
        """
        self.write_pid_file()
        inline_type = self.package_location.replace("inline://", "")
        logger.info(f"Running inline task: {inline_type} ({self.task_id[:8]})")

        await asyncio.to_thread(self.client.update_task_status, self.task_id, "STARTED")

        exit_code = 1
        failure_reason = None

        try:
            env = self.config.get("env", {})
            if isinstance(env, str):
                import json as _json

                try:
                    env = _json.loads(env)
                except Exception:
                    env = {}

            if inline_type == "upgrade-deployment":
                exit_code = await self._inline_upgrade_deployment(env)
            else:
                # Only known-safe inline types are allowed. The removed
                # `inline://bash` path ran an attacker-controlled string via
                # subprocess_shell *outside* the podman sandbox.
                failure_reason = f"Unknown inline type: {inline_type}"
                logger.error(failure_reason)

        except Exception as e:
            failure_reason = str(e)
            logger.error(f"Inline task failed: {e}")

        status = "COMPLETED" if exit_code == 0 else "FAILED"
        await asyncio.to_thread(
            self.client.update_task_status,
            self.task_id,
            status,
            exit_code=exit_code,
            failure_reason=failure_reason,
        )

        self.remove_pid_file()
        self.client.close()
        return exit_code

    async def _inline_upgrade_deployment(self, env: dict) -> int:
        """Pull a new image from store, load it, and restart the container."""
        import subprocess as sp

        image_url = env.get("UPGRADE_IMAGE_URL", "")
        tarball = env.get("UPGRADE_IMAGE_TARBALL", "")
        container = env.get("UPGRADE_CONTAINER", "")

        if not image_url or not tarball or not container:
            logger.error(
                "Missing UPGRADE_IMAGE_URL, UPGRADE_IMAGE_TARBALL, or UPGRADE_CONTAINER"
            )
            return 1

        tmp_path = f"/tmp/{tarball}"

        # 1. Download image from store
        logger.info(f"Downloading image from {image_url}...")
        success = await asyncio.to_thread(
            self.client.download_job_package, image_url, tmp_path
        )
        if not success:
            logger.error("Failed to download image from store")
            return 1

        # 2. Load into podman
        logger.info("Loading image into podman...")
        result = await asyncio.to_thread(
            sp.run,
            ["podman", "load", "-i", tmp_path],
            capture_output=True,
            text=True,
            timeout=120,
        )
        # Clean up tarball
        try:
            os.unlink(tmp_path)
        except Exception:
            pass

        if result.returncode != 0:
            logger.error(f"podman load failed: {result.stderr}")
            return 1

        logger.info(f"Image loaded: {result.stdout.strip()}")

        # 3. Gracefully stop old container
        logger.info(f"Stopping {container}...")
        await asyncio.to_thread(
            sp.run,
            ["podman", "stop", "-t", "30", container],
            capture_output=True,
            timeout=45,
        )

        # 4. Remove old container
        await asyncio.to_thread(
            sp.run,
            ["podman", "rm", "-f", container],
            capture_output=True,
            timeout=10,
        )

        logger.info(
            f"Upgrade complete for {container}. "
            f"Deployment manager will restart with new image."
        )
        return 0

    async def _ensure_image(self, image_name: str) -> Optional[str]:
        """
        Ensure a container image is available locally.
        If not found, try to download from sage-store and podman load it.
        Returns the resolved image name or None if unavailable.
        """
        import subprocess as sp

        # Check if image exists locally (try both bare and localhost/ prefix)
        for candidate in [image_name, f"localhost/{image_name}"]:
            result = await asyncio.to_thread(
                sp.run,
                ["podman", "image", "exists", candidate],
                capture_output=True,
            )
            if result.returncode == 0:
                logger.info(f"Image {candidate} found locally")
                return candidate

        # Not local — try to pull from sage-store
        logger.info(f"Image {image_name} not found locally, checking sage-store...")
        tarball_name = f"{image_name.replace(':', '-')}.tar"
        store_path = f"images/{tarball_name}"

        try:
            import tempfile

            with tempfile.NamedTemporaryFile(suffix=".tar", delete=False) as tmp:
                tmp_path = tmp.name

            # Download from store
            success = await asyncio.to_thread(
                self.client.download_job_package,
                f"/artifacts/download/{store_path}",
                tmp_path,
            )
            if not success:
                logger.warning(f"Image {image_name} not found in sage-store")
                os.unlink(tmp_path)
                return None

            # Load into podman
            logger.info(f"Loading image from sage-store...")
            result = await asyncio.to_thread(
                sp.run,
                ["podman", "load", "-i", tmp_path],
                capture_output=True,
                text=True,
                timeout=120,
            )
            os.unlink(tmp_path)

            if result.returncode == 0:
                logger.info(f"Image {image_name} loaded from sage-store")
                # Re-check which name it loaded as
                for candidate in [image_name, f"localhost/{image_name}"]:
                    check = await asyncio.to_thread(
                        sp.run,
                        ["podman", "image", "exists", candidate],
                        capture_output=True,
                    )
                    if check.returncode == 0:
                        return candidate
                # Loaded but name unknown — return original
                return image_name
            else:
                logger.error(f"podman load failed: {result.stderr}")  # type: ignore[str-bytes-safe]
                return None
        except Exception as e:
            logger.error(f"Failed to pull image from store: {e}")
            return None

    async def _run_deployment(self) -> int:
        """
        Deployment lifecycle: run a container image with restart-on-failure.
        Deployments don't complete — they run until explicitly stopped.
        """
        self.write_pid_file()
        logger.info(
            f"Starting deployment {self.task_id[:8]} ({self.job_name}) "
            f"image={self.image}"
        )

        await asyncio.to_thread(self.client.update_task_status, self.task_id, "STARTED")

        # Ensure image is available locally — pull from sage-store if needed
        image = await self._ensure_image(self.image)  # type: ignore[arg-type]
        if not image:
            logger.error(f"Image {self.image} not available locally or in store")
            await asyncio.to_thread(
                self.client.update_task_status,
                self.task_id,
                "FAILED",
                failure_reason=f"Image not found: {self.image}",
            )
            self.remove_pid_file()
            self.client.close()
            return 1

        heartbeat_task = asyncio.create_task(self.heartbeat_loop())
        health_probe_task: Optional[asyncio.Task] = None
        if self.config.get("health_endpoint"):
            health_probe_task = asyncio.create_task(self.health_probe_loop())
        container_name = f"sagent-task-{self.task_id}"
        restart_count = 0

        try:
            while self.running:
                # Build podman run command from image
                cmd = ["podman", "run", "--rm", "--name", container_name]

                # Environment
                env_data = self.config.get("env", {})
                if isinstance(env_data, str):
                    import json as _json

                    try:
                        env_data = _json.loads(env_data)
                    except Exception:
                        env_data = {}
                for k, v in env_data.items():
                    cmd.extend(["-e", f"{k}={v}"])

                # Volumes
                volumes = self.config.get("volumes", [])
                if isinstance(volumes, str):
                    import json as _json

                    try:
                        volumes = _json.loads(volumes)
                    except Exception:
                        volumes = []
                for vol in volumes:
                    if isinstance(vol, dict):
                        host = vol.get("host", "")
                        container = vol.get("container", "")
                        mode = vol.get("mode", "rw")
                        cmd.extend(["-v", f"{host}:{container}:{mode}"])
                    elif isinstance(vol, str):
                        cmd.extend(["-v", vol])

                # Ports
                ports = self.config.get("ports", [])
                if isinstance(ports, str):
                    import json as _json

                    try:
                        ports = _json.loads(ports)
                    except Exception:
                        ports = []
                for port in ports:
                    if isinstance(port, dict):
                        hp = port.get("host", "")
                        cp = port.get("container", hp)
                        cmd.extend(["-p", f"{hp}:{cp}"])
                    else:
                        cmd.extend(["-p", str(port)])

                # Network host on Linux
                import platform

                if platform.system() == "Linux":
                    cmd.extend(["--network", "host"])

                cmd.append(image)

                # Command override
                command = self.config.get("command")
                if command:
                    if isinstance(command, list):
                        cmd.extend(command)
                    elif isinstance(command, str):
                        cmd.extend(command.split())

                logger.info(f"Deployment {self.job_name}: starting container")

                # Run the container (blocks until it exits)
                proc = await asyncio.create_subprocess_exec(
                    *cmd,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.STDOUT,
                )

                await asyncio.to_thread(
                    self.client.update_task_status,
                    self.task_id,
                    "RUNNING",
                    heartbeat=True,
                )

                # Wait for container to exit
                await proc.wait()
                exit_code = proc.returncode

                if not self.running:
                    break

                # Container exited — check restart policy
                if self.restart_policy == "never":
                    logger.info(
                        f"Deployment {self.job_name} exited ({exit_code}), "
                        f"restart_policy=never"
                    )
                    break

                if self.restart_policy == "on-failure" and exit_code == 0:
                    logger.info(
                        f"Deployment {self.job_name} exited cleanly, "
                        f"restart_policy=on-failure"
                    )
                    break

                # Restart with backoff
                restart_count += 1
                delay = min(2 ** min(restart_count, 6), 60)
                logger.warning(
                    f"Deployment {self.job_name} exited ({exit_code}), "
                    f"restarting in {delay}s (restart #{restart_count})"
                )

                # Clean up old container name
                await asyncio.create_subprocess_exec(
                    "podman",
                    "rm",
                    "-f",
                    container_name,
                    stdout=asyncio.subprocess.DEVNULL,
                    stderr=asyncio.subprocess.DEVNULL,
                )

                await asyncio.sleep(delay)

        except Exception as e:
            logger.error(f"Deployment {self.job_name} error: {e}")
        finally:
            if heartbeat_task:
                heartbeat_task.cancel()
                try:
                    await heartbeat_task
                except asyncio.CancelledError:
                    pass

            if health_probe_task:
                health_probe_task.cancel()
                try:
                    await health_probe_task
                except asyncio.CancelledError:
                    pass

            self.running = False
            self.remove_pid_file()
            self.client.close()

        return 0

    async def _run_task(self) -> int:
        """Full task lifecycle. Returns process exit code (0=success, 1=failure)."""
        self.write_pid_file()
        failure_reason: Optional[str] = None
        status = "FAILED"
        exit_code = -1
        heartbeat_task = None
        health_probe_task = None
        streamer_task = None

        try:
            # Setup directories
            os.makedirs(self.task_work_dir, exist_ok=True)
            os.makedirs(self.task_log_path, exist_ok=True)
            os.makedirs(self.task_artifacts_dir, exist_ok=True)

            self.log_file = self.task_log_path / "output.log"
            self.log_file.touch()

            # Report STARTED
            await asyncio.to_thread(
                self.client.update_task_status, self.task_id, "STARTED"
            )

            # Start heartbeat immediately
            heartbeat_task = asyncio.create_task(self.heartbeat_loop())

            # Start health probe loop if the task declared an endpoint
            if self.config.get("health_endpoint"):
                health_probe_task = asyncio.create_task(self.health_probe_loop())

            # Start log streamer
            if self.store_url:
                streamer_task = asyncio.create_task(self.stream_logs())

            # Check disk space
            try:
                import psutil

                disk = psutil.disk_usage(str(self.task_dir))
                free_pct = (disk.free / disk.total) * 100
                min_disk = float(self.config.get("min_disk_pct", 5.0))
                if free_pct < min_disk:
                    raise RuntimeError(
                        f"Insufficient disk space: {free_pct:.1f}% free, need {min_disk}%"
                    )
            except ImportError:
                pass

            # Download package
            if not self.package_location:
                raise ValueError("No package_location defined")

            is_pyz = self.package_location.endswith(".pyz")
            package_filename = "task.pyz" if is_pyz else "package.tar.gz"
            package_path = self.task_work_dir / package_filename
            manifest = {}

            if await asyncio.to_thread(
                self.client.download_job_package,
                self.package_location,
                str(package_path),
            ):
                if is_pyz:
                    task_args = ["python3", "/app/task.pyz"]
                    image = "sage-base:latest"
                else:
                    try:
                        self._safe_extract_archive(package_path, self.task_work_dir)
                    except Exception as e:
                        raise RuntimeError(f"Failed to extract package: {e}")

                    task_args = ["python3", "main.py"]
                    manifest_path = self.task_work_dir / "MANIFEST.json"
                    if manifest_path.exists():
                        try:
                            with open(manifest_path) as f:
                                manifest = json.load(f)
                                if "entrypoint" in manifest:
                                    ep = manifest["entrypoint"]
                                    task_args = (
                                        ep if isinstance(ep, list) else ep.split()
                                    )
                        except Exception as e:
                            logger.warning(f"Failed to parse MANIFEST.json: {e}")
            else:
                raise RuntimeError("Failed to download package")

            # Inject SAGE_OVERVIEW.md into the task work directory
            self._inject_overview()

            # Prepare resources
            task = self.config
            resources = _merge_task_resources(task, manifest)
            if not is_pyz:
                image = resources.get("image", "sage-base:latest")

            # Parse CONFIG file
            config_env = {}
            config_path = self.task_work_dir / "CONFIG"
            if config_path.exists():
                try:
                    with open(config_path) as f:
                        for line in f:
                            line = line.strip()
                            if line and not line.startswith("#") and "=" in line:
                                key, _, value = line.partition("=")
                                value = value.strip().strip('"').strip("'")
                                config_env[key.strip()] = value
                except Exception as e:
                    logger.warning(f"Failed to parse CONFIG: {e}")

            # Download artifacts
            artifacts = task.get("artifacts", [])
            if artifacts:
                await self.download_artifacts(artifacts)

            # Build environment
            env = {
                "SAGE_TASK_ID": self.task_id,
                "SAGE_PROJECT_NAME": self.project_name,
                "SAGE_SERVER_URL": self.server_url,
                "PYTHONFAULTHANDLER": "1",
            }
            # Master task support — inject key so the task can spawn child tasks
            master_key = task.get("master_key")
            if master_key:
                env["SAGE_MASTER_KEY"] = master_key
                env["SAGE_MASTER_ID"] = self.task_id
            task_env = task.get("env") or {}
            if isinstance(task_env, dict):
                env.update(task_env)
            if self.store_url:
                env["SAGE_STORE_URL"] = self.store_url

            # Fetch secrets
            if self.project_name:
                secrets = await asyncio.to_thread(
                    self.client.get_secrets, self.project_name
                )
                if secrets:
                    logger.info(f"Injected {len(secrets)} secrets")
                    env.update(secrets)

            if config_env:
                env.update(config_env)

            # Start sidecar
            sidecar_url = self.start_sidecar()
            if sidecar_url:
                env["SAGE_SIDECAR_URL"] = sidecar_url

            # Determine execution mode
            execution_mode = task.get("execution_mode", "container")
            is_native = execution_mode == "native"

            if is_native:
                logger.info(f"Task {self.task_id} using NATIVE execution mode")
            else:
                logger.info(f"Task {self.task_id} using CONTAINER execution mode")

            # Run setup hook
            if is_native:
                setup_exit = await run_native_hook(
                    self.task_id,
                    self.task_work_dir,
                    "setup.sh",
                    env=env,
                    log_file=str(self.log_file),
                )
            else:
                setup_exit = await run_hook_script(
                    self.task_id,
                    self.task_work_dir,
                    "setup.sh",
                    image,
                    env=env,
                    log_file=str(self.log_file),
                )
            if setup_exit != 0:
                exit_code = setup_exit
                raise Exception("Setup hook failed")

            # Execute task
            runtime_os = resources.get("os", "linux").lower()

            try:
                if is_native:
                    exit_code = await run_native_task(
                        self.task_id,
                        str(self.task_work_dir),
                        str(self.log_file),
                        resources,
                        task_args,
                        env=env,
                        max_retries=task.get("max_retries", 0),
                        retry_delay=task.get("retry_delay_seconds", 5),
                    )
                elif runtime_os == "macos":
                    raise RuntimeError(
                        "macOS UTM tasks not yet supported in task_runner"
                    )
                else:
                    # Merge ports from manifest and task submission
                    task_ports = task.get("ports") or []
                    manifest_ports = manifest.get("ports") or []
                    all_ports = task_ports or manifest_ports

                    exit_code = await run_podman_task(
                        self.task_id,
                        str(self.task_work_dir),
                        str(self.log_file),
                        resources,
                        task_args,
                        env=env,
                        volumes=task.get("volumes"),
                        ports=all_ports if all_ports else None,
                        max_retries=task.get("max_retries", 0),
                        retry_delay=task.get("retry_delay_seconds", 5),
                    )
            except Exception as e:
                logger.error(f"Execution failed: {e}")
                exit_code = -1

            # Teardown hook
            if is_native:
                teardown_exit = await run_native_hook(
                    self.task_id,
                    self.task_work_dir,
                    "teardown.sh",
                    env=env,
                    log_file=str(self.log_file),
                )
            else:
                teardown_exit = await run_hook_script(
                    self.task_id,
                    self.task_work_dir,
                    "teardown.sh",
                    image,
                    env=env,
                    log_file=str(self.log_file),
                )
            if teardown_exit != 0:
                logger.warning("Teardown hook failed, continuing cleanup")

            # Determine status
            if exit_code == 0:
                status = "COMPLETED"
            elif exit_code == 100:
                status = "RETRY"
            elif exit_code == 101:
                status = "FAILED"
            else:
                status = "FAILED"

            # Capture diagnostics for failures
            if status == "FAILED":
                if exit_code > 128 or exit_code == 245:
                    dmesg_snippet = await self.capture_dmesg()
                    if dmesg_snippet and self.log_file:
                        with open(self.log_file, "a") as f:
                            f.write(f"\n--- Kernel Diagnostics ---\n")
                            f.write(dmesg_snippet + "\n")

            if status == "FAILED" and not failure_reason:
                log_snippet = self.extract_failure_from_log()
                if log_snippet:
                    failure_reason = log_snippet
                else:
                    failure_reason = self.classify_exit_code(exit_code)

            logger.info(f"Task finished: status={status} exit_code={exit_code}")

        except Exception as e:
            logger.error(f"Task runner error: {e}")
            status = "FAILED"
            failure_reason = failure_reason or str(e)
        finally:
            self.running = False

            # Stop heartbeat, health probe, and streamer
            if heartbeat_task:
                heartbeat_task.cancel()
                try:
                    await heartbeat_task
                except asyncio.CancelledError:
                    pass

            if health_probe_task:
                health_probe_task.cancel()
                try:
                    await health_probe_task
                except asyncio.CancelledError:
                    pass

            if streamer_task:
                streamer_task.cancel()
                try:
                    await streamer_task
                except asyncio.CancelledError:
                    pass
                # Final log sync
                await self.stream_logs_final()

            # Stop sidecar
            self.stop_sidecar()

            # Upload artifacts
            await self.upload_artifacts()

            # Report final status
            try:
                self.client.update_task_status(
                    self.task_id,
                    status,
                    exit_code=exit_code,
                    failure_reason=failure_reason,
                )
                logger.info(f"Reported {status} to server")
            except Exception as e:
                logger.error(f"Failed to report final status: {e}")

            # Cleanup work directory
            should_cleanup = True
            if self.preserve_failed and status == "FAILED":
                logger.info(
                    f"Preserving failed task work directory: {self.task_work_dir}"
                )
                should_cleanup = False

            if should_cleanup and self.task_work_dir.exists():
                try:
                    shutil.rmtree(self.task_work_dir)
                except Exception as e:
                    logger.warning(f"Failed to cleanup: {e}")

            # Remove PID file last
            self.remove_pid_file()
            self.client.close()

        return 0 if status == "COMPLETED" else 1

    async def stream_logs_final(self):
        """Final log sync after streamer is stopped."""
        if not self.store_url or not self.log_file or not self.log_file.exists():
            return
        try:
            with open(self.log_file, "r", errors="replace") as f:
                f.seek(self.log_stream_offset)
                data = f.read()
                if data:
                    url = f"{self.store_url}/logs/{self.task_id}/append"
                    r = requests.post(url, data=data, timeout=10)
                    if r.status_code == 200:
                        self.log_stream_offset = f.tell()
        except Exception:
            pass


def setup_logging(task_id: str, task_log_dir: str):
    """Configure logging for the task runner process."""
    log_dir = Path(task_log_dir) / task_id
    os.makedirs(log_dir, exist_ok=True)
    log_file = log_dir / "runner.log"

    handler = logging.FileHandler(log_file)
    handler.setFormatter(
        logging.Formatter("%(asctime)s - %(name)s - %(levelname)s - %(message)s")
    )

    root_logger = logging.getLogger()
    root_logger.setLevel(logging.INFO)
    root_logger.addHandler(handler)

    # Also log to stderr for debugging
    stderr_handler = logging.StreamHandler()
    stderr_handler.setFormatter(
        logging.Formatter("%(asctime)s - %(name)s - %(levelname)s - %(message)s")
    )
    root_logger.addHandler(stderr_handler)


def main():
    parser = argparse.ArgumentParser(description="Sagent Task Runner")
    parser.add_argument("--config", required=True, help="Path to task config JSON")
    args = parser.parse_args()

    with open(args.config) as f:
        config = json.load(f)

    setup_logging(config["task_id"], config["task_log_dir"])
    logger.info(f"Task runner starting for task {config['task_id']}")

    runner = TaskRunner(config)

    # Handle SIGTERM gracefully — stop the task and let cleanup run
    def handle_signal(signum, frame):
        logger.info(f"Received signal {signum}, stopping task...")
        runner.running = False
        execution_mode = runner.config.get("execution_mode", "container")
        if execution_mode == "native":
            asyncio.get_event_loop().call_soon_threadsafe(
                lambda: asyncio.ensure_future(stop_native_task(runner.task_id))
            )
        else:
            asyncio.get_event_loop().call_soon_threadsafe(
                lambda: asyncio.ensure_future(stop_podman_task(runner.task_id))
            )

    signal.signal(signal.SIGTERM, handle_signal)
    signal.signal(signal.SIGINT, handle_signal)

    exit_code = asyncio.run(runner.run())
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
