# Sage Overview

Sage is a distributed compute network for running containerized tasks across a fleet of machines. You package your code, submit it, and Sage handles scheduling, resource matching, execution, artifact storage, and monitoring.

This document is the complete reference for writing and running Sage tasks. It is injected into every task container at `/app/SAGE_OVERVIEW.md`.

---

## Architecture

```
                        +-----------------+
  sage task submit ---->| Sage Server     |----> PostgreSQL
                        | :54321          |
                        +---------+-------+
                                  |
           +----------------------+---------------------+
           |                      |                     |
    +------v------+       +------v------+       +------v------+
    | Sagent      |       | Sagent      |       | Sagent      |
    | (Node A)    |       | (Node B)    |       | (Node C)    |
    +------+------+       +------+------+       +------+------+
           |                      |                     |
    +------v------+       +------v------+       +------v------+
    | Podman      |       | Podman      |       | Podman      |
    | Container   |       | Container   |       | Container   |
    +-----------+-+       +-------------+       +-------------+
                |
         +------v------+
         | Sage Store  |
         | :54322      |
         +-------------+
```

- **Sage Server** (:54321) -- Central coordinator. Stores tasks, matches them to nodes, tracks status.
- **Sage Store** (:54322) -- Artifact and log storage. Tasks upload outputs here.
- **Sagent** -- Agent running on each compute node. Polls for tasks, runs them in containers.
- **Sidecar** (:54323) -- Per-task local HTTP API inside the container for progress, state, and messaging.

---

## Quick Start

### 1. Create a project

```
my-project/
  MANIFEST.json
  main.py
```

**MANIFEST.json:**
```json
{
  "name": "my-project",
  "entrypoint": ["python3", "-u", "main.py"],
  "resources": {
    "cpu_cores": 2,
    "ram_gb": 4.0
  }
}
```

**main.py:**
```python
import os

print(f"Task {os.environ['SAGE_TASK_ID']} running!")
print(f"Project: {os.environ['SAGE_PROJECT_NAME']}")
print("Done.")
```

### 2. Deploy

```bash
sage deploy my-project/
```

This packages, uploads, and submits the task in one step.

### 3. Monitor

```bash
sage task list --project my-project
sage task show <task-id>
sage logs <task-id>
```

---

## Environment Variables

Every task container receives these automatically:

| Variable | Description |
|----------|-------------|
| `SAGE_TASK_ID` | Unique UUID for this task execution |
| `SAGE_PROJECT_NAME` | Project name from MANIFEST.json or submission |
| `SAGE_SERVER_URL` | Sage Server URL (e.g. `http://192.168.1.10:54321`) |
| `SAGE_STORE_URL` | Sage Store URL (e.g. `http://192.168.1.10:54322`) |
| `SAGE_SIDECAR_URL` | Local sidecar API (`http://127.0.0.1:54323`) |
| `PYTHONFAULTHANDLER` | Set to `1` -- Python prints tracebacks on fatal signals (SIGSEGV, etc.) |

**Master tasks** (submitted with `"master": true`) also receive:

| Variable | Description |
|----------|-------------|
| `SAGE_MASTER_KEY` | Secret token for submitting child tasks to the server |
| `SAGE_MASTER_ID` | This task's own ID (same as `SAGE_TASK_ID`) |

**Custom variables** can be added via:
- `"env"` field in MANIFEST.json or submission JSON
- `CONFIG` file in the project root (key=value format, one per line)
- Project secrets (set via `sage secret set KEY VALUE`)

---

## MANIFEST.json Reference

```json
{
  "name": "project-name",
  "version": "1.0.0",
  "type": "JOB",
  "entrypoint": ["python3", "-u", "main.py"],
  "count": 1,
  "resources": {
    "cpu_cores": 4,
    "ram_gb": 16.0,
    "gpu_type": "NVIDIA",
    "gpu_vram_gb": 24.0,
    "image": "sage-base-gpu:latest"
  },
  "ports": [
    {"host": 8080, "container": 8080, "protocol": "http"}
  ],
  "health_endpoint": "/health",
  "env": {
    "BATCH_SIZE": "32"
  },
  "max_retries": 0,
  "priority": 5
}
```

| Field | Default | Description |
|-------|---------|-------------|
| `name` | required | Project identifier |
| `entrypoint` | `["python3", "main.py"]` | Command to run |
| `type` | `JOB` | One of: JOB, TRAINING, PREPROCESS, INFERENCE |
| `count` | `1` | Number of parallel instances |
| `resources.cpu_cores` | `1` | Minimum CPU cores |
| `resources.ram_gb` | `1.0` | Minimum RAM in GB |
| `resources.gpu_type` | `null` | GPU requirement: NVIDIA, AMD, INTEL, ANY, or null |
| `resources.gpu_vram_gb` | `null` | Minimum VRAM in GB |
| `resources.image` | `sage-base:latest` | Container base image |
| `ports` | `[]` | Host ports to bind (see Port Binding below) |
| `health_endpoint` | `null` | HTTP liveness path/URL polled by sagent (see Liveness Probes) |
| `env` | `{}` | Extra environment variables |
| `max_retries` | `0` | Retry count on failure |
| `priority` | `0` | Higher = scheduled first |

