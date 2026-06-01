"""
Data models for Sage Server using Pydantic for validation.
"""

from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional, Union

from pydantic import BaseModel, Field, model_validator


class ExecutionMode(str, Enum):
    """Enumeration of task execution modes."""

    CONTAINER = "container"  # Run inside a Podman container (default)
    NATIVE = "native"  # Run directly on the host without a container


class TaskType(str, Enum):
    """Enumeration of possible task types."""

    JOB = "JOB"
    TRAINING = "TRAINING"
    PREPROCESS = "PREPROCESS"
    INFERENCE = "INFERENCE"
    SAGESCRIPT = "SAGESCRIPT"
    DEPLOYMENT = "DEPLOYMENT"


class RestartPolicy(str, Enum):
    """Restart policy for deployments."""

    ALWAYS = "always"
    ON_FAILURE = "on-failure"
    NEVER = "never"


class TaskStatus(str, Enum):
    """Enumeration of possible task statuses."""

    CREATED = "CREATED"
    WAITING = "WAITING"  # Blocked on dependency completion
    STARTED = "STARTED"
    SUSPENDED = "SUSPENDED"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class Request(BaseModel):
    """
    Base request model with routing support.
    All client requests must include a route and data.
    """

    route: str = Field(
        ..., description="Route/endpoint to handle this request (e.g., '/register')"
    )
    data: Dict[str, Any] = Field(..., description="Request payload data")


class Response(BaseModel):
    """
    Base response model sent back to clients.
    """

    status: str = Field(..., description="Status of the request (ok, error)")
    message: str = Field(..., description="Human-readable message")
    data: Optional[Dict[str, Any]] = Field(
        default=None, description="Optional response data"
    )


class HostInfo(BaseModel):
    """
    Represents information about a compute node (Sagent).
    Used as the data payload for POST /register endpoint.
    """

    worker_id: str = Field(..., description="Unique identifier for the worker node")
    ip_address: str = Field(..., description="IP address of the worker node")
    ram_gb: float = Field(..., description="Total RAM in GB")
    vram_gb: Optional[float] = Field(
        default=None, description="Total VRAM in GB (if GPU present)"
    )
    available_vram_gb: Optional[float] = Field(
        default=None,
        description="Available VRAM in GB (after subtracting active tasks)",
    )
    storage_gb: float = Field(..., description="Available storage in GB")
    cpu_cores: int = Field(..., description="Number of CPU cores")
    gpu_class: Optional[str] = Field(default=None, description="GPU model/class")
    gpu_manufacturer: Optional[str] = Field(
        default=None, description="GPU manufacturer (NVIDIA, AMD, etc.)"
    )
    cpu_speed_ghz: Optional[float] = Field(default=None, description="CPU speed in GHz")
    gpu_speed_mhz: Optional[float] = Field(default=None, description="GPU speed in MHz")
    memory_bandwidth_gbps: Optional[float] = Field(
        default=None, description="Memory bandwidth in GB/s"
    )
    additional_info: Optional[str] = Field(
        default=None, description="Additional info as JSON string"
    )
    last_checkin: Optional[datetime] = Field(
        default=None, description="Last check-in timestamp"
    )
    is_active: bool = Field(
        default=True, description="Whether the host is currently active"
    )
    hostname: Optional[str] = Field(
        default="unknown", description="Hostname of the worker node"
    )
    macos_vms: bool = Field(
        default=False, description="Whether the host supports macOS VMs via UTM"
    )
    labels: Optional[Dict[str, str]] = Field(
        default=None, description="Arbitrary key-value labels for the node"
    )
    cuda_version: Optional[str] = Field(
        default=None, description="CUDA toolkit version"
    )
    rocm_version: Optional[str] = Field(
        default=None, description="ROCm toolkit version"
    )
    sagent_version: Optional[str] = Field(default=None, description="Sagent version")
    capabilities: Optional[List[str]] = Field(
        default=None, description="List of detected capabilities (podman, docker, etc.)"
    )
    metrics: Optional[Dict[str, Any]] = Field(
        default=None, description="Detailed system metrics (CPU core %, IO, etc.)"
    )


