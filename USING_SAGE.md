# Using Sage

This document covers day-to-day use of the Sage distributed compute network,
from project creation through artifact retrieval.

## Overview

Sage is a distributed compute scheduler with four runtime services:

| Service | Default Port | Purpose |
|---|---|---|
| Sage Server | 54321 | REST API, task scheduler, WebSocket hub |
| Sage Store | 54322 | Artifact upload/download |
| Sagent Sidecar | 54323 | Per-task local API (injected into running containers) |
| Sagent P2P | 54324 | Peer-to-peer artifact distribution |

**Service discovery:** Services announce themselves via mDNS. Override with environment variables:
- `SAGE_SERVER_URL` — skips mDNS for the server
- `SAGE_STORE_URL` — skips mDNS for the store

---

## 1. Project Structure

Every task submitted to Sage is a directory packaged as a `.tar.gz` or `.zip`. The only required file is `MANIFEST.json`.

```
project-name/
├── MANIFEST.json        # Task identity and resource requirements (REQUIRED)
├── main.py              # Entrypoint (REQUIRED)
├── setup.sh             # Pre-execution hook (OPTIONAL)
├── teardown.sh          # Post-execution hook (OPTIONAL)
├── requirements.txt     # Python dependencies (OPTIONAL)
└── .sageignore          # Exclusion patterns like .gitignore (OPTIONAL, filters deploy uploads)
```

### MANIFEST.json

```json
{
  "name": "project_name",
  "version": "0.1.0",
  "type": "JOB",
  "entrypoint": ["python3", "-u", "main.py"],
  "count": 1,
  "resources": {
    "cpu_cores": 4,
    "ram_gb": 16.0,
    "gpu_type": "NVIDIA",
    "gpu_vram_gb": 24
  },
  "ports": [
    {"host": 8080, "container": 8080, "protocol": "http"}
  ],
  "health_endpoint": "/health",
  "env": {
    "LOG_LEVEL": "INFO"
  },
  "max_retries": 3,
  "priority": 0
}
```

**`type` values and their defaults:**

| Type | Timeout | Priority Bonus |
|---|---|---|
| `JOB` | 8 hours | 0 |
| `TRAINING` | 24 hours | +10 |
| `PREPROCESS` | 12 hours | +10 |
| `INFERENCE` | 1 hour | 0 |

**`gpu_type`:** `"NVIDIA"`, `"AMD"`, `"ANY"`, or `null` (any or none).

### Environment Variables Injected Into Tasks

The scheduler injects these automatically — read them inside `main.py`:

```
SAGE_TASK_ID          — unique task UUID for this execution
SAGE_PROJECT_NAME     — the project name from MANIFEST.json
SAGE_SERVER_URL       — full URL of the Sage Server
SAGE_STORE_URL        — full URL of the Sage Store
SAGE_SIDECAR_URL      — local sidecar API (http://127.0.0.1:54323)
```

---

## 2. Deploying Tasks

### Via CLI

```bash
# Package the current project directory
sage build --format tar

# Upload to store and register with server
sage deploy --server http://server:54321 --store http://store:54322 --priority 5
```

`sage deploy` combines build + upload + submit in one step. It prints the task ID(s) on success.

### Via REST API

**Submit a single task:**

```
POST http://server:54321/task/submit
Content-Type: application/json

{
  "project_name": "mnist-training",
  "job_name": "train-run-1",
  "package_location": "http://store:54322/artifact/download/packages/mnist-training.tar.gz",
  "type": "TRAINING",
  "required_cpu_cores": 4,
  "required_ram_gb": 16.0,
  "required_gpu_type": "NVIDIA",
  "required_vram_gb": 24.0,
  "priority": 5,
  "max_retries": 3,
  "count": 1
}

→ 200 { "status": "ok", "task_ids": ["<uuid>"] }
```

**Submit a multi-task workflow (DAG):**

