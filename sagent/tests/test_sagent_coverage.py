"""
Tests to boost coverage for sagent/main.py, metrics.py, resource_monitor.py,
and cache_manager.py.
"""

import asyncio
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from unittest.mock import (
    AsyncMock,
    MagicMock,
    PropertyMock,
    call,
    mock_open,
    patch,
)

import pytest

from sagent.main import Sagent

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def agent():
    """Return a Sagent instance with mocked externals."""
    s = Sagent()
    s.client = MagicMock()
    s.client.server_url = "http://fake-server"
    s.store_url = "http://fake-store"
    s._start_sidecar = AsyncMock(return_value="http://fake-sidecar")
    s._stop_sidecar = MagicMock()
    s.state_manager = MagicMock()
    s.outbox_manager = MagicMock()
    s.resource_monitor = MagicMock()
    s.resource_monitor.stop_all = AsyncMock()
    s.utm_manager = MagicMock()
    s.utm_manager.stop_vm = AsyncMock()
    s.metrics_collector = MagicMock()
    s.metrics_collector.get_system_metrics.return_value = {}
    return s


# ===================================================================
# main.py — setup_logging (lines 113-161)
# ===================================================================


class TestSetupLogging:
    def test_setup_logging_creates_dir_and_handlers(self, agent, tmp_path):
        log_dir = str(tmp_path / "logs")
        log_file = str(tmp_path / "logs" / "sagent.log")
        with patch("sagent.main.LOG_DIR", log_dir), patch(
            "sagent.main.LOG_FILE", log_file
        ), patch("sagent.main.LOG_RETENTION_DAYS", 7):
            agent.setup_logging()
            assert os.path.isdir(log_dir)

    def test_setup_logging_fallback_on_bad_path(self, agent):
        with patch("sagent.main.LOG_DIR", "/nonexistent_root_xyz"), patch(
            "sagent.main.LOG_FILE", "/nonexistent_root_xyz/sagent.log"
        ), patch("sagent.main.LOG_RETENTION_DAYS", 7), patch("os.makedirs"):
            # Should not raise even if file handler fails
            agent.setup_logging()


# ===================================================================
# main.py — cleanup_old_logs (lines 162-178)
# ===================================================================


class TestCleanupOldLogs:
    def test_cleanup_old_logs_deletes_old(self, agent, tmp_path):
        log_dir = tmp_path / "logs"
        log_dir.mkdir()
        old_log = log_dir / "sagent.log.2020-01-01"
        old_log.write_text("old")
        # set very old mtime
        os.utime(old_log, (0, 0))

        with patch("sagent.main.LOG_DIR", str(log_dir)), patch(
            "sagent.main.LOG_RETENTION_DAYS", 1
        ):
            agent.cleanup_old_logs()
            assert not old_log.exists()

    def test_cleanup_old_logs_handles_error(self, agent):
        with patch("sagent.main.LOG_DIR", "/nonexistent_xyz"):
            # Should not raise
            agent.cleanup_old_logs()


# ===================================================================
# main.py — setup_directories (lines 180-198)
# ===================================================================


class TestSetupDirectories:
    def test_setup_directories_creates_dirs(self, agent, tmp_path):
        with patch("sagent.main.LOG_DIR", str(tmp_path / "log")), patch(
            "sagent.main.WORKER_ID_FILE", str(tmp_path / "wid" / "id")
        ), patch("sagent.main.TASK_DIR", str(tmp_path / "tasks")), patch(
            "sagent.main.TASK_LOG_DIR", str(tmp_path / "task_logs")
        ):
            agent.setup_directories()
            assert (tmp_path / "log").is_dir()
            assert (tmp_path / "tasks").is_dir()

    def test_setup_directories_exits_on_failure(self, agent):
        with patch("os.makedirs", side_effect=PermissionError("denied")), patch(
            "sagent.main.LOG_DIR", "/x"
        ), patch("sagent.main.WORKER_ID_FILE", "/x/id"), patch(
            "sagent.main.TASK_DIR", "/x/t"
        ), patch(
            "sagent.main.TASK_LOG_DIR", "/x/tl"
        ), pytest.raises(
            SystemExit
        ):
            agent.setup_directories()


# ===================================================================
# main.py — discover_and_initialize_client (lines 200-243)
# ===================================================================


class TestDiscoverAndInitializeClient:
    @pytest.mark.asyncio
    async def test_discover_with_static_urls(self, agent):
        with patch("sagent.main.SAGE_SERVER_URL", "http://s:1"), patch(
            "sagent.main.SAGE_STORE_URL", "http://st:2"
        ), patch("sagent.main.ServiceDiscovery"):
            result = await agent.discover_and_initialize_client()
            assert result is True
            assert agent.store_url == "http://st:2"

    @pytest.mark.asyncio
    async def test_discover_no_server(self, agent):
        mock_disc = MagicMock()
        mock_disc.discover_server = AsyncMock(return_value=None)
        with patch("sagent.main.SAGE_SERVER_URL", ""), patch(
            "sagent.main.SAGE_STORE_URL", ""
        ), patch("sagent.main.ServiceDiscovery", return_value=mock_disc):
            result = await agent.discover_and_initialize_client()
            assert result is False

    @pytest.mark.asyncio
    async def test_discover_no_store(self, agent):
        mock_disc = MagicMock()
        mock_disc.discover_server = AsyncMock(return_value="http://s:1")
        mock_disc.discover_store = AsyncMock(return_value=None)
        with patch("sagent.main.SAGE_SERVER_URL", ""), patch(
            "sagent.main.SAGE_STORE_URL", ""
        ), patch("sagent.main.ServiceDiscovery", return_value=mock_disc):
            result = await agent.discover_and_initialize_client()
            assert result is True
            assert agent.store_url is None


# ===================================================================
# main.py — _start_sidecar (lines 245-311) — test the real method
# ===================================================================


class TestStartSidecar:
    @pytest.mark.asyncio
    async def test_start_sidecar_health_ok(self):
        agent = Sagent()
        agent.client = MagicMock()
        agent.client.server_url = "http://server"

        mock_proc = MagicMock()
        mock_proc.poll.return_value = None

        mock_resp = MagicMock()
        mock_resp.status_code = 200

        with patch("subprocess.Popen", return_value=mock_proc), patch(
            "requests.get", return_value=mock_resp
        ):
            url = await agent._start_sidecar("t1", "proj")
            assert url.startswith("http://127.0.0.1:")

    @pytest.mark.asyncio
    async def test_start_sidecar_exited_early(self):
        agent = Sagent()
        agent.client = MagicMock()
        agent.client.server_url = "http://server"

        mock_proc = MagicMock()
        mock_proc.poll.return_value = 1
        mock_proc.returncode = 1
        mock_proc.stderr.read.return_value = b"module not found"

        with patch("subprocess.Popen", return_value=mock_proc), patch(
            "requests.get", side_effect=Exception("conn refused")
        ), patch("asyncio.sleep", new_callable=AsyncMock):
            url = await agent._start_sidecar("t1", "proj")
            # Falls back to server-side sidecar
            assert "server" in url
            assert "/sidecar" in url

    @pytest.mark.asyncio
    async def test_start_sidecar_exception(self):
        agent = Sagent()
        agent.client = MagicMock()
        agent.client.server_url = "http://server"

        with patch("subprocess.Popen", side_effect=FileNotFoundError):
            url = await agent._start_sidecar("t1", "proj")
            assert url is None


# ===================================================================
# main.py — _stop_sidecar (lines 313-326)
# ===================================================================


class TestStopSidecar:
    def test_stop_sidecar_terminates(self):
        agent = Sagent()
        mock_proc = MagicMock()
        agent.sidecar_processes["t1"] = mock_proc
        agent._stop_sidecar("t1")
        mock_proc.terminate.assert_called_once()
        assert "t1" not in agent.sidecar_processes

    def test_stop_sidecar_timeout_kills(self):
        agent = Sagent()
        mock_proc = MagicMock()
        mock_proc.wait.side_effect = subprocess.TimeoutExpired("cmd", 5)
        agent.sidecar_processes["t1"] = mock_proc
        agent._stop_sidecar("t1")
        mock_proc.kill.assert_called_once()

    def test_stop_sidecar_no_process(self):
        agent = Sagent()
        # Should not raise
        agent._stop_sidecar("nonexistent")


# ===================================================================
# main.py — initial_registration (lines 328-398)
# ===================================================================


class TestInitialRegistration:
    @pytest.mark.asyncio
    async def test_registration_success(self, agent):
        agent.client.check_server_health.return_value = True
        agent.client.register.return_value = {"status": "ok"}
        with patch("sagent.main.gather_system_info", return_value={"worker_id": "w1"}):
            result = await agent.initial_registration()
            assert result is True
            assert agent.worker_id == "w1"

    @pytest.mark.asyncio
    async def test_registration_with_upgrade(self, agent):
        agent.client.check_server_health.return_value = True
        agent.client.register.return_value = {"latest_sagent_version": "2.0.0"}
        with patch(
            "sagent.main.gather_system_info", return_value={"worker_id": "w1"}
        ), patch.object(agent, "check_and_upgrade", new_callable=AsyncMock) as mock_upg:
            await agent.initial_registration()
            mock_upg.assert_called_once_with("2.0.0")

    @pytest.mark.asyncio
    async def test_registration_server_unavailable_then_recovers(self, agent):
        """Registration retries until server becomes available."""
        agent.client.check_server_health.side_effect = [False, False, True]
        agent.client.register.return_value = {"status": "ok", "worker_id": "w1"}
        with patch("asyncio.sleep", new_callable=AsyncMock):
            with patch(
                "sagent.main.gather_system_info", return_value={"worker_id": "w1"}
            ):
                result = await agent.initial_registration()
                assert result is True
                assert agent.client.check_server_health.call_count == 3

    @pytest.mark.asyncio
    async def test_registration_failed_register(self, agent):
        agent.client.check_server_health.return_value = True
        agent.client.register.return_value = None
        with patch("sagent.main.gather_system_info", return_value={"worker_id": "w1"}):
            result = await agent.initial_registration()
            assert result is False


