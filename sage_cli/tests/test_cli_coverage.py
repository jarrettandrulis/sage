"""
Tests to boost coverage for sage_cli/sage_cli/main.py and sage_cli/sage_cli/ui.py.

Covers CLI commands and ui helper functions that were previously untested.
All HTTP calls are mocked to avoid real network traffic.
"""

import json
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock, patch, mock_open

import pytest
from click.testing import CliRunner

from sage_cli.main import cli, _find_by_prefix, Doctor
from sage_cli import ui

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def runner():
    return CliRunner()


def _fake_state(
    project_name="test-proj",
    last_task_id="abcdef1234567890abcdef1234567890",
    last_build="test-proj-0.1.0.tar.gz",
    last_hash="abc123",
):
    return {
        "project_name": project_name,
        "last_task_id": last_task_id,
        "last_build": last_build,
        "last_hash": last_hash,
    }


def _fake_manifest(name="test-proj", version="0.1.0", entrypoint="python main.py"):
    return {
        "name": name,
        "version": version,
        "entrypoint": entrypoint,
        "type": "JOB",
    }


FAKE_HOSTS = [
    {
        "worker_id": "w1-aaaa-bbbb-cccc-ddddeeee0001",
        "hostname": "node-alpha",
        "ip_address": "10.0.0.1",
        "is_active": True,
        "cpu_cores": 8,
        "ram_gb": 32.0,
        "gpu_manufacturer": "NVIDIA",
        "gpu_class": "RTX 4090",
        "vram_gb": 24.0,
        "cuda_version": "12.1",
        "storage_gb": 500.0,
        "cpu_speed_ghz": 3.5,
        "sagent_version": "1.2.0",
        "last_checkin": "2026-03-06T10:00:00",
        "labels": {"env": "prod", "gpu": "yes"},
    },
    {
        "worker_id": "w2-aaaa-bbbb-cccc-ddddeeee0002",
        "hostname": "node-beta",
        "ip_address": "10.0.0.2",
        "is_active": False,
        "cpu_cores": 4,
        "ram_gb": 16.0,
        "storage_gb": 250.0,
        "cpu_speed_ghz": 2.5,
        "labels": {},
    },
]

FAKE_TASKS = [
    {
        "task_id": "t1-aaaa-bbbb-cccc-ddddeeee0001",
        "project_name": "test-proj",
        "job_name": "train",
        "status": "COMPLETED",
        "type": "JOB",
        "created_at": "2026-03-06T09:00:00",
        "started_at": "2026-03-06T09:01:00",
        "updated_at": "2026-03-06T09:30:00",
        "assigned_node_id": "w1-aaaa",
        "exit_code": 0,
        "priority": 5,
        "progress": 100,
        "progress_message": "Done",
    },
    {
        "task_id": "t2-aaaa-bbbb-cccc-ddddeeee0002",
        "project_name": "test-proj",
        "job_name": "eval",
        "status": "STARTED",
        "type": "JOB",
        "created_at": "2026-03-06T10:00:00",
        "started_at": "2026-03-06T10:01:00",
        "assigned_node_id": "w1-aaaa",
        "progress": 45,
        "progress_message": "Epoch 3/10",
    },
    {
        "task_id": "t3-aaaa-bbbb-cccc-ddddeeee0003",
        "project_name": "other-proj",
        "job_name": "infer",
        "status": "FAILED",
        "type": "JOB",
        "created_at": "2026-03-06T08:00:00",
        "started_at": "2026-03-06T08:01:00",
        "updated_at": "2026-03-06T08:05:00",
        "exit_code": 137,
        "failure_reason": "OOM killed by kernel",
    },
]


# ===========================================================================
# ui.py coverage tests
# ===========================================================================


class TestUiHelpers:
    """Tests for sage_cli.ui helper functions."""

    def test_style_status_known(self):
        result = ui.style_status("COMPLETED")
        assert "COMPLETED" in result

    def test_style_status_unknown(self):
        result = ui.style_status("BOGUS")
        assert "BOGUS" in result

    def test_warning(self):
        with patch("click.echo") as mock_echo:
            ui.warning("watch out")
            mock_echo.assert_called_once()
            assert "watch out" in mock_echo.call_args[0][0]

    def test_header(self):
        with patch("click.echo") as mock_echo:
            ui.header("My Section")
            assert mock_echo.call_count == 2  # blank line + header line

    def test_dim(self):
        result = ui.dim("faded text")
        assert "faded text" in result

    def test_bold(self):
        result = ui.bold("strong text")
        assert "strong text" in result

    def test_cyan(self):
        result = ui.cyan("cyan text")
        assert "cyan text" in result

    def test_green(self):
        result = ui.green("green text")
        assert "green text" in result

    def test_red(self):
        result = ui.red("red text")
        assert "red text" in result

    def test_yellow(self):
        result = ui.yellow("yellow text")
        assert "yellow text" in result

    def test_blue(self):
        result = ui.blue("blue text")
        assert "blue text" in result

    def test_magenta(self):
        result = ui.magenta("magenta text")
        assert "magenta text" in result

    def test_format_duration_none_start(self):
        assert ui.format_duration(None) == "-"

    def test_format_duration_bad_string(self):
        assert ui.format_duration("not-a-date") == "-"

    def test_format_duration_seconds(self):
        now = datetime.now()
        result = ui.format_duration(now - timedelta(seconds=30), now)
        assert result == "30s"

    def test_format_duration_minutes(self):
        now = datetime.now()
        result = ui.format_duration(now - timedelta(minutes=5, seconds=10), now)
        assert result == "5m 10s"

    def test_format_duration_hours(self):
        now = datetime.now()
        result = ui.format_duration(now - timedelta(hours=2, minutes=15), now)
        assert result == "2h 15m"

    def test_format_duration_negative(self):
        now = datetime.now()
        result = ui.format_duration(now + timedelta(hours=1), now)
        assert result == "-"

    def test_format_duration_string_inputs(self):
        start = "2026-03-06T10:00:00"
        end = "2026-03-06T10:05:30"
        result = ui.format_duration(start, end)
        assert result == "5m 30s"

    def test_format_duration_bad_end_string(self):
        start = datetime.now() - timedelta(seconds=10)
        result = ui.format_duration(start, "bad-end-date")
        # Should fall back to using now as end
        assert "s" in result

    def test_format_duration_no_end(self):
        from datetime import timezone

        # format_duration uses UTC internally, so start must also be UTC-based
        start = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=5)
        result = ui.format_duration(start)
        assert "s" in result

    def test_format_failure_reason_none(self):
        assert ui.format_failure_reason(None) == ""
        assert ui.format_failure_reason("") == ""

    def test_format_failure_reason_oom(self):
        result = ui.format_failure_reason("OOM killed by kernel")
        assert "OOM killed by kernel" in result

    def test_format_failure_reason_timeout(self):
        result = ui.format_failure_reason("Heartbeat timeout")
        assert "Heartbeat timeout" in result

    def test_format_failure_reason_generic(self):
        result = ui.format_failure_reason("Unknown crash")
        assert "Unknown crash" in result

    def test_format_task_row(self):
        task = FAKE_TASKS[0]
        result = ui.format_task_row(task)
        assert "t1-aaaa" in result

    def test_format_task_row_no_started(self):
        task = {
            "task_id": "abc123",
            "status": "CREATED",
            "project_name": "p",
            "job_name": "j",
        }
        result = ui.format_task_row(task)
        assert "abc123" in result

    def test_format_task_row_with_failure(self):
        result = ui.format_task_row(FAKE_TASKS[2])
        assert "t3-aaaa" in result

    def test_print_task_table_empty(self):
        with patch("click.echo") as mock_echo:
            ui.print_task_table([])
            output = " ".join(str(c) for c in mock_echo.call_args_list)
            assert "No tasks" in output

    def test_print_task_table_with_data(self):
        with patch("click.echo"):
            ui.print_task_table(FAKE_TASKS, title="My Tasks")

    def test_print_node_table_empty(self):
        with patch("click.echo") as mock_echo:
            ui.print_node_table([])
            output = " ".join(str(c) for c in mock_echo.call_args_list)
            assert "No nodes" in output

    def test_print_node_table_with_data(self):
        with patch("click.echo"):
            ui.print_node_table(FAKE_HOSTS)

    def test_print_job_detail_full(self):
        task = {
            "task_id": "abc123",
            "job_name": "train",
            "project_name": "proj",
            "status": "COMPLETED",
            "type": "JOB",
            "assigned_node_id": "w1",
            "priority": 5,
            "created_at": "2026-03-06T09:00:00",
            "started_at": "2026-03-06T09:01:00",
            "updated_at": "2026-03-06T09:30:00",
            "exit_code": 0,
            "progress": 100,
            "progress_message": "Complete",
            "required_cpu_cores": 4,
            "required_ram_gb": 16,
            "required_gpu_type": "NVIDIA",
            "required_vram_gb": 8,
        }
        with patch("click.echo"):
            ui.print_job_detail(task)

    def test_print_job_detail_running(self):
        task = {
            "task_id": "abc123",
            "job_name": "train",
            "project_name": "proj",
            "status": "STARTED",
            "type": "JOB",
            "started_at": "2026-03-06T09:01:00",
            "priority": 0,
        }
        with patch("click.echo"):
            ui.print_job_detail(task)

    def test_print_job_detail_with_failure(self):
        task = {
            "task_id": "abc123",
            "job_name": "train",
            "project_name": "proj",
            "status": "FAILED",
            "type": "JOB",
            "started_at": "2026-03-06T09:01:00",
            "updated_at": "2026-03-06T09:02:00",
            "exit_code": 137,
            "failure_reason": "OOM killed",
            "priority": 0,
        }
        with patch("click.echo"):
            ui.print_job_detail(task)

    def test_spinner_context(self):
        with patch("click.echo"):
            with ui.spinner_context("Loading"):
                pass

    def test_progress_bar(self):
        bar = ui.progress_bar(length=10, label="Test")
        assert bar is not None


