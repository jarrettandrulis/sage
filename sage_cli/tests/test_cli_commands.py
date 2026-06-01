import os
from unittest.mock import MagicMock, patch

import pytest
from click.testing import CliRunner

from sage_cli.main import cli


@pytest.fixture
def runner():
    return CliRunner()


def test_artifact_get_command(runner):
    with patch(
        "sage_cli.commands.artifact.discover_store", return_value="http://store"
    ):
        with patch("requests.get") as mock_get:
            # Setup mock for streaming response
            mock_response = MagicMock()
            mock_response.status_code = 200
            mock_response.headers = {"content-length": "4"}
            mock_response.iter_content.return_value = [b"test"]
            mock_get.return_value.__enter__.return_value = mock_response

            with runner.isolated_filesystem():
                result = runner.invoke(cli, ["artifact", "get", "test.txt"])
                assert result.exit_code == 0
                assert "Successfully downloaded" in result.output
                assert os.path.exists("test.txt")
                with open("test.txt", "rb") as f:
                    assert f.read() == b"test"

                # Verify it calls the correct endpoint
                called_url = mock_get.call_args[0][0]
                assert "artifacts/download/test.txt" in called_url


def test_artifact_get_command_subdir(runner):
    with patch(
        "sage_cli.commands.artifact.discover_store", return_value="http://store"
    ):
        with patch("requests.get") as mock_get:
            # Setup mock for streaming response
            mock_response = MagicMock()
            mock_response.status_code = 200
            mock_response.headers = {"content-length": "4"}
            mock_response.iter_content.return_value = [b"test"]
            mock_get.return_value.__enter__.return_value = mock_response

            with runner.isolated_filesystem():
                # Test with output path that includes a new directory
                result = runner.invoke(
                    cli, ["artifact", "get", "results/model.pt", "out/model.pt"]
                )
                assert result.exit_code == 0
                assert "Successfully downloaded" in result.output
                assert os.path.exists("out/model.pt")
                with open("out/model.pt", "rb") as f:
                    assert f.read() == b"test"

                # Verify it calls the correct endpoint
                called_url = mock_get.call_args[0][0]
                assert "artifacts/download/results/model.pt" in called_url


def test_node_list_command(runner):
    with patch("sage_cli.main.discover_server", return_value="http://server"):
        with patch("requests.get") as mock_get:
            mock_get.return_value.status_code = 200
            mock_get.return_value.json.return_value = {
                "status": "ok",
                "data": [
                    {
                        "worker_id": "w1",
                        "ip_address": "1.1.1.1",
                        "is_active": True,
                        "cpu_cores": 4,
                        "ram_gb": 16.0,
                    }
                ],
            }
            result = runner.invoke(cli, ["node", "list"])
            assert result.exit_code == 0
            assert "w1" in result.output


def test_task_list_command(runner):
    with patch("sage_cli.main.discover_server", return_value="http://server"):
        with patch("requests.get") as mock_get:
            mock_get.return_value.status_code = 200
            mock_get.return_value.json.return_value = {
                "status": "ok",
                "data": [
                    {
                        "task_id": "t1",
                        "job_name": "j1",
                        "status": "COMPLETED",
                        "assigned_node_id": "w1",
                    }
                ],
            }
            result = runner.invoke(cli, ["list"])
            assert result.exit_code == 0
            assert "t1" in result.output


def test_artifact_list_command(runner):
    with patch(
        "sage_cli.commands.artifact.discover_store", return_value="http://store"
    ):
        with patch("requests.get") as mock_get:
            mock_get.return_value.status_code = 200
            mock_get.return_value.json.return_value = {
                "status": "ok",
                "files": [{"name": "f1.txt", "size": 1024}],
            }
            result = runner.invoke(cli, ["artifact", "list"])
            assert result.exit_code == 0
            assert "f1.txt" in result.output
            assert mock_get.called
            # Verify it calls the correct endpoint (fixed from /list to /artifacts/list)
            assert "artifacts/list" in mock_get.call_args[0][0]


def test_logs_command(runner):
    task_id = "12345678-1234-1234-1234-1234567890ab"
    with patch("sage_cli.main.discover_server", return_value="http://server"):
        with patch(
            "sage_cli.commands.artifact.discover_store", return_value="http://store"
        ):
            with patch("requests.get") as mock_get:
                mock_get.return_value = MagicMock(
                    status_code=200, text="log line 1\nlog line 2"
                )
                result = runner.invoke(cli, ["logs", task_id])
                assert result.exit_code == 0
                assert "log line 1" in result.output


def test_version_command_explicit(runner):
    result = runner.invoke(cli, ["version"])
    assert result.exit_code == 0
    assert "Sage CLI version" in result.output
