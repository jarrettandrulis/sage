# Sage Server

Central coordinator and REST API server for the Sage distributed compute network.

## Overview

Sage Server is the brain of the Sage system. It:

- Exposes an **aiohttp REST API** on port **54321** (configurable)
- Manages a fleet of compute nodes running `sagent` via registration and heartbeat
- Accepts job submissions (single tasks or multi-task DAG workflows)
- Schedules tasks to available nodes based on resource requirements and affinity
- Runs a **workflow DAG reconciler** that automatically unblocks dependent tasks
- Runs a **CRON-based schedule executor** for recurring jobs
- Provides per-project **secrets management** and **key-value state storage**
- Supports **inter-task pub/sub messaging** across projects
- Supports **master tasks** that can dynamically spawn child tasks at runtime
- Announces itself via **mDNS** (`_sage._tcp.local.`) for zero-config discovery
- Stores all state in **PostgreSQL** (asyncpg)

## Installation

```bash
cd ..
python -m pip install -r sage_server/requirements.txt
```

## Usage

```bash
# Run from the repository root. --database-url is required unless DATABASE_URL is set.
PYTHONPATH=.:sage_server python -m sage_server.main \
  --database-url "$DATABASE_URL"

# Custom port and database
PYTHONPATH=.:sage_server python -m sage_server.main \
  --http-port 8080 \
  --database-url "$DATABASE_URL"

# Enable debug logging
PYTHONPATH=.:sage_server python -m sage_server.main \
  --database-url "$DATABASE_URL" \
  --log-level DEBUG

# Log to file with rotation (10 MB, 5 backups)
PYTHONPATH=.:sage_server python -m sage_server.main \
  --database-url "$DATABASE_URL" \
  --log-file /var/log/sage-server.log
```

### Command-Line Options

| Flag | Default | Description |
|------|---------|-------------|
| `--database-url` | `$DATABASE_URL` | PostgreSQL connection URL — required; no default is shipped |
| `--http-port` | `54321` | HTTP port for the REST API |
| `--log-level` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL` |
| `--log-file` | (none) | Path to log file; enables rotation |

## Architecture

### Components

1. **HTTP Server** (`http_server.py`) -- aiohttp application with ~50 route handlers covering nodes, tasks, workflows, schedules, secrets, state, messaging, swarm/P2P, sidecar proxy, observability, and sagent distribution.

2. **Database Backend** (`db/postgres_backend.py`) -- async PostgreSQL via asyncpg. Creates tables and indexes on startup. Provides all CRUD operations, workflow reconciliation, and schedule management.

3. **Data Models** (`models.py`) -- Pydantic models: `HostInfo`, `Task`, `TaskDefinition`, `JobSubmission`, `ScheduleCreate`, `Schedule`, `ScheduleUpdate`, `Response`.

4. **Main Orchestrator** (`main.py`) -- Starts the HTTP server, database, and three background loops:
   - **Inactive host marker** (every 60 s) -- marks nodes inactive after 30 min without check-in.
   - **Workflow reconciler** (every 60 s) -- scans WAITING tasks whose dependencies have completed and promotes them to CREATED so they can be scheduled.
   - **Schedule executor** (every 30 s) -- evaluates CRON schedules and submits jobs when due; auto-deactivates schedules that reach `max_runs`.

5. **Service Discovery** (`service_discovery.py`) -- Zeroconf/mDNS announcer. Registers `_sage._tcp.local.` so Sagent nodes and the CLI can find the server without configuration.

6. **CRON Utilities** (`cron_utils.py`) -- Parses cron expressions and human-friendly intervals (`every 5m`, `every 1h`) to compute `next_run_at`.

7. **API Validation Middleware** -- Validates incoming requests against YAML specs in `sage_api/specs/`. Enforces `X-Sage-Task-ID` header for project state access (tasks can only access state for their own project).

### Request/Response Format

Most endpoints return JSON. The standard envelope is:

```json
{
  "status": "ok" | "error",
  "message": "Human-readable message",
  "data": { ... }
}
```

Some endpoints (e.g., `/health`, `/metrics`, list endpoints) return flat JSON objects directly.

### Task Lifecycle

```
CREATED --> WAITING (if depends_on is set)
CREATED --> STARTED (assigned to a node)
WAITING --> CREATED (dependencies satisfied, via reconciler)
STARTED --> COMPLETED | FAILED | CANCELLED
FAILED  --> CREATED  (if retries remain)
```

Task types: `JOB`, `TRAINING`, `PREPROCESS`, `INFERENCE`.

### Master Tasks

A job submitted with `"master": true` receives a `master_key`. The running task can use this key (via `X-Sage-Master-Key` header) to submit child tasks through the API at runtime, enabling dynamic fan-out patterns.

---

## API Reference

All endpoints are served at `http://localhost:54321`. Base URL is configurable via `--http-port`.

