from unittest.mock import MagicMock, patch

import pytest
from click.testing import CliRunner

from sage_cli.main import cli


@pytest.fixture
def runner():
    return CliRunner()


def test_node_label_command(runner):
    """Test 'sage node label' command."""
    with patch("sage_cli.main.discover_server", return_value="http://server"):
        with patch("sage_cli.main.requests.get") as mock_get, patch(
            "sage_cli.main.requests.post"
        ) as mock_post:

            mock_get.return_value.status_code = 200
            mock_get.return_value.json.return_value = {
                "status": "ok",
                "data": [{"worker_id": "w1", "hostname": "h1"}],
            }

            mock_post.return_value.status_code = 200
            mock_post.return_value.json.return_value = {
                "status": "ok",
                "message": "Labels updated",
            }

            # Run command: sage node label w1 region=us-east
            result = runner.invoke(cli, ["node", "label", "w1", "region=us-east"])

            assert result.exit_code == 0
            assert "Labels updated" in result.output

            # Verify request
            mock_post.assert_called_once()
            call_url = mock_post.call_args[0][0]
            assert "/hosts/w1/labels" in call_url
            payload = mock_post.call_args[1]["json"]
            assert payload == {"region": "us-east"}


def test_node_label_multiple(runner):
    """Test 'sage node label' with multiple labels."""
    with patch("sage_cli.main.discover_server", return_value="http://server"):
        with patch("sage_cli.main.requests.get") as mock_get, patch(
            "sage_cli.main.requests.post"
        ) as mock_post:

            mock_get.return_value.status_code = 200
            mock_get.return_value.json.return_value = {
                "status": "ok",
                "data": [{"worker_id": "w1", "hostname": "h1"}],
            }

            mock_post.return_value.status_code = 200

            result = runner.invoke(cli, ["node", "label", "w1", "a=1", "b=2"])
            assert result.exit_code == 0
            payload = mock_post.call_args[1]["json"]
            assert payload == {"a": "1", "b": "2"}
