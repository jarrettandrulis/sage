"""
Tests to increase coverage for sagent/sagent/client.py and sagent/sagent/container.py.
"""

import asyncio
import os
import subprocess
import tempfile
from pathlib import Path
from unittest.mock import (
    AsyncMock,
    MagicMock,
    Mock,
    call,
    mock_open,
    patch,
)

import pytest
import requests

# ---------------------------------------------------------------------------
# client.py tests
# ---------------------------------------------------------------------------


class TestWithRetryDecorator:
    """Test the with_retry decorator (lines 49-61)."""

    def test_retry_succeeds_on_first_attempt(self):
        from sagent.client import with_retry

        @with_retry(max_retries=3, backoff_factor=0.01)
        def good():
            return "ok"

        assert good() == "ok"

    @patch("sagent.client.time.sleep")
    def test_retry_succeeds_on_second_attempt(self, mock_sleep):
        from sagent.client import with_retry

        call_count = 0

        @with_retry(
            max_retries=3,
            backoff_factor=0.01,
            retryable_exceptions=(ValueError,),
        )
        def flaky():
            nonlocal call_count
            call_count += 1
            if call_count < 2:
                raise ValueError("transient")
            return "recovered"

        assert flaky() == "recovered"
        assert call_count == 2
        mock_sleep.assert_called_once()

    @patch("sagent.client.time.sleep")
    def test_retry_exhausted_returns_none(self, mock_sleep):
        from sagent.client import with_retry

        @with_retry(
            max_retries=2,
            backoff_factor=0.01,
            retryable_exceptions=(RuntimeError,),
        )
        def always_fail():
            raise RuntimeError("boom")

        result = always_fail()
        assert result is None
        assert mock_sleep.call_count == 1  # retried once then gave up


class TestSageClientInit:
    """Test SageClient.__init__ and _create_session (lines 76-152, 154-175)."""

    @patch("sagent.client.SageClient._create_session")
    def test_init_sets_urls_and_session(self, mock_create):
        mock_create.return_value = MagicMock()
        from sagent.client import SageClient

        with patch.dict(
            "sys.modules", {"sage_api": None, "sage_api.generated_clients": None}
        ):
            client = SageClient(
                server_url="http://localhost:54321/",
                store_url="http://localhost:54322/",
                timeout=5,
            )

        assert client.server_url == "http://localhost:54321"
        assert client.store_url == "http://localhost:54322"
        assert client.timeout == 5
        assert client.register_url == "http://localhost:54321/register"
        assert client.health_url == "http://localhost:54321/health"
        assert client.next_task_url == "http://localhost:54321/tasks/next"

    @patch("sagent.client.SageClient._create_session")
    def test_init_no_store_url(self, mock_create):
        mock_create.return_value = MagicMock()
        from sagent.client import SageClient

        client = SageClient(server_url="http://host:54321")
        assert client.store_url is None

    def test_create_session_returns_session(self):
        from sagent.client import SageClient

        client = SageClient.__new__(SageClient)
        session = client._create_session()
        assert isinstance(session, requests.Session)
        session.close()


class TestSageClientClose:
    """Test close() (lines 179-180)."""

    def test_close_closes_session(self):
        from sagent.client import SageClient

        client = SageClient.__new__(SageClient)
        client.session = MagicMock()
        client.close()
        client.session.close.assert_called_once()


def _make_client(
    node_client=None,
    task_client=None,
    artifact_client=None,
    outbox_manager=None,
    store_url=None,
):
    """Helper to build a SageClient without hitting the network."""
    from sagent.client import SageClient

    client = SageClient.__new__(SageClient)
    client.server_url = "http://server:54321"
    client.store_url = store_url or "http://store:54322"
    client.timeout = 5
    client.outbox_manager = outbox_manager
    client.node_client = node_client
    client.task_client = task_client
    client.artifact_client = artifact_client
    client.session = MagicMock(spec=requests.Session)
    client.register_url = f"{client.server_url}/register"
    client.health_url = f"{client.server_url}/health"
    client.next_task_url = f"{client.server_url}/tasks/next"
    client.task_status_url_template = f"{client.server_url}/tasks/{{task_id}}/status"
    client.task_progress_url_template = (
        f"{client.server_url}/tasks/{{task_id}}/progress"
    )
    client.job_download_url_template = f"{client.server_url}/jobs/download/{{job_id}}"
    client.secrets_url_template = f"{client.server_url}/secrets/{{project_name}}"
    return client


class TestCheckServerHealth:
    """Test check_server_health() (lines 192-199)."""

    def test_health_ok(self):
        client = _make_client()
        resp = MagicMock()
        resp.status_code = 200
        resp.json.return_value = {"status": "ok"}
        client.session.get.return_value = resp
        assert client.check_server_health() is True

    def test_health_bad_status_code(self):
        client = _make_client()
        resp = MagicMock()
        resp.status_code = 503
        client.session.get.return_value = resp
        assert client.check_server_health() is False

    def test_health_not_ok_payload(self):
        client = _make_client()
        resp = MagicMock()
        resp.status_code = 200
        resp.json.return_value = {"status": "degraded"}
        client.session.get.return_value = resp
        assert client.check_server_health() is False

    def test_health_exception(self):
        client = _make_client()
        client.session.get.side_effect = ConnectionError("unreachable")
        assert client.check_server_health() is False


class TestCheckin:
    """Test checkin() delegates to register (line 260)."""

    @patch("sagent.client.time.sleep")
    def test_checkin_calls_register(self, _):
        client = _make_client()
        resp = MagicMock()
        resp.status_code = 200
        resp.json.return_value = {"status": "ok", "message": "registered"}
        client.session.post.return_value = resp
        result = client.checkin({"hostname": "box1"})
        assert result == {"status": "ok", "message": "registered"}