class Task(BaseModel):
    """
    Represents a compute task assigned to a node.
    """

    task_id: str = Field(..., description="Unique UUID for the task")
    job_name: str = Field(..., description="Name of the job/package")
    project_name: Optional[str] = Field(
        default=None, description="Name of the project this task belongs to"
    )
    status: TaskStatus = Field(
        default=TaskStatus.CREATED, description="Current status of the task"
    )
    exit_code: Optional[int] = Field(
        default=None, description="Process exit code after completion"
    )
    failure_reason: Optional[str] = Field(
        default=None,
        description="Human-readable reason for failure (e.g. OOM, timeout)",
    )
    assigned_node_id: Optional[str] = Field(
        default=None, description="Worker ID of the node assigned to this task"
    )
    package_location: str = Field(
        ..., description="Path or URL to the job's tar.gz package"
    )
    type: TaskType = Field(default=TaskType.JOB, description="Type of execution")
    started_at: Optional[datetime] = Field(
        default=None, description="Timestamp when task started running"
    )
    count: int = Field(default=1, description="Number of instances to run")
    required_cpu_cores: int = Field(default=1, description="Minimum CPU cores required")
    required_ram_gb: float = Field(
        default=1.0, description="Minimum RAM in GB required"
    )
    required_gpu_type: Optional[str] = Field(
        default=None, description="Optional GPU type required (AMD, NVIDIA)"
    )
    required_vram_gb: Optional[float] = Field(
        default=None, description="Minimum VRAM in GB required"
    )
    affinity: Optional[Dict[str, str]] = Field(
        default=None, description="Key-value requirements for node labels"
    )
    priority: int = Field(
        default=0, description="Task priority (higher is more important)"
    )
    volumes: Optional[List[Dict[str, str]]] = Field(
        default=None,
        description="List of volume mounts: [{'host': '/path', 'container': '/path', 'mode': 'rw'}]",
    )
    ports: Optional[List[Dict[str, Any]]] = Field(
        default=None,
        description="Port bindings: [{'host': 8080, 'container': 8080, 'protocol': 'tcp'}]",
    )
    artifacts: Optional[List[str]] = Field(
        default=None, description="List of artifact paths to cache and mount"
    )
    max_retries: int = Field(
        default=0, description="Maximum number of retries on failure"
    )
    retry_count: int = Field(default=0, description="Current retry attempt")
    retry_delay_seconds: int = Field(
        default=5, description="Delay between retries in seconds"
    )
    timeout_minutes: Optional[int] = Field(
        default=None,
        description="Per-task timeout in minutes (None = type-based default)",
    )
    heartbeat: Optional[datetime] = Field(
        default=None, description="Last heartbeat from Sagent"
    )
    created_at: datetime = Field(
        default_factory=datetime.now, description="Task creation timestamp"
    )
    updated_at: datetime = Field(
        default_factory=datetime.now, description="Last status update timestamp"
    )
    # ML Pipeline Fields
    depends_on: Optional[List[str]] = Field(
        default=None, description="List of task_ids this task depends on"
    )
    checkpoint_interval_minutes: Optional[int] = Field(
        default=None, description="Interval for periodic checkpoint uploads"
    )
    node_count: int = Field(
        default=1, description="Number of nodes for distributed training"
    )
    node_rank: Optional[int] = Field(
        default=None, description="Rank of this node in distributed training"
    )
    master_addr: Optional[str] = Field(
        default=None, description="Master node address for distributed training"
    )
    input_artifacts: Optional[List[str]] = Field(
        default=None, description="Artifacts from upstream tasks to consume"
    )
    output_artifacts: Optional[List[str]] = Field(
        default=None, description="Artifacts this task produces"
    )
    metrics: Optional[Dict[str, Any]] = Field(
        default=None, description="ML metrics (loss, accuracy, epoch, etc.)"
    )
    parent_task_id: Optional[str] = Field(
        default=None,
        description="Parent task ID for tasks spawned by a master/control task",
    )
    master_key: Optional[str] = Field(
        default=None,
        description="Secret key that authorizes this task to submit child tasks",
    )
    execution_mode: ExecutionMode = Field(
        default=ExecutionMode.CONTAINER,
        description="Execution mode: 'container' (Podman) or 'native' (direct host execution)",
    )
    # Deployment fields
    restart_policy: Optional[str] = Field(
        default=None,
        description="Restart policy: 'always', 'on-failure', 'never' (deployments only)",
    )
    health_check: Optional[Dict[str, Any]] = Field(
        default=None,
        description="Health check config: {'http': 'url', 'command': 'cmd', 'interval': 30, 'timeout': 10, 'retries': 3}",
    )
    health_endpoint: Optional[str] = Field(
        default=None,
        description=(
            "HTTP liveness endpoint polled by sagent on the task's first declared port. "
            "Accepts a path like '/health' or an absolute URL. When set, sagent probes it "
            "every 10s and reports the `ready` flag."
        ),
    )
    ready: Optional[bool] = Field(
        default=None,
        description=(
            "Liveness flag set by sagent from the health probe. True means the most recent "
            "probe succeeded; False means three consecutive probes failed; None means no probe "
            "has been attempted yet (or health_endpoint is not configured)."
        ),
    )
    image: Optional[str] = Field(
        default=None,
        description="Container image for deployments (e.g. 'postgres:16-alpine')",
    )