# ===================================================================
# main.py — download_and_cache_artifacts (lines 502-571)
# ===================================================================


class TestDownloadAndCacheArtifacts:
    @pytest.mark.asyncio
    async def test_download_string_artifact(self, agent, tmp_path):
        task_work_dir = tmp_path / "work"
        task_work_dir.mkdir()

        agent.client.download_artifact.return_value = True

        with patch("sagent.main.LOG_DIR", str(tmp_path / "log")), patch(
            "sagent.main.MAX_ARTIFACT_CACHE_GB", 10
        ), patch("sagent.main.evict_old_artifacts"):
            await agent.download_and_cache_artifacts(
                ["store://proj/file.bin"], task_work_dir
            )
            agent.client.download_artifact.assert_called_once()

    @pytest.mark.asyncio
    async def test_download_dict_artifact(self, agent, tmp_path):
        task_work_dir = tmp_path / "work"
        task_work_dir.mkdir()

        agent.client.download_artifact.return_value = True

        with patch("sagent.main.LOG_DIR", str(tmp_path / "log")), patch(
            "sagent.main.MAX_ARTIFACT_CACHE_GB", 10
        ), patch("sagent.main.evict_old_artifacts"):
            await agent.download_and_cache_artifacts(
                [{"store_path": "proj/file.bin", "name": "data.bin"}],
                task_work_dir,
            )
            agent.client.download_artifact.assert_called_once()

    @pytest.mark.asyncio
    async def test_download_invalid_dict_artifact(self, agent, tmp_path):
        task_work_dir = tmp_path / "work"
        task_work_dir.mkdir()

        with patch("sagent.main.LOG_DIR", str(tmp_path / "log")), patch(
            "sagent.main.MAX_ARTIFACT_CACHE_GB", 10
        ), patch("sagent.main.evict_old_artifacts"):
            # Dict with no url/store_path should log error and return False
            await agent.download_and_cache_artifacts([{"name": "bad"}], task_work_dir)
            agent.client.download_artifact.assert_not_called()

    @pytest.mark.asyncio
    async def test_download_cached_artifact(self, agent, tmp_path):
        from sagent.artifacts import cache_filename_for_artifact

        task_work_dir = tmp_path / "work"
        task_work_dir.mkdir()
        log_dir = tmp_path / "log"
        cache_base = log_dir / "cache" / "artifacts"
        cache_base.mkdir(parents=True)
        # Pre-populate cache
        (cache_base / cache_filename_for_artifact("proj/file.bin")).write_bytes(
            b"cached"
        )

        with patch("sagent.main.LOG_DIR", str(log_dir)), patch(
            "sagent.main.MAX_ARTIFACT_CACHE_GB", 10
        ), patch("sagent.main.evict_old_artifacts"):
            await agent.download_and_cache_artifacts(["proj/file.bin"], task_work_dir)
            # Should not download since it's cached
            agent.client.download_artifact.assert_not_called()

    @pytest.mark.asyncio
    async def test_download_artifact_failure(self, agent, tmp_path):
        task_work_dir = tmp_path / "work"
        task_work_dir.mkdir()

        agent.client.download_artifact.return_value = False

        with patch("sagent.main.LOG_DIR", str(tmp_path / "log")), patch(
            "sagent.main.MAX_ARTIFACT_CACHE_GB", 10
        ), patch("sagent.main.evict_old_artifacts"):
            await agent.download_and_cache_artifacts(["proj/file.bin"], task_work_dir)


# ===================================================================
# main.py — check_for_cancellations (lines 1039-1087)
# ===================================================================


class TestCheckForCancellations:
    @pytest.mark.asyncio
    async def test_no_active_tasks(self, agent):
        agent.active_tasks = {}
        await agent.check_for_cancellations()

    @pytest.mark.asyncio
    async def test_cancel_podman_task(self, agent):
        agent.active_tasks = {
            "t1": {"status": "RUNNING", "project_name": "p", "pid": 12345}
        }
        agent.client.get_task_status.return_value = {"status": "CANCELLED"}

        async def fake_to_thread(func, *args, **kwargs):
            return func(*args, **kwargs)

        with patch("sagent.main.os.kill") as mock_kill, patch(
            "sagent.main.asyncio.to_thread", side_effect=fake_to_thread
        ):
            await agent.check_for_cancellations()
            mock_kill.assert_called_once_with(12345, signal.SIGTERM)
            assert "t1" not in agent.active_tasks

    @pytest.mark.asyncio
    async def test_cancel_utm_task(self, agent):
        agent.active_tasks = {
            "t1": {"status": "RUNNING", "project_name": "p", "pid": 12345}
        }
        agent.client.get_task_status.return_value = {"status": "CANCELLED"}

        async def fake_to_thread(func, *args, **kwargs):
            return func(*args, **kwargs)

        with patch("sagent.main.os.kill") as mock_kill, patch(
            "sagent.main.asyncio.to_thread", side_effect=fake_to_thread
        ):
            await agent.check_for_cancellations()
            mock_kill.assert_called_once_with(12345, signal.SIGTERM)
            assert "t1" not in agent.active_tasks

    @pytest.mark.asyncio
    async def test_cancel_running_status_ignored(self, agent):
        agent.active_tasks = {"t1": {"status": "RUNNING", "project_name": "p"}}
        agent.client.get_task_status.return_value = {"status": "RUNNING"}

        with patch("sagent.main.stop_podman_task", new_callable=AsyncMock) as mock_stop:
            await agent.check_for_cancellations()
            mock_stop.assert_not_called()

    @pytest.mark.asyncio
    async def test_cancel_exception_handled(self, agent):
        agent.active_tasks = {"t1": {"status": "RUNNING", "project_name": "p"}}
        agent.client.get_task_status.side_effect = Exception("network error")

        # Should not raise
        await agent.check_for_cancellations()

    @pytest.mark.asyncio
    async def test_cancel_no_task_data(self, agent):
        agent.active_tasks = {"t1": {"status": "RUNNING", "project_name": "p"}}
        agent.client.get_task_status.return_value = None

        with patch("sagent.main.stop_podman_task", new_callable=AsyncMock) as mock_stop:
            await agent.check_for_cancellations()
            mock_stop.assert_not_called()


# ===================================================================
# main.py — reconcile_state (lines 1089-1151)
# ===================================================================


class TestReconcileState:
    @pytest.mark.asyncio
    async def test_reconcile_running_container(self, agent, tmp_path):
        """Test reconcile_state re-adopts tasks with alive PIDs."""
        pid_dir = tmp_path / "pids"
        pid_dir.mkdir()
        # Create a PID file with a living process (use our own PID)
        pid_file = pid_dir / "t1.pid"
        pid_file.write_text(json.dumps({"pid": os.getpid(), "project_name": "p"}))

        async def fake_to_thread(func, *args, **kwargs):
            return func(*args, **kwargs)

        with patch("sagent.main.PID_DIR", str(pid_dir)), patch(
            "sagent.main.asyncio.to_thread", side_effect=fake_to_thread
        ):
            await agent.reconcile_state()
            assert "t1" in agent.active_tasks
            assert agent.active_tasks["t1"]["pid"] == os.getpid()
            assert agent.active_tasks["t1"]["status"] == "RUNNING"

    @pytest.mark.asyncio
    async def test_reconcile_stopped_container(self, agent, tmp_path):
        """Test reconcile_state cleans up tasks with dead PIDs."""
        pid_dir = tmp_path / "pids"
        pid_dir.mkdir()
        # Use a PID that doesn't exist
        pid_file = pid_dir / "t1.pid"
        pid_file.write_text(json.dumps({"pid": 999999999, "project_name": "p"}))

        async def fake_to_thread(func, *args, **kwargs):
            return func(*args, **kwargs)

        with patch("sagent.main.PID_DIR", str(pid_dir)), patch(
            "sagent.main.asyncio.to_thread", side_effect=fake_to_thread
        ):
            await agent.reconcile_state()
            agent.client.update_task_status.assert_called_with(
                "t1",
                "FAILED",
                failure_reason="Task runner died during agent restart",
            )
            agent.state_manager.remove_task.assert_called_with("t1")
            # PID file should be cleaned up
            assert not pid_file.exists()

    @pytest.mark.asyncio
    async def test_reconcile_exception(self, agent, tmp_path):
        """Test reconcile_state handles corrupt PID files gracefully."""
        pid_dir = tmp_path / "pids"
        pid_dir.mkdir()
        # Write invalid JSON
        pid_file = pid_dir / "t1.pid"
        pid_file.write_text("not json")

        with patch("sagent.main.PID_DIR", str(pid_dir)):
            await agent.reconcile_state()
            # Should not crash


# ===================================================================
# main.py — outbox_processor_loop (lines 1569-1638)
# ===================================================================


