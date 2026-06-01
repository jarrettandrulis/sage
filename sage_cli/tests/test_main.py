import json
import os
from pathlib import Path
from unittest.mock import MagicMock, patch, AsyncMock

import pytest
import httpx
from click.testing import CliRunner

from sage_cli.main import cli


@pytest.fixture
def runner():
    return CliRunner()


def test_create_project(runner, tmp_path):
    """Test 'sage project create' command."""
    with runner.isolated_filesystem(temp_dir=tmp_path):
        result = runner.invoke(
            cli, ["project", "create", "test-project"], input="\n\n\n"
        )
        assert result.exit_code == 0

        assert "created successfully" in result.output

        project_dir = Path("test-project")
        assert project_dir.exists()
        assert (project_dir / "MANIFEST.json").exists()
        assert (project_dir / "main.py").exists()


def test_build_project(runner, tmp_path):
    """Test 'sage build' command."""
    with runner.isolated_filesystem(temp_dir=tmp_path):
        # Create a dummy project first
        runner.invoke(cli, ["project", "create", "my-proj"], input="\n\n\n")
        os.chdir("my-proj")

        # Mock subprocess.run for isort and black
        with patch("subprocess.run") as mock_run:
            mock_run.return_value.returncode = 0
            mock_run.return_value.stdout = "formatter output that should stay quiet"
            result = runner.invoke(cli, ["build"])
            assert result.exit_code == 0
            assert "formatter output" not in result.output
            assert "Build complete" in result.output
            assert Path("dist").exists()
            assert any(Path("dist").glob("*.tar.gz"))


def test_build_skips_missing_formatters(runner, tmp_path):
    with runner.isolated_filesystem(temp_dir=tmp_path):
        runner.invoke(cli, ["project", "create", "missing-tools"], input="\n\n\n")
        os.chdir("missing-tools")

        with patch("sage_cli.main.shutil.which", return_value=None), patch(
            "subprocess.run"
        ) as mock_run:
            result = runner.invoke(cli, ["build"])

        assert result.exit_code == 0
        assert "Skipping isort" in result.output
        assert "Skipping black" in result.output
        assert "Build complete" in result.output
        mock_run.assert_not_called()


def test_build_sagescript_packages_compiled_task(runner, tmp_path):
    def fake_compile(script, output_dir, backend):
        task_dir = Path(output_dir) / "default"
        task_dir.mkdir(parents=True)
        (task_dir / "MANIFEST.json").write_text(
            json.dumps(
                {
                    "entrypoint": "python3 main.py",
                    "resources": {"image": "compiled:latest", "gpu": 1},
                }
            )
        )
        (task_dir / "main.py").write_text("print('compiled')\n")
        (task_dir / "install_deps.sh").write_text("#!/bin/bash\ntrue\n")

    with runner.isolated_filesystem(temp_dir=tmp_path):
        result = runner.invoke(
            cli,
            [
                "project",
                "create",
                "script-proj",
                "--type",
                "sagescript",
                "--template",
                "generic",
            ],
        )
        assert result.exit_code == 0
        os.chdir("script-proj")

        with patch("sage_script.main.compile_script", side_effect=fake_compile), patch(
            "sage_cli.main._run_optional_formatter"
        ):
            result = runner.invoke(cli, ["build"])

        assert result.exit_code == 0
        assert "Compiling Sage Script for package: model.sage" in result.output

        import tarfile

        pkg = next(Path("dist").glob("*.tar.gz"))
        with tarfile.open(pkg, "r:gz") as tar:
            names = tar.getnames()
            assert "main.py" in names
            assert "setup.sh" in names
            assert "install_deps.sh" in names
            assert "model.sage" not in names
            manifest = json.loads(tar.extractfile("MANIFEST.json").read().decode())

        assert manifest["name"] == "script-proj"
        assert manifest["type"] == "SAGESCRIPT"
        assert manifest["entrypoint"] == "python3 main.py"
        assert manifest["resources"]["image"] == "sage-base-gpu:latest"


def test_setup_runbook_non_interactive(runner):
    result = runner.invoke(
        cli,
        [
            "setup",
            "--non-interactive",
            "--role",
            "full",
            "--server",
            "http://hub.local:54321",
            "--store",
            "http://hub.local:54322",
            "--amd",
            "--node-host",
            "node-01.local",
        ],
    )

    assert result.exit_code == 0
    assert "Ubuntu Server 26.04 LTS" in result.output
    assert "ssh sage@node-01.local" in result.output
    assert "curl -fsSL" in result.output
    assert "sagent.main setup" in result.output
    assert "--install-rocm" in result.output


def test_help_shows_project_cycle_commands(runner):
    result = runner.invoke(cli, ["--help"])

    assert result.exit_code == 0
    for command in ("init", "run", "build", "deploy", "setup"):
        assert command in result.output


def test_sageignore_logic(runner, tmp_path):
    """Test that .sageignore correctly excludes files."""
    with runner.isolated_filesystem(temp_dir=tmp_path):
        runner.invoke(cli, ["project", "create", "ignore-test"], input="\n\n\n")
        os.chdir("ignore-test")

        # Create a file to ignore
        secret_file = Path("secret.txt")
        secret_file.write_text("shhh")
        Path("venv/bin").mkdir(parents=True)
        Path("venv/bin/python").write_text("local interpreter")
        Path("data/raw").mkdir(parents=True)
        Path("data/raw/input.csv").write_text("large,data")

        # Add to .sageignore
        Path(".sageignore").write_text("secret.txt\nvenv/\ndata/raw/\n")

        with patch("subprocess.run"):
            runner.invoke(cli, ["build"])

            # Check tarball contents
            import tarfile

            pkg = list(Path("dist").glob("*.tar.gz"))[0]
            with tarfile.open(pkg, "r:gz") as tar:
                names = tar.getnames()
                assert "secret.txt" not in names
                assert "venv/bin/python" not in names
                assert "data/raw/input.csv" not in names
                assert "main.py" in names