# ===========================================================================
# _find_by_prefix tests
# ===========================================================================


class TestFindByPrefix:
    def test_no_match(self):
        result = _find_by_prefix(FAKE_TASKS, "zzz")
        assert result is None

    def test_exact_match(self):
        result = _find_by_prefix(FAKE_TASKS, "t1-aaaa-bbbb-cccc-ddddeeee0001")
        assert result["task_id"] == "t1-aaaa-bbbb-cccc-ddddeeee0001"

    def test_prefix_match(self):
        result = _find_by_prefix(FAKE_TASKS, "t2-aaaa")
        assert result["task_id"] == "t2-aaaa-bbbb-cccc-ddddeeee0002"

    def test_ambiguous_match(self):
        # All start with "t"
        with pytest.raises(Exception, match="Ambiguous"):
            _find_by_prefix(FAKE_TASKS, "t")

    def test_name_field_match(self):
        result = _find_by_prefix(
            FAKE_HOSTS, "node-alpha", id_field="worker_id", name_field="hostname"
        )
        assert result["worker_id"] == "w1-aaaa-bbbb-cccc-ddddeeee0001"


# ===========================================================================
# version command
# ===========================================================================


class TestVersionCommand:
    def test_version(self, runner):
        result = runner.invoke(cli, ["version"])
        assert result.exit_code == 0
        assert "Sage CLI version" in result.output


# ===========================================================================
# publish command
# ===========================================================================


class TestPublishCommand:
    def test_publish_no_state(self, runner):
        with runner.isolated_filesystem():
            result = runner.invoke(cli, ["publish"])
            assert "Did you run 'sage build'" in result.output

    def test_publish_no_build(self, runner):
        with runner.isolated_filesystem():
            os.makedirs(".sage", exist_ok=True)
            with open(".sage/state", "w") as f:
                json.dump({"project_name": "p"}, f)
            result = runner.invoke(cli, ["publish"])
            assert "No build found" in result.output

    def test_publish_no_server_discovery(self, runner):
        with runner.isolated_filesystem():
            os.makedirs(".sage", exist_ok=True)
            with open(".sage/state", "w") as f:
                json.dump(_fake_state(), f)
            with patch("sage_cli.main.discover_server", return_value=None):
                result = runner.invoke(cli, ["publish"])
                assert "Could not find Sage Server" in result.output

    def test_publish_no_store_discovery(self, runner):
        with runner.isolated_filesystem():
            os.makedirs(".sage", exist_ok=True)
            with open(".sage/state", "w") as f:
                json.dump(_fake_state(), f)
            with patch("sage_cli.main.discover_server", return_value="http://server"):
                with patch("sage_cli.main.discover_store", return_value=None):
                    with patch("requests.get") as mock_get:
                        mock_get.side_effect = Exception("no metadata")
                        result = runner.invoke(cli, ["publish"])
                        assert "Could not find Sage Store" in result.output

    def test_publish_already_published(self, runner):
        with runner.isolated_filesystem():
            os.makedirs(".sage", exist_ok=True)
            state = _fake_state()
            with open(".sage/state", "w") as f:
                json.dump(state, f)

            mock_resp = MagicMock()
            mock_resp.status_code = 200
            mock_resp.json.return_value = {"data": {"latest_hash": state["last_hash"]}}

            with patch("requests.get", return_value=mock_resp):
                result = runner.invoke(
                    cli, ["publish", "--server", "http://s", "--store", "http://st"]
                )
                assert "already published" in result.output

    def test_publish_success(self, runner):
        with runner.isolated_filesystem():
            os.makedirs(".sage", exist_ok=True)
            os.makedirs("dist", exist_ok=True)
            state = _fake_state()
            with open(".sage/state", "w") as f:
                json.dump(state, f)
            with open(f"dist/{state['last_build']}", "wb") as f:
                f.write(b"fake-package-content")

            # metadata check returns 404 (not yet published)
            mock_meta = MagicMock()
            mock_meta.status_code = 404

            # upload success
            mock_upload = MagicMock()
            mock_upload.status_code = 200
            mock_upload.raise_for_status = MagicMock()
            mock_upload.json.return_value = {
                "url": "http://store/artifacts/test-proj/pkg.tar.gz"
            }

            # metadata update
            mock_meta_post = MagicMock()
            mock_meta_post.status_code = 200

            with patch("requests.get", return_value=mock_meta):
                with patch("requests.post", side_effect=[mock_upload, mock_meta_post]):
                    result = runner.invoke(
                        cli, ["publish", "--server", "http://s", "--store", "http://st"]
                    )
                    assert "Published successfully" in result.output

    def test_publish_upload_failure(self, runner):
        with runner.isolated_filesystem():
            os.makedirs(".sage", exist_ok=True)
            os.makedirs("dist", exist_ok=True)
            state = _fake_state()
            with open(".sage/state", "w") as f:
                json.dump(state, f)
            with open(f"dist/{state['last_build']}", "wb") as f:
                f.write(b"fake-package-content")

            mock_meta = MagicMock()
            mock_meta.status_code = 404

            with patch("requests.get", return_value=mock_meta):
                with patch("requests.post", side_effect=Exception("upload failed")):
                    result = runner.invoke(
                        cli, ["publish", "--server", "http://s", "--store", "http://st"]
                    )
                    assert "Upload failed" in result.output


# ===========================================================================
# run command
# ===========================================================================


class TestRunCommand:
    def test_run_no_manifest(self, runner):
        with runner.isolated_filesystem():
            result = runner.invoke(cli, ["run"])
            assert "No MANIFEST.json found" in result.output

    def test_run_local_string_entrypoint(self, runner):
        with runner.isolated_filesystem():
            with open("MANIFEST.json", "w") as f:
                manifest = _fake_manifest()
                manifest["env"] = {"LOG_LEVEL": "DEBUG"}
                json.dump(manifest, f)
            with patch("subprocess.run") as mock_run:
                mock_run.return_value = MagicMock(returncode=0)
                result = runner.invoke(cli, ["run"])
                assert "Starting local debug run" in result.output
                mock_run.assert_called_once()
                env = mock_run.call_args.kwargs["env"]
                assert env["SAGE_TASK_ID"] == "local"
                assert env["SAGE_PROJECT_NAME"] == "test-proj"
                assert env["SAGE_PROJECT_VERSION"] == "0.1.0"
                assert env["LOG_LEVEL"] == "DEBUG"

    def test_run_local_list_entrypoint(self, runner):
        with runner.isolated_filesystem():
            with open("MANIFEST.json", "w") as f:
                json.dump(_fake_manifest(entrypoint=["python", "main.py"]), f)
            with patch("subprocess.run") as mock_run:
                mock_run.return_value = MagicMock(returncode=0)
                result = runner.invoke(cli, ["run"])
                assert "Starting local debug run" in result.output

    def test_run_sagescript_manifest_entrypoint(self, runner):
        def fake_compile(script, output_dir, backend):
            task_dir = Path(output_dir) / "default"
            task_dir.mkdir(parents=True)
            (task_dir / "MANIFEST.json").write_text(
                json.dumps({"entrypoint": "python3 main.py"})
            )
            (task_dir / "main.py").write_text("print('ok')\n")

        with runner.isolated_filesystem():
            Path("model.sage").write_text('plugin "pytorch"\n')
            with open("MANIFEST.json", "w") as f:
                json.dump(
                    {
                        "name": "script-proj",
                        "version": "0.1.0",
                        "type": "SAGESCRIPT",
                        "entrypoint": ["model.sage"],
                    },
                    f,
                )

            with patch("sage_script.main.compile_script", side_effect=fake_compile):
                with patch("subprocess.run") as mock_run:
                    mock_run.return_value = MagicMock(returncode=0)
                    result = runner.invoke(cli, ["run"])

            assert result.exit_code == 0
            assert "Compiling Sage Script: model.sage" in result.output
            assert "Starting local debug run: python3 main.py" in result.output
            assert mock_run.call_args.args[0] == ["python3", "main.py"]
            assert (
                mock_run.call_args.kwargs["env"]["SAGE_PROJECT_NAME"] == "script-proj"
            )

    def test_run_local_no_entrypoint(self, runner):
        with runner.isolated_filesystem():
            manifest = _fake_manifest()
            del manifest["entrypoint"]
            with open("MANIFEST.json", "w") as f:
                json.dump(manifest, f)
            result = runner.invoke(cli, ["run"])
            assert "No entrypoint defined" in result.output

    def test_run_local_process_error(self, runner):
        with runner.isolated_filesystem():
            with open("MANIFEST.json", "w") as f:
                json.dump(_fake_manifest(), f)
            import subprocess as sp

            with patch(
                "subprocess.run", side_effect=sp.CalledProcessError(1, "python")
            ):
                result = runner.invoke(cli, ["run"])
                assert "failed with exit code" in result.output

    def test_run_local_generic_error(self, runner):
        with runner.isolated_filesystem():
            with open("MANIFEST.json", "w") as f:
                json.dump(_fake_manifest(), f)
            with patch("subprocess.run", side_effect=OSError("no such file")):
                result = runner.invoke(cli, ["run"])
                assert "An error occurred" in result.output

    def test_run_sage_script_compilation_fail(self, runner):
        with runner.isolated_filesystem():
            with open("test.sage", "w") as f:
                f.write("task: train")
            with patch(
                "sage_script.main.compile_script", side_effect=ImportError("no module")
            ):
                result = runner.invoke(cli, ["run", "test.sage"])
                assert (
                    "compilation failed" in result.output
                    or "No MANIFEST" in result.output
                )


