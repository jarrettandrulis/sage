import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sagent.utm import UTMManager


@pytest.fixture
def utm_manager():
    return UTMManager(utmctl_path="/usr/local/bin/utmctl")


@pytest.fixture
def mock_subprocess():
    with patch("asyncio.create_subprocess_exec") as mock:

        def side_effect(*args, **kwargs):
            cmd = args[0]
            process = AsyncMock()
            process.returncode = 0
            process.wait = AsyncMock(return_value=0)

            if "list" in args:
                process.communicate = AsyncMock(
                    return_value=(b"UUID-1  VM-1  running\nUUID-2  VM-2  stopped", b"")
                )
            elif "ip" in args:
                process.communicate = AsyncMock(return_value=(b"192.168.64.10", b""))
            else:
                process.communicate = AsyncMock(return_value=(b"success", b""))

            return process

        mock.side_effect = side_effect
        yield mock


@pytest.mark.asyncio
async def test_run_utm_task_basic(utm_manager, mock_subprocess, tmp_path):
    # Setup
    vm_id = "test-vm-uuid"
    ip = "192.168.64.2"
    user = "sage"
    key_path = "/path/to/key"
    task_id = "task-123"
    task_dir = str(tmp_path / "task")
    log_file = str(tmp_path / "task.log")
    entrypoint = ["python3", "main.py"]

    # Run
    exit_code = await utm_manager.run_utm_task(
        vm_id, ip, user, key_path, task_id, task_dir, log_file, entrypoint
    )

    # Assert
    assert exit_code == 0

    # Should have called mkdir (ssh), scp and ssh (run)
    assert mock_subprocess.call_count >= 3

    # Check mkdir call
    mkdir_call = mock_subprocess.call_args_list[0][0]
    assert "ssh" in mkdir_call
    assert "mkdir -p" in mkdir_call[-1]

    # Check scp call
    scp_call = mock_subprocess.call_args_list[1][0]
    assert "scp" in scp_call

    # Check ssh run call
    ssh_run_call = mock_subprocess.call_args_list[2][0]
    assert "ssh" in ssh_run_call
    assert f"{user}@{ip}" in ssh_run_call
    assert "python3 main.py" in ssh_run_call[-1]


@pytest.mark.asyncio
async def test_run_utm_task_with_env(utm_manager, mock_subprocess, tmp_path):
    # Setup
    vm_id = "test-vm-uuid"
    ip = "192.168.64.2"
    user = "sage"
    key_path = "/path/to/key"
    task_id = "task-456"
    task_dir = str(tmp_path / "task")
    log_file = str(tmp_path / "task.log")
    entrypoint = ["./run.sh"]
    env = {"DEBUG": "true", "API_URL": "http://example.com"}

    # Run
    await utm_manager.run_utm_task(
        vm_id, ip, user, key_path, task_id, task_dir, log_file, entrypoint, env=env
    )

    # Assert
    ssh_run_call = mock_subprocess.call_args_list[2][0]
    remote_cmd = ssh_run_call[-1]
    assert "DEBUG=true" in remote_cmd
    assert "API_URL=http://example.com" in remote_cmd
    assert "./run.sh" in remote_cmd


@pytest.mark.asyncio
async def test_run_utm_task_scp_failure(utm_manager, mock_subprocess, tmp_path):
    # Setup
    log_file = str(tmp_path / "task.log")

    # Mock failure for the second call (SCP)
    mock_subprocess.side_effect = [
        AsyncMock(returncode=0),  # mkdir
        AsyncMock(
            returncode=1, communicate=AsyncMock(return_value=(b"", b"SCP Error"))
        ),  # scp fails
    ]

    # Run
    exit_code = await utm_manager.run_utm_task(
        "vm", "ip", "user", "key", "task", "dir", log_file, ["ls"]
    )

    # Assert
    assert exit_code == 1


@pytest.mark.asyncio
async def test_clone_vm_arguments(utm_manager, mock_subprocess):
    source_id = "base-vm"
    new_name = "clone-vm"

    # Mock list_vms to return the new VM after clone
    with patch.object(UTMManager, "list_vms", new_callable=AsyncMock) as mock_list:
        mock_list.return_value = [
            {"uuid": "new-uuid", "name": new_name, "status": "stopped"}
        ]

        uuid = await utm_manager.clone_vm(source_id, new_name)

        assert uuid == "new-uuid"
        # Check utmctl call arguments
        call_args = mock_subprocess.call_args[0]
        assert "clone" in call_args
        assert source_id in call_args
        assert "--name" in call_args
        assert new_name in call_args
        # Verify --name precedes the new name
        assert call_args[call_args.index("--name") + 1] == new_name


@pytest.mark.asyncio
async def test_list_vms(utm_manager, mock_subprocess):
    vms = await utm_manager.list_vms()
    assert len(vms) == 2
    assert vms[0]["name"] == "VM-1"
    assert vms[0]["status"] == "running"
    assert vms[1]["uuid"] == "UUID-2"


@pytest.mark.asyncio
async def test_start_stop_delete_vm(utm_manager, mock_subprocess):
    # Test start
    await utm_manager.start_vm("vm-id")
    assert "start" in mock_subprocess.call_args[0]

    # Test stop
    await utm_manager.stop_vm("vm-id", force=True)
    stop_args = mock_subprocess.call_args[0]
    assert "stop" in stop_args
    assert "--kill" in stop_args

    # Test delete
    await utm_manager.delete_vm("vm-id")
    assert "delete" in mock_subprocess.call_args[0]


@pytest.mark.asyncio
async def test_get_ip_address(utm_manager, mock_subprocess):
    ip = await utm_manager.get_ip_address("vm-id")
    assert ip == "192.168.64.10"
    assert "ip" in mock_subprocess.call_args[0]