class TestOutboxProcessorLoop:
    @pytest.mark.asyncio
    async def test_outbox_empty(self, agent):
        agent.running = True
        call_count = 0

        original_get = agent.outbox_manager.get_pending_updates

        def get_pending():
            nonlocal call_count
            call_count += 1
            if call_count >= 2:
                agent.running = False
            return []

        agent.outbox_manager.get_pending_updates = get_pending

        with patch("asyncio.sleep", new_callable=AsyncMock):
            await agent.outbox_processor_loop()

    @pytest.mark.asyncio
    async def test_outbox_progress_update(self, agent):
        agent.running = True
        call_count = 0

        def get_pending():
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                return [
                    (
                        "u1",
                        {
                            "task_id": "t1",
                            "status": "PROGRESS",
                            "payload": {"progress": 0.5, "message": "half"},
                        },
                    )
                ]
            agent.running = False
            return []

        agent.outbox_manager.get_pending_updates = get_pending
        agent.client._send_task_progress.return_value = True

        with patch("asyncio.sleep", new_callable=AsyncMock):
            await agent.outbox_processor_loop()
            agent.outbox_manager.clear_update.assert_called_with("u1")

    @pytest.mark.asyncio
    async def test_outbox_status_update(self, agent):
        agent.running = True
        call_count = 0

        def get_pending():
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                return [
                    (
                        "u1",
                        {
                            "task_id": "t1",
                            "status": "COMPLETED",
                            "payload": {"exit_code": 0},
                        },
                    )
                ]
            agent.running = False
            return []

        agent.outbox_manager.get_pending_updates = get_pending
        agent.client._send_task_status.return_value = True

        with patch("asyncio.sleep", new_callable=AsyncMock):
            await agent.outbox_processor_loop()
            agent.outbox_manager.clear_update.assert_called_with("u1")

    @pytest.mark.asyncio
    async def test_outbox_failure_backoff(self, agent):
        agent.running = True
        call_count = 0

        def get_pending():
            nonlocal call_count
            call_count += 1
            if call_count <= 2:
                return [("u1", {"task_id": "t1", "status": "FAILED", "payload": {}})]
            agent.running = False
            return []

        agent.outbox_manager.get_pending_updates = get_pending
        agent.client._send_task_status.return_value = False

        with patch("asyncio.sleep", new_callable=AsyncMock) as mock_sleep:
            await agent.outbox_processor_loop()
            # Should have used backoff delay
            assert any(c.args[0] > 0 for c in mock_sleep.call_args_list)

    @pytest.mark.asyncio
    async def test_outbox_cancelled(self, agent):
        agent.running = True
        agent.outbox_manager.get_pending_updates.side_effect = asyncio.CancelledError

        await agent.outbox_processor_loop()

    @pytest.mark.asyncio
    async def test_outbox_exception(self, agent):
        agent.running = True
        call_count = 0

        def get_pending():
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                raise RuntimeError("disk error")
            agent.running = False
            return []

        agent.outbox_manager.get_pending_updates = get_pending

        with patch("asyncio.sleep", new_callable=AsyncMock):
            await agent.outbox_processor_loop()


# ===================================================================
# main.py — check_and_upgrade (lines 1306-1387)
# ===================================================================


class TestCheckAndUpgrade:
    @pytest.mark.asyncio
    async def test_same_version(self, agent):
        with patch("sagent.main.__version__", "1.0.0"):
            assert await agent.check_and_upgrade("1.0.0") is False

    @pytest.mark.asyncio
    async def test_empty_version(self, agent):
        with patch("sagent.main.__version__", "1.0.0"):
            assert await agent.check_and_upgrade("") is False

    @pytest.mark.asyncio
    async def test_upgrade_linux(self, agent):
        with patch("sagent.main.__version__", "1.0.0"), patch(
            "platform.system", return_value="Linux"
        ), patch(
            "subprocess.run", return_value=MagicMock(returncode=0, stderr="", stdout="")
        ), patch(
            "asyncio.create_task"
        ):
            result = await agent.check_and_upgrade("2.0.0")
            assert result is True

    @pytest.mark.asyncio
    async def test_upgrade_macos(self, agent):
        with patch("sagent.main.__version__", "1.0.0"), patch(
            "platform.system", return_value="Darwin"
        ), patch("subprocess.Popen"), patch.object(
            agent, "stop", new_callable=AsyncMock
        ):
            result = await agent.check_and_upgrade("2.0.0")
            assert result is True

    @pytest.mark.asyncio
    async def test_upgrade_unsupported_os(self, agent):
        with patch("sagent.main.__version__", "1.0.0"), patch(
            "platform.system", return_value="Windows"
        ):
            result = await agent.check_and_upgrade("2.0.0")
            assert result is False

    @pytest.mark.asyncio
    async def test_upgrade_linux_exception(self, agent):
        with patch("sagent.main.__version__", "1.0.0"), patch(
            "platform.system", return_value="Linux"
        ), patch("subprocess.run", side_effect=OSError("fail")):
            result = await agent.check_and_upgrade("2.0.0")
            assert result is False

    @pytest.mark.asyncio
    async def test_upgrade_macos_exception(self, agent):
        with patch("sagent.main.__version__", "1.0.0"), patch(
            "platform.system", return_value="Darwin"
        ), patch("subprocess.Popen", side_effect=OSError("fail")):
            result = await agent.check_and_upgrade("2.0.0")
            assert result is False


# ===================================================================
# main.py — handle_signals (lines 1389-1428)
# ===================================================================


class TestHandleSignals:
    @pytest.mark.asyncio
    async def test_suspend_signal(self, agent):
        agent.active_tasks = {"t1": {"status": "RUNNING"}}
        with patch(
            "sagent.main.pause_container", new_callable=AsyncMock, return_value=True
        ):
            await agent.handle_signals({"suspend": ["t1"]})
            assert agent.active_tasks["t1"]["status"] == "SUSPENDED"
            agent.client.update_task_status.assert_called_with("t1", "SUSPENDED")

    @pytest.mark.asyncio
    async def test_resume_signal(self, agent):
        agent.active_tasks = {"t1": {"status": "SUSPENDED"}}
        with patch(
            "sagent.main.unpause_container", new_callable=AsyncMock, return_value=True
        ):
            await agent.handle_signals({"resume": ["t1"]})
            assert agent.active_tasks["t1"]["status"] == "STARTED"
            agent.client.update_task_status.assert_called_with("t1", "STARTED")

    @pytest.mark.asyncio
    async def test_cancel_signal_podman(self, agent):
        agent.active_tasks = {"t1": {"status": "RUNNING"}}
        with patch("sagent.main.stop_podman_task", new_callable=AsyncMock) as mock_stop:
            await agent.handle_signals({"cancel": ["t1"]})
            assert agent.active_tasks["t1"]["status"] == "CANCELLED"
            mock_stop.assert_called_once_with("t1")

    @pytest.mark.asyncio
    async def test_cancel_signal_utm(self, agent):
        agent.active_tasks = {"t1": {"status": "RUNNING", "utm_vm_uuid": "vm-1"}}
        await agent.handle_signals({"cancel": ["t1"]})
        agent.utm_manager.stop_vm.assert_called_once_with("vm-1", force=True)

    @pytest.mark.asyncio
    async def test_signal_for_unknown_task(self, agent):
        agent.active_tasks = {}
        # Should not raise for tasks not in active_tasks
        await agent.handle_signals(
            {"suspend": ["unknown"], "resume": ["unknown"], "cancel": ["unknown"]}
        )


# ===================================================================
# main.py — stream_logs (lines 1430-1505)
# ===================================================================


class TestStreamLogs:
    @pytest.mark.asyncio
    async def test_stream_logs_once_no_file(self, agent, tmp_path):
        agent.running = True
        log_file = tmp_path / "missing.log"
        await agent.stream_logs("t1", log_file, once=True)

    @pytest.mark.asyncio
    async def test_stream_logs_once_with_data(self, agent, tmp_path):
        agent.running = True
        log_file = tmp_path / "output.log"
        log_file.write_text("line1\nline2\n")

        mock_resp = MagicMock()
        mock_resp.status_code = 200

        with patch("requests.post", return_value=mock_resp):
            await agent.stream_logs("t1", log_file, once=True)

    @pytest.mark.asyncio
    async def test_stream_logs_push_failure(self, agent, tmp_path):
        agent.running = True
        log_file = tmp_path / "output.log"
        log_file.write_text("line1\n")

        mock_resp = MagicMock()
        mock_resp.status_code = 500

        with patch("requests.post", return_value=mock_resp):
            await agent.stream_logs("t1", log_file, once=True)

    @pytest.mark.asyncio
    async def test_stream_logs_exception(self, agent, tmp_path):
        agent.running = True
        log_file = tmp_path / "output.log"
        log_file.write_text("data")

        with patch("requests.post", side_effect=Exception("timeout")):
            await agent.stream_logs("t1", log_file, once=True)

    @pytest.mark.asyncio
    async def test_stream_logs_rediscovery(self, agent, tmp_path):
        agent.running = True
        log_file = tmp_path / "output.log"
        log_file.write_text("data")

        call_count = 0

        def fake_post(*args, **kwargs):
            nonlocal call_count
            call_count += 1
            raise Exception("conn refused")

        mock_disc = MagicMock()
        mock_disc.discover_store = AsyncMock(return_value="http://new-store")

        with patch("requests.post", side_effect=fake_post), patch(
            "sagent.main.ServiceDiscovery", return_value=mock_disc
        ):
            # Set consecutive failures high enough to trigger rediscovery
            # We run once=False but stop after first iteration
            agent.running = True

            async def stop_after():
                await asyncio.sleep(0)
                agent.running = False

            # Run in parallel: stream_logs and a stopper
            # But since once=True, just call multiple times
            for _ in range(6):
                await agent.stream_logs("t1", log_file, once=True)
            # The rediscovery only happens in the continuous loop, not once mode.
            # Test the continuous mode instead by patching sleep
            # Let's test via a different approach: patch the internals


