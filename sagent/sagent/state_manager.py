import json
import logging
import os
import time
import uuid
from pathlib import Path
from typing import Optional, Dict, Any

logger = logging.getLogger(__name__)


class StateManager:
    """
    Manages local persistence of task state for Sagent reliability.
    """

    def __init__(self, state_dir: str):
        self.state_dir = Path(state_dir)
        self.tasks_dir = self.state_dir / "tasks"
        self.setup_directories()

    def setup_directories(self):
        """Ensure state directories exist."""
        try:
            os.makedirs(self.tasks_dir, exist_ok=True)
            logger.info(f"State directories ensured at {self.tasks_dir}")
        except Exception as e:
            logger.error(f"Failed to create state directories: {e}")

    def save_task(self, task: dict):
        """
        Save task metadata to disk.
        """
        task_id = task.get("task_id")
        if not task_id:
            logger.error("Cannot save task without task_id")
            return

        file_path = self.tasks_dir / f"{task_id}.json"
        try:
            temp_path = file_path.with_suffix(".tmp")
            with open(temp_path, "w") as f:
                json.dump(task, f, indent=2)
            os.replace(temp_path, file_path)
            logger.debug(f"Saved state for task {task_id}")
        except Exception as e:
            logger.error(f"Failed to save state for task {task_id}: {e}")

    def remove_task(self, task_id: str):
        """
        Remove task state from disk upon completion.
        """
        file_path = self.tasks_dir / f"{task_id}.json"
        try:
            if file_path.exists():
                file_path.unlink()
                logger.debug(f"Removed state for task {task_id}")
        except Exception as e:
            logger.error(f"Failed to remove state for task {task_id}: {e}")

    def load_all_tasks(self) -> Dict[str, dict]:
        """
        Load all active tasks from disk.
        """
        tasks: Dict[str, dict] = {}
        if not self.tasks_dir.exists():
            return tasks

        for file_path in self.tasks_dir.glob("*.json"):
            try:
                with open(file_path, "r") as f:
                    task = json.load(f)
                    task_id = task.get("task_id")
                    if task_id:
                        tasks[task_id] = task
            except Exception as e:
                logger.error(f"Failed to load task state from {file_path}: {e}")

        logger.info(f"Loaded {len(tasks)} tasks from local state")
        return tasks


class OutboxManager:
    """
    Manages local persistence of status updates for Outbox Pattern.
    Ensures updates are delivered even after network failure or agent restart.
    """

    def __init__(self, state_dir: str):
        self.state_dir = Path(state_dir)
        self.outbox_dir = self.state_dir / "outbox"
        self.setup_directories()

    def setup_directories(self):
        """Ensure outbox directory exists."""
        try:
            os.makedirs(self.outbox_dir, exist_ok=True)
            logger.info(f"Outbox directory ensured at {self.outbox_dir}")
        except Exception as e:
            logger.error(f"Failed to create outbox directory: {e}")

    def enqueue_status_update(
        self, task_id: str, status: str, payload: Optional[Dict[Any, Any]] = None
    ) -> str:
        """
        Save status update metadata to disk.
        Returns a unique update_id.
        """
        update_id = f"{time.time_ns()}-{uuid.uuid4().hex[:8]}"
        file_path = self.outbox_dir / f"{update_id}.json"

        content = {
            "update_id": update_id,
            "task_id": task_id,
            "status": status,
            "payload": payload or {},
            "timestamp": time.time(),
        }

        try:
            temp_path = file_path.with_suffix(".tmp")
            with open(temp_path, "w") as f:
                json.dump(content, f, indent=2)
            os.replace(temp_path, file_path)
            logger.debug(f"Enqueued status update {update_id} for task {task_id}")
            return update_id
        except Exception as e:
            logger.error(f"Failed to enqueue status update {update_id}: {e}")
            return ""

    def get_pending_updates(self) -> list[tuple[str, dict]]:
        """
        Load all pending status updates from disk, sorted by timestamp.
        Returns list of (update_id, content).
        """
        updates: list[tuple[str, dict]] = []
        if not self.outbox_dir.exists():
            return updates

        # Sorting by filename should give correct order since it starts with timestamp
        for file_path in sorted(self.outbox_dir.glob("*.json")):
            try:
                with open(file_path, "r") as f:
                    content = json.load(f)
                    update_id = content.get("update_id")
                    if update_id:
                        updates.append((update_id, content))
            except Exception as e:
                logger.error(f"Failed to load status update from {file_path}: {e}")

        return updates

    def clear_update(self, update_id: str):
        """
        Remove status update from disk upon successful delivery.
        """
        file_path = self.outbox_dir / f"{update_id}.json"
        try:
            if file_path.exists():
                file_path.unlink()
                logger.debug(f"Cleared status update {update_id}")
        except Exception as e:
            logger.error(f"Failed to clear status update {update_id}: {e}")
