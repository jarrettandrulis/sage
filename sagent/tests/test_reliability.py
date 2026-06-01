import asyncio
import json
import os
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sagent.container import run_podman_task
from sagent.state_manager import StateManager

# --- StateManager Tests ---


@pytest.fixture
def state_dir(tmp_path):
    return tmp_path / "sagent_state"


def test_state_manager_persistence(state_dir):
    sm = StateManager(str(state_dir))

    task = {"task_id": "t1", "job_name": "test"}
    sm.save_task(task)

    # Verify file exists
    assert (state_dir / "tasks" / "t1.json").exists()

    # Verify load
    loaded = sm.load_all_tasks()
    assert loaded["t1"]["job_name"] == "test"

    # Verify remove
    sm.remove_task("t1")
    assert not (state_dir / "tasks" / "t1.json").exists()
    assert not sm.load_all_tasks()


# --- Retry Logic Tests ---


@pytest.mark.asyncio
async def test_retry_success_after_failure(tmp_path):
    """Test that retry logic retries on failure and eventually succeeds."""
    task_id = "retry_test"
    bundle_path = tmp_path

    # Mock create_subprocess_exec to simulate failure then success
    with patch("asyncio.create_subprocess_exec") as mock_exec:

        def _proc(code):
            p = AsyncMock()
            p.wait.return_value = code
            p.communicate.return_value = (b"", b"")
            p.returncode = code
            return p

        # 0. Pull call (always first if image is not sage-base)
        mock_proc_pull = _proc(0)

        # 1. First call (try 0): fail
        mock_proc_fail = _proc(1)

        # 2. Rm call (cleanup before retry) - succeed
        mock_proc_rm = _proc(0)

        # 3. Second call (try 1): succeed
        mock_proc_ok = _proc(0)

        # Side effect sequence: Pull, Run(fail), Rm(ok), Run(ok)
        mock_exec.side_effect = [
            mock_proc_pull,
            mock_proc_fail,
            mock_proc_rm,
            mock_proc_ok,
        ]

        # We rely on real filesystem for Dockerfile check (it won't exist in tmp_path)

        exit_code = await run_podman_task(
            task_id=task_id,
            bundle_path=str(bundle_path),
            log_file=str(tmp_path / "log.txt"),
            resources={"image": "foo"},
            entrypoint=["echo"],
            max_retries=1,
            retry_delay=0,  # fast test
        )

        assert exit_code == 0
        # Should have called: Pull(1) + Run(1) + Rm(1) + Run(1) = 4 calls.
        assert mock_exec.call_count == 4


@pytest.mark.asyncio
async def test_retry_exhaustion(tmp_path):
    """Test that retry logic gives up after max retries."""
    task_id = "exhaust_test"

    with patch("asyncio.create_subprocess_exec") as mock_exec:

        def _proc(code):
            p = AsyncMock()
            p.wait.return_value = code
            p.communicate.return_value = (b"", b"")
            p.returncode = code
            return p

        # Always fail
        mock_proc_fail = _proc(1)

        # Mocking generic subprocess calls (rm, run, etc) to always return the fail proc or clean proc
        # But 'rm' should probably succeed even if run fails, or pass silently
        mock_proc_clean = _proc(0)

        # Sequence: Run(fail), Rm(ok), Run(fail), Rm(ok), ...
        # If max_retries = 2.
        # 0: Run -> Fail
        # 1: Rm -> Ok, Run -> Fail
        # 2: Rm -> Ok, Run -> Fail
        # Stop.

        def side_effect(*args, **kwargs):
            cmd_args = args
            if len(args) == 0:  # handle no args case?
                pass

            # args[0] is program, args[1] is subcommand
            if args[1] == "pull":
                return mock_proc_clean  # Pull succeeds
            if args[1] == "rm":
                return mock_proc_clean
            return mock_proc_fail

        mock_exec.side_effect = side_effect

        exit_code = await run_podman_task(
            task_id=task_id,
            bundle_path=str(tmp_path),
            log_file=str(tmp_path / "log.txt"),
            resources={"image": "foo"},
            entrypoint=["echo"],
            max_retries=2,
            retry_delay=0,
        )

        assert exit_code == 1
        # Should have attempted 3 runs (0, 1, 2)
        # We can count calls to run
        runs = [call for call in mock_exec.mock_calls if call.args[1] == "run"]
        assert len(runs) == 3