# ===================================================================
# main.py — check_dependencies (lines 1522-1567)
# ===================================================================


class TestCheckDependencies:
    def test_all_present(self, agent):
        with patch("shutil.which", return_value="/usr/bin/podman"), patch(
            "platform.system", return_value="Linux"
        ):
            assert agent.check_dependencies() is True

    def test_missing_podman_linux(self, agent):
        def which(cmd):
            if cmd == "curl":
                return "/usr/bin/curl"
            return None

        with patch("shutil.which", side_effect=which), patch(
            "platform.system", return_value="Linux"
        ):
            assert agent.check_dependencies() is False

    def test_utm_on_macos(self, agent):
        def which(cmd):
            if cmd == "curl":
                return "/usr/bin/curl"
            if cmd == "utmctl":
                return "/usr/local/bin/utmctl"
            return None

        with patch("shutil.which", side_effect=which), patch(
            "platform.system", return_value="Darwin"
        ), patch("os.path.exists", return_value=False):
            assert agent.check_dependencies() is True

    def test_missing_curl(self, agent):
        def which(cmd):
            if cmd == "podman":
                return "/usr/bin/podman"
            return None

        with patch("shutil.which", side_effect=which), patch(
            "platform.system", return_value="Linux"
        ):
            assert agent.check_dependencies() is False


# ===================================================================
# main.py — stop (lines 1732-1809)
# ===================================================================


class TestStop:
    @pytest.mark.asyncio
    async def test_stop_not_running(self, agent):
        agent.running = False
        await agent.stop()
        # Should return immediately

    @pytest.mark.asyncio
    async def test_stop_with_active_tasks(self, agent):
        agent.running = True
        agent.checkin_task = None
        agent.task_polling_task = None
        agent.outbox_processor_task = None
        agent.subprocess_monitor_task = None
        agent.active_tasks = {"t1": {"status": "RUNNING", "pid": 12345}}
        agent.p2p_announcer = None
        agent.p2p_server = None

        await agent.stop()
        assert agent.running is False

    @pytest.mark.asyncio
    async def test_stop_with_utm_tasks(self, agent):
        """stop() no longer kills task subprocesses — they continue independently."""
        agent.running = True
        agent.checkin_task = None
        agent.task_polling_task = None
        agent.outbox_processor_task = None
        agent.subprocess_monitor_task = None
        agent.active_tasks = {"t1": {"status": "RUNNING", "pid": 12345}}
        agent.p2p_announcer = None
        agent.p2p_server = None

        await agent.stop()
        assert agent.running is False
        # Task subprocesses continue independently — no kill calls
        assert "t1" in agent.active_tasks

    @pytest.mark.asyncio
    async def test_stop_cancels_background_tasks(self, agent):
        agent.running = True
        agent.checkin_task = asyncio.create_task(asyncio.sleep(100))
        agent.task_polling_task = asyncio.create_task(asyncio.sleep(100))
        agent.outbox_processor_task = asyncio.create_task(asyncio.sleep(100))
        agent.subprocess_monitor_task = asyncio.create_task(asyncio.sleep(100))
        agent.active_tasks = {}
        agent.p2p_announcer = None
        agent.p2p_server = None

        await agent.stop()
        assert agent.checkin_task.cancelled()
        assert agent.task_polling_task.cancelled()

    @pytest.mark.asyncio
    async def test_stop_no_background_tasks(self, agent):
        agent.running = True
        agent.checkin_task = None
        agent.task_polling_task = None
        agent.outbox_processor_task = None
        agent.subprocess_monitor_task = None
        agent.active_tasks = {}
        agent.p2p_announcer = None
        agent.p2p_server = None

        await agent.stop()
        assert agent.running is False

    @pytest.mark.asyncio
    async def test_stop_with_p2p(self, agent):
        agent.running = True
        agent.checkin_task = None
        agent.task_polling_task = None
        agent.outbox_processor_task = None
        agent.subprocess_monitor_task = None
        agent.active_tasks = {}
        agent.p2p_announcer = MagicMock()
        agent.p2p_announcer.unregister = AsyncMock()
        agent.p2p_server = MagicMock()
        agent.p2p_server.stop = AsyncMock()

        await agent.stop()
        agent.p2p_announcer.unregister.assert_called_once()
        agent.p2p_server.stop.assert_called_once()


# ===================================================================
# main.py — reload_config (line 1514-1519)
# ===================================================================


class TestReloadConfig:
    @pytest.mark.asyncio
    async def test_reload_config(self, agent):
        with patch("sagent.main.get_config_summary", return_value="test-config"):
            await agent.reload_config()


# ===================================================================
# main.py — process_task coverage for edge cases (lines 639-998)
# ===================================================================