---

## Container File Structure

Your project runs inside a Podman container with this layout:

```
/app/                          <-- Working directory
  MANIFEST.json                    Project metadata
  main.py                         Your entrypoint
  requirements.txt                 Auto-installed via pip if present
  setup.sh                        Runs before main task (optional)
  teardown.sh                     Runs after main task (optional)
  CONFIG                          Extra env vars, key=value (optional)
  Dockerfile                      Custom image build (optional)
  SAGE_OVERVIEW.md                This document
  artifacts/                      Output directory (auto-uploaded)
    model.pt
    results.csv
```

**Key points:**
- If `requirements.txt` exists but no `Dockerfile`, a synthetic Dockerfile is generated to install dependencies.
- If a `Dockerfile` exists, it's built as a custom image before execution.
- Everything in `/app/artifacts/` is uploaded to Sage Store when the task finishes.
- `setup.sh` runs before your entrypoint. Non-zero exit = task FAILS.
- `teardown.sh` runs after your entrypoint regardless of success/failure.

---

## Resource Limits

The container runs with enforced resource limits:

| Limit | Source | Notes |
|-------|--------|-------|
| CPU cores | `resources.cpu_cores` | `--cpus` flag |
| RAM | `resources.ram_gb` | Hard limit, no swap |
| PIDs | 512 | Prevents fork bombs |
| GPU | `resources.gpu_type` | Device passthrough (NVIDIA CDI, AMD /dev/kfd, Intel /dev/dri) |
| Shared memory | 8G (GPU tasks) | `--shm-size 8g` for PyTorch/TF |

If your task exceeds the memory limit, the OOM killer terminates it (exit code 137).

---

## Port Binding

Tasks that listen on host ports declare them in MANIFEST.json. Sage uses host networking, so the scheduler prevents two tasks that bind the same port from landing on the same node.

**Object format** (recommended):

```json
{
  "ports": [
    {"host": 8080, "container": 8080, "protocol": "http"},
    {"host": 9090, "container": 9090}
  ]
}
```

**Shorthand format** (host port only):

```json
{
  "ports": [8080, 9090]
}
```

| Field | Required | Description |
|-------|----------|-------------|
| `host` | yes | Port number on the host |
| `container` | no | Port inside the container (defaults to `host`) |
| `protocol` | no | Label for display (`http`, `grpc`, etc.) |

Bound ports are visible in `sage task show` and `sage list`.

---

## Liveness Probes

Tasks that bind ports can declare an HTTP `health_endpoint`. Sagent polls it periodically and reports whether the app is "ready" — a signal independent of container STARTED/RUNNING state.

```json
{
  "ports": [{"host": 8080, "container": 8080}],
  "health_endpoint": "/health"
}
```

**Behavior:**

- Polled every 10s with a 5s timeout.
- First 2xx response flips `ready` → `true`.
- Three consecutive failures flip `ready` → `false`.
- `ready` is reset to `false` when the task reaches a terminal state.

**Endpoint resolution:**

- Paths like `/health` are resolved against the first declared host port (e.g. `http://127.0.0.1:8080/health`).
- Absolute URLs (`http://…`, `https://…`) are used verbatim.
- If `health_endpoint` is set but the task has no ports, the probe is skipped and a warning is logged.

**Visible in CLI:**

- `sage list` — shows `●` (ready) / `○` (starting/unhealthy) next to Status.
- `sage task show` — prints `Health Endpoint` and `Readiness` fields.

Readiness is purely observational. It does not gate scheduling or trigger restarts (yet).

---

## Sidecar API

The sidecar is a local HTTP server at `SAGE_SIDECAR_URL` (default `http://127.0.0.1:54323`). It provides convenience APIs that don't require authentication or task IDs.

### Report Progress

```python
import os, requests

sidecar = os.environ["SAGE_SIDECAR_URL"]
requests.post(f"{sidecar}/progress", json={"progress_pct": 50.0})
```

Progress is visible in `sage task show` and the web UI.

### Shared Project State (Key-Value Store)

State is shared across all tasks in the same project. Use it to coordinate.

```python
# Write
requests.post(f"{sidecar}/state/best_loss", json={"value": "0.234"})

# Read
r = requests.get(f"{sidecar}/state/best_loss")
value = r.json()["data"]["value"]  # "0.234"

# List all keys
r = requests.get(f"{sidecar}/state")
all_state = r.json()["state"]  # {"best_loss": "0.234", ...}
```