class TestRegisterLegacy:
    """Test register() legacy path (lines 226-247)."""

    @patch("sagent.client.time.sleep")
    def test_register_legacy_success(self, _):
        client = _make_client()
        resp = MagicMock()
        resp.status_code = 200
        resp.json.return_value = {"status": "ok", "message": "registered"}
        client.session.post.return_value = resp
        result = client.register({"hostname": "node1"})
        assert result == {"status": "ok", "message": "registered"}

    @patch("sagent.client.time.sleep")
    def test_register_legacy_server_error(self, _):
        client = _make_client()
        resp = MagicMock()
        resp.status_code = 500
        resp.text = "Internal error"
        client.session.post.return_value = resp
        result = client.register({"hostname": "node1"})
        assert result is None

    @patch("sagent.client.time.sleep")
    def test_register_legacy_status_not_ok(self, _):
        client = _make_client()
        resp = MagicMock()
        resp.status_code = 200
        resp.json.return_value = {"status": "error", "message": "bad payload"}
        client.session.post.return_value = resp
        result = client.register({"hostname": "node1"})
        assert result is None


class TestGetNextTask:
    """Test get_next_task() (lines 273-291)."""

    def test_get_next_task_legacy_success(self):
        client = _make_client()
        resp = MagicMock()
        resp.status_code = 200
        resp.json.return_value = {"status": "ok", "task": {"id": "t1"}}
        client.session.get.return_value = resp
        result = client.get_next_task("worker-1")
        assert result == {"status": "ok", "task": {"id": "t1"}}

    def test_get_next_task_legacy_no_task(self):
        client = _make_client()
        resp = MagicMock()
        resp.status_code = 204
        client.session.get.return_value = resp
        result = client.get_next_task("worker-1")
        assert result is None

    def test_get_next_task_legacy_412_raises(self):
        from sagent.client import NeedRegistrationError

        client = _make_client()
        resp = MagicMock()
        resp.status_code = 412
        client.session.get.return_value = resp
        with pytest.raises(NeedRegistrationError):
            client.get_next_task("worker-1")

    def test_get_next_task_legacy_exception(self):
        client = _make_client()
        client.session.get.side_effect = ConnectionError("timeout")
        result = client.get_next_task("worker-1")
        assert result is None

    def test_get_next_task_integrated_success(self):
        tc = MagicMock()
        tc.next.return_value = {"task_id": "t2"}
        client = _make_client(task_client=tc)
        result = client.get_next_task("w1")
        assert result == {"task_id": "t2"}
        tc.next.assert_called_once_with(worker_id="w1")

    def test_get_next_task_integrated_error(self):
        tc = MagicMock()
        tc.next.side_effect = Exception("api err")
        client = _make_client(task_client=tc)
        result = client.get_next_task("w1")
        assert result is None


class TestGetTaskStatus:
    """Test get_task_status() (lines 297-307)."""

    def test_get_task_status_success(self):
        client = _make_client()
        resp = MagicMock()
        resp.status_code = 200
        resp.json.return_value = {"status": "ok", "data": {"state": "RUNNING"}}
        client.session.get.return_value = resp
        result = client.get_task_status("t1")
        assert result == {"state": "RUNNING"}

    def test_get_task_status_not_found(self):
        client = _make_client()
        resp = MagicMock()
        resp.status_code = 404
        client.session.get.return_value = resp
        assert client.get_task_status("t1") is None

    def test_get_task_status_exception(self):
        client = _make_client()
        client.session.get.side_effect = Exception("err")
        assert client.get_task_status("t1") is None


class TestUpdateTaskStatus:
    """Test update_task_status() and _send_task_status() (lines 325-371)."""

    def test_heartbeat_bypasses_outbox(self):
        outbox = MagicMock()
        client = _make_client(outbox_manager=outbox)
        resp = MagicMock()
        resp.status_code = 200
        client.session.post.return_value = resp
        # heartbeat=True, exit_code=None, failure_reason=None -> bypass outbox
        result = client.update_task_status("t1", "RUNNING", heartbeat=True)
        outbox.enqueue_status_update.assert_not_called()
        assert result is True

    def test_non_heartbeat_uses_outbox(self):
        outbox = MagicMock()
        client = _make_client(outbox_manager=outbox)
        result = client.update_task_status("t1", "COMPLETED", exit_code=0)
        outbox.enqueue_status_update.assert_called_once()
        assert result is True

    def test_failure_reason_uses_outbox(self):
        outbox = MagicMock()
        client = _make_client(outbox_manager=outbox)
        result = client.update_task_status("t1", "FAILED", failure_reason="OOM")
        outbox.enqueue_status_update.assert_called_once()
        assert result is True

    def test_send_task_status_legacy_success(self):
        client = _make_client()
        resp = MagicMock()
        resp.status_code = 200
        client.session.post.return_value = resp
        result = client._send_task_status("t1", "COMPLETED", exit_code=0)
        assert result is True

    def test_send_task_status_legacy_with_failure_reason(self):
        client = _make_client()
        resp = MagicMock()
        resp.status_code = 200
        client.session.post.return_value = resp
        result = client._send_task_status("t1", "FAILED", failure_reason="segfault")
        assert result is True
        posted_json = client.session.post.call_args[1]["json"]
        assert posted_json["failure_reason"] == "segfault"

    def test_send_task_status_legacy_error(self):
        client = _make_client()
        client.session.post.side_effect = Exception("net err")
        result = client._send_task_status("t1", "FAILED")
        assert result is False

    def test_send_task_status_integrated_success(self):
        tc = MagicMock()
        client = _make_client(task_client=tc)
        assert client._send_task_status("t1", "COMPLETED", exit_code=0) is True
        tc.status.assert_called_once()

    def test_send_task_status_integrated_error(self):
        tc = MagicMock()
        tc.status.side_effect = Exception("api err")
        client = _make_client(task_client=tc)
        assert client._send_task_status("t1", "COMPLETED") is False