class TaskDefinition(BaseModel):
    """
    Configuration for a single task within a job/workflow.
    """

    task_id: Optional[str] = Field(
        default=None, description="Optional UUID, will be generated if not provided"
    )
    job_name: str = Field(..., description="Name of the specific task/job step")
    type: TaskType = Field(default=TaskType.JOB)
    package_location: Optional[str] = Field(
        default=None, description="Overrides top-level package if provided"
    )
    required_cpu_cores: int = Field(default=1)
    required_ram_gb: float = Field(default=1.0)
    required_gpu_type: Optional[str] = Field(default=None)
    required_cuda_version: Optional[str] = Field(default=None)
    required_rocm_version: Optional[str] = Field(default=None)
    required_vram_gb: Optional[float] = Field(default=None)
    assigned_node_id: Optional[str] = Field(
        default=None,
        description="Pin this workflow step to a specific worker by ID.",
    )
    affinity: Optional[Dict[str, str]] = Field(
        default=None,
        description="Key-value requirements for node labels.",
    )
    priority: int = Field(default=0)
    depends_on: Optional[List[str]] = Field(
        default=None, description="IDs of tasks this task depends on"
    )
    volumes: Optional[List[Dict[str, str]]] = Field(default=None)
    artifacts: Optional[List[str]] = Field(default=None)
    ports: Optional[List[Union[Dict[str, Any], int]]] = Field(
        default=None,
        description="Host ports bound by this task. Scheduler avoids port conflicts on a node.",
    )
    env: Optional[Dict[str, str]] = Field(default=None)
    timeout_minutes: Optional[int] = Field(
        default=None,
        description="Per-task timeout in minutes (None = type-based default)",
    )
    execution_mode: ExecutionMode = Field(
        default=ExecutionMode.CONTAINER,
        description="Execution mode: 'container' (Podman) or 'native' (direct host execution)",
    )
    # Deployment fields
    restart_policy: Optional[str] = Field(default=None)
    health_check: Optional[Dict[str, Any]] = Field(default=None)
    health_endpoint: Optional[str] = Field(
        default=None,
        description="HTTP liveness endpoint polled by sagent (e.g. '/health'). Requires at least one declared port.",
    )
    image: Optional[str] = Field(
        default=None, description="Container image for deployments"
    )