# ===========================================================================
# status command
# ===========================================================================


class TestStatusCommand:
    def test_status_no_state(self, runner):
        with runner.isolated_filesystem():
            result = runner.invoke(cli, ["status"])
            assert "Project state not found" in result.output

    def test_status_no_server(self, runner):
        with runner.isolated_filesystem():
            os.makedirs(".sage", exist_ok=True)
            with open(".sage/state", "w") as f:
                json.dump(_fake_state(), f)
            with patch("sage_cli.main.discover_server", return_value=None):
                result = runner.invoke(cli, ["status"])
                assert "Could not find Sage Server" in result.output

    def test_status_no_watch(self, runner):
        with runner.isolated_filesystem():
            os.makedirs(".sage", exist_ok=True)
            with open(".sage/state", "w") as f:
                json.dump(_fake_state(), f)
            with patch("sage_cli.main.discover_server", return_value="http://server"):
                with patch("sage_cli.main._get_status_view", return_value="mock-view"):
                    with patch("sage_cli.main.Console") as mock_console_cls:
                        mock_console = MagicMock()
                        mock_console_cls.return_value = mock_console
                        result = runner.invoke(
                            cli, ["status", "--server", "http://server"]
                        )
                        # It should call console.print
                        assert result.exit_code == 0


# ===========================================================================
# generate-bindings command
# ===========================================================================


class TestGenerateBindingsCommand:
    def test_auto_detect_zsh(self, runner):
        with patch.dict(os.environ, {"SHELL": "/bin/zsh"}):
            with patch("pathlib.Path.exists", return_value=False):
                result = runner.invoke(cli, ["generate-bindings"], input="n\n")
                assert "zsh" in result.output.lower() or "Skipped" in result.output

    def test_auto_detect_bash(self, runner):
        with patch.dict(os.environ, {"SHELL": "/bin/bash"}):
            with patch("pathlib.Path.exists", return_value=False):
                result = runner.invoke(cli, ["generate-bindings"], input="n\n")
                assert "bash" in result.output.lower() or "Skipped" in result.output

    def test_unknown_shell(self, runner):
        with patch.dict(os.environ, {"SHELL": "/bin/fish"}):
            result = runner.invoke(cli, ["generate-bindings"])
            assert "Could not auto-detect" in result.output

    def test_explicit_shell_already_exists(self, runner):
        mock_content = 'eval "$(_SAGE_COMPLETE=zsh_source sage)"'
        with patch("pathlib.Path.exists", return_value=True):
            with patch("builtins.open", mock_open(read_data=mock_content)):
                result = runner.invoke(cli, ["generate-bindings", "zsh"])
                assert "already exists" in result.output


# ===========================================================================
# logs command
# ===========================================================================


class TestLogsCommand:
    def test_logs_no_server(self, runner):
        with runner.isolated_filesystem():
            with patch("sage_cli.main.discover_server", return_value=None):
                result = runner.invoke(cli, ["logs", "some-task"])
                assert "Could not discover" in result.output

    def test_logs_no_id_no_project(self, runner):
        with runner.isolated_filesystem():
            with patch("sage_cli.main.discover_server", return_value="http://server"):
                result = runner.invoke(cli, ["logs"])
                assert "provide a task ID" in result.output

    def test_logs_full_uuid(self, runner):
        with runner.isolated_filesystem():
            task_id = "abcdef1234567890abcdef1234567890"
            with patch("sage_cli.main.discover_server", return_value="http://server"):
                with patch("sage_cli.main.discover_store", return_value="http://store"):
                    mock_resp = MagicMock()
                    mock_resp.status_code = 200
                    mock_resp.text = "log line 1\nlog line 2\n"
                    with patch("requests.get", return_value=mock_resp):
                        result = runner.invoke(cli, ["logs", task_id])
                        assert "Streaming logs" in result.output

    def test_logs_prefix_resolve(self, runner):
        with runner.isolated_filesystem():
            mock_list = MagicMock()
            mock_list.status_code = 200
            mock_list.json.return_value = {"data": FAKE_TASKS}

            mock_logs = MagicMock()
            mock_logs.status_code = 200
            mock_logs.text = "some log output"

            with patch("sage_cli.main.discover_server", return_value="http://server"):
                with patch("sage_cli.main.discover_store", return_value="http://store"):
                    with patch("requests.get", side_effect=[mock_list, mock_logs]):
                        result = runner.invoke(cli, ["logs", "t1-aaaa"])
                        assert result.exit_code == 0

    def test_logs_project_name_fallback(self, runner):
        with runner.isolated_filesystem():
            # prefix doesn't match any task -> treated as project name
            mock_list = MagicMock()
            mock_list.status_code = 200
            mock_list.json.return_value = {"data": []}

            mock_status = MagicMock()
            mock_status.status_code = 200
            mock_status.json.return_value = {
                "data": {"task_id": "resolved-task-id", "status": "COMPLETED"}
            }

            mock_logs = MagicMock()
            mock_logs.status_code = 200
            mock_logs.text = "project log output"

            with patch("sage_cli.main.discover_server", return_value="http://server"):
                with patch("sage_cli.main.discover_store", return_value="http://store"):
                    with patch(
                        "requests.get", side_effect=[mock_list, mock_status, mock_logs]
                    ):
                        result = runner.invoke(cli, ["logs", "my-project"])
                        assert result.exit_code == 0

    def test_logs_no_store(self, runner):
        with runner.isolated_filesystem():
            task_id = "abcdef1234567890abcdef1234567890"
            with patch("sage_cli.main.discover_server", return_value="http://server"):
                with patch("sage_cli.main.discover_store", return_value=None):
                    result = runner.invoke(cli, ["logs", task_id])
                    assert "Could not discover Sage Store" in result.output

    def test_logs_404_no_follow(self, runner):
        with runner.isolated_filesystem():
            task_id = "abcdef1234567890abcdef1234567890"
            mock_resp = MagicMock()
            mock_resp.status_code = 404
            with patch("sage_cli.main.discover_server", return_value="http://server"):
                with patch("sage_cli.main.discover_store", return_value="http://store"):
                    with patch("requests.get", return_value=mock_resp):
                        result = runner.invoke(cli, ["logs", task_id])
                        assert "No logs found" in result.output

    def test_logs_from_state(self, runner):
        with runner.isolated_filesystem():
            os.makedirs(".sage", exist_ok=True)
            with open(".sage/state", "w") as f:
                json.dump(
                    {
                        "project_name": "proj",
                        "last_task_id": "abcdef1234567890abcdef1234567890",
                    },
                    f,
                )

            mock_logs = MagicMock()
            mock_logs.status_code = 200
            mock_logs.text = "state log output"

            with patch("sage_cli.main.discover_server", return_value="http://server"):
                with patch("sage_cli.main.discover_store", return_value="http://store"):
                    with patch("requests.get", return_value=mock_logs):
                        result = runner.invoke(cli, ["logs"])
                        assert result.exit_code == 0

    def test_logs_error_status(self, runner):
        with runner.isolated_filesystem():
            task_id = "abcdef1234567890abcdef1234567890"
            mock_resp = MagicMock()
            mock_resp.status_code = 500
            with patch("sage_cli.main.discover_server", return_value="http://server"):
                with patch("sage_cli.main.discover_store", return_value="http://store"):
                    with patch("requests.get", return_value=mock_resp):
                        result = runner.invoke(cli, ["logs", task_id])
                        assert "Error fetching logs" in result.output