### Inter-Task Messaging (Pub/Sub)

Tasks in the same project can exchange messages on named channels.

```python
# Publish
requests.post(f"{sidecar}/message/checkpoint_ready", json={
    "payload": {"path": "store://checkpoints/epoch5.pt", "loss": 0.15}
})

# Subscribe (long-poll, waits up to 30s)
r = requests.get(f"{sidecar}/message/checkpoint_ready")
messages = r.json()["messages"]
for msg in messages:
    print(f"From {msg['sender_task_id']}: {msg['payload']}")
```

### Task Info

```python
r = requests.get(f"{sidecar}/info")
# {"project_name": "my-project", "task_id": "abc-123", "server_url": "http://..."}
```

---

## Sage Store API

The store is an artifact and log server at `SAGE_STORE_URL`.

### Upload Artifacts

```python
import os, requests

store = os.environ["SAGE_STORE_URL"]
task_id = os.environ["SAGE_TASK_ID"]

# Upload a file
with open("model.pt", "rb") as f:
    requests.post(f"{store}/artifact/upload", files={"file": f},
                  data={"sub_dir": f"tasks/{task_id}"})
```

Or just write to `/app/artifacts/` and Sage uploads automatically when the task finishes.

### Download Artifacts

```python
r = requests.get(f"{store}/artifact/download/tasks/{task_id}/model.pt")
with open("model.pt", "wb") as f:
    f.write(r.content)
```

### List Artifacts

```python
r = requests.get(f"{store}/artifact/list", params={"prefix": f"tasks/{task_id}"})
files = r.json()["files"]
```

### Read Task Logs

```python
r = requests.get(f"{store}/log/{task_id}")
print(r.text)
```

---

## Sage Server API

The server is the central coordinator at `SAGE_SERVER_URL`. Tasks can call it directly for operations not covered by the sidecar.

### Submit a Task

```python
resp = requests.post(f"{server}/task/submit", json={
    "job_name": "my-task",
    "project_name": "my-project",
    "package_location": "http://store:54322/artifact/download/my-package.tar.gz",
    "required_cpu_cores": 4,
    "required_ram_gb": 16,
    "required_gpu_type": "AMD",
    "env": {"LEARNING_RATE": "0.001"},
})
task_ids = resp.json()["task_ids"]
```

### Check Task Status

```python
r = requests.get(f"{server}/tasks/status", params={"task_id": task_id})
task = r.json()["data"]
print(f"Status: {task['status']}, Exit Code: {task.get('exit_code')}")
```

### Cancel a Task

```python
requests.post(f"{server}/tasks/{task_id}/cancel")
```

### Project Secrets

Secrets are injected as environment variables automatically. To manage them:

```bash
sage secret set MY_API_KEY <provider-token> --project my-project
sage secret list --project my-project
sage secret delete MY_API_KEY --project my-project
```

Inside the task, just read the env var:

```python
api_key = os.environ["MY_API_KEY"]
```

---

## Master Tasks

Master tasks are control processes that dynamically spawn and coordinate child tasks at runtime.

### Submit a Master Task

```bash
sage deploy my-orchestrator/ --master
```

Or via API:

```json
POST /task/submit
{
  "job_name": "orchestrator",
  "project_name": "my-project",
  "master": true
}
```

### Spawn Child Tasks

Inside the master task container:

```python
import os, requests, time

server = os.environ["SAGE_SERVER_URL"]
master_key = os.environ["SAGE_MASTER_KEY"]
headers = {"X-Sage-Master-Key": master_key}

# Child tasks inherit project_name and package_location from the parent
child_ids = []
for region in ["us-east", "us-west", "eu"]:
    resp = requests.post(f"{server}/task/submit", headers=headers, json={
        "job_name": f"train-{region}",
        "required_gpu_type": "AMD",
        "required_ram_gb": 32,
        "env": {"REGION": region},
    })
    child_ids.extend(resp.json()["task_ids"])

# Wait for all children to finish
while True:
    statuses = {}
    for tid in child_ids:
        r = requests.get(f"{server}/tasks/status", params={"task_id": tid})
        statuses[tid] = r.json()["data"]["status"]

    if all(s in ("COMPLETED", "FAILED", "CANCELLED") for s in statuses.values()):
        break
    time.sleep(15)

failed = [tid for tid, s in statuses.items() if s != "COMPLETED"]
if failed:
    print(f"FAILED: {failed}")
    exit(1)
```

### View Master/Child Relationships

```bash
# Master task shows its children
sage task show <master-id>
# Output includes:
#   Role: MASTER
#   Child Tasks (3)
#   ID        Status       Job              Duration
#   9f30fc2d  COMPLETED    train-us-east    15m
#   ...

# Child task shows its parent
sage task show <child-id>
# Output includes:
#   Parent Task: cdef4b19 (orchestrator)
```