class JobSubmission(BaseModel):
    """
    Data required to submit a new job or workflow.
    """

    job_name: Optional[str] = Field(
        default=None, description="Job name (required if 'tasks' is empty)"
    )
    project_name: Optional[str] = Field(default=None, description="Name of the project")
    version_hash: Optional[str] = Field(
        default=None, description="SHA256 hash of the package"
    )
    package_location: Optional[str] = Field(
        default=None, description="URL or relative path to the job's package"
    )
    assigned_node_id: Optional[str] = Field(
        default=None,
        description="Pin this task to a specific worker by ID (bypasses scheduler node selection)",
    )
    # Support for simple single-task jobs (legacy)
    type: TaskType = Field(default=TaskType.JOB)
    count: int = Field(default=1)
    required_cpu_cores: int = Field(default=1)
    required_ram_gb: float = Field(default=1.0)
    required_gpu_type: Optional[str] = Field(default=None)
    required_cuda_version: Optional[str] = Field(default=None)
    required_rocm_version: Optional[str] = Field(default=None)
    required_vram_gb: Optional[float] = Field(
        default=None, description="Minimum VRAM in GB required"
    )
    affinity: Optional[Dict[str, str]] = Field(
        default=None,
        description="Key-value requirements for node labels.",
    )
    volumes: Optional[List[Dict[str, str]]] = Field(default=None)
    artifacts: Optional[List[str]] = Field(default=None)
    priority: int = Field(default=0)
    depends_on: Optional[List[str]] = Field(default=None)
    max_parallel_tasks: Optional[int] = Field(
        default=None, description="Maximum number of tasks to run in parallel"
    )

    # Support for multi-task workflows
    tasks: Optional[List[TaskDefinition]] = Field(
        default=None, description="List of tasks in this workflow"
    )

    # Host ports this task binds to (used by scheduler for conflict avoidance)
    ports: Optional[List[Union[Dict[str, Any], int]]] = Field(
        default=None,
        description="Host ports bound by this task. Scheduler avoids port conflicts on a node.",
    )

    # Environment variables to inject into the task container
    env: Optional[Dict[str, str]] = Field(default=None)

    # Timeout override
    timeout_minutes: Optional[int] = Field(
        default=None,
        description="Per-task timeout in minutes (None = type-based default)",
    )

    # Execution mode
    execution_mode: ExecutionMode = Field(
        default=ExecutionMode.CONTAINER,
        description="Execution mode: 'container' (Podman) or 'native' (direct host execution)",
    )

    # Deployment fields
    restart_policy: Optional[str] = Field(
        default=None,
        description="Restart policy for deployments: always, on-failure, never",
    )
    health_check: Optional[Dict[str, Any]] = Field(
        default=None, description="Health check config for deployments"
    )
    health_endpoint: Optional[str] = Field(
        default=None,
        description="HTTP liveness endpoint polled by sagent (e.g. '/health'). Requires at least one declared port.",
    )
    image: Optional[str] = Field(
        default=None,
        description="Container image for deployments (e.g. 'postgres:16-alpine')",
    )

    # Master/control task — generates a master_key that allows spawning child tasks
    master: bool = Field(
        default=False,
        description="If true, this task can submit child tasks via the API",
    )

    # ML Pipeline Fields (Legacy top-level)
    checkpoint_interval_minutes: Optional[int] = Field(default=None)
    node_count: int = Field(default=1)
    input_artifacts: Optional[List[str]] = Field(default=None)
    output_artifacts: Optional[List[str]] = Field(default=None)

    @model_validator(mode="after")
    def check_name_or_tasks(self) -> "JobSubmission":
        if not self.job_name and not self.tasks:
            raise ValueError("Either 'job_name' or 'tasks' must be provided")
        return self


class JobMetadataUpdate(BaseModel):
    """Metadata update payload for a project's latest package."""

    latest_hash: Optional[str] = Field(default=None)
    version_hash: Optional[str] = Field(default=None)
    package_url: Optional[str] = Field(default=None)
    package_location: Optional[str] = Field(default=None)

    @model_validator(mode="after")
    def check_hash_present(self) -> "JobMetadataUpdate":
        if not self.latest_hash and not self.version_hash:
            raise ValueError("Either 'latest_hash' or 'version_hash' must be provided")
        return self


class ScheduleCreate(BaseModel):
    """Data required to create a new scheduled task."""

    name: str = Field(..., description="Human-readable schedule name")
    project_name: Optional[str] = Field(default=None, description="Project name")
    cron_expression: str = Field(
        ..., description="Cron expression or interval (e.g. 'every 5m', '*/5 * * * *')"
    )
    job_template: JobSubmission = Field(
        ..., description="Job submission template to execute on each trigger"
    )
    max_runs: Optional[int] = Field(
        default=None, description="Maximum number of runs (None = unlimited)"
    )


class Schedule(BaseModel):
    """Represents a scheduled/recurring task."""

    schedule_id: str = Field(..., description="Unique identifier")
    name: str = Field(..., description="Human-readable schedule name")
    project_name: Optional[str] = Field(default=None)
    cron_expression: str = Field(..., description="Cron expression or interval")
    job_template: Dict[str, Any] = Field(
        ..., description="Job submission template as dict"
    )
    is_active: bool = Field(default=True)
    last_run_at: Optional[datetime] = Field(default=None)
    next_run_at: Optional[datetime] = Field(default=None)
    run_count: int = Field(default=0)
    max_runs: Optional[int] = Field(default=None)
    created_at: Optional[datetime] = Field(default=None)
    updated_at: Optional[datetime] = Field(default=None)


class ScheduleUpdate(BaseModel):
    """Partial update for a schedule."""

    cron_expression: Optional[str] = Field(default=None)
    is_active: Optional[bool] = Field(default=None)
    job_template: Optional[Dict[str, Any]] = Field(default=None)
    max_runs: Optional[int] = Field(default=None)


# Backward compatibility alias
class RegistrationResponse(Response):
    """
    Deprecated: Use Response instead.
    Kept for backward compatibility.
    """

    pass