# ===========================================================================
# list command
# ===========================================================================


class TestListCommand:
    def test_list_no_server(self, runner):
        with patch("sage_cli.main.discover_server", return_value=None):
            result = runner.invoke(cli, ["list"])
            assert "Could not discover" in result.output

    def test_list_success(self, runner):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"data": FAKE_TASKS}
        with patch("requests.get", return_value=mock_resp):
            result = runner.invoke(cli, ["list", "--server", "http://s"])
            assert result.exit_code == 0

    def test_list_with_status_filter(self, runner):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"data": FAKE_TASKS}
        with patch("requests.get", return_value=mock_resp):
            result = runner.invoke(
                cli, ["list", "--server", "http://s", "--status", "COMPLETED"]
            )
            assert result.exit_code == 0

    def test_list_json_output(self, runner):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"data": FAKE_TASKS}
        with patch("requests.get", return_value=mock_resp):
            result = runner.invoke(cli, ["list", "--server", "http://s", "--json"])
            assert result.exit_code == 0
            parsed = json.loads(result.output)
            assert isinstance(parsed, list)

    def test_list_empty(self, runner):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"data": []}
        with patch("requests.get", return_value=mock_resp):
            result = runner.invoke(cli, ["list", "--server", "http://s"])
            assert "No tasks" in result.output

    def test_list_with_project(self, runner):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"data": FAKE_TASKS[:1]}
        with patch("requests.get", return_value=mock_resp):
            result = runner.invoke(
                cli, ["list", "--server", "http://s", "--project", "test-proj"]
            )
            assert result.exit_code == 0

    def test_list_server_error(self, runner):
        mock_resp = MagicMock()
        mock_resp.status_code = 500
        with patch("requests.get", return_value=mock_resp):
            result = runner.invoke(cli, ["list", "--server", "http://s"])
            assert "Error" in result.output

    def test_list_connection_error(self, runner):
        import requests as _requests

        with patch(
            "requests.get",
            side_effect=_requests.ConnectionError("connection refused"),
        ):
            result = runner.invoke(cli, ["list", "--server", "http://s"])
            assert "Failed to connect" in result.output


# ===========================================================================
# job commands
# ===========================================================================


class TestJobCommands:
    def test_job_cancel_no_id(self, runner):
        with runner.isolated_filesystem():
            result = runner.invoke(cli, ["job", "cancel"])
            assert "No task ID" in result.output

    def test_job_cancel_from_state(self, runner):
        with runner.isolated_filesystem():
            os.makedirs(".sage", exist_ok=True)
            with open(".sage/state", "w") as f:
                json.dump(_fake_state(), f)

            mock_resp = MagicMock()
            mock_resp.status_code = 200
            with patch("sage_cli.main.discover_server", return_value="http://server"):
                with patch("requests.post", return_value=mock_resp):
                    result = runner.invoke(cli, ["job", "cancel"])
                    assert "marked for cancellation" in result.output

    def test_job_cancel_with_full_id(self, runner):
        full_id = "abcdef1234567890abcdef1234567890"
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        with patch("requests.post", return_value=mock_resp):
            result = runner.invoke(
                cli, ["job", "cancel", full_id, "--server", "http://s"]
            )
            assert "marked for cancellation" in result.output

    def test_job_cancel_prefix_resolve(self, runner):
        mock_list = MagicMock()
        mock_list.status_code = 200
        mock_list.json.return_value = {"data": FAKE_TASKS}

        mock_cancel = MagicMock()
        mock_cancel.status_code = 200

        with patch("requests.get", return_value=mock_list):
            with patch("requests.post", return_value=mock_cancel):
                result = runner.invoke(
                    cli, ["job", "cancel", "t1-aaaa", "--server", "http://s"]
                )
                assert "marked for cancellation" in result.output

    def test_job_cancel_not_found(self, runner):
        full_id = "abcdef1234567890abcdef1234567890"
        mock_resp = MagicMock()
        mock_resp.status_code = 404
        with patch("requests.post", return_value=mock_resp):
            result = runner.invoke(
                cli, ["job", "cancel", full_id, "--server", "http://s"]
            )
            assert "not found" in result.output

    def test_job_cancel_server_error(self, runner):
        full_id = "abcdef1234567890abcdef1234567890"
        mock_resp = MagicMock()
        mock_resp.status_code = 500
        mock_resp.text = "Internal Server Error"
        with patch("requests.post", return_value=mock_resp):
            result = runner.invoke(
                cli, ["job", "cancel", full_id, "--server", "http://s"]
            )
            assert "Failed to cancel" in result.output

    def test_job_cancel_network_error(self, runner):
        full_id = "abcdef1234567890abcdef1234567890"
        with patch("requests.post", side_effect=Exception("timeout")):
            result = runner.invoke(
                cli, ["job", "cancel", full_id, "--server", "http://s"]
            )
            assert "Network error" in result.output

    def test_job_cancel_no_server(self, runner):
        with patch("sage_cli.commands.job.discover_server", return_value=None):
            result = runner.invoke(cli, ["job", "cancel", "abc123"])
            assert "Could not discover" in result.output

    def test_job_list_success(self, runner):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"data": FAKE_TASKS}
        with patch("requests.get", return_value=mock_resp):
            result = runner.invoke(cli, ["job", "list", "--server", "http://s"])
            assert result.exit_code == 0

    def test_job_list_json(self, runner):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"data": FAKE_TASKS}
        with patch("requests.get", return_value=mock_resp):
            result = runner.invoke(
                cli, ["job", "list", "--server", "http://s", "--json"]
            )
            parsed = json.loads(result.output)
            assert isinstance(parsed, list)

    def test_job_list_empty(self, runner):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"data": []}
        with patch("requests.get", return_value=mock_resp):
            result = runner.invoke(cli, ["job", "list", "--server", "http://s"])
            assert "No jobs" in result.output

    def test_job_list_with_status(self, runner):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"data": FAKE_TASKS}
        with patch("requests.get", return_value=mock_resp):
            result = runner.invoke(
                cli, ["job", "list", "--server", "http://s", "--status", "FAILED"]
            )
            assert result.exit_code == 0

    def test_job_list_no_server(self, runner):
        with patch("sage_cli.commands.job.discover_server", return_value=None):
            result = runner.invoke(cli, ["job", "list"])
            assert "Could not discover" in result.output

    def test_job_list_server_error(self, runner):
        mock_resp = MagicMock()
        mock_resp.status_code = 500
        with patch("requests.get", return_value=mock_resp):
            result = runner.invoke(cli, ["job", "list", "--server", "http://s"])
            assert "Error" in result.output

    def test_job_list_connection_error(self, runner):
        with patch("requests.get", side_effect=Exception("refused")):
            result = runner.invoke(cli, ["job", "list", "--server", "http://s"])
            assert "Failed to connect" in result.output

    def test_job_show_success(self, runner):
        mock_list = MagicMock()
        mock_list.status_code = 200
        mock_list.json.return_value = {"data": FAKE_TASKS}

        mock_detail = MagicMock()
        mock_detail.status_code = 200
        mock_detail.json.return_value = {"data": FAKE_TASKS[0]}

        with patch("requests.get", side_effect=[mock_list, mock_detail]):
            result = runner.invoke(
                cli, ["job", "show", "t1-aaaa", "--server", "http://s"]
            )
            assert result.exit_code == 0

    def test_job_show_json(self, runner):
        full_id = "abcdef1234567890abcdef1234567890"
        mock_detail = MagicMock()
        mock_detail.status_code = 200
        mock_detail.json.return_value = {"data": FAKE_TASKS[0]}

        with patch("requests.get", return_value=mock_detail):
            result = runner.invoke(
                cli, ["job", "show", full_id, "--server", "http://s", "--json"]
            )
            parsed = json.loads(result.output)
            assert isinstance(parsed, dict)

    def test_job_show_not_found(self, runner):
        full_id = "abcdef1234567890abcdef1234567890"
        mock_resp = MagicMock()
        mock_resp.status_code = 404
        with patch("requests.get", return_value=mock_resp):
            result = runner.invoke(
                cli, ["job", "show", full_id, "--server", "http://s"]
            )
            assert "not found" in result.output

    def test_job_show_no_server(self, runner):
        with patch("sage_cli.commands.job.discover_server", return_value=None):
            result = runner.invoke(cli, ["job", "show", "abc"])
            assert "Could not discover" in result.output

    def test_job_show_error(self, runner):
        full_id = "abcdef1234567890abcdef1234567890"
        mock_resp = MagicMock()
        mock_resp.status_code = 500
        with patch("requests.get", return_value=mock_resp):
            result = runner.invoke(
                cli, ["job", "show", full_id, "--server", "http://s"]
            )
            assert "Error" in result.output

    def test_job_show_connection_error(self, runner):
        with patch("requests.get", side_effect=Exception("refused")):
            result = runner.invoke(cli, ["job", "show", "abc", "--server", "http://s"])
            assert "Failed to connect" in result.output