class TestUpdateTaskProgress:
    """Test update_task_progress() and _send_task_progress() (lines 379-415)."""

    def test_progress_with_outbox(self):
        outbox = MagicMock()
        client = _make_client(outbox_manager=outbox)
        assert client.update_task_progress("t1", 0.5, "halfway") is True
        outbox.enqueue_status_update.assert_called_once_with(
            "t1", "PROGRESS", {"progress": 0.5, "message": "halfway"}
        )

    def test_send_progress_integrated_success(self):
        tc = MagicMock()
        client = _make_client(task_client=tc)
        assert client._send_task_progress("t1", 0.75, "almost") is True
        tc.progress.assert_called_once_with(
            task_id="t1", progress_pct=75.0, progress_message="almost"
        )

    def test_send_progress_integrated_error(self):
        tc = MagicMock()
        tc.progress.side_effect = Exception("fail")
        client = _make_client(task_client=tc)
        assert client._send_task_progress("t1", 0.5) is False

    def test_send_progress_legacy_success(self):
        client = _make_client()
        resp = MagicMock()
        resp.status_code = 200
        client.session.post.return_value = resp
        assert client._send_task_progress("t1", 0.5, "msg") is True

    def test_send_progress_legacy_clamps_and_truncates(self):
        client = _make_client()
        resp = MagicMock()
        resp.status_code = 200
        client.session.post.return_value = resp
        client._send_task_progress("t1", 2.0, "x" * 300)
        posted = client.session.post.call_args[1]["json"]
        assert posted["progress"] == 1.0
        assert len(posted["message"]) == 200

    def test_send_progress_legacy_exception(self):
        client = _make_client()
        client.session.post.side_effect = Exception("err")
        assert client._send_task_progress("t1", 0.1) is False


class TestGetSecrets:
    """Test get_secrets() (lines 421-431)."""

    def test_get_secrets_success(self):
        client = _make_client()
        resp = MagicMock()
        resp.status_code = 200
        resp.json.return_value = {"status": "ok", "secrets": {"API_KEY": "abc"}}
        client.session.get.return_value = resp
        assert client.get_secrets("myproj") == {"API_KEY": "abc"}

    def test_get_secrets_no_secrets(self):
        client = _make_client()
        resp = MagicMock()
        resp.status_code = 200
        resp.json.return_value = {"status": "ok"}
        client.session.get.return_value = resp
        assert client.get_secrets("proj") == {}

    def test_get_secrets_error(self):
        client = _make_client()
        client.session.get.side_effect = Exception("err")
        assert client.get_secrets("proj") == {}


class TestDownloadJobPackage:
    """Test download_job_package() (lines 438-439, 445-470)."""

    def test_download_empty_url(self):
        client = _make_client()
        assert client.download_job_package("", "/tmp/out.tgz") is False

    @patch("sagent.client.time.sleep")
    def test_download_relative_url_success(self, _):
        client = _make_client()
        resp = MagicMock()
        resp.status_code = 200
        resp.iter_content.return_value = [b"data"]
        client.session.get.return_value = resp

        with tempfile.NamedTemporaryFile(delete=False) as f:
            out_path = f.name
        try:
            assert client.download_job_package("packages/foo.tgz", out_path) is True
        finally:
            os.unlink(out_path)

    @patch("sagent.client.time.sleep")
    def test_download_absolute_url_success(self, _):
        client = _make_client()
        resp = MagicMock()
        resp.status_code = 200
        resp.iter_content.return_value = [b"chunk1", b"chunk2"]
        client.session.get.return_value = resp

        with tempfile.NamedTemporaryFile(delete=False) as f:
            out_path = f.name
        try:
            assert client.download_job_package("http://cdn/pkg.tgz", out_path) is True
        finally:
            os.unlink(out_path)

    @patch("sagent.client.time.sleep")
    def test_download_all_retries_fail(self, mock_sleep):
        client = _make_client()
        resp = MagicMock()
        resp.status_code = 500
        client.session.get.return_value = resp
        assert client.download_job_package("http://cdn/pkg.tgz", "/tmp/out") is False

    @patch("sagent.client.time.sleep")
    def test_download_exception_retry(self, mock_sleep):
        client = _make_client()
        client.session.get.side_effect = ConnectionError("timeout")
        assert client.download_job_package("/packages/foo.tgz", "/tmp/out") is False


class TestDownloadArtifact:
    """Test download_artifact() (lines 492-563)."""

    def test_download_artifact_empty_url(self):
        client = _make_client()
        assert client.download_artifact("", "/tmp/out") is False

    @patch("sagent.client.time.sleep")
    def test_download_artifact_relative_url_store(self, _):
        client = _make_client()
        resp = MagicMock()
        resp.status_code = 200
        resp.iter_content.return_value = [b"artifact"]
        client.session.get.return_value = resp

        with tempfile.TemporaryDirectory() as td:
            out = os.path.join(td, "sub", "file.bin")
            assert client.download_artifact("models/v1.bin", out) is True
            assert os.path.exists(out)

    @patch("sagent.client.time.sleep")
    def test_download_artifact_absolute_http_url(self, _):
        client = _make_client()
        resp = MagicMock()
        resp.status_code = 200
        resp.iter_content.return_value = [b"data"]
        client.session.get.return_value = resp

        with tempfile.TemporaryDirectory() as td:
            out = os.path.join(td, "art.bin")
            assert client.download_artifact("http://cdn/art.bin", out) is True

    @patch("sagent.client.time.sleep")
    def test_download_artifact_all_fail(self, _):
        client = _make_client()
        resp = MagicMock()
        resp.status_code = 404
        client.session.get.return_value = resp

        with tempfile.TemporaryDirectory() as td:
            out = os.path.join(td, "art.bin")
            assert client.download_artifact("some/path", out) is False

    @patch("sagent.client.time.sleep")
    def test_download_artifact_with_artifact_client_fallback(self, _):
        ac = MagicMock()
        client = _make_client(artifact_client=ac)
        resp = MagicMock()
        resp.status_code = 200
        resp.iter_content.return_value = [b"data"]
        client.session.get.return_value = resp

        with tempfile.TemporaryDirectory() as td:
            out = os.path.join(td, "art.bin")
            # artifact_client path is a pass-through, falls to manual download
            assert client.download_artifact("/artifacts/download/foo/bar", out) is True

    @patch("sagent.client.time.sleep")
    def test_download_artifact_no_store_url(self, _):
        client = _make_client(store_url=None)
        client.store_url = None
        with tempfile.TemporaryDirectory() as td:
            out = os.path.join(td, "art.bin")
            assert client.download_artifact("file.bin", out) is False