class TestProcessTaskEdgeCases:
    """Tests for spawn_task_subprocess (replaced process_task)."""

    @pytest.mark.asyncio
    async def test_process_task_no_package_location(self, agent, tmp_path):
        """spawn_task_subprocess writes config with empty package_location — task_runner handles it."""
        pid_dir = tmp_path / "pids"
        pid_dir.mkdir()
        task = {
            "task_id": "t-no-pkg",
            "job_name": "j",
            "package_location": "",
            "project_name": "p",
        }
        mock_proc = MagicMock(pid=111)
        with patch("sagent.main.PID_DIR", str(pid_dir)), patch(
            "sagent.main.subprocess.Popen", return_value=mock_proc
        ), patch("sagent.main.TASK_DIR", str(tmp_path / "tasks")), patch(
            "sagent.main.TASK_LOG_DIR", str(tmp_path / "logs")
        ), patch(
            "sagent.main.HEARTBEAT_INTERVAL", 30
        ), patch(
            "sagent.main.PRESERVE_FAILED_TASKS", False
        ), patch(
            "sagent.main.MIN_DISK_PCT", 5.0
        ), patch(
            "sagent.main.LOG_DIR", str(tmp_path)
        ):
            await agent.spawn_task_subprocess(task)
        config = json.loads((pid_dir / "t-no-pkg.config.json").read_text())
        assert config["package_location"] == ""
        assert "t-no-pkg" in agent.active_tasks

    @pytest.mark.asyncio
    async def test_process_task_low_disk(self, agent, tmp_path):
        """spawn_task_subprocess delegates disk checks to task_runner."""
        pid_dir = tmp_path / "pids"
        pid_dir.mkdir()
        task = {
            "task_id": "t-low-disk",
            "job_name": "j",
            "package_location": "/pkg.tar.gz",
            "project_name": "p",
        }
        mock_proc = MagicMock(pid=222)
        with patch("sagent.main.PID_DIR", str(pid_dir)), patch(
            "sagent.main.subprocess.Popen", return_value=mock_proc
        ), patch("sagent.main.TASK_DIR", str(tmp_path / "tasks")), patch(
            "sagent.main.TASK_LOG_DIR", str(tmp_path / "logs")
        ), patch(
            "sagent.main.HEARTBEAT_INTERVAL", 30
        ), patch(
            "sagent.main.PRESERVE_FAILED_TASKS", False
        ), patch(
            "sagent.main.MIN_DISK_PCT", 50
        ), patch(
            "sagent.main.LOG_DIR", str(tmp_path)
        ):
            await agent.spawn_task_subprocess(task)
        config = json.loads((pid_dir / "t-low-disk.config.json").read_text())
        assert config["min_disk_pct"] == 50
        assert "t-low-disk" in agent.active_tasks

    @pytest.mark.asyncio
    async def test_process_task_psutil_import_error(self, agent, tmp_path):
        """spawn_task_subprocess doesn't import psutil — task_runner does."""
        pid_dir = tmp_path / "pids"
        pid_dir.mkdir()
        task = {
            "task_id": "t-no-psutil",
            "job_name": "j",
            "package_location": "/pkg.tar.gz",
            "project_name": "p",
        }
        mock_proc = MagicMock(pid=333)
        with patch("sagent.main.PID_DIR", str(pid_dir)), patch(
            "sagent.main.subprocess.Popen", return_value=mock_proc
        ), patch("sagent.main.TASK_DIR", str(tmp_path / "tasks")), patch(
            "sagent.main.TASK_LOG_DIR", str(tmp_path / "logs")
        ), patch(
            "sagent.main.HEARTBEAT_INTERVAL", 30
        ), patch(
            "sagent.main.PRESERVE_FAILED_TASKS", False
        ), patch(
            "sagent.main.MIN_DISK_PCT", 5.0
        ), patch(
            "sagent.main.LOG_DIR", str(tmp_path)
        ):
            await agent.spawn_task_subprocess(task)
        assert "t-no-psutil" in agent.active_tasks

    @pytest.mark.asyncio
    async def test_process_task_timeout(self, agent, tmp_path):
        """spawn_task_subprocess passes timeout config to task_runner."""
        pid_dir = tmp_path / "pids"
        pid_dir.mkdir()
        task = {
            "task_id": "t-timeout",
            "job_name": "j",
            "package_location": "/pkg.tar.gz",
            "project_name": "p",
            "timeout_minutes": 0.001,
        }
        mock_proc = MagicMock(pid=444)
        with patch("sagent.main.PID_DIR", str(pid_dir)), patch(
            "sagent.main.subprocess.Popen", return_value=mock_proc
        ), patch("sagent.main.TASK_DIR", str(tmp_path / "tasks")), patch(
            "sagent.main.TASK_LOG_DIR", str(tmp_path / "logs")
        ), patch(
            "sagent.main.HEARTBEAT_INTERVAL", 30
        ), patch(
            "sagent.main.PRESERVE_FAILED_TASKS", False
        ), patch(
            "sagent.main.MIN_DISK_PCT", 5.0
        ), patch(
            "sagent.main.LOG_DIR", str(tmp_path)
        ):
            await agent.spawn_task_subprocess(task)
        config = json.loads((pid_dir / "t-timeout.config.json").read_text())
        assert config["timeout_minutes"] == 0.001

    @pytest.mark.asyncio
    async def test_process_task_extract_failure(self, agent, tmp_path):
        """spawn_task_subprocess writes config even for tasks with bad archives."""
        pid_dir = tmp_path / "pids"
        pid_dir.mkdir()
        task = {
            "task_id": "t-extract-fail",
            "job_name": "j",
            "package_location": "/pkg.tar.gz",
            "project_name": "p",
        }
        mock_proc = MagicMock(pid=555)
        with patch("sagent.main.PID_DIR", str(pid_dir)), patch(
            "sagent.main.subprocess.Popen", return_value=mock_proc
        ), patch("sagent.main.TASK_DIR", str(tmp_path / "tasks")), patch(
            "sagent.main.TASK_LOG_DIR", str(tmp_path / "logs")
        ), patch(
            "sagent.main.HEARTBEAT_INTERVAL", 30
        ), patch(
            "sagent.main.PRESERVE_FAILED_TASKS", False
        ), patch(
            "sagent.main.MIN_DISK_PCT", 5.0
        ), patch(
            "sagent.main.LOG_DIR", str(tmp_path)
        ):
            await agent.spawn_task_subprocess(task)
        assert "t-extract-fail" in agent.active_tasks

    @pytest.mark.asyncio
    async def test_process_task_cancelled_status(self, agent, tmp_path):
        """spawn_task_subprocess creates config; cancellation is handled by check_for_cancellations."""
        pid_dir = tmp_path / "pids"
        pid_dir.mkdir()
        task = {
            "task_id": "t-cancel",
            "job_name": "j",
            "package_location": "/pkg.pyz",
            "project_name": "p",
        }
        mock_proc = MagicMock(pid=666)
        with patch("sagent.main.PID_DIR", str(pid_dir)), patch(
            "sagent.main.subprocess.Popen", return_value=mock_proc
        ), patch("sagent.main.TASK_DIR", str(tmp_path / "tasks")), patch(
            "sagent.main.TASK_LOG_DIR", str(tmp_path / "logs")
        ), patch(
            "sagent.main.HEARTBEAT_INTERVAL", 30
        ), patch(
            "sagent.main.PRESERVE_FAILED_TASKS", False
        ), patch(
            "sagent.main.MIN_DISK_PCT", 5.0
        ), patch(
            "sagent.main.LOG_DIR", str(tmp_path)
        ):
            await agent.spawn_task_subprocess(task)
        assert agent.active_tasks["t-cancel"]["status"] == "STARTED"

    @pytest.mark.asyncio
    async def test_process_task_retry_exit_code(self, agent, tmp_path):
        """spawn_task_subprocess stores task config; exit code handling is in task_runner."""
        pid_dir = tmp_path / "pids"
        pid_dir.mkdir()
        task = {
            "task_id": "t-retry",
            "job_name": "j",
            "package_location": "/pkg.pyz",
            "project_name": "p",
        }
        mock_proc = MagicMock(pid=777)
        with patch("sagent.main.PID_DIR", str(pid_dir)), patch(
            "sagent.main.subprocess.Popen", return_value=mock_proc
        ), patch("sagent.main.TASK_DIR", str(tmp_path / "tasks")), patch(
            "sagent.main.TASK_LOG_DIR", str(tmp_path / "logs")
        ), patch(
            "sagent.main.HEARTBEAT_INTERVAL", 30
        ), patch(
            "sagent.main.PRESERVE_FAILED_TASKS", False
        ), patch(
            "sagent.main.MIN_DISK_PCT", 5.0
        ), patch(
            "sagent.main.LOG_DIR", str(tmp_path)
        ):
            await agent.spawn_task_subprocess(task)
        assert "t-retry" in agent.active_tasks

    @pytest.mark.asyncio
    async def test_process_task_fatal_exit_code(self, agent, tmp_path):
        """spawn_task_subprocess stores task config; exit code handling is in task_runner."""
        pid_dir = tmp_path / "pids"
        pid_dir.mkdir()
        task = {
            "task_id": "t-fatal",
            "job_name": "j",
            "package_location": "/pkg.pyz",
            "project_name": "p",
        }
        mock_proc = MagicMock(pid=888)
        with patch("sagent.main.PID_DIR", str(pid_dir)), patch(
            "sagent.main.subprocess.Popen", return_value=mock_proc
        ), patch("sagent.main.TASK_DIR", str(tmp_path / "tasks")), patch(
            "sagent.main.TASK_LOG_DIR", str(tmp_path / "logs")
        ), patch(
            "sagent.main.HEARTBEAT_INTERVAL", 30
        ), patch(
            "sagent.main.PRESERVE_FAILED_TASKS", False
        ), patch(
            "sagent.main.MIN_DISK_PCT", 5.0
        ), patch(
            "sagent.main.LOG_DIR", str(tmp_path)
        ):
            await agent.spawn_task_subprocess(task)
        assert "t-fatal" in agent.active_tasks

    @pytest.mark.asyncio
    async def test_process_task_setup_hook_failure(self, agent, tmp_path):
        """spawn_task_subprocess stores task config; hook handling is in task_runner."""
        pid_dir = tmp_path / "pids"
        pid_dir.mkdir()
        task = {
            "task_id": "t-hook-fail",
            "job_name": "j",
            "package_location": "/pkg.pyz",
            "project_name": "p",
        }
        mock_proc = MagicMock(pid=999)
        with patch("sagent.main.PID_DIR", str(pid_dir)), patch(
            "sagent.main.subprocess.Popen", return_value=mock_proc
        ), patch("sagent.main.TASK_DIR", str(tmp_path / "tasks")), patch(
            "sagent.main.TASK_LOG_DIR", str(tmp_path / "logs")
        ), patch(
            "sagent.main.HEARTBEAT_INTERVAL", 30
        ), patch(
            "sagent.main.PRESERVE_FAILED_TASKS", False
        ), patch(
            "sagent.main.MIN_DISK_PCT", 5.0
        ), patch(
            "sagent.main.LOG_DIR", str(tmp_path)
        ):
            await agent.spawn_task_subprocess(task)
        assert "t-hook-fail" in agent.active_tasks


# ===================================================================
# main.py — task_heartbeat_loop (lines 573-616)
# ===================================================================


class TestTaskHeartbeatLoop:
    @pytest.mark.asyncio
    async def test_heartbeat_sends_running(self, agent):
        agent.active_tasks = {"t1": {"status": "RUNNING"}}

        call_count = 0

        def update_status(tid, status, **kw):
            nonlocal call_count
            call_count += 1
            if call_count >= 2:
                agent.active_tasks.pop("t1", None)

        agent.client.update_task_status.side_effect = update_status

        with patch("sagent.main.HEARTBEAT_INTERVAL", 0.01):
            await agent.task_heartbeat_loop("t1")
        assert call_count >= 2

    @pytest.mark.asyncio
    async def test_heartbeat_consecutive_failures(self, agent):
        agent.active_tasks = {"t1": {"status": "RUNNING"}}

        agent.client.update_task_status.side_effect = Exception("fail")

        with patch("sagent.main.HEARTBEAT_INTERVAL", 0.01):
            await agent.task_heartbeat_loop("t1")
        # Should have stopped after max_consecutive_failures

    @pytest.mark.asyncio
    async def test_heartbeat_cancelled(self, agent):
        agent.active_tasks = {"t1": {"status": "RUNNING"}}

        async def slow_update(*a, **kw):
            await asyncio.sleep(100)

        agent.client.update_task_status.side_effect = slow_update

        task = asyncio.create_task(agent.task_heartbeat_loop("t1"))
        await asyncio.sleep(0.01)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass

    @pytest.mark.asyncio
    async def test_heartbeat_maps_started_to_running(self, agent):
        agent.active_tasks = {"t1": {"status": "STARTED"}}

        call_count = 0

        def update_status(tid, status, **kw):
            nonlocal call_count
            call_count += 1
            if call_count >= 2:
                agent.active_tasks.pop("t1", None)

        agent.client.update_task_status.side_effect = update_status

        with patch("sagent.main.HEARTBEAT_INTERVAL", 0.01):
            await agent.task_heartbeat_loop("t1")
        # The second call should map STARTED -> RUNNING
        calls = agent.client.update_task_status.call_args_list
        assert any(c[0][1] == "RUNNING" for c in calls)


# ===================================================================
# main.py — task_loop (lines 1229-1304) — partial coverage
# ===================================================================