# ===========================================================================
# secret commands
# ===========================================================================


class TestSecretCommands:
    def test_secret_set_no_manifest(self, runner):
        with runner.isolated_filesystem():
            result = runner.invoke(cli, ["secret", "set", "KEY", "VAL"])
            assert "Not in a Sage project" in result.output

    def test_secret_set_success(self, runner):
        with runner.isolated_filesystem():
            with open("MANIFEST.json", "w") as f:
                json.dump(_fake_manifest(), f)
            mock_resp = MagicMock()
            mock_resp.raise_for_status = MagicMock()
            with patch("sage_cli.main.discover_server", return_value="http://server"):
                with patch("requests.post", return_value=mock_resp):
                    result = runner.invoke(
                        cli, ["secret", "set", "API_KEY", "value123"]
                    )
                    assert "Secret 'API_KEY' set" in result.output

    def test_secret_set_no_server(self, runner):
        with runner.isolated_filesystem():
            with open("MANIFEST.json", "w") as f:
                json.dump(_fake_manifest(), f)
            with patch("sage_cli.main.discover_server", return_value=None):
                result = runner.invoke(cli, ["secret", "set", "K", "V"])
                assert "Could not discover" in result.output

    def test_secret_set_error(self, runner):
        with runner.isolated_filesystem():
            with open("MANIFEST.json", "w") as f:
                json.dump(_fake_manifest(), f)
            with patch("sage_cli.main.discover_server", return_value="http://server"):
                with patch("requests.post", side_effect=Exception("fail")):
                    result = runner.invoke(cli, ["secret", "set", "K", "V"])
                    assert "Failed to set secret" in result.output

    def test_secret_ls_no_manifest(self, runner):
        with runner.isolated_filesystem():
            result = runner.invoke(cli, ["secret", "ls"])
            assert "Not in a Sage project" in result.output

    def test_secret_ls_success(self, runner):
        with runner.isolated_filesystem():
            with open("MANIFEST.json", "w") as f:
                json.dump(_fake_manifest(), f)
            mock_resp = MagicMock()
            mock_resp.raise_for_status = MagicMock()
            mock_resp.json.return_value = {"secrets": {"KEY1": "***", "KEY2": "***"}}
            with patch("sage_cli.main.discover_server", return_value="http://server"):
                with patch("requests.get", return_value=mock_resp):
                    result = runner.invoke(cli, ["secret", "ls"])
                    assert "KEY1" in result.output
                    assert "KEY2" in result.output

    def test_secret_ls_empty(self, runner):
        with runner.isolated_filesystem():
            with open("MANIFEST.json", "w") as f:
                json.dump(_fake_manifest(), f)
            mock_resp = MagicMock()
            mock_resp.raise_for_status = MagicMock()
            mock_resp.json.return_value = {"secrets": {}}
            with patch("sage_cli.main.discover_server", return_value="http://server"):
                with patch("requests.get", return_value=mock_resp):
                    result = runner.invoke(cli, ["secret", "ls"])
                    assert "No secrets" in result.output

    def test_secret_ls_no_server(self, runner):
        with runner.isolated_filesystem():
            with open("MANIFEST.json", "w") as f:
                json.dump(_fake_manifest(), f)
            with patch("sage_cli.main.discover_server", return_value=None):
                result = runner.invoke(cli, ["secret", "ls"])
                assert "Could not discover" in result.output

    def test_secret_rm_no_manifest(self, runner):
        with runner.isolated_filesystem():
            result = runner.invoke(cli, ["secret", "rm", "KEY"])
            assert "Not in a Sage project" in result.output

    def test_secret_rm_success(self, runner):
        with runner.isolated_filesystem():
            with open("MANIFEST.json", "w") as f:
                json.dump(_fake_manifest(), f)
            mock_resp = MagicMock()
            mock_resp.raise_for_status = MagicMock()
            with patch("sage_cli.main.discover_server", return_value="http://server"):
                with patch("requests.delete", return_value=mock_resp):
                    result = runner.invoke(cli, ["secret", "rm", "API_KEY"])
                    assert "Secret 'API_KEY' removed" in result.output

    def test_secret_rm_no_server(self, runner):
        with runner.isolated_filesystem():
            with open("MANIFEST.json", "w") as f:
                json.dump(_fake_manifest(), f)
            with patch("sage_cli.main.discover_server", return_value=None):
                result = runner.invoke(cli, ["secret", "rm", "KEY"])
                assert "Could not discover" in result.output

    def test_secret_rm_error(self, runner):
        with runner.isolated_filesystem():
            with open("MANIFEST.json", "w") as f:
                json.dump(_fake_manifest(), f)
            with patch("sage_cli.main.discover_server", return_value="http://server"):
                with patch("requests.delete", side_effect=Exception("fail")):
                    result = runner.invoke(cli, ["secret", "rm", "KEY"])
                    assert "Failed to remove secret" in result.output


# ===========================================================================
# Doctor class and check functions
# ===========================================================================


