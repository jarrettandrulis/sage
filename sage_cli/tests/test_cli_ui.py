import pytest
from unittest.mock import MagicMock, patch
from sage_cli.ui import (
    format_json,
    print_task_table,
    print_node_table,
    info,
    error,
    success,
)


def test_format_json():
    data = {"a": 1}
    formatted = format_json(data)
    assert '"a": 1' in formatted


def test_ui_helpers():
    # Just verify they don't crash
    with patch("click.echo") as mock_echo:
        info("msg")
        error("err")
        success("ok")
        assert mock_echo.call_count == 3


def test_print_tables():
    # Verify no crash and calls click.echo
    tasks = [
        {
            "task_id": "t1",
            "project_name": "p1",
            "status": "COMPLETED",
            "created_at": "now",
        }
    ]
    nodes = [
        {
            "worker_id": "w1",
            "hostname": "h1",
            "is_active": True,
            "cpu_cores": 4,
            "ram_gb": 8.0,
        }
    ]

    with patch("click.echo") as mock_echo:
        print_task_table(tasks)
        print_node_table(nodes)
        assert mock_echo.called
        # Verify some content was printed
        all_output = "".join([str(c) for c in mock_echo.call_args_list])
        assert "t1" in all_output or "p1" in all_output
        assert "w1" in all_output or "h1" in all_output
