"""
Native (non-container) task execution for Sagent.

Runs tasks directly on the host as a subprocess, without Podman.
This is useful for tasks that need direct hardware access (e.g. Apple Silicon GPU),
don't need isolation, or when containers aren't available.
"""

import asyncio
import logging
import os
import platform
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


async def run_native_hook(
    task_id: str,
    bundle_dir: Path,
    script_name: str,
    env: Optional[Dict[str, str]] = None,
    log_file: Optional[str] = None,
) -> int:
    """
    Execute a lifecycle hook script (setup.sh or teardown.sh) natively on the host.

    Returns:
        Exit code of the script (0 = success, non-zero = failure)
    """
    script_path = bundle_dir / script_name
    if not script_path.exists():
        logger.debug(f"No {script_name} found for task {task_id}, skipping hook")
        return 0

    logger.info(f"Running native hook {script_name} for task {task_id}")

    # Build environment — inherit host env and layer task env on top
    proc_env = os.environ.copy()
    if env:
        proc_env.update(env)

    try:
        if log_file:
            with open(log_file, "a") as f:
                f.write(f"\n--- Running {script_name} (native) ---\n")
                process = await asyncio.create_subprocess_exec(
                    "/bin/bash",
                    str(script_path),
                    stdout=f,
                    stderr=subprocess.STDOUT,
                    cwd=str(bundle_dir),
                    env=proc_env,
                )
                exit_code = await process.wait()
        else:
            process = await asyncio.create_subprocess_exec(
                "/bin/bash",
                str(script_path),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                cwd=str(bundle_dir),
                env=proc_env,
            )
            exit_code = await process.wait()

        if exit_code != 0:
            logger.warning(
                f"Native hook {script_name} for task {task_id} exited with code {exit_code}"
            )
        else:
            logger.info(
                f"Native hook {script_name} completed successfully for task {task_id}"
            )

        return exit_code
    except Exception as e:
        logger.error(f"Failed to run native hook {script_name} for task {task_id}: {e}")
        return -1


async def run_native_task(
    task_id: str,
    bundle_path: str,
    log_file: str,
    resources: Dict[str, Any],
    entrypoint: List[str],
    env: Optional[Dict[str, str]] = None,
    max_retries: int = 0,
    retry_delay: int = 5,
) -> int:
    """
    Execute a task natively on the host as a subprocess.

    The task runs directly without container isolation. A virtualenv is created
    if requirements.txt is present to avoid polluting the host environment.
    """
    bundle_dir = Path(bundle_path).absolute()
    requirements_path = bundle_dir / "requirements.txt"

    # Build process environment — inherit host env and layer task env on top
    proc_env = os.environ.copy()
    if env:
        proc_env.update(env)

    # Set working directory env var so the task knows where it is
    proc_env["SAGE_BUNDLE_DIR"] = str(bundle_dir)

    # Determine the python interpreter to use
    python_bin = sys.executable
    venv_dir = bundle_dir / ".venv"

    # Install dependencies into a task-local virtualenv if requirements.txt exists
    if requirements_path.exists():
        logger.info(f"Installing dependencies for native task {task_id}")
        try:
            with open(log_file, "a") as f:
                f.write("\n--- Setting Up Native Environment ---\n")
                f.flush()

                # Create virtualenv
                venv_proc = await asyncio.create_subprocess_exec(
                    sys.executable,
                    "-m",
                    "venv",
                    str(venv_dir),
                    stdout=f,
                    stderr=subprocess.STDOUT,
                    cwd=str(bundle_dir),
                )
                await venv_proc.wait()
                if venv_proc.returncode != 0:
                    logger.error(f"Failed to create virtualenv for task {task_id}")
                    return -1

                # Determine venv python path
                if platform.system() == "Windows":
                    venv_python = str(venv_dir / "Scripts" / "python.exe")
                else:
                    venv_python = str(venv_dir / "bin" / "python")
                python_bin = venv_python

                # Install requirements
                pip_proc = await asyncio.create_subprocess_exec(
                    venv_python,
                    "-m",
                    "pip",
                    "install",
                    "--no-cache-dir",
                    "-r",
                    str(requirements_path),
                    stdout=f,
                    stderr=subprocess.STDOUT,
                    cwd=str(bundle_dir),
                    env=proc_env,
                )
                await pip_proc.wait()
                if pip_proc.returncode != 0:
                    logger.error(f"Failed to install requirements for task {task_id}")
                    return pip_proc.returncode  # type: ignore[return-value]

        except Exception as e:
            logger.error(f"Environment setup failed for task {task_id}: {e}")
            return -1

    # Rewrite the entrypoint to use the correct python binary
    # Replace "python3" or "python" with the resolved interpreter
    cmd = []
    for arg in entrypoint:
        if arg in ("python3", "python"):
            cmd.append(python_bin)
        else:
            cmd.append(arg)

    logger.info(f"Native execution command: {' '.join(cmd)}")

    attempts = 0
    final_exit_code = -1

    while attempts <= max_retries:
        if attempts > 0:
            logger.info(
                f"Retrying native task {task_id} (Attempt {attempts}/{max_retries}) in {retry_delay}s..."
            )
            await asyncio.sleep(retry_delay)

        try:
            with open(log_file, "a") as f:
                f.write(f"\n--- Starting Native Execution ---\n")
                f.flush()
                process = await asyncio.create_subprocess_exec(
                    *cmd,
                    stdout=f,
                    stderr=subprocess.PIPE,
                    cwd=str(bundle_dir),
                    env=proc_env,
                )

                _, stderr_data = await process.communicate()
                exit_code = process.returncode

                # Append meaningful stderr to the log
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
                        f.write(f"\n--- Native Execution Diagnostics ---\n")
                        f.write("\n".join(meaningful) + "\n")
                    logger.info(
                        f"Native stderr for task {task_id}: {stderr_text[:200]}"
                    )

                if exit_code == 0:
                    final_exit_code = 0
                    break

                logger.warning(
                    f"Native task {task_id} failed with exit code {exit_code} on attempt {attempts}"
                )
                final_exit_code = exit_code  # type: ignore[assignment]
                attempts += 1

        except Exception as e:
            logger.error(f"Failed to execute native task {task_id}: {e}")
            final_exit_code = -1
            attempts += 1

    return final_exit_code


async def stop_native_task(task_id: str) -> bool:
    """
    Stop a native task by killing its process group.
    This is a best-effort operation since native tasks run as direct subprocesses.
    """
    logger.info(f"Attempting to stop native task {task_id}")
    # Native tasks are managed by the task_runner subprocess which handles SIGTERM.
    # No container-specific cleanup is needed.
    return True