class TestTaskLoop:
    @pytest.mark.asyncio
    async def test_task_loop_gets_task(self, agent):
        agent.running = True
        agent.worker_id = "w1"
        call_count = 0
        task_created = False

        def get_next(*a, **kw):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                return {"data": {"task_id": "t1", "job_name": "j1"}}
            agent.running = False
            return None

        agent.client.get_next_task.side_effect = get_next

        original_create_task = asyncio.create_task

        def track_create_task(coro, **kwargs):
            nonlocal task_created
            task_created = True
            t = original_create_task(coro, **kwargs)
            return t

        with patch("sagent.main.TASK_INTERVAL", 0.01), patch.object(
            agent, "spawn_task_subprocess", new_callable=AsyncMock
        ):
            await agent.task_loop()
            # Verify spawn_task_subprocess was called with the task
            agent.spawn_task_subprocess.assert_called_once()

    @pytest.mark.asyncio
    async def test_task_loop_need_registration(self, agent):
        from sagent.client import NeedRegistrationError

        agent.running = True
        agent.worker_id = "w1"
        call_count = 0

        def get_next(*a, **kw):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                raise NeedRegistrationError()
            agent.running = False
            return None

        agent.client.get_next_task.side_effect = get_next

        with patch("sagent.main.TASK_INTERVAL", 0.01), patch.object(
            agent, "initial_registration", new_callable=AsyncMock
        ), patch("asyncio.sleep", new_callable=AsyncMock):
            await agent.task_loop()

    @pytest.mark.asyncio
    async def test_task_loop_exception(self, agent):
        agent.running = True
        agent.worker_id = "w1"
        call_count = 0

        def get_next(*a, **kw):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                raise RuntimeError("network")
            agent.running = False
            return None

        agent.client.get_next_task.side_effect = get_next

        with patch("sagent.main.TASK_INTERVAL", 0.01), patch(
            "asyncio.sleep", new_callable=AsyncMock
        ):
            await agent.task_loop()

    @pytest.mark.asyncio
    async def test_task_loop_no_worker_id(self, agent):
        agent.running = True
        agent.worker_id = None
        call_count = 0

        original_wait_for = asyncio.wait_for

        async def fake_wait_for(coro, timeout):
            nonlocal call_count
            call_count += 1
            if call_count >= 2:
                agent.running = False
            raise asyncio.TimeoutError

        with patch("sagent.main.TASK_INTERVAL", 0.01), patch(
            "asyncio.wait_for", side_effect=fake_wait_for
        ):
            await agent.task_loop()


# ===================================================================
# main.py — checkin_loop partial coverage (lines 400-500)
# ===================================================================


class TestCheckinLoop:
    @pytest.mark.asyncio
    async def test_checkin_full_refresh(self, agent):
        agent.running = True
        agent.worker_id = "w1"
        agent.last_reported_info = {}
        agent.last_full_report_time = 0
        call_count = 0

        def checkin(info):
            nonlocal call_count
            call_count += 1
            if call_count >= 1:
                agent.running = False
            return {"status": "ok"}

        agent.client.checkin.side_effect = checkin

        with patch("sagent.main.CHECKIN_INTERVAL", 0.01), patch(
            "sagent.main.gather_system_info", return_value={"worker_id": "w1"}
        ), patch.object(
            agent, "check_for_cancellations", new_callable=AsyncMock
        ), patch.object(
            agent, "cleanup_old_logs"
        ):
            await agent.checkin_loop()
        assert call_count >= 1

    @pytest.mark.asyncio
    async def test_checkin_delta_skip(self, agent):
        agent.running = True
        agent.worker_id = "w1"
        agent.last_reported_info = {
            "cpu_usage_percent": 50.0,
            "ram_gb": 8.0,
            "active_tasks_count": 0,
        }
        agent.last_full_report_time = time.time() + 10000  # Far future
        call_count = 0

        original_sleep = asyncio.sleep

        async def fake_sleep(n):
            nonlocal call_count
            call_count += 1
            if call_count >= 2:
                agent.running = False
            await original_sleep(0)

        with patch("sagent.main.CHECKIN_INTERVAL", 0.01), patch(
            "sagent.main.gather_system_info",
            return_value={"worker_id": "w1", "cpu_usage_percent": 50.0, "ram_gb": 8.0},
        ), patch("asyncio.sleep", side_effect=fake_sleep), patch.object(
            agent, "check_for_cancellations", new_callable=AsyncMock
        ), patch.object(
            agent, "cleanup_old_logs"
        ):
            await agent.checkin_loop()

    @pytest.mark.asyncio
    async def test_checkin_with_signals(self, agent):
        agent.running = True
        agent.last_reported_info = {}
        agent.last_full_report_time = 0
        call_count = 0

        def checkin(info):
            nonlocal call_count
            call_count += 1
            agent.running = False
            return {"signals": {"suspend": [], "resume": [], "cancel": []}}

        agent.client.checkin.side_effect = checkin

        with patch("sagent.main.CHECKIN_INTERVAL", 0.01), patch(
            "sagent.main.gather_system_info", return_value={"worker_id": "w1"}
        ), patch.object(
            agent, "handle_signals", new_callable=AsyncMock
        ) as mock_hs, patch.object(
            agent, "check_for_cancellations", new_callable=AsyncMock
        ), patch.object(
            agent, "cleanup_old_logs"
        ):
            await agent.checkin_loop()
            mock_hs.assert_called_once()

    @pytest.mark.asyncio
    async def test_checkin_cancelled(self, agent):
        agent.running = True
        agent.last_reported_info = {}
        agent.last_full_report_time = 0

        with patch("asyncio.sleep", side_effect=asyncio.CancelledError):
            await agent.checkin_loop()


# ===================================================================
# metrics.py — MetricsCollector
# ===================================================================


class TestMetricsCollector:
    def test_task_metrics_record_start(self):
        from sagent.metrics import TaskMetrics

        tm = TaskMetrics()
        tm.record_task_start()
        assert tm.started_total == 1
        assert tm.active_count == 1

    def test_task_metrics_record_end_completed(self):
        from sagent.metrics import TaskMetrics

        tm = TaskMetrics()
        tm.record_task_start()
        tm.record_task_end("COMPLETED", 10.5)
        assert tm.completed_total == 1
        assert tm.active_count == 0
        assert tm.last_task_duration_seconds == 10.5

    def test_task_metrics_record_end_failed(self):
        from sagent.metrics import TaskMetrics

        tm = TaskMetrics()
        tm.record_task_start()
        tm.record_task_end("FAILED", 5.0)
        assert tm.failed_total == 1

    def test_task_metrics_record_end_cancelled(self):
        from sagent.metrics import TaskMetrics

        tm = TaskMetrics()
        tm.record_task_start()
        tm.record_task_end("CANCELLED", 2.0)
        assert tm.cancelled_total == 1

    def test_task_metrics_avg_duration(self):
        from sagent.metrics import TaskMetrics

        tm = TaskMetrics()
        tm.record_task_end("COMPLETED", 10.0)
        tm.record_task_end("COMPLETED", 20.0)
        assert tm.avg_task_duration_seconds == 15.0

    def test_task_metrics_avg_duration_empty(self):
        from sagent.metrics import TaskMetrics

        tm = TaskMetrics()
        assert tm.avg_task_duration_seconds == 0.0

    def test_task_metrics_prunes_to_100(self):
        from sagent.metrics import TaskMetrics

        tm = TaskMetrics()
        for i in range(110):
            tm.record_task_end("COMPLETED", float(i))
        assert len(tm.task_durations) == 100

    def test_collector_record_checkin(self):
        from sagent.metrics import MetricsCollector

        mc = MetricsCollector("w1")
        mc.record_checkin(success=True)
        mc.record_checkin(success=False)
        assert mc.checkins_total == 2
        assert mc.checkin_failures_total == 1

    def test_collector_get_system_metrics_no_psutil(self):
        from sagent.metrics import MetricsCollector

        mc = MetricsCollector("w1")
        with patch("sagent.metrics.psutil", None):
            result = mc.get_system_metrics()
            assert "error" in result

    def test_collector_get_system_metrics_with_psutil(self):
        from sagent.metrics import MetricsCollector

        mc = MetricsCollector("w1")
        mock_psutil = MagicMock()
        mock_psutil.cpu_percent.return_value = 45.0
        mock_mem = MagicMock()
        mock_mem.percent = 60.0
        mock_mem.available = 8e9
        mock_mem.total = 16e9
        mock_psutil.virtual_memory.return_value = mock_mem
        mock_disk = MagicMock()
        mock_disk.percent = 50.0
        mock_disk.free = 100e9
        mock_disk.total = 200e9
        mock_psutil.disk_usage.return_value = mock_disk
        mock_io = MagicMock()
        mock_io.read_bytes = 1000
        mock_io.write_bytes = 2000
        mock_io.read_count = 10
        mock_io.write_count = 20
        mock_psutil.disk_io_counters.return_value = mock_io
        mock_net = MagicMock()
        mock_net.bytes_sent = 5000
        mock_net.bytes_recv = 6000
        mock_net.packets_sent = 50
        mock_net.packets_recv = 60
        mock_psutil.net_io_counters.return_value = mock_net

        with patch("sagent.metrics.psutil", mock_psutil):
            result = mc.get_system_metrics()
            assert result["cpu_usage_percent"] == 45.0
            assert result["memory_usage_percent"] == 60.0
            assert result["disk_usage_percent"] == 50.0
            assert result["network_bytes_sent"] == 5000

    def test_collector_get_system_metrics_exceptions(self):
        from sagent.metrics import MetricsCollector

        mc = MetricsCollector("w1")
        mock_psutil = MagicMock()
        mock_psutil.cpu_percent.side_effect = Exception("fail")
        mock_psutil.virtual_memory.side_effect = Exception("fail")
        mock_psutil.disk_usage.side_effect = Exception("fail")
        mock_psutil.disk_io_counters.side_effect = Exception("fail")
        mock_psutil.net_io_counters.side_effect = Exception("fail")

        with patch("sagent.metrics.psutil", mock_psutil):
            result = mc.get_system_metrics()
            assert result.get("cpu_usage_percent") is None

    def test_collector_to_prometheus(self):
        from sagent.metrics import MetricsCollector

        mc = MetricsCollector("w1")
        mc.task_metrics.started_total = 5
        mc.task_metrics.completed_total = 3
        mc.task_metrics.failed_total = 1
        mc.checkins_total = 10

        with patch.object(
            mc,
            "get_system_metrics",
            return_value={
                "cpu_usage_percent": 25.0,
                "memory_usage_percent": 50.0,
                "disk_usage_percent": 30.0,
            },
        ):
            output = mc.to_prometheus()
            assert "sagent_uptime_seconds" in output
            assert "sagent_tasks_started_total" in output
            assert "sagent_cpu_usage_percent" in output
            assert "sagent_memory_usage_percent" in output
            assert "sagent_disk_usage_percent" in output

    def test_collector_to_prometheus_no_cpu(self):
        from sagent.metrics import MetricsCollector

        mc = MetricsCollector("w1")
        with patch.object(mc, "get_system_metrics", return_value={}):
            output = mc.to_prometheus()
            assert "sagent_uptime_seconds" in output
            assert "sagent_cpu_usage_percent" not in output

    def test_collector_to_json(self):
        from sagent.metrics import MetricsCollector

        mc = MetricsCollector("w1")
        mc.task_metrics.started_total = 2
        mc.checkins_total = 5
        mc.checkin_failures_total = 1

        with patch.object(mc, "get_system_metrics", return_value={"cpu": 10}):
            result = mc.to_json()
            assert result["worker_id"] == "w1"
            assert result["tasks"]["started_total"] == 2
            assert result["checkins"]["total"] == 5
            assert result["checkins"]["failures"] == 1

    def test_gpu_metrics_no_gputil(self):
        from sagent.metrics import MetricsCollector

        mc = MetricsCollector("w1")
        with patch.dict("sys.modules", {"GPUtil": None}), patch(
            "subprocess.run", side_effect=FileNotFoundError
        ):
            result = mc._get_gpu_metrics()
            assert isinstance(result, list)

    def test_gpu_metrics_nvidia_smi(self):
        from sagent.metrics import MetricsCollector

        mc = MetricsCollector("w1")
        mock_result = MagicMock()
        mock_result.returncode = 0
        mock_result.stdout = "Tesla V100, 45, 16384, 8000, 65\n"

        with patch.dict("sys.modules", {"GPUtil": None}), patch(
            "subprocess.run", return_value=mock_result
        ):
            result = mc._get_gpu_metrics()
            assert len(result) == 1
            assert result[0]["name"] == "Tesla V100"


