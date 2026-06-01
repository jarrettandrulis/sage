import pytest
from unittest.mock import MagicMock, patch
from click.testing import CliRunner
from sage_cli.main import cli


@pytest.fixture
def runner():
    return CliRunner()


def test_workflow_status_empty(runner):
    """Test workflow status when no tasks found."""
    with patch("sage_cli.main.discover_server", return_value="http://server"), patch(
        "sage_cli.main.requests.get"
    ) as mock_get:

        mock_get.return_value.status_code = 200
        mock_get.return_value.json.return_value = {"status": "ok", "data": []}

        result = runner.invoke(cli, ["workflow", "status", "test-proj"])
        assert result.exit_code == 0
        assert "No tasks found" in result.output


def test_workflow_status_graph(runner):
    """Test hierarchical display of workflow."""
    with patch("sage_cli.main.discover_server", return_value="http://server"), patch(
        "sage_cli.main.requests.get"
    ) as mock_get:

        tasks = [
            {
                "task_id": "id1",
                "job_name": "t1",
                "status": "COMPLETED",
                "depends_on": None,
            },
            {
                "task_id": "id2",
                "job_name": "t2",
                "status": "STARTED",
                "depends_on": ["t1"],
            },
        ]
        mock_get.return_value.status_code = 200
        mock_get.return_value.json.return_value = {"status": "ok", "data": tasks}

        result = runner.invoke(cli, ["workflow", "status", "test-proj"])
        assert result.exit_code == 0
        assert "Workflow: test-proj" in result.output
        assert "t1" in result.output
        assert "└──" in result.output or "├──" in result.output
        assert "t2" in result.output