```
POST http://server:54321/task/submit
Content-Type: application/json

{
  "project_name": "ml-pipeline",
  "tasks": [
    {
      "job_name": "preprocess",
      "type": "PREPROCESS",
      "required_cpu_cores": 2,
      "required_ram_gb": 8.0
    },
    {
      "job_name": "train",
      "type": "TRAINING",
      "depends_on": ["<preprocess-task-id>"],
      "required_gpu_type": "NVIDIA",
      "required_vram_gb": 24.0
    },
    {
      "job_name": "evaluate",
      "type": "INFERENCE",
      "depends_on": ["<train-task-id>"]
    }
  ],
  "max_parallel_tasks": 3
}

→ 200 { "status": "ok", "task_ids": ["<uuid-1>", "<uuid-2>", "<uuid-3>"] }
```

The `depends_on` array references `job_name` values within the same submission, or previously submitted task IDs.

### Task Package Upload (Separate Step)

If you need to upload the package before submitting:

```
POST http://store:54322/artifact/upload
Content-Type: multipart/form-data

file=<binary>
sub_dir=packages

→ 200 { "status": "ok", "path": "packages/filename.tar.gz", "url": "http://store:54322/artifact/download/packages/filename.tar.gz" }
```

Use the returned `url` as `package_location` in the submit call.

---

## 3. Task State Machine

Tasks move through the following states:

```
CREATED ──────────────────────────► STARTED ──► COMPLETED
   ▲                                    │
   │  (all deps COMPLETED)              ├──────► FAILED
WAITING                                 │
   │  (any dep FAILED)                  └──────► SUSPENDED ──► STARTED
   └──────────────────────────────────► CANCELLED
```

| State | Meaning |
|---|---|
| `CREATED` | Ready to run; no blocking dependencies |
| `WAITING` | Has unmet dependencies; auto-transitions to `CREATED` when all deps reach `COMPLETED` |
| `STARTED` | Running on a worker node |
| `COMPLETED` | Finished with exit code 0 (terminal) |
| `FAILED` | Exit code ≠ 0, or exceeded `max_retries` (terminal) |
| `CANCELLED` | Upstream task failed, or manually cancelled (terminal) |
| `SUSPENDED` | Paused; can resume |

**Failure propagation:** When a task fails and exhausts retries, all tasks with a `depends_on` reference to it transition to `CANCELLED`. This cascades through the DAG.

**Retries:** On failure, the scheduler requeues the task up to `max_retries` times before marking it `FAILED`.

---

## 4. Monitoring Task Progress

### Poll Task Status

```
GET http://server:54321/task/tasks/{task_id}

→ 200 {
  "status": "ok",
  "data": {
    "task_id": "...",
    "project_name": "mnist-training",
    "status": "STARTED",
    "progress": 45.5,
    "progress_message": "Epoch 5/10",
    "assigned_node_id": "worker-uuid",
    "created_at": "2026-03-02T10:00:00",
    "started_at": "2026-03-02T10:01:00",
    "scheduled_at": "2026-03-02T10:00:55",
    "exit_code": null,
    "failure_reason": null,
    "metrics": {
      "loss": 0.234,
      "accuracy": 0.92
    }
  }
}
```

### Polling Pattern

```python
import requests, time

def wait_for_task(server_url, task_id, poll_interval=5):
    terminal = {"COMPLETED", "FAILED", "CANCELLED"}
    while True:
        resp = requests.get(f"{server_url}/task/tasks/{task_id}").json()
        task = resp["data"]
        status = task["status"]
        progress = task.get("progress", 0)
        print(f"[{task_id}] {status} — {progress:.1f}% — {task.get('progress_message', '')}")
        if status in terminal:
            return task
        time.sleep(poll_interval)
```

### List Tasks

```
GET http://server:54321/task/tasks?project_name=mnist-training&status=STARTED&limit=50

→ 200 { "status": "ok", "data": [ { ... }, ... ] }
```

Filter parameters (all optional): `project_name`, `status`, `limit`.

### Stream Logs

```
GET http://server:54321/log/{task_id}
→ 200  Binary plaintext, full log file

GET http://server:54321/log/{task_id}?follow=true
→ 200  Streaming response, stays open until task ends
```

Via CLI:

```bash
sage logs <task_id> --follow
```

### Task Dependency Graph

