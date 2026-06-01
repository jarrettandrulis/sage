import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sagent.container import run_podman_task


@pytest.fixture
def mock_subprocess():
    with patch("asyncio.create_subprocess_exec") as mock:
        process = AsyncMock()
        process.wait.return_value = 0
        process.communicate.return_value = (b"", b"")
        process.returncode = 0
        mock.return_value = process
        yield mock


@pytest.mark.asyncio
async def test_run_podman_task_basic(mock_subprocess, tmp_path):
    log_file = tmp_path / "task.log"
    resources = {"cpus": 2, "memory": "2g"}
    entrypoint = ["python3", "main.py"]

    exit_code = await run_podman_task(
        "t1", str(tmp_path), str(log_file), resources, entrypoint
    )

    assert exit_code == 0
    mock_subprocess.assert_called()
    args = mock_subprocess.call_args[0]
    assert "podman" in args
    assert "run" in args
    assert f"sagent-task-t1" in args
    assert "sage-base:latest" in args


@pytest.mark.asyncio
async def test_run_podman_task_with_resources(mock_subprocess, tmp_path):
    log_file = tmp_path / "task.log"
    resources = {"cpu_cores": 4, "ram_gb": 8.0}
    entrypoint = ["./run.sh"]

    await run_podman_task("t2", str(tmp_path), str(log_file), resources, entrypoint)

    args = mock_subprocess.call_args[0]
    assert "--cpus" in args
    assert "4" in args
    assert "--memory" in args
    assert "8.0g" in args


@pytest.mark.asyncio
async def test_run_podman_task_custom_dockerfile(mock_subprocess, tmp_path):
    log_file = tmp_path / "task.log"
    (tmp_path / "Dockerfile").write_text("FROM alpine")
    resources = {}
    entrypoint = ["ls"]

    await run_podman_task("t3", str(tmp_path), str(log_file), resources, entrypoint)

    # Should call build first, then run, then rmi
    assert mock_subprocess.call_count == 3

    # Check build call
    build_args = mock_subprocess.call_args_list[0][0]
    assert "build" in build_args
    assert "sage-task-t3:latest" in build_args

    # Check run call
    run_args = mock_subprocess.call_args_list[1][0]
    assert "sage-task-t3:latest" in run_args

    # Check cleanup (rmi)
    rmi_args = mock_subprocess.call_args_list[2][0]
    assert "rmi" in rmi_args
    assert "sage-task-t3:latest" in rmi_args


@pytest.mark.asyncio
async def test_run_podman_task_with_env(mock_subprocess, tmp_path):
    log_file = tmp_path / "task.log"
    env = {"SAGE_TEST_ENV": "value"}
    await run_podman_task("t4", str(tmp_path), str(log_file), {}, ["ls"], env=env)

    args = mock_subprocess.call_args[0]
    assert "--env" in args
    assert "SAGE_TEST_ENV=value" in args


@pytest.mark.asyncio
async def test_run_podman_task_failure(mock_subprocess, tmp_path):
    log_file = tmp_path / "task.log"
    mock_subprocess.return_value.communicate.return_value = (b"", b"some error\n")
    mock_subprocess.return_value.returncode = 1

    exit_code = await run_podman_task("t5", str(tmp_path), str(log_file), {}, ["ls"])
    assert exit_code == 1