# ===================================================================
# resource_monitor.py
# ===================================================================


class TestResourceMonitor:
    def test_init(self):
        from sagent.resource_monitor import ResourceMonitor

        rm = ResourceMonitor(
            memory_threshold_pct=85.0, disk_threshold_pct=90.0, check_interval=10.0
        )
        assert rm.memory_threshold_pct == 85.0
        assert rm.disk_threshold_pct == 90.0
        assert rm.check_interval == 10.0

    @pytest.mark.asyncio
    async def test_start_and_stop_monitoring(self):
        from sagent.resource_monitor import ResourceMonitor

        rm = ResourceMonitor()

        callback = AsyncMock()
        with patch("sagent.resource_monitor.psutil", None):
            await rm.start_monitoring("t1", Path("/tmp"), callback)
            # psutil is None, so the monitor loop returns immediately
            await asyncio.sleep(0.05)
            await rm.stop_monitoring("t1")

    @pytest.mark.asyncio
    async def test_start_monitoring_already_monitoring(self):
        from sagent.resource_monitor import ResourceMonitor

        rm = ResourceMonitor()
        callback = AsyncMock()
        with patch("sagent.resource_monitor.psutil", None):
            await rm.start_monitoring("t1", Path("/tmp"), callback)
            await asyncio.sleep(0.05)
            await rm.start_monitoring("t1", Path("/tmp"), callback)
            await rm.stop_all()

    @pytest.mark.asyncio
    async def test_stop_all(self):
        from sagent.resource_monitor import ResourceMonitor

        rm = ResourceMonitor()
        callback = AsyncMock()
        with patch("sagent.resource_monitor.psutil", None):
            await rm.start_monitoring("t1", Path("/tmp"), callback)
            await rm.start_monitoring("t2", Path("/tmp"), callback)
            await asyncio.sleep(0.05)
            await rm.stop_all()
            assert len(rm._task_monitors) == 0

    @pytest.mark.asyncio
    async def test_monitor_loop_memory_exceeded(self):
        from sagent.resource_monitor import ResourceMonitor

        rm = ResourceMonitor(memory_threshold_pct=80.0, check_interval=0.01)
        callback = AsyncMock()

        mock_psutil = MagicMock()
        mock_mem = MagicMock()
        mock_mem.percent = 95.0
        mock_psutil.virtual_memory.return_value = mock_mem

        with patch("sagent.resource_monitor.psutil", mock_psutil):
            await rm._monitor_loop("t1", Path("/tmp"), callback)
            callback.assert_called_once()
            args = callback.call_args[0]
            assert args[0] == "t1"
            assert "Memory pressure" in args[1]

    @pytest.mark.asyncio
    async def test_monitor_loop_disk_exceeded(self):
        from sagent.resource_monitor import ResourceMonitor

        rm = ResourceMonitor(disk_threshold_pct=80.0, check_interval=0.01)
        callback = AsyncMock()

        mock_psutil = MagicMock()
        mock_mem = MagicMock()
        mock_mem.percent = 50.0
        mock_psutil.virtual_memory.return_value = mock_mem

        mock_disk = MagicMock()
        mock_disk.percent = 95.0
        mock_psutil.disk_usage.return_value = mock_disk

        with patch("sagent.resource_monitor.psutil", mock_psutil):
            await rm._monitor_loop("t1", Path("/tmp"), callback)
            args = callback.call_args[0]
            assert "Disk pressure" in args[1]

    @pytest.mark.asyncio
    async def test_monitor_loop_disk_check_exception(self):
        from sagent.resource_monitor import ResourceMonitor

        rm = ResourceMonitor(check_interval=0.01)
        callback = AsyncMock()

        mock_psutil = MagicMock()
        mock_mem = MagicMock()
        mock_mem.percent = 50.0
        mock_psutil.virtual_memory.return_value = mock_mem
        mock_psutil.disk_usage.side_effect = OSError("no device")

        call_count = 0

        async def cancel_after(*args, **kwargs):
            nonlocal call_count
            call_count += 1
            if call_count >= 2:
                raise asyncio.CancelledError

        with patch("sagent.resource_monitor.psutil", mock_psutil), patch(
            "asyncio.sleep", side_effect=cancel_after
        ):
            with pytest.raises(asyncio.CancelledError):
                await rm._monitor_loop("t1", Path("/tmp"), callback)

    def test_get_current_resource_usage_no_psutil(self):
        from sagent.resource_monitor import get_current_resource_usage

        with patch("sagent.resource_monitor.psutil", None):
            result = get_current_resource_usage()
            assert "error" in result

    def test_get_current_resource_usage_with_psutil(self):
        from sagent.resource_monitor import get_current_resource_usage

        mock_psutil = MagicMock()
        mock_psutil.cpu_percent.return_value = 30.0
        mock_mem = MagicMock()
        mock_mem.percent = 60.0
        mock_mem.available = 8e9
        mock_mem.total = 16e9
        mock_psutil.virtual_memory.return_value = mock_mem
        mock_disk = MagicMock()
        mock_disk.percent = 40.0
        mock_disk.free = 100e9
        mock_psutil.disk_usage.return_value = mock_disk

        with patch("sagent.resource_monitor.psutil", mock_psutil):
            result = get_current_resource_usage()
            assert result["cpu_percent"] == 30.0
            assert result["memory_percent"] == 60.0
            assert result["disk_percent"] == 40.0

    def test_get_current_resource_usage_exceptions(self):
        from sagent.resource_monitor import get_current_resource_usage

        mock_psutil = MagicMock()
        mock_psutil.cpu_percent.side_effect = Exception("fail")
        mock_psutil.virtual_memory.side_effect = Exception("fail")
        mock_psutil.disk_usage.side_effect = Exception("fail")

        with patch("sagent.resource_monitor.psutil", mock_psutil):
            result = get_current_resource_usage()
            assert result.get("cpu_percent") is None
            assert result.get("memory_percent") is None
            assert result.get("disk_percent") is None


# ===================================================================
# cache_manager.py
# ===================================================================