### Health and Observability

#### `GET /health`

Returns server health with cluster statistics.

```bash
curl http://localhost:54321/health
```

Response:
```json
{
  "status": "ok",
  "message": "HEALTHY",
  "active_nodes": 3,
  "total_nodes": 5,
  "tasks": {
    "pending": 2,
    "running": 1,
    "completed": 47,
    "failed": 0
  },
  "db_connected": true
}
```

#### `GET /metrics`

Returns Prometheus-style or JSON metrics for all registered nodes.

```bash
curl http://localhost:54321/metrics
```

---

### Node Management

#### `POST /register`

Register or update a compute node (heartbeat). Called periodically by Sagent.

```bash
curl -X POST http://localhost:54321/register \
  -H "Content-Type: application/json" \
  -d '{
    "worker_id": "node-uuid",
    "hostname": "gpu-box-01",
    "ip_address": "192.168.1.50",
    "ram_gb": 64.0,
    "vram_gb": 24.0,
    "cpu_cores": 16,
    "gpu_class": "NVIDIA RTX 4090",
    "gpu_manufacturer": "NVIDIA",
    "cuda_version": "12.1",
    "sagent_version": "1.3.0",
    "capabilities": ["podman", "docker"],
    "labels": {"pool": "training", "region": "us-west"}
  }'
```

Also available at `POST /node/register`.

#### `GET /hosts`

List all registered nodes.

```bash
curl http://localhost:54321/hosts
```

Also available at `GET /node/hosts`.

#### `GET /node/topology`

Returns the cluster topology: nodes grouped by status, GPU type, and labels.

#### `GET /node/{worker_id}/metrics/history`

Returns historical metrics (CPU %, RAM %, GPU %, disk, network) for a specific node.

#### `POST /hosts/{worker_id}/labels`

Update labels on a node.

```bash
curl -X POST http://localhost:54321/hosts/node-uuid/labels \
  -H "Content-Type: application/json" \
  -d '{"labels": {"pool": "inference"}}'
```

#### `DELETE /hosts/{worker_id}`

Remove a node from the registry.

Also available at `DELETE /node/{worker_id}`.

#### `POST /hosts/{worker_id}/reboot`