```
GET http://server:54321/task/topology

→ 200 {
  "status": "ok",
  "nodes": [
    { "id": "task-1", "label": "preprocess", "status": "COMPLETED" },
    { "id": "task-2", "label": "train",      "status": "STARTED"   }
  ],
  "links": [
    { "source": "task-1", "target": "task-2" }
  ]
}
```

### Update Progress (From Inside a Task)

Running tasks can report their own progress:

```
POST http://server:54321/task/{task_id}/progress
Content-Type: application/json

{ "progress_pct": 45.5 }

→ 200 { "status": "ok" }
```

Or via the sidecar (no task ID needed — it's inferred):

```python
import requests, os

sidecar = os.environ["SAGE_SIDECAR_URL"]  # http://127.0.0.1:54323
requests.post(f"{sidecar}/progress", json={"progress_pct": 45.5})
```

---

## 5. Artifact Management

### Upload

```
POST http://store:54322/artifact/upload
Content-Type: multipart/form-data

file=<binary>
sub_dir=<optional-subdirectory>

→ 200 {
  "status": "ok",
  "path": "sub_dir/filename",
  "url":  "http://store:54322/artifact/download/sub_dir/filename"
}
```

Streaming upload for large files:

```python
import requests

store_url = os.environ.get("SAGE_STORE_URL", "http://localhost:54322")

with open("model.bin", "rb") as f:
    r = requests.post(
        f"{store_url}/artifact/upload",
        files={"file": f},
        data={"sub_dir": "models"}
    )
result = r.json()
print(result["url"])
```

### Download

```bash
# Via CLI
sage artifact get <path> [out] [--store URL]
```

Or via REST API:

```
GET http://store:54322/artifact/download/{path}
→ 200  Binary file content

# Supports HTTP Range requests for resumable/partial downloads
# Range: bytes=1048576-  →  206 Partial Content
```

Streaming download (Python):

```python
url = f"{store_url}/artifact/download/models/checkpoint.bin"

with requests.get(url, stream=True) as r:
    r.raise_for_status()
    with open("checkpoint.bin", "wb") as f:
        for chunk in r.iter_content(chunk_size=1024 * 1024):
            f.write(chunk)
```

### List Artifacts

```
GET http://store:54322/artifact/list?sub_dir=checkpoints

→ 200 {
  "status": "ok",
  "files": [
    { "path": "checkpoints/epoch_1.bin", "size": 2048, "created_at": "..." }
  ],
  "count": 1
}
```

### Chunk Manifest (For Integrity or P2P)

```
GET http://store:54322/artifact/manifest/{path}

→ 200 {
  "status": "ok",
  "manifest": {
    "chunks": [
      { "index": 0, "hash": "sha256-...", "size": 1048576 },
      { "index": 1, "hash": "sha256-...", "size": 524288 }
    ],
    "total_size": 1572864
  }
}
```

### Automatic Artifact Collection

Place output files in `./artifacts/` during task execution. The sagent automatically compresses and uploads everything in that directory when the task completes. No explicit upload code required.

```python
import os, shutil

os.makedirs("/app/artifacts/checkpoints", exist_ok=True)
torch.save(model.state_dict(), "/app/artifacts/checkpoints/final.pt")
# Sagent uploads /app/artifacts/** to Sage Store on exit
```

---

## 6. Shared Project State (KV Store)

Tasks within the same project can read and write a shared key-value store. Useful for passing information between pipeline stages (e.g., the path to the best checkpoint).

All requests require either the `X-Sage-Task-ID` header or the sidecar proxy.

### Set a Value

```
POST http://server:54321/state/{project_name}/{key}
X-Sage-Task-ID: <task_id>
Content-Type: application/json

{ "value": "0.95" }

→ 200 { "status": "ok" }
```

### Get a Value

```
GET http://server:54321/state/{project_name}/{key}
X-Sage-Task-ID: <task_id>

→ 200 {
  "status": "ok",
  "data": {
    "key": "best_accuracy",
    "value": "0.95",
    "updated_at": "2026-03-02T12:34:56"
  }
}
```

### List All Values for a Project

```
GET http://server:54321/state/{project_name}
X-Sage-Task-ID: <task_id>

→ 200 {
  "status": "ok",
  "project_name": "ml-pipeline",
  "state": {
    "best_loss": "0.234",
    "checkpoint_path": "store://checkpoints/best.pt"
  }
}
```

### Via Sidecar (No Header Needed)

```python
sidecar = os.environ["SAGE_SIDECAR_URL"]

# Write
requests.post(f"{sidecar}/state/best_accuracy", json={"value": "0.95"})

# Read
r = requests.get(f"{sidecar}/state/best_accuracy")
print(r.json()["data"]["value"])  # "0.95"
```

---

## 7. Secrets Management

Secrets are stored encrypted and are only accessible to tasks within the same project.

### Set a Secret

```
POST http://server:54321/secrets/set
Content-Type: application/json

{
  "project_name": "ml-pipeline",
  "key": "api_key",
  "value": "sk-..."
}

→ 200 { "status": "ok" }
```

### Get All Secrets for a Project

```
GET http://server:54321/secrets/{project_name}
X-Sage-Task-ID: <task_id>

→ 200 {
  "status": "ok",
  "secrets": {
    "api_key": "<provider-token>",
    "db_password": "..."
  }
}
```

### Delete a Secret

```
DELETE http://server:54321/secrets/{project_name}/{key}

→ 200 { "status": "ok" }
```

Via CLI:

```bash
sage secret set api_key sk-...
sage secret ls
sage secret rm api_key
```

---

## 8. Inter-Task Messaging (Pub/Sub)

Tasks within the same project can exchange messages over named channels. The server holds messages until they are consumed.

### Publish a Message

```
POST http://server:54321/message/{project_name}/{channel}
X-Sage-Task-ID: <task_id>
Content-Type: application/json

{
  "payload": {
    "event": "checkpoint_ready",
    "path": "store://checkpoints/epoch_5.pt"
  }
}

→ 200 { "status": "ok" }
```

### Subscribe (Long-Poll)

```
GET http://server:54321/message/{project_name}/{channel}?last_id=0
X-Sage-Task-ID: <task_id>

→ 200 {
  "status": "ok",
  "messages": [
    {
      "id": "msg-1",
      "sender_task_id": "...",
      "payload": { "event": "checkpoint_ready", "path": "..." },
      "timestamp": "2026-03-02T12:34:56"
    }
  ]
}
```

The server waits up to 30 seconds for new messages before returning an empty list.

```python
last_id = 0
while True:
    r = requests.get(
        f"{server}/message/{project}/{channel}",
        params={"last_id": last_id},
        headers={"X-Sage-Task-ID": task_id},
        timeout=35
    )
    for msg in r.json().get("messages", []):
        handle(msg["payload"])
        last_id = msg["id"]
```

---

## 9. Node Management

### List Nodes

```
GET http://server:54321/node/hosts

→ 200 {
  "status": "ok",
  "data": [
    {
      "worker_id": "w1",
      "hostname": "compute-01",
      "is_active": true,
      "cpu_cores": 16,
      "ram_gb": 64.0,
      "gpu_class": "A100",
      "vram_gb": 40.0,
      "last_checkin": "2026-03-02T12:34:56",
      "labels": { "zone": "us-west-2a" }
    }
  ]
}
```

### Get Node Metrics History

```
GET http://server:54321/node/{worker_id}/metrics/history?minutes=60

→ 200 {
  "status": "ok",
  "data": [
    { "timestamp": "...", "cpu_usage_pct": 45.2, "ram_usage_gb": 32.1 }
  ]
}
```

### Update Node Labels

```
POST http://server:54321/node/{worker_id}/labels
Content-Type: application/json

{ "zone": "us-west-2b", "tier": "premium" }

→ 200 { "status": "ok" }
```

### Task Affinity

Set required node labels in the task submission body:

```json
{
  "job_name": "gpu-task",
  "affinity": {
    "zone": "us-west-2a",
    "tier": "premium"
  }
}
```

The scheduler only assigns this task to nodes whose labels match all specified affinity keys.

Via CLI:

```bash
sage node list
sage node show <worker_id>
sage node label <worker_id> zone=us-west-2a tier=premium
```

### Cordoning Nodes

Mark a node as **unschedulable** so it stops receiving new tasks. Running tasks on the node continue to completion — only the scheduler's next-task assignment is affected.

```bash
# Stop assigning new tasks to a node (accepts hostname or worker_id prefix)
sage node cordon compute-01
sage node cordon ea4e7d2e

# Restore scheduling
sage node uncordon compute-01
```

REST equivalents:

```
POST http://server:54321/hosts/{worker_id}/cordon    → 200 {"status": "ok", "cordoned": true}
POST http://server:54321/hosts/{worker_id}/uncordon  → 200 {"status": "ok", "cordoned": false}
```

Cordoned nodes appear with status `CORDONED` in `sage node list` and `sage node show`. The cordon flag persists across node restarts.

**Typical uses:**

- Hosts running infrastructure (sage-server, sage-store) that shouldn't compete with compute workloads.
- Pre-maintenance drain: cordon first, wait for running tasks to finish, then reboot.
- Temporarily routing work away from a misbehaving node.

### Port Binding

Tasks that bind to host ports declare them in MANIFEST.json or the submission body. Sage uses host networking, so the scheduler ensures no two tasks on the same node bind the same port.

**MANIFEST.json:**

```json
{
  "name": "web-api",
  "type": "JOB",
  "entrypoint": ["python3", "-u", "main.py"],
  "ports": [
    {"host": 8080, "container": 8080, "protocol": "http"},
    {"host": 9090, "container": 9090}
  ],
  "resources": { "cpu_cores": 2, "ram_gb": 4.0 }
}
```

**Shorthand format** (host port only):

```json
{
  "ports": [8080, 9090]
}
```

**Via REST API:**

```
POST http://server:54321/task/submit
Content-Type: application/json

{
  "job_name": "web-api",
  "ports": [{"host": 8080, "container": 8080, "protocol": "http"}],
  "required_cpu_cores": 2,
  "required_ram_gb": 4.0
}
```

**Port-aware scheduling:** When a task declares ports, the scheduler checks all STARTED/RUNNING tasks on each candidate node. If any declared host port is already in use on a node, the task will not be scheduled there. This prevents port conflicts when using host networking.

**Viewing ports:** Bound ports are displayed in `sage task show` and `sage list` for any task that declares them.

### Liveness Probes

Tasks with ports can declare a `health_endpoint` — a path or URL that sagent polls periodically to determine whether the app is actually ready to serve traffic. A RUNNING container is *not* necessarily READY; the liveness probe is how you distinguish "process is up" from "app is actually responding".

**MANIFEST.json:**

```json
{
  "name": "web-api",
  "type": "JOB",
  "ports": [{"host": 8080, "container": 8080}],
  "health_endpoint": "/health"
}
```

**How it works:**

1. Sagent polls `http://127.0.0.1:<first host port>/<path>` every 10 seconds (5s timeout per probe).
2. First 2xx response flips the task's `ready` flag to `true`.
3. Three consecutive probe failures flip it back to `false`.
4. When the task reaches a terminal state (COMPLETED/FAILED/CANCELLED), `ready` is reset to `false`.

**Endpoint format:**

- A path starting with `/` — resolved against the first declared host port: `/health` → `http://127.0.0.1:8080/health`
- An absolute URL — used verbatim, useful for non-default paths or IPs: `http://127.0.0.1:8080/api/v1/ping`

**Requirements:**

- The task must declare at least one port in `ports`. A `health_endpoint` without a port is a no-op.
- Sagent uses host networking, so `127.0.0.1:<host_port>` from the node reaches the container.

**Viewing readiness:**

- `sage list` shows a ● (green) or ○ (yellow) glyph next to Status for tasks with a `health_endpoint`.
- `sage task show` prints `Health Endpoint` and `Readiness` fields.

Readiness is purely observational — it does not affect task state or scheduling. It's a signal you can watch to know whether your service has warmed up.

---

## 10. Cancel a Task

```
POST http://server:54321/task/{task_id}/status
Content-Type: application/json

{ "status": "CANCELLED" }

→ 200 { "status": "ok" }
```

Via CLI:

```bash
sage job cancel <task_id>
```

Cancelling a task also propagates `CANCELLED` to any downstream tasks that `depends_on` it.

---

## 11. Sidecar API Reference

The sidecar runs at `http://127.0.0.1:54323` and is only accessible from inside a running task container. It proxies state/progress calls to the server without requiring the task ID as a parameter.

| Endpoint | Method | Purpose |
|---|---|---|
| `/health` | GET | Returns `{ "status": "ok" }` |
| `/info` | GET | Returns project name, task ID, server URL |
| `/state/{key}` | GET | Read a state value |
| `/state/{key}` | POST | Write a state value: `{ "value": "..." }` |
| `/progress` | POST | Report progress: `{ "progress_pct": 45.5 }` |
| `/log` | POST | Append a log line: `{ "line": "..." }` |

---

## 12. Complete Workflow Example

### Setup

```bash
# 1. Create and enter project directory
sage project create mnist-training --type job --framework pytorch
cd mnist-training
```

### main.py

```python
import os, torch, torch.nn as nn, requests

task_id   = os.environ["SAGE_TASK_ID"]
sidecar   = os.environ["SAGE_SIDECAR_URL"]
store_url = os.environ["SAGE_STORE_URL"]

model = nn.Sequential(nn.Flatten(), nn.Linear(784, 10))
opt   = torch.optim.Adam(model.parameters())

for epoch in range(10):
    loss = train_one_epoch(model, opt)
    print(f"Epoch {epoch+1}/10  loss={loss:.4f}", flush=True)

    # Report progress via sidecar
    requests.post(f"{sidecar}/progress", json={"progress_pct": (epoch + 1) * 10})

    # Share best loss via project state
    requests.post(f"{sidecar}/state/best_loss", json={"value": str(loss)})

# Save artifact — sagent auto-uploads ./artifacts/
os.makedirs("artifacts", exist_ok=True)
torch.save(model.state_dict(), "artifacts/model.pt")
```

### Deploy and Monitor

```bash
# 2. Deploy
sage deploy --server http://localhost:54321 --store http://localhost:54322
# → Submitted task: abc123

# 3. Watch progress
sage status --watch mnist-training

# 4. Tail logs in another terminal
sage logs abc123 --follow
```

### Retrieve Artifact

```bash
# 5. After COMPLETED, list available artifacts
sage artifact list --prefix mnist-training

# 6. Download
sage artifact get mnist-training/model.pt
```

---

## 13. Error Handling

### Exit Code Conventions

| Code | Meaning |
|---|---|
| `0` | Success |
| `1–125` | Execution error |
| `126` | Permission denied |
| `127` | Command not found |
| `137` | Out of memory (SIGKILL) |
| `143` | Terminated (SIGTERM / timeout) |

### Diagnosing Failures

```bash
# Check task status and failure reason
sage job show <task_id> --as-json

# Read full logs
sage logs <task_id>

# Run connectivity checks
sage doctor --verbose
```

### Common Problems

| Symptom | Cause | Fix |
|---|---|---|
| Task stuck in `WAITING` | Dependency task ID not found | Verify `depends_on` references correct task IDs |
| Task stuck in `WAITING` | Dependency is `FAILED` | Check upstream task logs; resubmit after fixing |
| Task `CANCELLED` immediately | Parent failed | Fix root cause upstream |
| `FAILED` with exit 137 | OOM | Increase `ram_gb` in MANIFEST.json |
| Submit returns "no active compute nodes" | No Sagent workers registered | Start at least one Sagent worker |
| Logs endpoint 404 | Task ID wrong or task not started yet | Verify task ID; confirm status is `STARTED` or later |

---

## 14. CLI Quick Reference

```bash
# Project
sage project create <name> [--type job|daemon|cli] [--framework pytorch|tensorflow|none]
sage init [name]

# Build & Deploy
sage build [--format tar|zip]
sage publish [--server URL] [--store URL]
sage deploy [--server URL] [--store URL] [--priority N]

# Monitor
sage status [PROJECT|TASK_ID] [--watch]
sage logs [TASK_ID|PROJECT] [--follow] [--server URL]
sage list [--project P] [--status STATUS] [--limit N] [--as-json]
sage watch [PROJECT]

# Jobs
sage job list [--project P] [--limit N]
sage job show <task_id> [--as-json]
sage job cancel <task_id>

# Artifacts
sage artifact upload <file> [--sub-dir DIR]
sage artifact get <path> [out] [--store URL]
sage artifact list [--prefix P]

# Nodes
sage node list
sage node show <worker_id>
sage node label <worker_id> [KEY=VALUE ...]
sage node cordon <worker_id>     # mark unschedulable
sage node uncordon <worker_id>   # restore scheduling
sage node ssh <worker_id>

# Secrets
sage secret set <key> <value>
sage secret ls
sage secret rm <key>

# Diagnostics
sage doctor [--verbose]
sage cluster [info|status]
sage version
```

---

## 15. Master Tasks (Dynamic Orchestration)

Master tasks are control processes that dynamically spawn and coordinate child tasks at runtime. Unlike static DAG workflows (where the task graph is defined upfront), master tasks decide what to run based on runtime conditions.

### Submitting a Master Task

Add `"master": true` to your submission:

```bash
# Via CLI
sage task submit --master --job-name "orchestrator" --project "my-project"

# Via REST API
curl -X POST http://server:54321/task/submit -H "Content-Type: application/json" -d '{
  "job_name": "orchestrator",
  "project_name": "my-project",
  "master": true,
  "required_cpu_cores": 1,
  "required_ram_gb": 2
}'
```

### Environment Variables in the Master Container

| Variable | Description |
|----------|-------------|
| `SAGE_MASTER_KEY` | Secret token for authenticating child task submissions |
| `SAGE_MASTER_ID` | The master task's own task ID |
| `SAGE_SERVER_URL` | Server endpoint for API calls |
| `SAGE_TASK_ID` | Same as `SAGE_MASTER_ID` |

### Spawning Child Tasks

From inside the master task, use the Sage Server API with the `X-Sage-Master-Key` header:

```python
import os, requests

server = os.environ["SAGE_SERVER_URL"]
master_key = os.environ["SAGE_MASTER_KEY"]

# Submit a child task (inherits project and package from parent)
resp = requests.post(
    f"{server}/task/submit",
    headers={"X-Sage-Master-Key": master_key},
    json={
        "job_name": "train-gpu-node",
        "required_gpu_type": "AMD",
        "required_ram_gb": 32,
        "env": {"BATCH_SIZE": "64"},
    },
)
child_task_ids = resp.json()["task_ids"]
```

### Monitoring Child Tasks

```python
import time

def wait_for_tasks(server, task_ids):
    """Block until all tasks reach a terminal state."""
    while True:
        statuses = {}
        for tid in task_ids:
            r = requests.get(f"{server}/task/status", params={"task_id": tid})
            statuses[tid] = r.json()["data"]["status"]

        if all(s in ("COMPLETED", "FAILED", "CANCELLED") for s in statuses.values()):
            return statuses
        time.sleep(15)

results = wait_for_tasks(server, child_task_ids)
failed = [tid for tid, s in results.items() if s == "FAILED"]
if failed:
    print(f"Tasks failed: {failed}")
```

### Use Cases

- **Hyperparameter search**: Master spawns N training tasks with different params, collects results
- **Regional fan-out**: Master spawns one task per region/node class
- **Iterative training**: Master spawns a training task, checks metrics, spawns another round
- **Adaptive pipelines**: Master inspects data, decides which processing steps to run

## 16. P2P Artifact Distribution

Sage supports BitTorrent-style chunk distribution between workers. This is automatic when multiple workers have overlapping artifacts.

Chunk size is 1 MB. Workers announce pieces via mDNS (`_sage-p2p._tcp.local.`) and the server's swarm tracker.

**Get peers for an artifact:**

```
GET http://server:54321/swarm/{artifact_id}/peers

→ 200 {
  "status": "ok",
  "peers": [
    { "worker_id": "w1", "ip_address": "192.168.1.10", "port": 54324, "pieces": [0,1,2] },
    { "worker_id": "w2", "ip_address": "192.168.1.11", "port": 54324, "pieces": [3,4,5] }
  ]
}
```

Workers that support P2P will automatically use this before falling back to the central Sage Store.