@patch("httpx.AsyncClient.get", new_callable=AsyncMock)
@patch("sage_cli.main._upload_to_store", new_callable=AsyncMock)
def test_deploy_search(mock_upload, mock_get, runner, tmp_path):
    """Test deploy command discovery (mocked)."""
    # Setup mocks
    mock_get.return_value = MagicMock(spec=httpx.Response)
    mock_get.return_value.status_code = 404  # Force upload

    with runner.isolated_filesystem(temp_dir=tmp_path):
        runner.invoke(cli, ["project", "create", "deploy-test"], input="\n\n\n")
        os.chdir("deploy-test")
        with patch("subprocess.run"):
            runner.invoke(cli, ["build"])

        # Mock discovery
        with patch(
            "sage_cli.main.discover_server", return_value="http://fake-server"
        ), patch("sage_cli.main.discover_store", return_value="http://fake-store"):

            result = runner.invoke(cli, ["deploy"])
            assert "Found server at http://fake-server" in result.output
            assert "Found store at http://fake-store" in result.output


@patch("httpx.AsyncClient.get", new_callable=AsyncMock)
@patch("httpx.AsyncClient.post", new_callable=AsyncMock)
@patch("sage_cli.main._upload_to_store", new_callable=AsyncMock)
def test_deploy_with_volumes(mock_upload, mock_post, mock_get, runner, tmp_path):
    """Test that volumes are included in the deployment payload."""
    # Setup mocks
    mock_get.return_value = MagicMock(spec=httpx.Response)
    mock_get.return_value.status_code = 404  # Force upload

    mock_upload.return_value = {
        "status": "ok",
        "url": "http://fake-store.com/pkg.tar.gz",
    }

    mock_post.return_value = MagicMock(spec=httpx.Response)
    mock_post.return_value.status_code = 200
    mock_post.return_value.json.return_value = {"status": "ok", "task_id": "t1"}

    with runner.isolated_filesystem(temp_dir=tmp_path):
        runner.invoke(cli, ["project", "create", "vol-proj"], input="\n\n\n")
        os.chdir("vol-proj")

        # Manually add volumes to MANIFEST.json
        with open("MANIFEST.json", "r") as f:
            manifest = json.load(f)
        manifest["volumes"] = [
            {"host": "/data", "container": "/app/data", "mode": "ro"}
        ]
        with open("MANIFEST.json", "w") as f:
            json.dump(manifest, f)

        with patch("subprocess.run"):
            runner.invoke(cli, ["build"])

        # Mock discovery
        with patch(
            "sage_cli.main.discover_server", return_value="http://fake-server"
        ), patch("sage_cli.main.discover_store", return_value="http://fake-store"):

            result = runner.invoke(cli, ["deploy"])
            assert result.exit_code == 0
            assert "Submitting task to Sage Network..." in result.output

            # Check the payload sent to the server
            # It should be the last call to post()
            args, kwargs = mock_post.call_args
            payload = kwargs.get("json", {})
            assert "volumes" in payload
            assert payload["volumes"] == [
                {"host": "/data", "container": "/app/data", "mode": "ro"}
            ]
            assert payload["required_cpu_cores"] == 2
            assert payload["required_ram_gb"] == 4.0
            assert payload["required_gpu_type"] is None
            assert payload["required_vram_gb"] is None


@patch("sage_cli.main.requests.get")
def test_nodes_command(mock_get, runner):
    """Test 'sage node list' command."""
    mock_get.return_value.status_code = 200
    mock_get.return_value.json.return_value = {
        "data": [
            {
                "worker_id": "w1",
                "hostname": "host1",
                "is_active": True,
                "cpu_cores": 4,
                "ram_gb": 16.0,
            }
        ]
    }

    with patch("sage_cli.main.discover_server", return_value="http://fake"):
        result = runner.invoke(cli, ["node", "list"])
        assert result.exit_code == 0
        assert "host1" in result.output
        assert "ACTIVE" in result.output


@patch("sage_cli.main.requests.get")
def test_tasks_command(mock_get, runner):
    """Test 'sage list' command."""
    mock_get.return_value.status_code = 200
    mock_get.return_value.json.return_value = {
        "data": [
            {
                "task_id": "t1",
                "project_name": "p1",
                "status": "COMPLETED",
                "created_at": "today",
            }
        ]
    }

    with patch("sage_cli.main.discover_server", return_value="http://fake"):
        result = runner.invoke(cli, ["list"])
        assert result.exit_code == 0
        assert "p1" in result.output
        assert "COMPLETED" in result.output


@patch("sage_cli.main.requests.get")
def test_logs_command(mock_get, runner):
    """Test 'sage logs' command."""
    mock_get.return_value.status_code = 200
    mock_get.return_value.text = "log line 1\nlog line 2"

    with patch("sage_cli.main.discover_store", return_value="http://fake-store"):
        result = runner.invoke(cli, ["logs", "test-task"])
        assert result.exit_code == 0
        assert "log line 1" in result.output


def test_version_command(runner):
    """Test 'sage version' command."""
    with patch("sage_cli.__version__", "1.0.0", create=True):
        result = runner.invoke(cli, ["version"])
        assert result.exit_code == 0
        assert "Sage CLI version 1.0.0" in result.output