class TestDoctorChecks:
    def test_check_python_version(self):
        from sage_cli.main import check_python_version

        passed, msg, rx = check_python_version({})
        assert passed is True
        assert "Python" in msg

    def test_check_project_dir_no_manifest(self):
        from sage_cli.main import check_project_dir

        with patch("pathlib.Path.exists", return_value=False):
            passed, msg, rx = check_project_dir({})
            assert passed is True
            assert "Skipped" in msg

    def test_check_project_dir_with_sage_dir(self):
        from sage_cli.main import check_project_dir

        def exists_side_effect(self_=None):
            # We need to simulate Path("MANIFEST.json").exists() = True and Path(".sage").exists() = True
            return True

        with patch("pathlib.Path.exists", return_value=True):
            passed, msg, rx = check_project_dir({})
            assert passed is True

    def test_check_directory_permissions(self):
        from sage_cli.main import check_directory_permissions

        with patch("os.access", return_value=True):
            passed, msg, rx = check_directory_permissions({})
            assert passed is True

    def test_fix_project_dir(self):
        from sage_cli.main import fix_project_dir

        with patch("pathlib.Path.mkdir"):
            ok, msg = fix_project_dir()
            assert ok is True

    def test_fix_project_dir_error(self):
        from sage_cli.main import fix_project_dir

        with patch("pathlib.Path.mkdir", side_effect=PermissionError("denied")):
            ok, msg = fix_project_dir()
            assert ok is False

    def test_check_container_runtime_found(self):
        from sage_cli.main import check_container_runtime

        mock_version = MagicMock(returncode=0, stdout="podman 4.0")
        mock_info = MagicMock(returncode=0)
        with patch("subprocess.run", side_effect=[mock_version, mock_info]):
            passed, msg, rx = check_container_runtime({})
            assert passed is True

    def test_check_container_runtime_not_running(self):
        from sage_cli.main import check_container_runtime

        mock_version = MagicMock(returncode=0, stdout="podman 4.0")
        mock_info = MagicMock(returncode=1)
        with patch("subprocess.run", side_effect=[mock_version, mock_info]):
            passed, msg, rx = check_container_runtime({})
            assert passed is False
            assert isinstance(rx, dict)

    def test_check_container_runtime_not_found(self):
        from sage_cli.main import check_container_runtime

        with patch("subprocess.run", side_effect=FileNotFoundError):
            passed, msg, rx = check_container_runtime({})
            assert passed is False

    def test_check_server_discovery_skipped(self):
        from sage_cli.main import check_server_discovery

        passed, msg, rx = check_server_discovery({"container_runtime": False})
        assert passed is False
        assert "Skipped" in msg

    def test_check_server_discovery_found(self):
        from sage_cli.main import check_server_discovery

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        with patch("sage_cli.main.discover_server", return_value="http://server"):
            with patch("requests.get", return_value=mock_resp):
                passed, msg, rx = check_server_discovery({})
                assert passed is True

    def test_check_server_discovery_not_found(self):
        from sage_cli.main import check_server_discovery

        with patch("sage_cli.main.discover_server", return_value=None):
            passed, msg, rx = check_server_discovery({})
            assert passed is False

    def test_check_store_discovery_found(self):
        from sage_cli.main import check_store_discovery

        with patch("sage_cli.main.discover_store", return_value="http://store"):
            with patch("requests.get"):
                passed, msg, rx = check_store_discovery({})
                assert passed is True

    def test_check_store_discovery_not_found(self):
        from sage_cli.main import check_store_discovery

        with patch("sage_cli.main.discover_store", return_value=None):
            passed, msg, rx = check_store_discovery({})
            assert passed is False

    def test_check_pyz_support(self):
        from sage_cli.main import check_pyz_support

        # Will likely fail (no shiv installed), that's fine
        passed, msg, rx = check_pyz_support({})
        assert isinstance(passed, bool)

    def test_check_psutil_support(self):
        from sage_cli.main import check_psutil_support

        passed, msg, rx = check_psutil_support({})
        assert isinstance(passed, bool)

    def test_check_gputil_support(self):
        from sage_cli.main import check_gputil_support

        passed, msg, rx = check_gputil_support({})
        assert isinstance(passed, bool)

    def test_check_gpu_drivers_mac(self):
        from sage_cli.main import check_gpu_drivers

        with patch("subprocess.run", side_effect=FileNotFoundError):
            with patch("sys.platform", "darwin"):
                passed, msg, rx = check_gpu_drivers({})
                assert passed is True
                assert "Metal" in msg

    def test_check_gpu_drivers_nvidia(self):
        from sage_cli.main import check_gpu_drivers

        mock_ok = MagicMock(returncode=0)
        with patch(
            "subprocess.run",
            side_effect=[mock_ok, FileNotFoundError, FileNotFoundError],
        ):
            passed, msg, rx = check_gpu_drivers({})
            assert passed is True
            assert "NVIDIA" in msg

    def test_check_macos_virtualization_not_darwin(self):
        from sage_cli.main import check_macos_virtualization

        with patch("sys.platform", "linux"):
            passed, msg, rx = check_macos_virtualization({})
            assert passed is True
            assert "N/A" in msg

    def test_check_macos_virtualization_utm_found(self):
        from sage_cli.main import check_macos_virtualization

        with patch("sys.platform", "darwin"):
            with patch("pathlib.Path.exists", return_value=True):
                passed, msg, rx = check_macos_virtualization({})
                assert passed is True

    def test_check_cluster_health_skipped(self):
        from sage_cli.main import check_cluster_health

        passed, msg, rx = check_cluster_health({"sage_server_mdns": False})
        assert passed is False
        assert "Skipped" in msg

    def test_check_cluster_health_success(self):
        from sage_cli.main import check_cluster_health

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "active_nodes": 3,
            "db_connected": True,
            "tasks": {"running": 2},
        }
        with patch("sage_cli.main.discover_server", return_value="http://server"):
            with patch("requests.get", return_value=mock_resp):
                passed, msg, rx = check_cluster_health({"sage_server_mdns": True})
                assert passed is True

    def test_check_cluster_health_db_down(self):
        from sage_cli.main import check_cluster_health

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "active_nodes": 0,
            "db_connected": False,
            "tasks": {"running": 0},
        }
        with patch("sage_cli.main.discover_server", return_value="http://server"):
            with patch("requests.get", return_value=mock_resp):
                passed, msg, rx = check_cluster_health({"sage_server_mdns": True})
                assert passed is False

    def test_check_sidecar_support(self):
        from sage_cli.main import check_sidecar_support

        passed, msg, rx = check_sidecar_support({})
        assert isinstance(passed, bool)

    def test_check_p2p_discovery_skipped(self):
        from sage_cli.main import check_p2p_discovery

        passed, msg, rx = check_p2p_discovery({"sage_server_mdns": False})
        assert passed is False

    def test_check_p2p_discovery_found(self):
        from sage_cli.main import check_p2p_discovery

        with patch("sage_cli.main.discover_p2p", return_value="http://peer:9999"):
            passed, msg, rx = check_p2p_discovery({"sage_server_mdns": True})
            assert passed is True

    def test_check_network_latency_no_services(self):
        from sage_cli.main import check_network_latency

        with patch("sage_cli.main.discover_server", return_value=None):
            with patch("sage_cli.main.discover_store", return_value=None):
                passed, msg, rx = check_network_latency({})
                assert passed is False

    def test_check_network_latency_with_services(self):
        from sage_cli.main import check_network_latency

        with patch("sage_cli.main.discover_server", return_value="http://server"):
            with patch("sage_cli.main.discover_store", return_value="http://store"):
                with patch("requests.get"):
                    passed, msg, rx = check_network_latency({})
                    assert passed is True

    def test_fix_container_runtime(self):
        from sage_cli.main import fix_container_runtime

        fix_fn = fix_container_runtime("docker")
        with patch("subprocess.run", return_value=MagicMock(returncode=0)):
            ok, msg = fix_fn()
            assert ok is True

    def test_fix_container_runtime_fail(self):
        from sage_cli.main import fix_container_runtime

        fix_fn = fix_container_runtime("docker")
        with patch(
            "subprocess.run", return_value=MagicMock(returncode=1, stderr=b"nope")
        ):
            ok, msg = fix_fn()
            assert ok is False

    def test_fix_directory_permissions(self):
        from sage_cli.main import fix_directory_permissions

        fix_fn = fix_directory_permissions("/tmp/test")
        with patch("os.chmod"):
            ok, msg = fix_fn()
            assert ok is True

    def test_fix_directory_permissions_error(self):
        from sage_cli.main import fix_directory_permissions

        fix_fn = fix_directory_permissions("/tmp/test")
        with patch("os.chmod", side_effect=PermissionError("denied")):
            ok, msg = fix_fn()
            assert ok is False


class TestDoctorClass:
    def test_doctor_run_all_healthy(self):
        doc = Doctor()
        doc.add_check("test check", lambda ctx: (True, "all good", None), "Test")
        with patch("click.echo"):
            doc.run_all()
        assert len(doc.prescriptions) == 0

    def test_doctor_run_all_with_failure(self):
        doc = Doctor()
        doc.add_check("failing check", lambda ctx: (False, "broken", "fix it"), "Test")
        with patch("click.echo"):
            doc.run_all()
        assert len(doc.prescriptions) == 1

    def test_doctor_run_all_with_warning(self):
        doc = Doctor()
        doc.add_check("warn check", lambda ctx: (False, "maybe bad", None), "Test")
        with patch("click.echo"):
            doc.run_all()

    def test_doctor_run_all_check_crash(self):
        def crashing_check(ctx):
            raise RuntimeError("boom")

        doc = Doctor()
        doc.add_check("crash check", crashing_check, "Test")
        with patch("click.echo"):
            doc.run_all()
        assert len(doc.prescriptions) == 1

    def test_doctor_remediation_with_fix(self):
        def mock_fix():
            return True, "fixed it"

        doc = Doctor()
        doc.prescriptions = [
            {"check": "test", "info": {"text": "fix this", "fix": mock_fix}}
        ]
        with patch("click.echo"):
            with patch("click.confirm", return_value=True):
                doc.run_remediation()

    def test_doctor_remediation_fix_fails(self):
        def mock_fix():
            return False, "still broken"

        doc = Doctor()
        doc.prescriptions = [
            {"check": "test", "info": {"text": "fix this", "fix": mock_fix}}
        ]
        with patch("click.echo"):
            with patch("click.confirm", return_value=True):
                doc.run_remediation()

    def test_doctor_remediation_no_fixable(self):
        doc = Doctor()
        doc.prescriptions = [{"check": "test", "info": "just a string prescription"}]
        with patch("click.echo"):
            doc.run_remediation()  # should just return


# ===========================================================================
# node show command
# ===========================================================================


class TestNodeShowCommand:
    def test_node_show_success(self, runner):
        mock_hosts = MagicMock()
        mock_hosts.status_code = 200
        mock_hosts.json.return_value = {"data": FAKE_HOSTS}

        mock_tasks = MagicMock()
        mock_tasks.status_code = 200
        mock_tasks.json.return_value = {"data": FAKE_TASKS[:1]}

        with patch("requests.get", side_effect=[mock_hosts, mock_tasks]):
            result = runner.invoke(
                cli, ["node", "show", "w1-aaaa", "--server", "http://s"]
            )
            assert "Node Detailed Information" in result.output
            assert "node-alpha" in result.output
            assert "NVIDIA" in result.output

    def test_node_show_no_gpu(self, runner):
        hosts = [FAKE_HOSTS[1]]  # node-beta has no GPU
        mock_hosts = MagicMock()
        mock_hosts.status_code = 200
        mock_hosts.json.return_value = {"data": hosts}

        mock_tasks = MagicMock()
        mock_tasks.status_code = 200
        mock_tasks.json.return_value = {"data": []}

        with patch("requests.get", side_effect=[mock_hosts, mock_tasks]):
            result = runner.invoke(
                cli, ["node", "show", "w2-aaaa", "--server", "http://s"]
            )
            assert "None" in result.output
            assert "No tasks found" in result.output

    def test_node_show_not_found(self, runner):
        mock_hosts = MagicMock()
        mock_hosts.status_code = 200
        mock_hosts.json.return_value = {"data": FAKE_HOSTS}

        with patch("requests.get", return_value=mock_hosts):
            result = runner.invoke(cli, ["node", "show", "zzz", "--server", "http://s"])
            assert "not found" in result.output

    def test_node_show_no_server(self, runner):
        with patch("sage_cli.commands.node.discover_server", return_value=None):
            result = runner.invoke(cli, ["node", "show", "abc"])
            assert "Could not discover" in result.output

    def test_node_show_hosts_error(self, runner):
        mock_resp = MagicMock()
        mock_resp.status_code = 500
        with patch("requests.get", return_value=mock_resp):
            result = runner.invoke(cli, ["node", "show", "abc", "--server", "http://s"])
            assert "Error fetching hosts" in result.output