class TestUploadLogs:
    """Test upload_logs() (lines 576-590)."""

    def test_upload_logs_no_store_url(self):
        client = _make_client()
        client.store_url = None
        assert client.upload_logs("t1", "log lines") is False

    def test_upload_logs_success(self):
        client = _make_client()
        resp = MagicMock()
        resp.status_code = 201
        client.session.post.return_value = resp
        assert client.upload_logs("t1", "some logs") is True

    def test_upload_logs_200(self):
        client = _make_client()
        resp = MagicMock()
        resp.status_code = 200
        client.session.post.return_value = resp
        assert client.upload_logs("t1", "logs") is True

    def test_upload_logs_failure(self):
        client = _make_client()
        resp = MagicMock()
        resp.status_code = 500
        client.session.post.return_value = resp
        assert client.upload_logs("t1", "logs") is False

    def test_upload_logs_exception(self):
        client = _make_client()
        client.session.post.side_effect = Exception("err")
        assert client.upload_logs("t1", "logs") is False


# ---------------------------------------------------------------------------
# container.py tests
# ---------------------------------------------------------------------------


def run_async(coro):
    """Helper to run an async function in tests."""
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


class TestRunHookScript:
    """Test run_hook_script() (lines 31-83)."""

    def test_no_script_returns_zero(self):
        from sagent.container import run_hook_script

        with tempfile.TemporaryDirectory() as td:
            result = run_async(
                run_hook_script("t1", Path(td), "setup.sh", "img:latest")
            )
            assert result == 0

    @patch("sagent.container.asyncio.create_subprocess_exec")
    def test_script_runs_with_log_file(self, mock_exec):
        from sagent.container import run_hook_script

        mock_proc = AsyncMock()
        mock_proc.wait = AsyncMock(return_value=0)
        mock_exec.return_value = mock_proc

        with tempfile.TemporaryDirectory() as td:
            script = Path(td) / "setup.sh"
            script.write_text("#!/bin/bash\necho hi")
            log_path = os.path.join(td, "log.txt")
            # Create empty log file
            Path(log_path).touch()

            result = run_async(
                run_hook_script(
                    "t1",
                    Path(td),
                    "setup.sh",
                    "img:latest",
                    env={"FOO": "bar"},
                    log_file=log_path,
                )
            )
            assert result == 0

    @patch("sagent.container.asyncio.create_subprocess_exec")
    def test_script_runs_without_log_file(self, mock_exec):
        from sagent.container import run_hook_script

        mock_proc = AsyncMock()
        mock_proc.wait = AsyncMock(return_value=0)
        mock_exec.return_value = mock_proc

        with tempfile.TemporaryDirectory() as td:
            script = Path(td) / "teardown.sh"
            script.write_text("#!/bin/bash\necho bye")

            result = run_async(
                run_hook_script("t1", Path(td), "teardown.sh", "img:latest")
            )
            assert result == 0

    @patch("sagent.container.asyncio.create_subprocess_exec")
    def test_script_nonzero_exit(self, mock_exec):
        from sagent.container import run_hook_script

        mock_proc = AsyncMock()
        mock_proc.wait = AsyncMock(return_value=1)
        mock_exec.return_value = mock_proc

        with tempfile.TemporaryDirectory() as td:
            script = Path(td) / "setup.sh"
            script.write_text("#!/bin/bash\nexit 1")

            result = run_async(
                run_hook_script("t1", Path(td), "setup.sh", "img:latest")
            )
            assert result == 1

    @patch("sagent.container.asyncio.create_subprocess_exec")
    def test_script_exception_returns_neg1(self, mock_exec):
        from sagent.container import run_hook_script

        mock_exec.side_effect = OSError("no podman")

        with tempfile.TemporaryDirectory() as td:
            script = Path(td) / "setup.sh"
            script.write_text("#!/bin/bash\necho hi")

            result = run_async(
                run_hook_script("t1", Path(td), "setup.sh", "img:latest")
            )
            assert result == -1


