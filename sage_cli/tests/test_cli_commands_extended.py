import json
import os
from pathlib import Path
from unittest.mock import MagicMock, patch
import pytest
from click.testing import CliRunner
from sage_cli.main import cli


@pytest.fixture
def runner():
    return CliRunner()


def test_logs_no_args_no_state(runner):
    """Test logs command fails without args and no local state."""
    with runner.isolated_filesystem():
        result = runner.invoke(cli, ["logs"])
        assert "Error: Please provide a task ID or project name" in result.output


@patch("requests.get")
def test_logs_streaming(mock_get, runner, tmp_path):
    """Test logs command streaming logic."""
    # Mock responses: 1. status check, 2. log content
    mock_resp_status = MagicMock()
    mock_resp_status.status_code = 200
    mock_resp_status.json.return_value = {
        "data": [{"status": "COMPLETED", "task_id": "my-task"}]
    }

    mock_resp_logs = MagicMock()
    mock_resp_logs.status_code = 200
    mock_resp_logs.text = "log content"

    mock_get.side_effect = [mock_resp_status, mock_resp_logs]

    with runner.isolated_filesystem(temp_dir=tmp_path):
        # Mock discovery
        with (
            patch("sage_cli.main.discover_server", return_value="http://server"),
            patch("sage_cli.main.discover_store", return_value="http://store"),
        ):

            result = runner.invoke(cli, ["logs", "my-task"])
            assert "Streaming logs for my-task" in result.output
            assert "log content" in result.output


@patch("requests.get")
def test_list_tasks(mock_get, runner):
    """Test list command."""
    mock_get.return_value.status_code = 200
    mock_get.return_value.json.return_value = {
        "data": [{"task_id": "t1", "status": "CREATED"}]
    }

    with patch("sage_cli.main.discover_server", return_value="http://server"):
        result = runner.invoke(cli, ["list"])
        assert result.exit_code == 0
        assert "t1" in result.output


@patch("requests.post")
def test_job_cancel(mock_post, runner, tmp_path):
    """Test job cancel command."""
    mock_post.return_value.status_code = 200

    with runner.isolated_filesystem(temp_dir=tmp_path):
        with patch("sage_cli.main.discover_server", return_value="http://server"):
            result = runner.invoke(cli, ["job", "cancel", "t1"])
            assert "marked for cancellation" in result.output
            assert mock_post.called


@patch("requests.post")
def test_secret_set(mock_post, runner, tmp_path):
    """Test secret set command."""
    mock_post.return_value.status_code = 200

    with runner.isolated_filesystem(temp_dir=tmp_path):
        # Create MANIFEST.json
        with open("MANIFEST.json", "w") as f:
            json.dump({"name": "my-proj"}, f)

        with patch("sage_cli.main.discover_server", return_value="http://server"):
            result = runner.invoke(cli, ["secret", "set", "MY_KEY", "MY_VAL"])
            assert "Secret 'MY_KEY' set" in result.output
            assert mock_post.called


@patch("requests.get")
def test_secret_ls(mock_get, runner, tmp_path):
    """Test secret ls command."""
    mock_get.return_value.status_code = 200
    mock_get.return_value.json.return_value = {"secrets": {"K1": "v1"}}

    with runner.isolated_filesystem(temp_dir=tmp_path):
        with open("MANIFEST.json", "w") as f:
            json.dump({"name": "my-proj"}, f)

        with patch("sage_cli.main.discover_server", return_value="http://server"):
            result = runner.invoke(cli, ["secret", "ls"])
            assert "K1" in result.output


@patch("requests.delete")
def test_secret_rm(mock_delete, runner, tmp_path):
    """Test secret rm command."""
    mock_delete.return_value.status_code = 200

    with runner.isolated_filesystem(temp_dir=tmp_path):
        with open("MANIFEST.json", "w") as f:
            json.dump({"name": "my-proj"}, f)

        with patch("sage_cli.main.discover_server", return_value="http://server"):
            result = runner.invoke(cli, ["secret", "rm", "K1"])
            assert "Secret 'K1' removed" in result.output
            assert mock_delete.called