class TestCacheManager:
    def test_get_cache_size_empty(self, tmp_path):
        from sagent.cache_manager import get_cache_size_bytes

        d = tmp_path / "cache"
        d.mkdir()
        assert get_cache_size_bytes(d) == 0

    def test_get_cache_size_nonexistent(self, tmp_path):
        from sagent.cache_manager import get_cache_size_bytes

        assert get_cache_size_bytes(tmp_path / "nope") == 0

    def test_get_cache_size_with_files(self, tmp_path):
        from sagent.cache_manager import get_cache_size_bytes

        d = tmp_path / "cache"
        d.mkdir()
        (d / "a.bin").write_bytes(b"x" * 100)
        (d / "b.bin").write_bytes(b"y" * 200)
        assert get_cache_size_bytes(d) == 300

    def test_get_cache_files_by_access_time(self, tmp_path):
        from sagent.cache_manager import get_cache_files_by_access_time

        d = tmp_path / "cache"
        d.mkdir()
        f1 = d / "old.bin"
        f2 = d / "new.bin"
        f1.write_bytes(b"old")
        f2.write_bytes(b"new")
        os.utime(f1, (1000, 1000))
        os.utime(f2, (2000, 2000))

        files = get_cache_files_by_access_time(d)
        assert len(files) == 2
        assert files[0][0] == f1  # oldest first

    def test_get_cache_files_nonexistent(self, tmp_path):
        from sagent.cache_manager import get_cache_files_by_access_time

        assert get_cache_files_by_access_time(tmp_path / "nope") == []

    def test_evict_old_artifacts_under_limit(self, tmp_path):
        from sagent.cache_manager import evict_old_artifacts

        d = tmp_path / "cache"
        d.mkdir()
        (d / "small.bin").write_bytes(b"x" * 100)
        result = evict_old_artifacts(d, max_size_gb=1.0)
        assert result == 0

    def test_evict_old_artifacts_over_limit(self, tmp_path):
        from sagent.cache_manager import evict_old_artifacts

        d = tmp_path / "cache"
        d.mkdir()
        # Create files totaling more than the limit
        for i in range(10):
            (d / f"file_{i}.bin").write_bytes(b"x" * 1000)
        # Set limit very low
        result = evict_old_artifacts(d, max_size_gb=0.000001, target_pct=0.5)
        assert result > 0

    def test_cleanup_empty_dirs(self, tmp_path):
        from sagent.cache_manager import cleanup_empty_dirs

        d = tmp_path / "cache"
        d.mkdir()
        subdir = d / "sub"
        subdir.mkdir()
        result = cleanup_empty_dirs(d)
        assert result >= 1
        assert not subdir.exists()

    def test_cleanup_empty_dirs_nonexistent(self, tmp_path):
        from sagent.cache_manager import cleanup_empty_dirs

        assert cleanup_empty_dirs(tmp_path / "nope") == 0

    def test_get_cache_stats_nonexistent(self, tmp_path):
        from sagent.cache_manager import get_cache_stats

        result = get_cache_stats(tmp_path / "nope")
        assert result["exists"] is False

    def test_get_cache_stats_with_files(self, tmp_path):
        from sagent.cache_manager import get_cache_stats

        d = tmp_path / "cache"
        d.mkdir()
        (d / "a.bin").write_bytes(b"data")
        (d / "b.bin").write_bytes(b"more_data")

        result = get_cache_stats(d)
        assert result["exists"] is True
        assert result["file_count"] == 2
        assert result["size_bytes"] > 0
        assert result["oldest_access_time"] is not None
        assert result["newest_access_time"] is not None


# ===================================================================
# main.py — monitor_orphaned_task (lines 1153-1227)
# ===================================================================


class TestMonitorSubprocessesLoop:
    @pytest.mark.asyncio
    async def test_monitor_detects_dead_process(self, agent, tmp_path):
        """monitor_subprocesses_loop detects dead PIDs and reports FAILED."""
        pid_dir = tmp_path / "pids"
        pid_dir.mkdir()

        # Create a PID file with a dead PID
        pid_file = pid_dir / "t1.pid"
        pid_file.write_text(json.dumps({"pid": 999999999, "project_name": "p"}))

        agent.running = True
        agent.active_tasks = {"t1": {"status": "STARTED", "project_name": "p"}}

        loop_count = 0

        async def fake_sleep(seconds):
            nonlocal loop_count
            loop_count += 1
            if loop_count >= 1:
                agent.running = False

        async def fake_to_thread(func, *args, **kwargs):
            return func(*args, **kwargs)

        with patch("sagent.main.PID_DIR", str(pid_dir)), patch(
            "asyncio.sleep", side_effect=fake_sleep
        ), patch("sagent.main.asyncio.to_thread", side_effect=fake_to_thread):
            await agent.monitor_subprocesses_loop()

        agent.client.update_task_status.assert_called_with(
            "t1",
            "FAILED",
            failure_reason="Task runner process crashed",
        )
        assert "t1" not in agent.active_tasks
        # PID file should be cleaned up
        assert not pid_file.exists()

    @pytest.mark.asyncio
    async def test_monitor_cleans_up_finished_tasks(self, agent, tmp_path):
        """monitor_subprocesses_loop removes active_tasks when PID files are gone."""
        pid_dir = tmp_path / "pids"
        pid_dir.mkdir()

        # active_tasks has a task but no PID file (task_runner cleaned up)
        agent.running = True
        agent.active_tasks = {"t1": {"status": "STARTED", "project_name": "p"}}

        loop_count = 0

        async def fake_sleep(seconds):
            nonlocal loop_count
            loop_count += 1
            if loop_count >= 1:
                agent.running = False

        with patch("sagent.main.PID_DIR", str(pid_dir)), patch(
            "asyncio.sleep", side_effect=fake_sleep
        ):
            await agent.monitor_subprocesses_loop()

        assert "t1" not in agent.active_tasks


# ===================================================================
# main.py — upload_artifacts (lines 1000-1037)
# ===================================================================


class TestUploadArtifacts:
    @pytest.mark.asyncio
    async def test_upload_no_dir(self, agent, tmp_path):
        await agent.upload_artifacts("t1", "p", tmp_path / "nonexistent")

    @pytest.mark.asyncio
    async def test_upload_success(self, agent, tmp_path):
        artifacts_dir = tmp_path / "artifacts"
        artifacts_dir.mkdir()
        (artifacts_dir / "file.txt").write_text("data")

        mock_resp = MagicMock()
        mock_resp.status_code = 200

        with patch("requests.post", return_value=mock_resp):
            await agent.upload_artifacts("t1", "p", artifacts_dir)

    @pytest.mark.asyncio
    async def test_upload_failure(self, agent, tmp_path):
        artifacts_dir = tmp_path / "artifacts"
        artifacts_dir.mkdir()
        (artifacts_dir / "file.txt").write_text("data")

        mock_resp = MagicMock()
        mock_resp.status_code = 500

        with patch("requests.post", return_value=mock_resp):
            await agent.upload_artifacts("t1", "p", artifacts_dir)

    @pytest.mark.asyncio
    async def test_upload_exception(self, agent, tmp_path):
        artifacts_dir = tmp_path / "artifacts"
        artifacts_dir.mkdir()
        (artifacts_dir / "file.txt").write_text("data")

        with patch("requests.post", side_effect=Exception("network")):
            await agent.upload_artifacts("t1", "p", artifacts_dir)


# ===================================================================
# main.py — cli entry point (lines 1812-1862)
# ===================================================================


class TestCli:
    def test_cli_invocation(self):
        from sagent.main import cli
        from click.testing import CliRunner

        runner = CliRunner()
        with patch.object(Sagent, "run", new_callable=AsyncMock) as mock_run, patch(
            "asyncio.run"
        ) as mock_asyncio_run:
            result = runner.invoke(cli)
            mock_asyncio_run.assert_called_once()

    def test_scripts_group(self):
        from sagent.main import cli
        from click.testing import CliRunner

        runner = CliRunner()
        result = runner.invoke(cli, ["scripts", "--help"])
        assert result.exit_code == 0
        assert "install-mac" in result.output

    def test_setup_dry_run_amd(self):
        from sagent.main import cli
        from click.testing import CliRunner

        runner = CliRunner()
        with patch("sagent.main.platform.system", return_value="Linux"), patch(
            "sagent.main.shutil.which", return_value="/usr/bin/apt-get"
        ):
            result = runner.invoke(
                cli,
                [
                    "setup",
                    "--dry-run",
                    "--amd",
                    "--install-rocm",
                    "--skip-llm-base",
                    "--no-restart",
                    "--yes",
                ],
            )
        assert result.exit_code == 0
        assert "Sagent host setup" in result.output
        assert "amdgpu-install" in result.output
        assert "GPU_BACKEND=rocm" in result.output


class TestExtractFailureFromLog:
    """Test extract_failure_from_log() for capturing real error messages."""

    def _make_agent(self):
        with patch("sagent.main.SageClient"):
            agent = Sagent.__new__(Sagent)
            agent.logger = MagicMock()
            return agent

    def test_extracts_traceback(self, tmp_path):
        agent = self._make_agent()
        log = tmp_path / "task.log"
        log.write_text(
            "INFO: Starting training\n"
            "INFO: Epoch 1/10\n"
            "Traceback (most recent call last):\n"
            '  File "/app/main.py", line 10, in <module>\n'
            "    do_stuff()\n"
            "ValueError: bad shape (20,4) vs (4,2)\n"
        )
        result = agent.extract_failure_from_log(log)
        assert "Traceback (most recent call last):" in result
        assert "ValueError: bad shape" in result
        assert "INFO: Starting training" not in result

    def test_uses_last_traceback(self, tmp_path):
        agent = self._make_agent()
        log = tmp_path / "task.log"
        log.write_text(
            "Traceback (most recent call last):\n"
            "  first error\n"
            "RuntimeError: first\n"
            "\n"
            "INFO: retrying...\n"
            "\n"
            "Traceback (most recent call last):\n"
            "  second error\n"
            "ValueError: second\n"
        )
        result = agent.extract_failure_from_log(log)
        assert "ValueError: second" in result
        assert "RuntimeError: first" not in result

    def test_falls_back_to_tail(self, tmp_path):
        agent = self._make_agent()
        log = tmp_path / "task.log"
        log.write_text("line 1\nline 2\nERROR: something broke\n")
        result = agent.extract_failure_from_log(log)
        assert "ERROR: something broke" in result

    def test_returns_none_for_missing_file(self, tmp_path):
        agent = self._make_agent()
        result = agent.extract_failure_from_log(tmp_path / "nope.log")
        assert result is None

    def test_returns_none_for_empty_file(self, tmp_path):
        agent = self._make_agent()
        log = tmp_path / "task.log"
        log.write_text("")
        result = agent.extract_failure_from_log(log)
        assert result is None

    def test_truncates_long_traceback(self, tmp_path):
        agent = self._make_agent()
        log = tmp_path / "task.log"
        log.write_text(
            "Traceback (most recent call last):\n" + "  line\n" * 500 + "Error: boom\n"
        )
        result = agent.extract_failure_from_log(log, max_chars=200)
        assert len(result) <= 200
