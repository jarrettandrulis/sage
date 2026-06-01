"""
Abstract database backend interface for Sage Server.
"""

from abc import ABC, abstractmethod
from datetime import datetime
from typing import Any, Dict, List, Optional


class DatabaseBackend(ABC):
    """
    Abstract interface for database operations.
    Implementation: PostgresBackend
    """

    # =========================================================================
    # Connection Management
    # =========================================================================

    @abstractmethod
    async def connect(self) -> None:
        """Establish database connection."""
        pass

    @abstractmethod
    async def close(self) -> None:
        """Close database connection."""
        pass

    @abstractmethod
    async def is_connected(self) -> bool:
        """Check if database is connected."""
        pass

    # =========================================================================
    # Host/Node Management
    # =========================================================================

    @abstractmethod
    async def upsert_host(self, host_data: dict) -> bool:
        """Insert or update a host record."""
        pass

    @abstractmethod
    async def get_all_hosts(self, active_only: bool = False) -> List[Dict[str, Any]]:
        """Query all hosts from the database."""
        pass

    @abstractmethod
    async def update_host_labels(self, worker_id: str, labels: Dict[str, str]) -> bool:
        """Update labels for a specific host."""
        pass

    @abstractmethod
    async def set_host_cordoned(self, worker_id: str, cordoned: bool) -> bool:
        """Mark a host as cordoned (unschedulable) or restore it to schedulable."""
        pass

    @abstractmethod
    async def delete_host(self, worker_id: str) -> bool:
        """Permanently delete a host record."""
        pass

    @abstractmethod
    async def is_worker_active(self, worker_id: str) -> bool:
        """Check if a worker exists and is active."""
        pass

    @abstractmethod
    async def get_best_host(self) -> Optional[Dict[str, Any]]:
        """Get the active host with highest CPU core count."""
        pass

    @abstractmethod
    async def mark_inactive_hosts(self, inactive_threshold_minutes: int = 30) -> int:
        """Mark hosts as inactive if they haven't checked in recently."""
        pass

    # =========================================================================
    # Task Management
    # =========================================================================

    @abstractmethod
    async def create_task(self, task_data: dict) -> Optional[str]:
        """Insert a new task into the database. Returns task_id."""
        pass

    @abstractmethod
    async def get_child_tasks(self, parent_task_id: str) -> List[Dict[str, Any]]:
        """Get all child tasks of a parent task."""
        pass

    @abstractmethod
    async def validate_master_key(self, master_key: str) -> Optional[Dict[str, Any]]:
        """Validate a master key and return parent task info if valid."""
        pass

    @abstractmethod
    async def get_task(self, task_id: str) -> Optional[Dict[str, Any]]:
        """Retrieve a task by its UUID."""
        pass

    @abstractmethod
    async def get_all_tasks(
        self,
        project_name: Optional[str] = None,
        assigned_node_id: Optional[str] = None,
        limit: int = 50,
    ) -> List[Dict[str, Any]]:
        """Query tasks from the database."""
        pass

    @abstractmethod
    async def get_next_task(self, worker_id: str) -> Optional[Dict[str, Any]]:
        """Find the next task for a worker considering priority and resources."""
        pass

    @abstractmethod
    async def update_task_status(
        self,
        task_id: str,
        status: Optional[str],
        exit_code: Optional[int] = None,
        heartbeat: bool = False,
        progress: Optional[float] = None,
        progress_message: Optional[str] = None,
        metrics: Optional[Dict[str, Any]] = None,
        failure_reason: Optional[str] = None,
        completion_status: Optional[str] = None,
        ready: Optional[bool] = None,
    ) -> bool:
        """Update the status, exit code, failure reason, and/or heartbeat of a task."""
        pass

    @abstractmethod
    async def flush_heartbeats(self, task_ids: List[str], at: datetime) -> int:
        """Batch-update the `heartbeat` column for active tasks.

        Only STARTED/RUNNING rows are touched — heartbeats for terminal
        tasks are dropped silently (the reaper ignores them either way).
        Returns the number of rows actually updated.
        """
        pass

    @abstractmethod
    async def get_latest_project_task(
        self, project_name: str
    ) -> Optional[Dict[str, Any]]:
        """Retrieve the latest task for a given project name."""
        pass

    @abstractmethod
    async def get_project_tasks(
        self, project_name: str, status: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """Retrieve all tasks for a given project."""
        pass

    @abstractmethod
    async def cancel_task(self, task_id: str) -> bool:
        """Mark a specific task as CANCELLED."""
        pass

    @abstractmethod
    async def cancel_project_tasks(
        self, project_name: str, except_task_ids: List[str]
    ) -> int:
        """Mark project tasks as CANCELLED, excluding specific task IDs."""
        pass

    @abstractmethod
    async def get_worker_signals(self, worker_id: str) -> Dict[str, List[str]]:
        """Retrieve pending signals (suspend, resume, cancel) for a worker."""
        pass

    @abstractmethod
    async def reconcile_workflows(self) -> int:
        """Verify and unblock tasks in the DAG, handling missed updates or cascading failures."""
        pass

    @abstractmethod
    async def get_task_topology(self) -> List[Dict[str, Any]]:
        """Retrieve task dependencies and their current host assignments."""
        pass

    @abstractmethod
    async def get_node_topology(self) -> Dict[str, Any]:
        """Retrieve network connectivity and estimated latency between nodes."""
        pass

    @abstractmethod
    async def get_historical_metrics(
        self, worker_id: str, minutes: int = 60
    ) -> List[Dict[str, Any]]:
        """Retrieve historical utilization data for a specific worker."""
        pass

    @abstractmethod
    async def prune_historical_metrics(self, older_than_minutes: int = 60) -> int:
        """Remove historical metrics older than the specified threshold."""
        pass

    # =========================================================================
    # Job Metadata
    # =========================================================================

    @abstractmethod
    async def get_job_metadata(self, project_name: str) -> Optional[Dict[str, Any]]:
        """Retrieve latest hash and version for a project."""
        pass

    @abstractmethod
    async def update_job_metadata(
        self, project_name: str, version_hash: str, package_url: Optional[str] = None
    ) -> bool:
        """Update or create job metadata with new hash and incremented version."""
        pass

    # =========================================================================
    # Configuration
    # =========================================================================

    @abstractmethod
    async def get_config(self, key: str) -> Optional[str]:
        """Get a configuration value."""
        pass

    @abstractmethod
    async def set_config(self, key: str, value: str) -> bool:
        """Set a configuration value."""
        pass

    # =========================================================================
    # Secrets
    # =========================================================================

    @abstractmethod
    async def set_secret(self, project_name: str, key: str, value: str) -> bool:
        """Set a project-scoped secret."""
        pass

    @abstractmethod
    async def get_secrets(self, project_name: str) -> Dict[str, str]:
        """Retrieve all secrets for a project."""
        pass

    @abstractmethod
    async def delete_secret(self, project_name: str, key: str) -> bool:
        """Delete a project-scoped secret."""
        pass

    # =========================================================================
    # Project State (Shared KV)
    # =========================================================================

    @abstractmethod
    async def set_project_state(self, project_name: str, key: str, value: str) -> bool:
        """Set a project-scoped key-value pair."""
        pass

    @abstractmethod
    async def get_project_state(
        self, project_name: str, key: str
    ) -> Optional[Dict[str, Any]]:
        """Retrieve a specific project-scoped value."""
        pass

    @abstractmethod
    async def list_project_state(self, project_name: str) -> Dict[str, str]:
        """List all keys and values for a project."""
        pass

    # =========================================================================
    # P2P Swarm Tracking
    # =========================================================================

    @abstractmethod
    async def announce_piece(
        self, artifact_id: str, worker_id: str, piece_index: int, ip: str, port: int
    ) -> bool:
        """Announce that a worker has a specific piece of an artifact."""
        pass

    @abstractmethod
    async def announce_pieces(
        self, artifact_id: str, worker_id: str, pieces: List[int], ip: str, port: int
    ) -> bool:
        """Announce multiple pieces at once."""
        pass

    @abstractmethod
    async def get_peers(self, artifact_id: str) -> List[Dict[str, Any]]:
        """Get a list of peers and their pieces for an artifact."""
        pass

    # =========================================================================
    # Schedule Management
    # =========================================================================

    @abstractmethod
    async def create_schedule(self, data: dict) -> str:
        """Create a new schedule. Returns schedule_id."""
        pass

    @abstractmethod
    async def get_schedule(self, schedule_id: str) -> Optional[Dict[str, Any]]:
        """Retrieve a schedule by ID."""
        pass

    @abstractmethod
    async def list_schedules(
        self,
        project_name: Optional[str] = None,
        active_only: bool = False,
    ) -> List[Dict[str, Any]]:
        """List schedules, optionally filtered."""
        pass

    @abstractmethod
    async def update_schedule(self, schedule_id: str, updates: dict) -> bool:
        """Update schedule fields. Returns True if updated."""
        pass

    @abstractmethod
    async def delete_schedule(self, schedule_id: str) -> bool:
        """Delete a schedule. Returns True if deleted."""
        pass

    @abstractmethod
    async def get_due_schedules(self) -> List[Dict[str, Any]]:
        """Get schedules where next_run_at <= NOW() and is_active = TRUE."""
        pass

    @abstractmethod
    async def mark_schedule_run(
        self, schedule_id: str, next_run_at: "datetime"
    ) -> bool:
        """Increment run_count, set last_run_at to now, update next_run_at."""
        pass

    @abstractmethod
    async def request_reboot(self, worker_id: str) -> bool:
        """Set the reboot_requested flag for a host."""
        pass

    # =========================================================================
    # Task Metrics
    # =========================================================================

    @abstractmethod
    async def insert_task_metrics(
        self, task_id: str, samples: List[Dict[str, Any]]
    ) -> int:
        """Batch-insert metric samples for a task."""
        pass

    @abstractmethod
    async def get_task_metrics(
        self, task_id: str, minutes: int = 60, limit: int = 500
    ) -> List[Dict[str, Any]]:
        """Retrieve recent metric samples for a task."""
        pass

    @abstractmethod
    async def summarize_task_metrics(self, task_id: str) -> Optional[Dict[str, Any]]:
        """Compute and store metrics summary for a completed task."""
        pass

    @abstractmethod
    async def get_project_resource_profile(
        self, project_name: str, limit: int = 20
    ) -> Dict[str, Any]:
        """Get aggregated resource profile for a project."""
        pass
