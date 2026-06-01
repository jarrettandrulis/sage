import pytest
from unittest.mock import MagicMock, patch, call
from click.testing import CliRunner
import json
import time
from pathlib import Path
from sage_cli.main import cli, _get_status_view


@pytest.fixture
def mock_project_state(tmp_path, monkeypatch):
    """Create a fake .sage/state file."""
    sage_dir = tmp_path / ".sage"
    sage_dir.mkdir()
    state_file = sage_dir / "state"
    state_data = {"project_name": "test-project", "last_task_id": "task-12345"}
    state_file.write_text(json.dumps(state_data))

    # Mock Path.exists and open to use our temp file
    monkeypatch.chdir(tmp_path)
    return state_data


def test_get_status_view_rendering(requests_mock):
    """Test that _get_status_view correctly handles API responses and returns a Layout."""
    server_url = "http://localhost:54321"
    project_name = "test-project"

    # Mock task list
    requests_mock.get(
        f"{server_url}/task/tasks?project_name={project_name}&limit=10",
        json={
            "status": "ok",
            "data": [
                {
                    "task_id": "task-1",
                    "job_name": "job-1",
                    "status": "COMPLETED",
                    "created_at": "2023-01-01T00:00:00",
                    "assigned_node_id": "node-1",
                }
            ],
        },
    )

    # Mock node list
    requests_mock.get(
        f"{server_url}/node/hosts",
        json={
            "status": "ok",
            "data": [
                {
                    "worker_id": "node-1",
                    "hostname": "host-1",
                    "is_active": True,
                    "metrics": {
                        "cpu_usage_percent": 45.5,
                        "memory_usage_percent": 60.2,
                        "gpus": [{"load_percent": 10.0}],
                    },
                }
            ],
        },
    )

    layout = _get_status_view(server_url, project_name, "task-1")

    assert layout is not None
    # We can't easily inspect the internal structure of Layout without deep-diving into Rich
    # but we can verify it has the expected split
    child_names = [child.name for child in layout.children]
    assert "tasks" in child_names
    assert "nodes" in child_names


@patch("sage_cli.main.Live")
@patch("sage_cli.main.discover_server")
@patch("time.sleep", side_effect=[None, KeyboardInterrupt])  # Loop twice then exit
def test_status_watch_mode(
    mock_sleep, mock_discover, mock_live, mock_project_state, requests_mock
):
    """Test 'sage status --watch' loop and Rich Live integration."""
    mock_discover.return_value = "http://localhost:54321"

    # Mock API calls for _get_status_view
    requests_mock.get("http://localhost:54321/task/tasks", json={"data": []})
    requests_mock.get("http://localhost:54321/node/hosts", json={"data": []})

    runner = CliRunner()
    result = runner.invoke(cli, ["status", "--watch"])

    # Verify Live was started
    assert mock_live.called

    # Verify update was called in the loop
    # We mocked sleep to raise KeyboardInterrupt on second call, so it should run at least once
    assert mock_live.return_value.__enter__.return_value.update.called

    assert result.exit_code == 0