class TestRunPodmanTask:
    """Test run_podman_task() with various GPU types and configurations."""

    def _make_proc(self, exit_code=0):
        proc = AsyncMock()
        proc.wait = AsyncMock(return_value=exit_code)
        proc.communicate = AsyncMock(return_value=(b"", b""))
        proc.returncode = exit_code
        return proc

    @patch("sagent.container.asyncio.create_subprocess_exec")
    @patch("sagent.container.platform.system", return_value="Linux")
    def test_basic_linux_run(self, mock_sys, mock_exec):
        from sagent.container import run_podman_task

        mock_exec.return_value = self._make_proc(0)

        with tempfile.TemporaryDirectory() as td:
            log_file = os.path.join(td, "task.log")
            Path(log_file).touch()

            result = run_async(
                run_podman_task(
                    task_id="t1",
                    bundle_path=td,
                    log_file=log_file,
                    resources={"cpu_cores": 2, "ram_gb": 4.0},
                    entrypoint=["python", "main.py"],
                )
            )
            assert result == 0

            # Verify --network host is present (Linux)
            cmd_args = mock_exec.call_args_list[-1]
            cmd_list = cmd_args[0]
            assert "--network" in cmd_list
            assert "host" in cmd_list

    @patch("sagent.container.asyncio.create_subprocess_exec")
    @patch("sagent.container.platform.system", return_value="Darwin")
    def test_macos_no_network_host(self, mock_sys, mock_exec):
        from sagent.container import run_podman_task

        mock_exec.return_value = self._make_proc(0)

        with tempfile.TemporaryDirectory() as td:
            log_file = os.path.join(td, "task.log")
            Path(log_file).touch()

            result = run_async(
                run_podman_task(
                    task_id="t2",
                    bundle_path=td,
                    log_file=log_file,
                    resources={"cpu_cores": 1, "ram_gb": 2.0},
                    entrypoint=["echo", "hi"],
                )
            )
            assert result == 0

    @patch(
        "sagent.container.get_gpu_info", return_value=(None, None, "NVIDIA", None, None)
    )
    @patch("sagent.container.asyncio.create_subprocess_exec")
    @patch("sagent.container.platform.system", return_value="Linux")
    def test_gpu_nvidia(self, mock_sys, mock_exec, mock_gpu):
        from sagent.container import run_podman_task

        mock_exec.return_value = self._make_proc(0)

        with tempfile.TemporaryDirectory() as td:
            log_file = os.path.join(td, "task.log")
            Path(log_file).touch()

            result = run_async(
                run_podman_task(
                    task_id="t3",
                    bundle_path=td,
                    log_file=log_file,
                    resources={"gpu_type": "NVIDIA"},
                    entrypoint=["python", "train.py"],
                )
            )
            assert result == 0
            cmd = mock_exec.call_args_list[-1][0]
            assert "nvidia.com/gpu=all" in cmd

    @patch("sagent.container.os.stat")
    @patch("sagent.container.asyncio.create_subprocess_exec")
    @patch("sagent.container.platform.system", return_value="Linux")
    def test_gpu_amd(self, mock_sys, mock_exec, mock_stat):
        from sagent.container import run_podman_task

        # Mock os.stat to return a gid
        stat_result = MagicMock()
        stat_result.st_gid = 44
        mock_stat.return_value = stat_result

        mock_exec.return_value = self._make_proc(0)

        with tempfile.TemporaryDirectory() as td:
            log_file = os.path.join(td, "task.log")
            Path(log_file).touch()

            result = run_async(
                run_podman_task(
                    task_id="t4",
                    bundle_path=td,
                    log_file=log_file,
                    resources={"gpu_type": "AMD"},
                    entrypoint=["python", "train.py"],
                )
            )
            assert result == 0
            cmd = mock_exec.call_args_list[-1][0]
            assert "/dev/kfd" in cmd
            assert "/dev/dri" in cmd

    @patch("sagent.container.asyncio.create_subprocess_exec")
    @patch("sagent.container.platform.system", return_value="Linux")
    def test_gpu_intel(self, mock_sys, mock_exec):
        from sagent.container import run_podman_task

        mock_exec.return_value = self._make_proc(0)

        with tempfile.TemporaryDirectory() as td:
            log_file = os.path.join(td, "task.log")
            Path(log_file).touch()

            result = run_async(
                run_podman_task(
                    task_id="t5",
                    bundle_path=td,
                    log_file=log_file,
                    resources={"gpu_type": "INTEL"},
                    entrypoint=["python", "train.py"],
                )
            )
            assert result == 0
            cmd = mock_exec.call_args_list[-1][0]
            assert "/dev/dri" in cmd

    @patch("sagent.container.asyncio.create_subprocess_exec")
    @patch("sagent.container.platform.system", return_value="Darwin")
    def test_gpu_apple_on_darwin(self, mock_sys, mock_exec):
        from sagent.container import run_podman_task

        mock_exec.return_value = self._make_proc(0)

        with tempfile.TemporaryDirectory() as td:
            log_file = os.path.join(td, "task.log")
            Path(log_file).touch()

            result = run_async(
                run_podman_task(
                    task_id="t6",
                    bundle_path=td,
                    log_file=log_file,
                    resources={"gpu_type": "APPLE"},
                    entrypoint=["python", "train.py"],
                )
            )
            assert result == 0

    @patch("sagent.container.asyncio.create_subprocess_exec")
    @patch("sagent.container.platform.system", return_value="Linux")
    def test_gpu_apple_on_linux_warns(self, mock_sys, mock_exec):
        from sagent.container import run_podman_task

        mock_exec.return_value = self._make_proc(0)

        with tempfile.TemporaryDirectory() as td:
            log_file = os.path.join(td, "task.log")
            Path(log_file).touch()

            result = run_async(
                run_podman_task(
                    task_id="t7",
                    bundle_path=td,
                    log_file=log_file,
                    resources={"gpu_type": "APPLE"},
                    entrypoint=["python", "train.py"],
                )
            )
            assert result == 0

    @patch(
        "sagent.container.get_gpu_info", return_value=(None, None, "NVIDIA", None, None)
    )
    @patch("sagent.container.asyncio.create_subprocess_exec")
    @patch("sagent.container.platform.system", return_value="Linux")
    def test_gpu_any_maps_to_local(self, mock_sys, mock_exec, mock_gpu):
        from sagent.container import run_podman_task

        mock_exec.return_value = self._make_proc(0)

        with tempfile.TemporaryDirectory() as td:
            log_file = os.path.join(td, "task.log")
            Path(log_file).touch()

            result = run_async(
                run_podman_task(
                    task_id="t8",
                    bundle_path=td,
                    log_file=log_file,
                    resources={"gpu_type": "ANY"},
                    entrypoint=["python", "train.py"],
                )
            )
            assert result == 0
            # Should have resolved to NVIDIA
            cmd = mock_exec.call_args_list[-1][0]
            assert "nvidia.com/gpu=all" in cmd

    @patch("sagent.container.asyncio.create_subprocess_exec")
    @patch("sagent.container.platform.system", return_value="Linux")
    def test_gpu_unknown_type(self, mock_sys, mock_exec):
        from sagent.container import run_podman_task

        mock_exec.return_value = self._make_proc(0)

        with tempfile.TemporaryDirectory() as td:
            log_file = os.path.join(td, "task.log")
            Path(log_file).touch()

            result = run_async(
                run_podman_task(
                    task_id="t9",
                    bundle_path=td,
                    log_file=log_file,
                    resources={"gpu_type": "TPU"},
                    entrypoint=["python", "train.py"],
                )
            )
            assert result == 0

    @patch("sagent.container.asyncio.create_subprocess_exec")
    @patch("sagent.container.platform.system", return_value="Linux")
    def test_volume_mounts(self, mock_sys, mock_exec):
        from sagent.container import run_podman_task

        mock_exec.return_value = self._make_proc(0)

        with tempfile.TemporaryDirectory() as td:
            log_file = os.path.join(td, "task.log")
            Path(log_file).touch()

            result = run_async(
                run_podman_task(
                    task_id="t10",
                    bundle_path=td,
                    log_file=log_file,
                    resources={"cpu_cores": 1, "ram_gb": 1.0},
                    entrypoint=["echo"],
                    volumes=[
                        {"host": "/data", "container": "/mnt/data", "mode": "ro"},
                        {"host": "/models", "container": "/mnt/models"},
                    ],
                    env={"KEY": "val"},
                )
            )
            assert result == 0

    @patch("sagent.container.asyncio.create_subprocess_exec")
    @patch("sagent.container.platform.system", return_value="Linux")
    def test_dockerfile_build(self, mock_sys, mock_exec):
        from sagent.container import run_podman_task

        build_proc = self._make_proc(0)
        run_proc = self._make_proc(0)
        cleanup_proc = self._make_proc(0)
        mock_exec.side_effect = [build_proc, run_proc, cleanup_proc]

        with tempfile.TemporaryDirectory() as td:
            # Create a Dockerfile in bundle
            (Path(td) / "Dockerfile").write_text("FROM python:3.11\n")
            log_file = os.path.join(td, "task.log")
            Path(log_file).touch()

            result = run_async(
                run_podman_task(
                    task_id="t11",
                    bundle_path=td,
                    log_file=log_file,
                    resources={},
                    entrypoint=["python", "app.py"],
                )
            )
            assert result == 0

    @patch("sagent.container.asyncio.create_subprocess_exec")
    @patch("sagent.container.platform.system", return_value="Linux")
    def test_dockerfile_build_failure(self, mock_sys, mock_exec):
        from sagent.container import run_podman_task

        build_proc = self._make_proc(1)  # build fails
        mock_exec.return_value = build_proc

        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "Dockerfile").write_text("FROM bad:image\n")
            log_file = os.path.join(td, "task.log")
            Path(log_file).touch()

            result = run_async(
                run_podman_task(
                    task_id="t12",
                    bundle_path=td,
                    log_file=log_file,
                    resources={},
                    entrypoint=["python", "app.py"],
                )
            )
            assert result == 1

    @patch("sagent.container.asyncio.create_subprocess_exec")
    @patch("sagent.container.platform.system", return_value="Linux")
    def test_synthetic_dockerfile_from_requirements(self, mock_sys, mock_exec):
        from sagent.container import run_podman_task

        build_proc = self._make_proc(0)
        run_proc = self._make_proc(0)
        cleanup_proc = self._make_proc(0)
        mock_exec.side_effect = [build_proc, run_proc, cleanup_proc]

        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "requirements.txt").write_text("numpy\n")
            log_file = os.path.join(td, "task.log")
            Path(log_file).touch()

            result = run_async(
                run_podman_task(
                    task_id="t13",
                    bundle_path=td,
                    log_file=log_file,
                    resources={},
                    entrypoint=["python", "app.py"],
                )
            )
            assert result == 0

    @patch("sagent.container.asyncio.create_subprocess_exec")
    @patch("sagent.container.platform.system", return_value="Linux")
    def test_image_pull_when_no_dockerfile(self, mock_sys, mock_exec):
        from sagent.container import run_podman_task

        # image exists check (returncode=1 triggers pull) -> pull -> run
        exists_proc = self._make_proc(1)
        pull_proc = self._make_proc(0)
        run_proc = self._make_proc(0)
        mock_exec.side_effect = [exists_proc, pull_proc, run_proc]

        with tempfile.TemporaryDirectory() as td:
            log_file = os.path.join(td, "task.log")
            Path(log_file).touch()

            result = run_async(
                run_podman_task(
                    task_id="t14",
                    bundle_path=td,
                    log_file=log_file,
                    resources={"image": "custom:v1"},
                    entrypoint=["echo", "hi"],
                )
            )
            assert result == 0
            # Pull call should be present
            pull_calls = [c for c in mock_exec.call_args_list if "pull" in c[0]]
            assert len(pull_calls) > 0

    @patch("sagent.container.asyncio.create_subprocess_exec")
    @patch("sagent.container.platform.system", return_value="Linux")
    def test_retry_on_failure(self, mock_sys, mock_exec):
        from sagent.container import run_podman_task

        fail_proc = self._make_proc(1)
        rm_proc = self._make_proc(0)
        ok_proc = self._make_proc(0)
        mock_exec.side_effect = [fail_proc, rm_proc, ok_proc]

        with tempfile.TemporaryDirectory() as td:
            log_file = os.path.join(td, "task.log")
            Path(log_file).touch()

            result = run_async(
                run_podman_task(
                    task_id="t15",
                    bundle_path=td,
                    log_file=log_file,
                    resources={},
                    entrypoint=["python", "run.py"],
                    max_retries=1,
                    retry_delay=0,
                )
            )
            assert result == 0

    @patch("sagent.container.asyncio.create_subprocess_exec")
    @patch("sagent.container.platform.system", return_value="Linux")
    def test_execution_exception(self, mock_sys, mock_exec):
        from sagent.container import run_podman_task

        mock_exec.side_effect = OSError("podman not found")

        with tempfile.TemporaryDirectory() as td:
            log_file = os.path.join(td, "task.log")
            Path(log_file).touch()

            result = run_async(
                run_podman_task(
                    task_id="t16",
                    bundle_path=td,
                    log_file=log_file,
                    resources={},
                    entrypoint=["echo"],
                )
            )
            assert result == -1

    @patch("sagent.container.asyncio.create_subprocess_exec")
    @patch("sagent.container.platform.system", return_value="Linux")
    def test_build_exception(self, mock_sys, mock_exec):
        from sagent.container import run_podman_task

        mock_exec.side_effect = OSError("podman not found")

        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "Dockerfile").write_text("FROM python:3\n")
            log_file = os.path.join(td, "task.log")
            Path(log_file).touch()

            result = run_async(
                run_podman_task(
                    task_id="t17",
                    bundle_path=td,
                    log_file=log_file,
                    resources={},
                    entrypoint=["echo"],
                )
            )
            assert result == -1

    @patch("sagent.container.asyncio.create_subprocess_exec")
    @patch("sagent.container.platform.system", return_value="Linux")
    def test_synthetic_dockerfile_cleanup_on_build_exception(self, mock_sys, mock_exec):
        from sagent.container import run_podman_task

        mock_exec.side_effect = OSError("fail")

        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "requirements.txt").write_text("torch\n")
            log_file = os.path.join(td, "task.log")
            Path(log_file).touch()

            result = run_async(
                run_podman_task(
                    task_id="t18",
                    bundle_path=td,
                    log_file=log_file,
                    resources={},
                    entrypoint=["echo"],
                )
            )
            assert result == -1
            # Synthetic Dockerfile should be cleaned up
            assert not (Path(td) / "Dockerfile").exists()