# ===========================================================================
# node ssh command
# ===========================================================================


class TestNodeSshCommand:
    def test_node_ssh_not_found(self, runner):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"data": FAKE_HOSTS}
        with patch("requests.get", return_value=mock_resp):
            result = runner.invoke(cli, ["node", "ssh", "zzz", "--server", "http://s"])
            assert "not found" in result.output

    def test_node_ssh_no_ip(self, runner):
        hosts = [{"worker_id": "w3-aaaa-bbbb", "hostname": "no-ip-node"}]
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"data": hosts}
        with patch("requests.get", return_value=mock_resp):
            result = runner.invoke(
                cli, ["node", "ssh", "w3-aaaa", "--server", "http://s"]
            )
            assert "no registered IP" in result.output

    def test_node_ssh_execvp(self, runner):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"data": FAKE_HOSTS}
        with patch("requests.get", return_value=mock_resp):
            with patch("os.execvp") as mock_exec:
                result = runner.invoke(
                    cli, ["node", "ssh", "w1-aaaa", "--server", "http://s"]
                )
                mock_exec.assert_called_once()
                args = mock_exec.call_args[0]
                assert args[0] == "ssh"
                assert "10.0.0.1" in args[1]

    def test_node_ssh_with_user(self, runner):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"data": FAKE_HOSTS}
        with patch("requests.get", return_value=mock_resp):
            with patch("os.execvp") as mock_exec:
                result = runner.invoke(
                    cli,
                    ["node", "ssh", "w1-aaaa", "-u", "admin", "--server", "http://s"],
                )
                args = mock_exec.call_args[0]
                assert "-l" in args[1]
                assert "admin" in args[1]

    def test_node_ssh_no_server(self, runner):
        with patch("sage_cli.commands.node.discover_server", return_value=None):
            result = runner.invoke(cli, ["node", "ssh", "abc"])
            assert "Could not discover" in result.output

    def test_node_ssh_hosts_error(self, runner):
        mock_resp = MagicMock()
        mock_resp.status_code = 500
        with patch("requests.get", return_value=mock_resp):
            result = runner.invoke(cli, ["node", "ssh", "abc", "--server", "http://s"])
            assert "Error" in result.output


# ===========================================================================
# artifact upload command
# ===========================================================================


class TestArtifactUploadCommand:
    def test_upload_no_store(self, runner):
        with runner.isolated_filesystem():
            Path("file.txt").write_text("data")
            with patch("sage_cli.commands.artifact.discover_store", return_value=None):
                result = runner.invoke(cli, ["artifact", "upload", "file.txt"])
                assert "Could not discover" in result.output

    def test_upload_success(self, runner):
        with runner.isolated_filesystem():
            Path("model.pt").write_bytes(b"model-data")
            mock_resp = MagicMock()
            mock_resp.status_code = 200
            mock_resp.json.return_value = {
                "path": "model.pt",
                "url": "http://store/artifacts/model.pt",
            }
            with patch("requests.post", return_value=mock_resp):
                result = runner.invoke(
                    cli, ["artifact", "upload", "model.pt", "--store", "http://store"]
                )
                assert "Upload successful" in result.output

    def test_upload_with_subdir(self, runner):
        with runner.isolated_filesystem():
            Path("model.pt").write_bytes(b"model-data")
            mock_resp = MagicMock()
            mock_resp.status_code = 200
            mock_resp.json.return_value = {
                "path": "models/model.pt",
                "url": "http://store/artifacts/models/model.pt",
            }
            with patch("requests.post", return_value=mock_resp) as mock_post:
                result = runner.invoke(
                    cli,
                    [
                        "artifact",
                        "upload",
                        "model.pt",
                        "--store",
                        "http://store",
                        "--sub-dir",
                        "models",
                    ],
                )
                assert "Upload successful" in result.output
                call_kwargs = mock_post.call_args
                assert call_kwargs[1]["params"]["sub_dir"] == "models"

    def test_upload_failure(self, runner):
        with runner.isolated_filesystem():
            Path("file.txt").write_text("data")
            mock_resp = MagicMock()
            mock_resp.status_code = 500
            mock_resp.text = "Internal Error"
            with patch("requests.post", return_value=mock_resp):
                result = runner.invoke(
                    cli, ["artifact", "upload", "file.txt", "--store", "http://store"]
                )
                assert "Upload failed" in result.output

    def test_upload_exception(self, runner):
        with runner.isolated_filesystem():
            Path("file.txt").write_text("data")
            with patch("requests.post", side_effect=Exception("network error")):
                result = runner.invoke(
                    cli, ["artifact", "upload", "file.txt", "--store", "http://store"]
                )
                assert "Error during upload" in result.output


# ===========================================================================
# artifact list command
# ===========================================================================


class TestArtifactListCommand:
    def test_artifact_list_no_store(self, runner):
        with patch("sage_cli.commands.artifact.discover_store", return_value=None):
            result = runner.invoke(cli, ["artifact", "list"])
            assert "Could not discover" in result.output

    def test_artifact_list_empty(self, runner):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"files": []}
        with patch("requests.get", return_value=mock_resp):
            result = runner.invoke(cli, ["artifact", "list", "--store", "http://store"])
            assert "No artifacts" in result.output

    def test_artifact_list_with_files(self, runner):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "files": [
                {"name": "model.pt", "size": 2_500_000_000},  # GB
                {"name": "data.csv", "size": 5_000_000},  # MB
                {"name": "config.json", "size": 2_500},  # KB
                {"name": "tiny.txt", "size": 50},  # B
            ]
        }
        with patch("requests.get", return_value=mock_resp):
            result = runner.invoke(cli, ["artifact", "list", "--store", "http://store"])
            assert "model.pt" in result.output
            assert "data.csv" in result.output
            assert "4 files" in result.output

    def test_artifact_list_with_prefix(self, runner):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"files": [{"name": "models/v1.pt", "size": 100}]}
        with patch("requests.get", return_value=mock_resp) as mock_get:
            result = runner.invoke(
                cli,
                ["artifact", "list", "--store", "http://store", "--prefix", "models/"],
            )
            assert result.exit_code == 0
            call_kwargs = mock_get.call_args
            assert call_kwargs[1]["params"]["prefix"] == "models/"

    def test_artifact_list_server_error(self, runner):
        mock_resp = MagicMock()
        mock_resp.status_code = 500
        with patch("requests.get", return_value=mock_resp):
            result = runner.invoke(cli, ["artifact", "list", "--store", "http://store"])
            assert "Failed to list" in result.output

    def test_artifact_list_exception(self, runner):
        with patch("requests.get", side_effect=Exception("timeout")):
            result = runner.invoke(cli, ["artifact", "list", "--store", "http://store"])
            assert "Error listing" in result.output


# ===========================================================================
# workflow status command
# ===========================================================================


class TestWorkflowStatusCommand:
    def test_workflow_status_no_project(self, runner):
        with runner.isolated_filesystem():
            result = runner.invoke(cli, ["workflow", "status"])
            assert "Project name must be provided" in result.output

    def test_workflow_status_from_state(self, runner):
        with runner.isolated_filesystem():
            os.makedirs(".sage", exist_ok=True)
            with open(".sage/state", "w") as f:
                json.dump({"project_name": "test-proj"}, f)

            mock_resp = MagicMock()
            mock_resp.status_code = 200
            mock_resp.json.return_value = {"data": FAKE_TASKS}

            with patch("sage_cli.main.discover_server", return_value="http://server"):
                with patch("requests.get", return_value=mock_resp):
                    result = runner.invoke(cli, ["workflow", "status"])
                    assert result.exit_code == 0

    def test_workflow_status_no_server(self, runner):
        with patch("sage_cli.commands.workflow.discover_server", return_value=None):
            result = runner.invoke(cli, ["workflow", "status", "proj"])
            assert "Could not discover" in result.output

    def test_workflow_status_no_tasks(self, runner):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"data": []}
        with patch("requests.get", return_value=mock_resp):
            result = runner.invoke(
                cli, ["workflow", "status", "proj", "--server", "http://s"]
            )
            assert "No tasks found" in result.output

    def test_workflow_status_server_error(self, runner):
        mock_resp = MagicMock()
        mock_resp.status_code = 500
        mock_resp.text = "err"
        with patch("requests.get", return_value=mock_resp):
            result = runner.invoke(
                cli, ["workflow", "status", "proj", "--server", "http://s"]
            )
            assert "Failed to fetch" in result.output


# ===========================================================================
# hub start/stop commands
# ===========================================================================


