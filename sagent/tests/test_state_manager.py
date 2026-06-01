import os
import shutil
import tempfile
import pytest
import json
from pathlib import Path
from sagent.state_manager import OutboxManager


@pytest.fixture
def temp_state_dir():
    dir_path = tempfile.mkdtemp()
    yield dir_path
    shutil.rmtree(dir_path)


def test_outbox_manager_persistence(temp_state_dir):
    manager = OutboxManager(temp_state_dir)

    # Enqueue two updates
    update_id1 = manager.enqueue_status_update("task-1", "RUNNING", {"progress": 0.1})
    update_id2 = manager.enqueue_status_update("task-1", "RUNNING", {"progress": 0.5})

    # Verify both are on disk
    pending = manager.get_pending_updates()
    assert len(pending) == 2

    id_a, content_a = pending[0]
    id_b, content_b = pending[1]

    assert id_a == update_id1
    assert content_a["task_id"] == "task-1"
    assert content_a["status"] == "RUNNING"
    assert content_a["payload"]["progress"] == 0.1

    assert id_b == update_id2
    assert content_b["payload"]["progress"] == 0.5

    # Clear first one
    manager.clear_update(update_id1)

    # Verify only second one remains
    pending = manager.get_pending_updates()
    assert len(pending) == 1
    assert pending[0][0] == update_id2


def test_outbox_manager_order(temp_state_dir):
    manager = OutboxManager(temp_state_dir)

    manager.enqueue_status_update("task-1", "RUNNING", {"step": 1})
    manager.enqueue_status_update("task-1", "RUNNING", {"step": 2})
    manager.enqueue_status_update("task-1", "RUNNING", {"step": 3})

    pending = manager.get_pending_updates()
    steps = [c["payload"]["step"] for _, c in pending]
    assert steps == [1, 2, 3]


def test_outbox_manager_restart_resilience(temp_state_dir):
    manager = OutboxManager(temp_state_dir)
    manager.enqueue_status_update("task-1", "COMPLETED")

    # New manager instance with same dir
    new_manager = OutboxManager(temp_state_dir)
    pending = new_manager.get_pending_updates()
    assert len(pending) == 1
    assert pending[0][1]["status"] == "COMPLETED"