class TestStopPodmanTask:
    """Test stop_podman_task() (lines 347-370)."""

    def test_stop_success(self):
        from sagent.container import stop_podman_task

        proc = AsyncMock()
        proc.communicate = AsyncMock(return_value=(b"", b""))
        proc.returncode = 0

        with patch(
            "sagent.container.asyncio.create_subprocess_exec", return_value=proc
        ):
            result = run_async(stop_podman_task("t1"))
            assert result is True

    def test_stop_failure(self):
        from sagent.container import stop_podman_task

        proc = AsyncMock()
        proc.communicate = AsyncMock(return_value=(b"", b"error"))
        proc.returncode = 1

        with patch(
            "sagent.container.asyncio.create_subprocess_exec", return_value=proc
        ):
            result = run_async(stop_podman_task("t1"))
            assert result is False

    def test_stop_exception(self):
        from sagent.container import stop_podman_task

        with patch(
            "sagent.container.asyncio.create_subprocess_exec",
            side_effect=OSError("no podman"),
        ):
            result = run_async(stop_podman_task("t1"))
            assert result is False


class TestPauseUnpauseContainer:
    """Test pause_container() and unpause_container() (lines 396-426)."""

    def test_pause_success(self):
        from sagent.container import pause_container

        proc = AsyncMock()
        proc.communicate = AsyncMock(return_value=(b"", b""))
        proc.returncode = 0

        with patch(
            "sagent.container.asyncio.create_subprocess_exec", return_value=proc
        ):
            assert run_async(pause_container("t1")) is True

    def test_pause_failure(self):
        from sagent.container import pause_container

        proc = AsyncMock()
        proc.communicate = AsyncMock(return_value=(b"", b"err"))
        proc.returncode = 1

        with patch(
            "sagent.container.asyncio.create_subprocess_exec", return_value=proc
        ):
            assert run_async(pause_container("t1")) is False

    def test_pause_exception(self):
        from sagent.container import pause_container

        with patch(
            "sagent.container.asyncio.create_subprocess_exec",
            side_effect=OSError("fail"),
        ):
            assert run_async(pause_container("t1")) is False

    def test_unpause_success(self):
        from sagent.container import unpause_container

        proc = AsyncMock()
        proc.communicate = AsyncMock(return_value=(b"", b""))
        proc.returncode = 0

        with patch(
            "sagent.container.asyncio.create_subprocess_exec", return_value=proc
        ):
            assert run_async(unpause_container("t1")) is True

    def test_unpause_failure(self):
        from sagent.container import unpause_container

        proc = AsyncMock()
        proc.communicate = AsyncMock(return_value=(b"", b"err"))
        proc.returncode = 1

        with patch(
            "sagent.container.asyncio.create_subprocess_exec", return_value=proc
        ):
            assert run_async(unpause_container("t1")) is False

    def test_unpause_exception(self):
        from sagent.container import unpause_container

        with patch(
            "sagent.container.asyncio.create_subprocess_exec",
            side_effect=OSError("fail"),
        ):
            assert run_async(unpause_container("t1")) is False


