"""
Podman container management for Sagent.
"""

import asyncio
import logging
import os
import platform
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional
from .system_info import get_gpu_info

logger = logging.getLogger(__name__)


async def run_hook_script(
    task_id: str,
    bundle_dir: Path,
    script_name: str,
    image: str,
    env: Optional[Dict[str, str]] = None,
    log_file: Optional[str] = None,
) -> int:
    """
    Execute a lifecycle hook script (setup.sh or teardown.sh) inside the container.

    Returns:
        Exit code of the script (0 = success, non-zero = failure)
    """
    script_path = bundle_dir / script_name
    if not script_path.exists():
        logger.debug(f"No {script_name} found for task {task_id}, skipping hook")
        return 0  # No hook = success

    logger.info(f"Running lifecycle hook {script_name} for task {task_id}")

    is_linux = platform.system() == "Linux"
    mount_opts = ":Z" if is_linux else ""

    cmd = [
        "podman",
        "run",
        "--rm",
        "--name",
        f"sagent-hook-{task_id}-{script_name.replace('.sh', '')}",
        "-w",
        "/app",
        "-v",
        f"{bundle_dir}:/app{mount_opts}",
    ]

    if env:
        for k, v in env.items():
            cmd.extend(["--env", f"{k}={v}"])

    cmd.extend([image, "/bin/bash", f"/app/{script_name}"])

    try:
        if log_file:
            with open(log_file, "a") as f:
                f.write(f"\n--- Running {script_name} ---\n")
                process = await asyncio.create_subprocess_exec(
                    *cmd, stdout=f, stderr=subprocess.STDOUT
                )
                exit_code = await process.wait()
        else:
            process = await asyncio.create_subprocess_exec(
                *cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT
            )
            exit_code = await process.wait()

        if exit_code != 0:
            logger.warning(
                f"Hook {script_name} for task {task_id} exited with code {exit_code}"
            )
        else:
            logger.info(f"Hook {script_name} completed successfully for task {task_id}")

        return exit_code
    except Exception as e:
        logger.error(f"Failed to run hook {script_name} for task {task_id}: {e}")
        return -1


