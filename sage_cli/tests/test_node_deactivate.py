from unittest.mock import MagicMock, patch

import pytest
from click.testing import CliRunner

from sage_cli.main import cli


@pytest.fixture
def runner():
    return CliRunner()


def test_node_deactivate_command(runner):
    """Test 'sage node deactivate' command with confirmation."""
    with patch("sage_cli.main.discover_server", return_value="http://server"):
        with patch("sage_cli.main.requests.get") as mock_get, patch(
            "sage_cli.main.requests.delete"
        ) as mock_delete:

            mock_get.return_value.status_code = 200
            mock_get.return_value.json.return_value = {
                "status": "ok",
                "data": [{"worker_id": "w1", "hostname": "h1"}],
            }

            mock_delete.return_value.status_code = 200
            mock_delete.return_value.json.return_value = {
                "status": "ok",
                "message": "Node deleted successfully",
            }

            # Run command: sage node deactivate w1
            # Simulate 'y' for confirmation
            result = runner.invoke(cli, ["node", "deactivate", "w1"], input="y\n")

            assert result.exit_code == 0
            assert "Node deleted successfully" in result.output
            assert "Are you sure you want to deactivate" in result.output

            # Verify request
            mock_delete.assert_called_once()
            call_url = mock_delete.call_args[0][0]
            assert "/hosts/w1" in call_url


def test_node_deactivate_yes_flag(runner):
    """Test 'sage node deactivate' command with --yes flag."""
    with patch("sage_cli.main.discover_server", return_value="http://server"):
        with patch("sage_cli.main.requests.get") as mock_get, patch(
            "sage_cli.main.requests.delete"
        ) as mock_delete:

            mock_get.return_value.status_code = 200
            mock_get.return_value.json.return_value = {
                "status": "ok",
                "data": [{"worker_id": "w1", "hostname": "h1"}],
            }

            mock_delete.return_value.status_code = 200
            mock_delete.return_value.json.return_value = {
                "status": "ok",
                "message": "Node deleted successfully",
            }

            # Run command: sage node deactivate w1 --yes
            result = runner.invoke(cli, ["node", "deactivate", "w1", "--yes"])

            assert result.exit_code == 0
            assert "Node deleted successfully" in result.output
            assert "Are you sure" not in result.output

            # Verify request
            mock_delete.assert_called_once()


def test_node_deactivate_abort(runner):
    """Test 'sage node deactivate' command aborting confirmation."""
    with patch("sage_cli.main.discover_server", return_value="http://server"):
        with patch("sage_cli.main.requests.get") as mock_get, patch(
            "sage_cli.main.requests.delete"
        ) as mock_delete:

            mock_get.return_value.status_code = 200
            mock_get.return_value.json.return_value = {
                "status": "ok",
                "data": [{"worker_id": "w1", "hostname": "h1"}],
            }

            # Run command: sage node deactivate w1
            # Simulate 'n' for confirmation
            result = runner.invoke(cli, ["node", "deactivate", "w1"], input="n\n")

            assert result.exit_code == 0
            assert "Aborted" in result.output
            mock_delete.assert_not_called()