class TestCheckContainerHealth:
    """Test check_container_health() (lines 436-465)."""

    def test_health_running(self):
        from sagent.container import check_container_health

        proc = AsyncMock()
        proc.communicate = AsyncMock(return_value=(b"true|running|1234", b""))
        proc.returncode = 0

        with patch(
            "sagent.container.asyncio.create_subprocess_exec", return_value=proc
        ):
            result = run_async(check_container_health("t1"))
            assert result["running"] is True
            assert result["status"] == "running"
            assert result["pid"] == 1234

    def test_health_not_found(self):
        from sagent.container import check_container_health

        proc = AsyncMock()
        proc.communicate = AsyncMock(return_value=(b"", b"not found"))
        proc.returncode = 1

        with patch(
            "sagent.container.asyncio.create_subprocess_exec", return_value=proc
        ):
            result = run_async(check_container_health("t1"))
            assert result["running"] is False
            assert result["status"] == "not_found"

    def test_health_exception(self):
        from sagent.container import check_container_health

        with patch(
            "sagent.container.asyncio.create_subprocess_exec",
            side_effect=OSError("fail"),
        ):
            result = run_async(check_container_health("t1"))
            assert result["status"] == "error"


class TestListSageContainers:
    """Test list_sage_containers() (lines 475-516)."""

    def test_list_containers(self):
        from sagent.container import list_sage_containers

        output = b"sagent-task-abc|Up 5 minutes|2024-01-01\nsagent-hook-xyz-setup|Running|2024-01-01\n"
        proc = AsyncMock()
        proc.communicate = AsyncMock(return_value=(output, b""))
        proc.returncode = 0

        with patch(
            "sagent.container.asyncio.create_subprocess_exec", return_value=proc
        ):
            result = run_async(list_sage_containers())
            assert len(result) == 2
            assert result[0]["task_id"] == "abc"
            assert result[1]["task_id"] == "xyz"

    def test_list_empty(self):
        from sagent.container import list_sage_containers

        proc = AsyncMock()
        proc.communicate = AsyncMock(return_value=(b"", b""))
        proc.returncode = 0

        with patch(
            "sagent.container.asyncio.create_subprocess_exec", return_value=proc
        ):
            result = run_async(list_sage_containers())
            assert result == []

    def test_list_exception(self):
        from sagent.container import list_sage_containers

        with patch(
            "sagent.container.asyncio.create_subprocess_exec",
            side_effect=OSError("fail"),
        ):
            result = run_async(list_sage_containers())
            assert result == []