async def run_podman_task(
    task_id: str,
    bundle_path: str,
    log_file: str,
    resources: Dict[str, Any],
    entrypoint: List[str],
    env: Optional[Dict[str, str]] = None,
    volumes: Optional[List[Dict[str, str]]] = None,
    ports: Optional[List[Dict[str, Any]]] = None,
    max_retries: int = 0,
    retry_delay: int = 5,
):
    """
    Execute a container using podman, building a custom image if a Dockerfile is present.
    """
    bundle_dir = Path(bundle_path).absolute()
    dockerfile_path = bundle_dir / "Dockerfile"
    requirements_path = bundle_dir / "requirements.txt"

    # 1. Determine image to use
    # Prefer the GPU-enabled base image for tasks that request a GPU
    gpu_type = resources.get("gpu_type") or resources.get("required_gpu_type")
    default_image = "sage-base:latest"
    if gpu_type:
        default_image = "sage-base-gpu:latest"
    image = resources.get("image", default_image)

    # 2. Ensure base image exists locally; pull if missing
    # Local-only images (built by sagent Makefile on each node, not in any registry)
    local_only_images = {"sage-base:latest", "sage-base-gpu:latest", "llm-base:latest"}
    if image not in local_only_images:
        try:
            check = await asyncio.create_subprocess_exec(
                "podman",
                "image",
                "exists",
                image,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            await check.wait()
            if check.returncode != 0:
                logger.info(f"Image {image} not found locally, pulling...")
                pull = await asyncio.create_subprocess_exec("podman", "pull", image)
                await pull.wait()
        except Exception as e:
            logger.warning(f"Failed to ensure image {image}: {e}")

    # 3. Handle custom dependency installation if no Dockerfile is present
    should_cleanup_synthetic_dockerfile = False
    if not dockerfile_path.exists() and requirements_path.exists():
        logger.info(
            f"requirements.txt found but no Dockerfile for task {task_id}. Generating synthetic Dockerfile."
        )
        with open(dockerfile_path, "w") as f:
            f.write(f"FROM {image}\n")
            f.write("ENV VIRTUAL_ENV=/opt/sage-task-venv\n")
            f.write('ENV PATH="/opt/sage-task-venv/bin:${PATH}"\n')
            f.write("COPY requirements.txt .\n")
            f.write(
                'RUN if [ -s requirements.txt ]; then python3 -m venv "$VIRTUAL_ENV" '
                '&& "$VIRTUAL_ENV/bin/pip" install --no-cache-dir -r requirements.txt; fi\n'
            )
        should_cleanup_synthetic_dockerfile = True

    if dockerfile_path.exists():
        image = f"sage-task-{task_id}:latest"
        logger.info(f"Building/Using custom image: {image}")
        try:
            with open(log_file, "a") as f:
                f.write(f"\n--- Building Task Environment ---\n")
                process = await asyncio.create_subprocess_exec(
                    "podman",
                    "build",
                    "--network=host",
                    "-t",
                    image,
                    ".",
                    cwd=str(bundle_dir),
                    stdout=f,
                    stderr=subprocess.STDOUT,
                )
                build_exit = await process.wait()

                # Cleanup synthetic Dockerfile immediately after build attempt
                if should_cleanup_synthetic_dockerfile and dockerfile_path.exists():
                    try:
                        os.remove(dockerfile_path)
                    except:
                        pass

                if build_exit != 0:
                    logger.error(f"Failed to build environment for task {task_id}")
                    return build_exit
        except Exception as e:
            logger.error(f"Error during environment build for task {task_id}: {e}")
            if should_cleanup_synthetic_dockerfile and dockerfile_path.exists():
                try:
                    os.remove(dockerfile_path)
                except:
                    pass
            return -1

    # 2. Prepare podman run command
    # Base command: run, non-interactive, auto-remove, mount bundle_path to /app
    cmd = ["podman", "run", "--rm", "--name", f"sagent-task-{task_id}", "-w", "/app"]

    # Add bundle mount with conditional SELinux flag
    is_linux = platform.system() == "Linux"
    bundle_mount_opts = "Z" if is_linux else ""

    # Use host networking on Linux so the sidecar (127.0.0.1:54323) is reachable
    # from inside the container. This shares the host network namespace, meaning
    # the container sees the host's loopback directly. GPU passthrough flags
    # (--device /dev/kfd, --device nvidia.com/gpu=all) are orthogonal to network mode
    # and continue to work with --network host on Linux.
    # On macOS (dev workstation), podman runs inside a VM and host networking
    # behaves differently, so we skip it there.
    if is_linux:
        cmd.extend(["--network", "host"])

    cmd.extend(
        [
            "-v",
            (
                f"{bundle_dir}:/app:{bundle_mount_opts}"
                if bundle_mount_opts
                else f"{bundle_dir}:/app"
            ),
        ]
    )
    cmd.extend(
        [
            "-v",
            (
                f"{bundle_dir}/artifacts:/app/artifacts:{bundle_mount_opts}"
                if bundle_mount_opts
                else f"{bundle_dir}/artifacts:/app/artifacts"
            ),
        ]
    )

    if env:
        for k, v in env.items():
            cmd.extend(["--env", f"{k}={v}"])

    def _has_env(name: str) -> bool:
        marker = f"{name}="
        for index, item in enumerate(cmd[:-1]):
            if item == "--env" and str(cmd[index + 1]).startswith(marker):
                return True
        return False

    # Add volume mounts
    if volumes:
        for vol in volumes:
            host_path = vol.get("host")
            container_path = vol.get("container")
            mode = vol.get("mode", "rw")  # default to rw
            if host_path and container_path:
                # Apply :Z for SELinux only on Linux
                mount_str = f"{host_path}:{container_path}:{mode}"
                if is_linux and "Z" not in mode:
                    mount_str += ",Z"
                cmd.extend(["-v", mount_str])

    # Add port bindings (effective on macOS/bridge networking;
    # on Linux with --network host all ports are already exposed)
    if ports:
        for port in ports:
            host_port = port.get("host")
            container_port = port.get("container", host_port)
            protocol = port.get("protocol", "tcp")
            if host_port and container_port:
                cmd.extend(["-p", f"{host_port}:{container_port}/{protocol}"])

    # Add resource limits for predictable, resource-conscious execution
    cpu_limit = resources.get("cpu_cores", resources.get("required_cpu_cores", 1))
    memory_gb = resources.get("ram_gb", resources.get("required_ram_gb", 2.0))

    # CPU limit
    cmd.extend(["--cpus", str(cpu_limit)])

    # Memory limit with swap disabled for predictable behavior
    cmd.extend(["--memory", f"{memory_gb}g"])
    cmd.extend(["--memory-swap", f"{memory_gb}g"])  # Same as memory = no swap

    # Prevent fork bombs and runaway processes
    cmd.extend(["--pids-limit", str(resources.get("max_pids", 512))])

    # Ensure OOM killer can act if memory is exceeded
    cmd.extend(["--oom-kill-disable=false"])

    # GPU Acceleration support
    gpu_type = resources.get("gpu_type") or resources.get("required_gpu_type")
    if gpu_type:
        gpu_type = gpu_type.upper()
        if gpu_type == "ANY":
            _, _, local_manufacturer, _, _ = get_gpu_info()
            if local_manufacturer:
                gpu_type = local_manufacturer.upper()
                logger.info(f"Mapping GPU ANY to detected local GPU: {gpu_type}")

        logger.info(f"GPU requested: {gpu_type}. Adding passthrough flags.")
        # Increase shm-size for AI workloads (essential for PyTorch/TF)
        cmd.extend(["--shm-size", "8g"])

        if gpu_type == "NVIDIA":
            # Use CDI device spec (requires nvidia-ctk cdi generate on the host)
            cmd.extend(["--device", "nvidia.com/gpu=all"])
        elif gpu_type == "AMD":
            # AMD ROCm needs /dev/kfd and /dev/dri with render group access.
            # Use numeric GIDs so the group doesn't need to exist inside the container.
            cmd.extend(["--device", "/dev/kfd", "--device", "/dev/dri"])
            if not _has_env("GPU_BACKEND"):
                cmd.extend(["--env", "GPU_BACKEND=rocm"])
            for _var in (
                "HSA_OVERRIDE_GFX_VERSION",
                "HIP_VISIBLE_DEVICES",
                "ROCR_VISIBLE_DEVICES",
            ):
                _value = os.environ.get(_var)
                if _value and not _has_env(_var):
                    cmd.extend(["--env", f"{_var}={_value}"])
            import stat as _stat

            _amd_groups = set()
            for _dev in ["/dev/kfd", "/dev/dri"]:
                try:
                    _gid = os.stat(_dev).st_gid
                    _amd_groups.add(str(_gid))
                except Exception:
                    pass
            for _gid in _amd_groups:  # type: ignore[assignment]
                cmd.extend(["--group-add", _gid])  # type: ignore[list-item]
            # Always include video (GID varies; add by name as fallback — harmless if absent)
            cmd.extend(["--group-add", "video"])
            # Detect GPU architecture for HSA override.
            # RDNA3/4 (gfx11xx) GPUs need HSA_OVERRIDE_GFX_VERSION because
            # precompiled HIP kernels target gfx11-generic but can fault on
            # newer silicon (gfx1100, gfx1151, etc.) without this.
            try:
                _rocminfo = subprocess.run(
                    ["rocminfo"], capture_output=True, text=True, timeout=5
                )
                _gfx = None
                for _line in _rocminfo.stdout.split("\n"):
                    if "Name:" in _line and "gfx" in _line:
                        _gfx = _line.split("gfx")[-1].strip().split()[0]
                        break
                if _gfx and _gfx.startswith("11"):
                    cmd.extend(["--env", "HSA_OVERRIDE_GFX_VERSION=11.0.0"])
                    logger.info(f"Set HSA_OVERRIDE_GFX_VERSION=11.0.0 for gfx{_gfx}")
            except Exception:
                pass
        elif gpu_type == "INTEL":
            # Intel Arc/iGPU containers usually just need /dev/dri
            cmd.extend(["--device", "/dev/dri"])
        elif gpu_type == "APPLE":
            if platform.system() == "Darwin":
                logger.warning(
                    "Apple Silicon GPU passthrough to Podman containers is not fully supported natively."
                )
            else:
                logger.warning(f"Apple GPU requested but system is {platform.system()}")
        else:
            logger.info(f"No specific mounting flags for GPU type: {gpu_type}")

    # Build the final run command
    cmd.append(image)
    cmd.extend(entrypoint)

    logger.info(f"Podman command: {' '.join(cmd)}")

    attempts = 0
    final_exit_code = -1

    while attempts <= max_retries:
        if attempts > 0:
            logger.info(
                f"Retrying task {task_id} (Attempt {attempts}/{max_retries}) in {retry_delay}s..."
            )
            await asyncio.sleep(retry_delay)
            # Remove the previous container name if it exists so we can reuse the name
            try:
                await asyncio.create_subprocess_exec(
                    "podman", "rm", "-f", f"sagent-task-{task_id}"
                )
            except:
                pass

        try:
            with open(log_file, "a") as f:
                f.write(f"\n--- Starting Container Execution ---\n")
                f.flush()
                process = await asyncio.create_subprocess_exec(
                    *cmd, stdout=f, stderr=subprocess.PIPE
                )

                # Wait for completion, capturing stderr from podman/runtime
                _, stderr_data = await process.communicate()
                exit_code = process.returncode

                # Append any stderr (runtime errors, OOM messages) to the log
                # Filter out noise (pip notices, deprecation warnings) to keep
                # the failure report focused on actionable diagnostics.
                if stderr_data and stderr_data.strip():
                    stderr_text = stderr_data.decode(errors="replace").strip()
                    noise_prefixes = (
                        "[notice]",
                        "WARNING: Running pip",
                        "DEPRECATION:",
                    )
                    meaningful = [
                        line
                        for line in stderr_text.splitlines()
                        if not line.strip().startswith(noise_prefixes)
                    ]
                    if meaningful:
                        f.write(f"\n--- Container Runtime Diagnostics ---\n")
                        f.write("\n".join(meaningful) + "\n")
                    logger.info(
                        f"Container stderr for task {task_id}: {stderr_text[:200]}"
                    )

                if exit_code == 0:
                    final_exit_code = 0
                    break  # Success

                # Classify the exit code for the log
                if exit_code == 125:
                    f.write(
                        "Reason: Podman run failed (image or configuration issue)\n"
                    )
                elif exit_code == 126:
                    f.write(
                        "Reason: Entrypoint cannot be invoked (permission denied)\n"
                    )
                elif exit_code == 127:
                    f.write("Reason: Entrypoint command not found\n")
                elif exit_code == 137:
                    f.write(
                        "Reason: OOM killed (SIGKILL) — container exceeded memory limit\n"
                    )
                elif exit_code == 245:
                    f.write(
                        "Reason: Container runtime error (GPU device, cgroup, or namespace failure)\n"
                    )
                elif exit_code > 128:  # type: ignore[operator]
                    signal_num = exit_code - 128  # type: ignore[operator]
                    f.write(f"Reason: Killed by signal {signal_num}\n")

                logger.warning(
                    f"Task {task_id} failed with exit code {exit_code} on attempt {attempts}"
                )
                final_exit_code = exit_code  # type: ignore[assignment]
                attempts += 1

        except Exception as e:
            logger.error(f"Failed to execute podman for task {task_id}: {e}")
            final_exit_code = -1
            attempts += 1

    # Cleanup custom image if it was built
    if dockerfile_path.exists() or should_cleanup_synthetic_dockerfile:
        try:
            await asyncio.create_subprocess_exec("podman", "rmi", image)
        except Exception as e:
            logger.warning(f"Failed to remove custom image {image}: {e}")

    return final_exit_code


async def stop_podman_task(task_id: str):
    """
    Stop a running podman container for a given task.
    """
    container_name = f"sagent-task-{task_id}"
    logger.info(f"Stopping podman container: {container_name}")
    try:
        process = await asyncio.create_subprocess_exec(
            "podman",
            "stop",
            "-t",
            "10",
            container_name,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        stdout, stderr = await process.communicate()
        if process.returncode == 0:
            logger.info(f"Successfully stopped container for task {task_id}")
            return True
        else:
            logger.warning(
                f"Failed to stop container for task {task_id}: {stderr.decode()}"
            )
            return False
    except Exception as e:
        logger.error(f"Error stopping podman task {task_id}: {e}")
        return False


async def pause_container(task_id: str) -> bool:
    """
    Pause a running podman container.
    """
    container_name = f"sagent-task-{task_id}"
    logger.info(f"Pausing podman container: {container_name}")
    try:
        process = await asyncio.create_subprocess_exec(
            "podman",
            "pause",
            container_name,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await process.communicate()
        if process.returncode == 0:
            logger.info(f"Successfully paused container for task {task_id}")
            return True
        else:
            logger.warning(
                f"Failed to pause container for task {task_id}: {stderr.decode()}"
            )
            return False
    except Exception as e:
        logger.error(f"Error pausing podman task {task_id}: {e}")
        return False


async def unpause_container(task_id: str) -> bool:
    """
    Unpause (resume) a paused podman container.
    """
    container_name = f"sagent-task-{task_id}"
    logger.info(f"Unpausing podman container: {container_name}")
    try:
        process = await asyncio.create_subprocess_exec(
            "podman",
            "unpause",
            container_name,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await process.communicate()
        if process.returncode == 0:
            logger.info(f"Successfully unpaused container for task {task_id}")
            return True
        else:
            logger.warning(
                f"Failed to unpause container for task {task_id}: {stderr.decode()}"
            )
            return False
    except Exception as e:
        logger.error(f"Error unpausing podman task {task_id}: {e}")
        return False


async def check_container_health(task_id: str) -> dict:
    """
    Check if a container is running and healthy.

    Returns:
        Dict with 'running' (bool), 'status' (str), and optionally 'pid', 'memory_mb'
    """
    container_name = f"sagent-task-{task_id}"
    result = {"running": False, "status": "unknown", "container_name": container_name}

    try:
        # Get container status
        process = await asyncio.create_subprocess_exec(
            "podman",
            "inspect",
            "--format",
            "{{.State.Running}}|{{.State.Status}}|{{.State.Pid}}",
            container_name,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        stdout, stderr = await process.communicate()

        if process.returncode == 0:
            parts = stdout.decode().strip().split("|")
            result["running"] = parts[0].lower() == "true"
            result["status"] = parts[1] if len(parts) > 1 else "unknown"
            if len(parts) > 2 and parts[2]:
                result["pid"] = int(parts[2])
        else:
            result["status"] = "not_found"

    except Exception as e:
        logger.debug(f"Container health check failed for {task_id}: {e}")
        result["status"] = "error"

    return result


async def list_sage_containers() -> list:
    """
    List all running sagent containers.

    Returns:
        List of dicts with container info: name, task_id, status, created_at
    """
    containers = []

    try:
        process = await asyncio.create_subprocess_exec(
            "podman",
            "ps",
            "--format",
            "{{.Names}}|{{.Status}}|{{.CreatedAt}}",
            "--filter",
            "name=sagent-",
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        stdout, stderr = await process.communicate()

        if process.returncode == 0:
            for line in stdout.decode().strip().split("\n"):
                if not line:
                    continue
                parts = line.split("|")
                if len(parts) >= 2:
                    name = parts[0]
                    # Extract task_id from container name
                    if name.startswith("sagent-task-"):
                        task_id = name.replace("sagent-task-", "")
                    elif name.startswith("sagent-hook-"):
                        task_id = name.replace("sagent-hook-", "").split("-")[0]
                    else:
                        task_id = None

                    containers.append(
                        {
                            "name": name,
                            "task_id": task_id,
                            "status": parts[1],
                            "created_at": parts[2] if len(parts) > 2 else None,
                        }
                    )
    except Exception as e:
        logger.error(f"Failed to list containers: {e}")

    return containers


async def cleanup_old_containers(max_age_hours: float = 24):
    """
    Remove stopped sagent containers older than max_age_hours.

    Returns:
        Number of containers removed
    """
    removed = 0

    try:
        # List all sagent containers (including stopped)
        process = await asyncio.create_subprocess_exec(
            "podman",
            "ps",
            "-a",
            "--format",
            "{{.Names}}|{{.Status}}",
            "--filter",
            "name=sagent-",
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        stdout, stderr = await process.communicate()

        if process.returncode == 0:
            for line in stdout.decode().strip().split("\n"):
                if not line:
                    continue
                parts = line.split("|")
                if len(parts) >= 2:
                    name = parts[0]
                    status = parts[1].lower()

                    # Only remove exited containers
                    if "exited" in status or "stopped" in status:
                        try:
                            rm_process = await asyncio.create_subprocess_exec(
                                "podman",
                                "rm",
                                "-f",
                                name,
                                stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE,
                            )
                            await rm_process.wait()
                            if rm_process.returncode == 0:
                                logger.info(f"Removed old container: {name}")
                                removed += 1
                        except Exception as e:
                            logger.debug(f"Failed to remove container {name}: {e}")

    except Exception as e:
        logger.error(f"Container cleanup failed: {e}")

    return removed


async def is_task_stale(task_id: str, max_hours: float = 24.0) -> bool:
    """
    Check if a task container has been running longer than expected.

    Args:
        task_id: The task ID
        max_hours: Maximum expected runtime in hours

    Returns:
        True if task appears stale
    """
    container_name = f"sagent-task-{task_id}"

    try:
        # Get container start time
        process = await asyncio.create_subprocess_exec(
            "podman",
            "inspect",
            "--format",
            "{{.State.StartedAt}}",
            container_name,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        stdout, stderr = await process.communicate()

        if process.returncode == 0:
            from datetime import datetime, timezone

            started_str = stdout.decode().strip()

            # Parse ISO format timestamp
            if started_str and started_str != "0001-01-01T00:00:00Z":
                # Handle various formats
                try:
                    if "." in started_str:
                        # Has microseconds
                        started_str = started_str.split(".")[0] + "Z"
                    started = datetime.fromisoformat(started_str.replace("Z", "+00:00"))
                    now = datetime.now(timezone.utc)
                    runtime_hours = (now - started).total_seconds() / 3600

                    if runtime_hours > max_hours:
                        logger.warning(
                            f"Task {task_id} is stale: running for {runtime_hours:.1f} hours"
                        )
                        return True
                except ValueError:
                    pass

    except Exception as e:
        logger.debug(f"Stale check failed for {task_id}: {e}")

    return False