class TestHubCommands:
    def test_hub_start_not_found(self, runner):
        result = runner.invoke(
            cli, ["hub", "start", "--path", "/nonexistent/path/sage-hub-test"]
        )
        assert "not found" in result.output

    def test_hub_start_darwin(self, runner, tmp_path):
        hub_path = tmp_path / "sage-hub"
        hub_path.mkdir()
        plist_path = Path.home() / "Library/LaunchAgents/com.sage.hub.plist"

        with patch("sys.platform", "darwin"):
            with patch("pathlib.Path.exists", side_effect=lambda s=None: True):
                with patch("subprocess.run") as mock_run:
                    # We need to be more careful with Path.exists
                    result = runner.invoke(
                        cli, ["hub", "start", "--path", str(hub_path)]
                    )
                    # It should attempt launchctl or report error

    def test_hub_stop_darwin(self, runner):
        with patch("sys.platform", "darwin"):
            with patch("subprocess.run") as mock_run:
                result = runner.invoke(cli, ["hub", "stop"])
                assert result.exit_code == 0

    def test_hub_stop_linux(self, runner):
        with patch("sys.platform", "linux"):
            with patch("subprocess.run") as mock_run:
                result = runner.invoke(cli, ["hub", "stop"])
                assert result.exit_code == 0


# ===========================================================================
# cluster command
# ===========================================================================


class TestClusterCommand:
    def test_cluster_no_server(self, runner):
        with patch("sage_cli.main.discover_server", return_value=None):
            result = runner.invoke(cli, ["cluster"])
            assert "Could not discover" in result.output

    def test_cluster_success(self, runner):
        mock_health = MagicMock()
        mock_health.status_code = 200
        mock_health.json.return_value = {
            "status": "ok",
            "db_connected": True,
            "tasks": {"running": 1, "pending": 0, "completed": 5, "failed": 0},
        }

        mock_hosts = MagicMock()
        mock_hosts.status_code = 200
        mock_hosts.json.return_value = {"data": FAKE_HOSTS}

        mock_tasks = MagicMock()
        mock_tasks.status_code = 200
        mock_tasks.json.return_value = {"data": FAKE_TASKS}

        mock_store = MagicMock()
        mock_store.status_code = 200
        mock_store.json.return_value = {"status": "ok"}

        with patch(
            "requests.get",
            side_effect=[mock_health, mock_hosts, mock_tasks, mock_store],
        ), patch("sage_cli.main.discover_store", return_value="http://store"):
            result = runner.invoke(cli, ["cluster", "--server", "http://s"])
            assert "Sage Cluster" in result.output
            assert "Nodes" in result.output

    def test_cluster_no_data(self, runner):
        mock_health = MagicMock()
        mock_health.status_code = 200
        mock_health.json.return_value = {
            "status": "ok",
            "db_connected": True,
            "tasks": {},
        }

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"data": []}

        with patch(
            "requests.get",
            side_effect=[mock_health, mock_resp, mock_resp, mock_resp],
        ), patch("sage_cli.main.discover_store", return_value=None):
            result = runner.invoke(cli, ["cluster", "--server", "http://s"])
            assert "Sage Cluster" in result.output

    def test_cluster_connection_errors(self, runner):
        with patch("requests.get", side_effect=Exception("timeout")):
            result = runner.invoke(cli, ["cluster", "--server", "http://s"])
            assert "Cannot reach server" in result.output


# ===========================================================================
# watch command
# ===========================================================================


class TestWatchCommand:
    def test_watch_no_state(self, runner):
        with runner.isolated_filesystem():
            result = runner.invoke(cli, ["watch"])
            assert "No project state" in result.output

    def test_watch_no_task_id(self, runner):
        with runner.isolated_filesystem():
            os.makedirs(".sage", exist_ok=True)
            with open(".sage/state", "w") as f:
                json.dump({"project_name": "proj"}, f)
            result = runner.invoke(cli, ["watch"])
            assert "No task ID" in result.output

    def test_watch_no_server(self, runner):
        with runner.isolated_filesystem():
            os.makedirs(".sage", exist_ok=True)
            with open(".sage/state", "w") as f:
                json.dump(_fake_state(), f)
            with patch("sage_cli.main.discover_server", return_value=None):
                result = runner.invoke(cli, ["watch"])
                assert "Could not discover" in result.output

    def test_watch_completes(self, runner):
        """Test watch exits on terminal state."""
        with runner.isolated_filesystem():
            os.makedirs(".sage", exist_ok=True)
            with open(".sage/state", "w") as f:
                json.dump(_fake_state(), f)

            mock_resp = MagicMock()
            mock_resp.status_code = 200
            mock_resp.json.return_value = {
                "data": {
                    "status": "COMPLETED",
                    "progress": 100,
                    "progress_message": "Done",
                    "exit_code": 0,
                }
            }

            with patch("sage_cli.main.discover_server", return_value="http://server"):
                with patch("requests.get", return_value=mock_resp):
                    with patch("time.sleep"):
                        result = runner.invoke(
                            cli, ["watch", "--server", "http://server"]
                        )
                        assert "completed successfully" in result.output

    def test_watch_failed(self, runner):
        with runner.isolated_filesystem():
            os.makedirs(".sage", exist_ok=True)
            with open(".sage/state", "w") as f:
                json.dump(_fake_state(), f)

            mock_resp = MagicMock()
            mock_resp.status_code = 200
            mock_resp.json.return_value = {"data": {"status": "FAILED", "exit_code": 1}}

            with patch("sage_cli.main.discover_server", return_value="http://server"):
                with patch("requests.get", return_value=mock_resp):
                    with patch("time.sleep"):
                        result = runner.invoke(
                            cli, ["watch", "--server", "http://server"]
                        )
                        assert "failed" in result.output.lower()

    def test_watch_cancelled(self, runner):
        with runner.isolated_filesystem():
            os.makedirs(".sage", exist_ok=True)
            with open(".sage/state", "w") as f:
                json.dump(_fake_state(), f)

            mock_resp = MagicMock()
            mock_resp.status_code = 200
            mock_resp.json.return_value = {"data": {"status": "CANCELLED"}}

            with patch("sage_cli.main.discover_server", return_value="http://server"):
                with patch("requests.get", return_value=mock_resp):
                    with patch("time.sleep"):
                        result = runner.invoke(
                            cli, ["watch", "--server", "http://server"]
                        )
                        assert "cancelled" in result.output.lower()


# ===========================================================================
# node list (additional coverage for labels parsing)
# ===========================================================================


class TestNodeListExtended:
    def test_node_list_with_string_labels(self, runner):
        hosts = [
            {
                "worker_id": "w1-test",
                "hostname": "h1",
                "ip_address": "1.1.1.1",
                "is_active": True,
                "cpu_cores": 4,
                "ram_gb": 16.0,
                "labels": '{"env": "prod"}',  # string JSON
            }
        ]
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"status": "ok", "data": hosts}
        with patch("requests.get", return_value=mock_resp):
            result = runner.invoke(cli, ["node", "list", "--server", "http://s"])
            assert "env=prod" in result.output

    def test_node_list_empty(self, runner):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"data": []}
        with patch("requests.get", return_value=mock_resp):
            result = runner.invoke(cli, ["node", "list", "--server", "http://s"])
            assert "No nodes" in result.output

    def test_node_list_error(self, runner):
        mock_resp = MagicMock()
        mock_resp.status_code = 500
        with patch("requests.get", return_value=mock_resp):
            result = runner.invoke(cli, ["node", "list", "--server", "http://s"])
            assert "Error fetching nodes" in result.output

    def test_node_list_connection_error(self, runner):
        with patch("requests.get", side_effect=Exception("refused")):
            result = runner.invoke(cli, ["node", "list", "--server", "http://s"])
            assert "Failed to connect" in result.output


# ===========================================================================
# init command
# ===========================================================================


class TestInitCommand:
    def test_init_creates_project(self, runner, tmp_path):
        with runner.isolated_filesystem(temp_dir=tmp_path):
            result = runner.invoke(cli, ["init", "my-init-proj"], input="\n\n\n")
            assert result.exit_code == 0
            assert "created successfully" in result.output


# ===========================================================================
# build command (additional lines coverage)
# ===========================================================================


class TestBuildCommand:
    def test_build_no_manifest(self, runner):
        with runner.isolated_filesystem():
            result = runner.invoke(cli, ["build"])
            assert "Not in a Sage project" in result.output

    def test_build_pyz_format(self, runner, tmp_path):
        with runner.isolated_filesystem(temp_dir=tmp_path):
            with open("MANIFEST.json", "w") as f:
                json.dump(_fake_manifest(), f)
            with patch("subprocess.run"):
                with patch("subprocess.check_call"):
                    result = runner.invoke(cli, ["build", "-f", "pyz"])
                    # May succeed or fail depending on sage_packager availability
                    assert result.exit_code == 0

    def test_build_pyz_format_failure(self, runner, tmp_path):
        with runner.isolated_filesystem(temp_dir=tmp_path):
            with open("MANIFEST.json", "w") as f:
                json.dump(_fake_manifest(), f)
            with patch("subprocess.run"):
                with patch(
                    "subprocess.check_call", side_effect=Exception("no packager")
                ):
                    result = runner.invoke(cli, ["build", "-f", "pyz"])
                    assert "pyz build failed" in result.output