---

## Workflow DAGs

For static pipelines where the task graph is known upfront, use `depends_on`:

```json
POST /task/submit
{
  "project_name": "pipeline",
  "tasks": [
    {"task_id": "step-1", "job_name": "preprocess"},
    {"task_id": "step-2", "job_name": "train", "depends_on": ["step-1"]},
    {"task_id": "step-3", "job_name": "evaluate", "depends_on": ["step-2"]}
  ]
}
```

- Tasks with `depends_on` start in `WAITING` status.
- When all dependencies `COMPLETE`, the task moves to `CREATED` and gets scheduled.
- If an upstream task `FAILS`, downstream tasks are cancelled automatically.

---

## Task Lifecycle

```
CREATED  ──>  STARTED  ──>  COMPLETED
   │              │
   │              └──>  FAILED
   │
   └──>  CANCELLED

WAITING  ──>  CREATED  (when all depends_on tasks complete)
```

| Status | Meaning |
|--------|---------|
| `CREATED` | Queued, waiting for a node with matching resources |
| `WAITING` | Blocked on upstream task dependencies |
| `STARTED` | Assigned to a node, container running, heartbeats active |
| `COMPLETED` | Exit code 0 |
| `FAILED` | Non-zero exit code or timeout |
| `CANCELLED` | Manually cancelled or cascade from upstream failure |

**Special exit codes:**
| Code | Meaning |
|------|---------|
| `0` | Success |
| `100` | Retry requested (task is re-queued) |
| `101` | Fatal error, no retry |
| `125` | Podman run command failed (image issue) |
| `126` | Entrypoint permission denied |
| `127` | Entrypoint command not found |
| `137` | OOM killed (SIGKILL) |
| `139` | Segmentation fault |
| `245` | Container runtime error (GPU/cgroup failure) |

---

## Saving Output

### Automatic Artifact Collection

Write files to `/app/artifacts/` and they're uploaded to Sage Store when the task finishes:

```python
import os, json

os.makedirs("/app/artifacts", exist_ok=True)

# Save model
torch.save(model.state_dict(), "/app/artifacts/model.pt")

# Save metrics
with open("/app/artifacts/metrics.json", "w") as f:
    json.dump({"accuracy": 0.95, "loss": 0.05}, f)
```

### Manual Upload During Execution

For large files or streaming results, upload directly to the store:

```python
store = os.environ["SAGE_STORE_URL"]
task_id = os.environ["SAGE_TASK_ID"]

with open("checkpoint.pt", "rb") as f:
    requests.post(f"{store}/artifact/upload",
                  files={"file": ("checkpoint.pt", f)},
                  data={"sub_dir": f"checkpoints/{task_id}"})
```

---

## Error Handling

### Retries

Set `max_retries` in MANIFEST.json or the submission. Return exit code 100 to explicitly request a retry:

```python
try:
    run_training()
except TransientError:
    sys.exit(100)  # Retry
except FatalError:
    sys.exit(101)  # No retry
```

### Crash Diagnostics

Sage automatically captures:
- **Python tracebacks** (via `PYTHONFAULTHANDLER=1`) even on SIGSEGV/SIGABRT
- **Container stderr** (podman runtime errors, OOM messages)
- **Kernel messages** (`dmesg` for OOM kills, GPU driver faults)

These appear in the `Failure` field of `sage task show`.

### Timeouts

Set via MANIFEST.json or submission:

```json
{"timeout_minutes": 120}
```

Default is 7 days. When a task times out, the container is stopped and status is set to FAILED with reason "Timed out after N minutes".

---

## CLI Reference

```bash
# Deploy a project
sage deploy ./my-project/

# Task management
sage task list                          # List all tasks
sage task list --project my-project     # Filter by project
sage task show <task-id>                # Detailed task view
sage task cancel <task-id>              # Cancel a task
sage logs <task-id>                     # View task logs

# Node management
sage node list                          # List compute nodes
sage node show <node-id>               # Node details and active tasks

# Secrets
sage secret set KEY VALUE --project p   # Set a secret
sage secret list --project p            # List secrets
sage secret delete KEY --project p      # Delete a secret

# Direct submission (advanced)
sage task submit --job-name "my-job" --project "my-project"
sage task submit --master --job-name "orchestrator" --project "my-project"
```

---

## Ports

| Service | Port | Purpose |
|---------|------|---------|
| Sage Server | 54321 | REST API, task scheduling, coordination |
| Sage Store | 54322 | Artifact storage, log storage |
| Sidecar | 54323 | Per-task local API (progress, state, messaging) |
| P2P | 54324 | Peer-to-peer artifact distribution |