Send a reboot command to a node (the node's Sagent must support it).

---

### Task Submission and Management

#### `POST /submit`

Submit a job (single task or multi-task workflow).

**Single task:**
```bash
curl -X POST http://localhost:54321/submit \
  -H "Content-Type: application/json" \
  -d '{
    "job_name": "train-model",
    "project_name": "my-project",
    "package_location": "/jobs/my-project/v3.tar.gz",
    "type": "TRAINING",
    "required_gpu_type": "NVIDIA",
    "required_vram_gb": 16.0,
    "required_ram_gb": 32.0,
    "priority": 10,
    "timeout_minutes": 120,
    "env": {"EPOCHS": "50", "LR": "0.001"},
    "master": true
  }'
```

**Multi-task DAG workflow:**
```bash
curl -X POST http://localhost:54321/submit \
  -H "Content-Type: application/json" \
  -d '{
    "project_name": "pipeline",
    "package_location": "/jobs/pipeline/latest.tar.gz",
    "tasks": [
      {"job_name": "preprocess", "task_id": "step-1", "type": "PREPROCESS"},
      {"job_name": "train", "task_id": "step-2", "type": "TRAINING",
       "depends_on": ["step-1"], "required_gpu_type": "NVIDIA"},
      {"job_name": "evaluate", "task_id": "step-3", "type": "INFERENCE",
       "depends_on": ["step-2"]}
    ]
  }'
```

Tasks with `depends_on` start in `WAITING` status. The workflow reconciler automatically promotes them to `CREATED` when all upstream tasks complete. If an upstream task fails, downstream tasks are cancelled.

Also available at `POST /task/submit`.

#### `POST /jobs/upload`

Upload a job package (tar.gz) directly to the server.

#### `GET /tasks`

List all tasks, optionally filtered by status or project.

```bash
curl http://localhost:54321/tasks
curl "http://localhost:54321/tasks?status=STARTED&project_name=my-project"
```

Also available at `GET /task/tasks`.

#### `GET /tasks/next`

Get the next task to execute (called by Sagent nodes to pull work).

Also available at `GET /task/next`.

#### `GET /tasks/status`

Get aggregated task status summary.

#### `POST /tasks/{task_id}/status`

Update a task's status (called by Sagent when a task starts, completes, or fails).

```bash
curl -X POST http://localhost:54321/tasks/abc-123/status \
  -H "Content-Type: application/json" \
  -d '{"status": "COMPLETED", "exit_code": 0}'
```

Also available at `POST /task/{task_id}/status`.

#### `POST /tasks/{task_id}/cancel`

Cancel a running or pending task.

```bash
curl -X POST http://localhost:54321/tasks/abc-123/cancel
```

#### `GET /tasks/{task_id}/children`

List child tasks spawned by a master task.

#### `POST /task/{task_id}/progress`

Update task progress (percent, message).

#### `GET /task/topology`

Returns the DAG topology of tasks showing dependency relationships.

#### `GET /task/jobs/{project_name}/metadata`

Get metadata for a project's jobs (latest hash, package URL, version).

Also available at `GET /jobs/{project_name}/metadata`.

---

### Sidecar Proxy Endpoints

These endpoints are called directly from inside task containers via `SAGE_SERVER_URL`, avoiding the need for a host-network sidecar process.

#### `POST /task/{task_id}/sidecar/progress`

Report task progress from within a container.

#### `POST /task/{task_id}/sidecar/log`

Stream log lines from within a container.

---

### Schedule Management (CRON)

Create recurring jobs that execute on a cron schedule.

#### `POST /schedules`

Create a new schedule.

```bash
curl -X POST http://localhost:54321/schedules \
  -H "Content-Type: application/json" \
  -d '{
    "name": "nightly-training",
    "project_name": "my-project",
    "cron_expression": "0 2 * * *",
    "job_template": {
      "job_name": "train-nightly",
      "project_name": "my-project",
      "package_location": "/jobs/my-project/latest.tar.gz",
      "type": "TRAINING"
    },
    "max_runs": 30
  }'
```

Supports standard cron expressions and human-friendly intervals: `every 5m`, `every 1h`, `every 30s`.

#### `GET /schedules`

List all schedules.

#### `GET /schedules/{schedule_id}`

Get a specific schedule.

#### `PUT /schedules/{schedule_id}`

Update a schedule (cron expression, active status, job template, max_runs).

#### `DELETE /schedules/{schedule_id}`

Delete a schedule.

#### `POST /schedules/{schedule_id}/trigger`

Manually trigger a schedule immediately (outside its cron cadence).

---

### Secrets Management

Per-project encrypted key-value secrets, injected into task environments at runtime.

#### `POST /secrets/set`

Set a secret.

```bash
curl -X POST http://localhost:54321/secrets/set \
  -H "Content-Type: application/json" \
  -d '{"project_name": "my-project", "key": "AWS_SECRET_KEY", "value": "..."}'
```

#### `GET /secrets/{project_name}`

List all secrets for a project (values may be redacted depending on implementation).

#### `DELETE /secrets/{project_name}/{key}`

Delete a specific secret.

---

### Project State (Key-Value Store)

Per-project key-value store accessible by running tasks. Access is enforced via the `X-Sage-Task-ID` header -- a task can only read/write state for its own project.

#### `POST /state/{project_name}/{key}`

Set a state value.

```bash
curl -X POST http://localhost:54321/state/my-project/best_accuracy \
  -H "X-Sage-Task-ID: task-uuid" \
  -H "Content-Type: application/json" \
  -d '{"value": "0.9742"}'
```

#### `GET /state/{project_name}/{key}`

Get a state value.

#### `GET /state/{project_name}`

List all state keys for a project.

---

### Inter-Task Messaging (Pub/Sub)

Real-time message passing between tasks within a project, organized by channels.

#### `POST /message/{project_name}/{channel}`

Publish a message to a channel.

```bash
curl -X POST http://localhost:54321/message/my-project/metrics \
  -H "Content-Type: application/json" \
  -d '{"loss": 0.042, "epoch": 15}'
```

#### `GET /message/{project_name}/{channel}`

Subscribe to a channel (long-poll or streaming).

---

### Swarm / P2P Artifact Distribution

Peer-to-peer artifact distribution across nodes (BitTorrent-style piece tracking).

#### `POST /swarm/announce`

Announce that a node has pieces of an artifact.

#### `POST /swarm/bitfield`

Update the bitfield (which pieces a node has) for an artifact.

#### `GET /swarm/{artifact_id}/peers`

Get the list of peers that have pieces of a given artifact.

---

### Sagent Distribution

#### `GET /get-sagent`

Download the latest Sagent installation package (tar.gz).

```bash
curl http://localhost:54321/get-sagent -o sagent.tar.gz
tar -xzf sagent.tar.gz && cd sagent && sudo make install
```

#### `GET /get-sagent/pyz`

Download the Sagent single-file executable (`.pyz`).

#### `GET /get-sagent/{version}`

Download a specific version of the Sagent package.

#### `GET /install`

Returns a shell script for one-line remote installation:

```bash
curl http://localhost:54321/install | bash
```

---

### Static File Serving

#### `/jobs/*`

Serves job packages from the `jobs/` directory as static files.

---

## Database Schema

Sage Server uses PostgreSQL. Tables are auto-created on startup.

### `hosts`

Registered compute nodes.

```sql
CREATE TABLE hosts (
    worker_id TEXT PRIMARY KEY,
    last_checkin TIMESTAMP,
    is_active BOOLEAN,
    ip_address TEXT,
    hostname TEXT,
    ram_gb REAL,
    vram_gb REAL,
    available_vram_gb REAL,
    storage_gb REAL,
    cpu_cores INTEGER,
    gpu_class TEXT,
    gpu_manufacturer TEXT,
    cpu_speed_ghz REAL,
    gpu_speed_mhz REAL,
    memory_bandwidth_gbps REAL,
    additional_info TEXT,
    sagent_version TEXT,
    macos_vms BOOLEAN DEFAULT FALSE,
    cuda_version TEXT,
    rocm_version TEXT,
    labels TEXT
);
```

### `tasks`

All compute tasks (pending, running, completed, failed).

```sql
CREATE TABLE tasks (
    task_id TEXT PRIMARY KEY,
    job_name TEXT,
    project_name TEXT,
    status TEXT,
    exit_code INTEGER,
    assigned_node_id TEXT,
    package_location TEXT,
    type TEXT DEFAULT 'JOB',
    count INTEGER DEFAULT 1,
    required_cpu_cores INTEGER,
    required_ram_gb REAL,
    required_gpu_type TEXT,
    required_vram_gb REAL,
    required_cuda_version TEXT,
    required_rocm_version TEXT,
    priority INTEGER DEFAULT 0,
    volumes TEXT,
    artifacts TEXT,
    max_retries INTEGER DEFAULT 0,
    retry_count INTEGER DEFAULT 0,
    retry_delay_seconds INTEGER DEFAULT 5,
    progress INTEGER,
    progress_message TEXT,
    heartbeat TIMESTAMP,
    updated_at TIMESTAMP,
    created_at TIMESTAMP,
    depends_on TEXT,
    checkpoint_interval_minutes INTEGER,
    node_count INTEGER DEFAULT 1,
    node_rank INTEGER,
    master_addr TEXT,
    input_artifacts TEXT,
    output_artifacts TEXT,
    metrics TEXT,
    affinity TEXT,
    failure_reason TEXT,
    started_at TIMESTAMP,
    scheduled_at TIMESTAMP,
    max_parallel_tasks INTEGER,
    env TEXT,
    timeout_minutes INTEGER,
    parent_task_id TEXT,
    master_key TEXT
);
```

### `schedules`

CRON-based recurring job definitions.

```sql
CREATE TABLE schedules (
    schedule_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    project_name TEXT,
    cron_expression TEXT NOT NULL,
    job_template TEXT NOT NULL,
    is_active BOOLEAN DEFAULT TRUE,
    last_run_at TIMESTAMP,
    next_run_at TIMESTAMP,
    run_count INTEGER DEFAULT 0,
    max_runs INTEGER,
    created_at TIMESTAMP,
    updated_at TIMESTAMP
);
```

### `secrets`

Per-project encrypted secrets.

```sql
CREATE TABLE secrets (
    project_name TEXT,
    key TEXT,
    value TEXT,
    updated_at TIMESTAMP,
    PRIMARY KEY (project_name, key)
);
```

### `project_state`

Per-project key-value store.

```sql
CREATE TABLE project_state (
    project_name TEXT,
    key TEXT,
    value TEXT,
    updated_at TIMESTAMP,
    PRIMARY KEY (project_name, key)
);
```

### `jobs_metadata`

Tracks the latest package version for each project.

```sql
CREATE TABLE jobs_metadata (
    project_name TEXT PRIMARY KEY,
    latest_hash TEXT,
    package_url TEXT,
    version INTEGER,
    updated_at TIMESTAMP
);
```

### `host_metrics`

Time-series node metrics for monitoring and diagnostics.

```sql
CREATE TABLE host_metrics (
    id SERIAL PRIMARY KEY,
    worker_id TEXT NOT NULL,
    timestamp TIMESTAMP NOT NULL,
    cpu_percent REAL,
    ram_percent REAL,
    gpu_percent REAL,
    vram_percent REAL,
    disk_usage_percent REAL,
    network_throughput_mbps REAL,
    disk_throughput_mbps REAL
);
```

### `swarm_pieces`

Tracks which nodes hold which pieces of an artifact (P2P distribution).

```sql
CREATE TABLE swarm_pieces (
    artifact_id TEXT,
    worker_id TEXT,
    piece_index INTEGER,
    ip_address TEXT,
    port INTEGER,
    updated_at TIMESTAMP,
    PRIMARY KEY (artifact_id, worker_id, piece_index)
);
```

### `config`

General server configuration key-value pairs.

```sql
CREATE TABLE config (
    key TEXT PRIMARY KEY,
    value TEXT,
    updated_at TIMESTAMP
);
```

### Indexes

The following indexes are created for query performance:

- `idx_tasks_status` on `tasks(status)`
- `idx_tasks_project` on `tasks(project_name)`
- `idx_tasks_node` on `tasks(assigned_node_id)`
- `idx_hosts_active` on `hosts(is_active)`
- `idx_state_project` on `project_state(project_name)`
- `idx_swarm_artifact` on `swarm_pieces(artifact_id)`
- `idx_host_metrics_worker` on `host_metrics(worker_id)`
- `idx_host_metrics_timestamp` on `host_metrics(timestamp)`
- `idx_schedules_active` on `schedules(is_active)`
- `idx_schedules_next_run` on `schedules(next_run_at)`

### Migrations

Alembic is configured in `sage_server/alembic.ini`. Migration files live in `sage_server/alembic/versions/`.

```bash
cd sage_server

# Create a new migration
alembic revision -m "description"

# Apply all migrations
alembic upgrade head

# Roll back one step
alembic downgrade -1
```

---

## Project Structure

```
sage_server/
├── sage_server/
│   ├── __init__.py
│   ├── main.py                 # Entry point, background loops, CLI args
│   ├── http_server.py          # All REST API route handlers
│   ├── models.py               # Pydantic data models
│   ├── cron_utils.py           # Cron expression parsing
│   ├── service_discovery.py    # mDNS announcer (_sage._tcp.local.)
│   └── db/
│       ├── backend.py          # Abstract database interface
│       └── postgres_backend.py # PostgreSQL implementation (asyncpg)
├── alembic.ini                 # Alembic config
├── alembic/
│   └── versions/               # Migration scripts
├── packages/                   # Built sagent packages served via /get-sagent
├── tests/
│   ├── test_server_api.py
│   ├── test_server_main.py
│   └── test_server_coverage.py
├── requirements.txt
└── README.md
```

## Environment Variables

| Variable | Description |
|----------|-------------|
| `DATABASE_URL` | PostgreSQL connection string (alternative to `--database-url`) |
| `ADVERTISE_IP` | IP address to use in mDNS announcements and install scripts |
| `SAGE_SERVER_URL` | Override mDNS discovery (used by clients and sagent nodes) |

## Troubleshooting

### Port in use

```bash
lsof -i :54321
```

### Database connection errors

```bash
pg_isready
psql -U sage -d sage -c '\dt'
```

### mDNS not working in containers

When running in Podman/Docker, mDNS may not cross container network boundaries. Use `SAGE_SERVER_URL` or the host-side announcer script (`scripts/announce_mdns.py`).

### sagent nodes not connecting

- Verify the server is reachable: `curl http://localhost:54321/health`
- Check that sagent nodes have the correct `SAGE_SERVER_URL` or that mDNS is functioning
- Inspect server logs: `--log-level DEBUG`

## License

MIT