class TestCleanupOldContainers:
    """Test cleanup_old_containers() (lines 543-573)."""

    def test_cleanup_removes_exited(self):
        from sagent.container import cleanup_old_containers

        ps_output = (
            b"sagent-task-old|Exited (0) 2 days ago\nsagent-task-running|Up 1 hour\n"
        )
        ps_proc = AsyncMock()
        ps_proc.communicate = AsyncMock(return_value=(ps_output, b""))
        ps_proc.returncode = 0

        rm_proc = AsyncMock()
        rm_proc.wait = AsyncMock(return_value=None)
        rm_proc.returncode = 0

        call_count = 0

        async def mock_exec(*args, **kwargs):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                return ps_proc
            return rm_proc

        with patch(
            "sagent.container.asyncio.create_subprocess_exec", side_effect=mock_exec
        ):
            result = run_async(cleanup_old_containers())
            assert result == 1

    def test_cleanup_stopped_containers(self):
        from sagent.container import cleanup_old_containers

        ps_output = b"sagent-task-x|stopped\n"
        ps_proc = AsyncMock()
        ps_proc.communicate = AsyncMock(return_value=(ps_output, b""))
        ps_proc.returncode = 0

        rm_proc = AsyncMock()
        rm_proc.wait = AsyncMock(return_value=None)
        rm_proc.returncode = 0

        procs = [ps_proc, rm_proc]
        idx = 0

        async def mock_exec(*args, **kwargs):
            nonlocal idx
            p = procs[idx]
            idx += 1
            return p

        with patch(
            "sagent.container.asyncio.create_subprocess_exec", side_effect=mock_exec
        ):
            result = run_async(cleanup_old_containers())
            assert result == 1

    def test_cleanup_exception(self):
        from sagent.container import cleanup_old_containers

        with patch(
            "sagent.container.asyncio.create_subprocess_exec",
            side_effect=OSError("fail"),
        ):
            result = run_async(cleanup_old_containers())
            assert result == 0


class TestIsTaskStale:
    """Test is_task_stale() (lines 587-629)."""

    def test_stale_task(self):
        from sagent.container import is_task_stale

        # Return a timestamp from 48 hours ago
        from datetime import datetime, timezone, timedelta

        old_time = (datetime.now(timezone.utc) - timedelta(hours=48)).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )

        proc = AsyncMock()
        proc.communicate = AsyncMock(return_value=(old_time.encode(), b""))
        proc.returncode = 0

        with patch(
            "sagent.container.asyncio.create_subprocess_exec", return_value=proc
        ):
            result = run_async(is_task_stale("t1", max_hours=24.0))
            assert result is True

    def test_not_stale_task(self):
        from sagent.container import is_task_stale
        from datetime import datetime, timezone

        recent = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        proc = AsyncMock()
        proc.communicate = AsyncMock(return_value=(recent.encode(), b""))
        proc.returncode = 0

        with patch(
            "sagent.container.asyncio.create_subprocess_exec", return_value=proc
        ):
            result = run_async(is_task_stale("t1", max_hours=24.0))
            assert result is False

    def test_stale_with_microseconds(self):
        from sagent.container import is_task_stale
        from datetime import datetime, timezone, timedelta

        old_time = (datetime.now(timezone.utc) - timedelta(hours=48)).strftime(
            "%Y-%m-%dT%H:%M:%S.123456Z"
        )

        proc = AsyncMock()
        proc.communicate = AsyncMock(return_value=(old_time.encode(), b""))
        proc.returncode = 0

        with patch(
            "sagent.container.asyncio.create_subprocess_exec", return_value=proc
        ):
            result = run_async(is_task_stale("t1", max_hours=24.0))
            assert result is True

    def test_stale_zero_timestamp(self):
        from sagent.container import is_task_stale

        proc = AsyncMock()
        proc.communicate = AsyncMock(return_value=(b"0001-01-01T00:00:00Z", b""))
        proc.returncode = 0

        with patch(
            "sagent.container.asyncio.create_subprocess_exec", return_value=proc
        ):
            result = run_async(is_task_stale("t1"))
            assert result is False

    def test_stale_container_not_found(self):
        from sagent.container import is_task_stale

        proc = AsyncMock()
        proc.communicate = AsyncMock(return_value=(b"", b"not found"))
        proc.returncode = 1

        with patch(
            "sagent.container.asyncio.create_subprocess_exec", return_value=proc
        ):
            result = run_async(is_task_stale("t1"))
            assert result is False

    def test_stale_exception(self):
        from sagent.container import is_task_stale

        with patch(
            "sagent.container.asyncio.create_subprocess_exec",
            side_effect=OSError("fail"),
        ):
            result = run_async(is_task_stale("t1"))
            assert result is False
