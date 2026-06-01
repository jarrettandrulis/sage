# Sage Sidecar API

The Sage Sidecar is a companion HTTP server that runs alongside every task in the Sage network. It provides a local API at `http://127.0.0.1:54323` for tasks to report progress, access shared state, and communicate with other tasks -- without needing authentication tokens or task IDs.

## Base URL

`http://127.0.0.1:54323` (available as the `SAGE_SIDECAR_URL` environment variable)

If the local sidecar fails to start, Sage falls back to server-side sidecar endpoints at `{SAGE_SERVER_URL}/task/{task_id}/sidecar/...`.

## Environment Variables

These are injected into every task container automatically:

| Variable | Description |
|----------|-------------|
| `SAGE_SIDECAR_URL` | Base URL for the local sidecar API |
| `SAGE_TASK_ID` | Unique UUID of the current task |
| `SAGE_PROJECT_NAME` | Project name this task belongs to |
| `SAGE_SERVER_URL` | Sage Server URL for direct API calls |
| `SAGE_STORE_URL` | Sage Store URL for artifact operations |
| `PYTHONFAULTHANDLER` | Set to `1` -- enables crash tracebacks on fatal signals |

**Master tasks** (submitted with `"master": true`) also receive:

| Variable | Description |
|----------|-------------|
| `SAGE_MASTER_KEY` | Secret token for spawning child tasks via the server API |
| `SAGE_MASTER_ID` | The master task's own task ID (same as `SAGE_TASK_ID`) |

## Endpoints

### 1. Progress Reporting

#### Report Progress
`POST /progress`
- **Body**: `{"progress_pct": 45.5}` (0-100 scale)
- **Response**: `{"status": "ok"}`
- Progress is visible in `sage task show` and the web UI.

```python
import os, requests
sidecar = os.environ["SAGE_SIDECAR_URL"]
requests.post(f"{sidecar}/progress", json={"progress_pct": 75.0})
```

---

### 2. Shared Project State (KV Store)

Key-value storage shared by all tasks within the same project. Use it to coordinate between tasks (e.g., share the best loss value, pass configuration between pipeline stages).

#### Set State
`POST /state/{key}`
- **Body**: `{"value": "your-value"}`
- **Response**: `{"status": "ok"}`

#### Get State
`GET /state/{key}`
- **Response**: `{"status": "ok", "data": {"key": "...", "value": "...", "updated_at": "..."}}`

#### List All State
`GET /state`
- **Response**: `{"status": "ok", "project_name": "...", "state": {"key1": "value1", "key2": "value2"}}`

```python
# Write a value
requests.post(f"{sidecar}/state/best_loss", json={"value": "0.234"})

# Read it back (from any task in the same project)
r = requests.get(f"{sidecar}/state/best_loss")
value = r.json()["data"]["value"]  # "0.234"
```

---

### 3. Inter-Task Messaging (Pub/Sub)

Publish and receive messages on project-scoped channels. Useful for signaling between tasks (e.g., "checkpoint ready", "data preprocessed").

#### Publish Message
`POST /message/{channel}`
- **Body**: `{"payload": {"your": "data"}}`
- **Response**: `{"status": "ok"}`

#### Subscribe to Channel
`GET /message/{channel}`
- Long-polling endpoint. Waits up to 30 seconds for a new message.
- **Response**: `{"status": "ok", "messages": [{"id": "...", "sender_task_id": "...", "payload": {...}, "timestamp": "..."}]}`
- Returns empty `messages` list if no messages arrive within 30s.

```python
# Publisher task
requests.post(f"{sidecar}/message/checkpoint_ready", json={
    "payload": {"path": "store://checkpoints/epoch5.pt", "loss": 0.15}
})

# Subscriber task (blocks up to 30s)
r = requests.get(f"{sidecar}/message/checkpoint_ready")
for msg in r.json()["messages"]:
    print(f"From {msg['sender_task_id']}: {msg['payload']}")
```

---

### 4. Logging

#### Append Log Line
`POST /log`
- **Body**: `{"line": "Custom log message"}`
- **Response**: `{"status": "ok"}`
- Logs are forwarded to the server and visible in task logs.

---

### 5. Diagnostics

#### Health Check
`GET /health`
- **Response**: `{"status": "ok"}`

#### Task Info
`GET /info`
- **Response**: `{"project_name": "...", "task_id": "...", "server_url": "...", "version": "..."}`

## Server-Side Fallback

If the local sidecar process fails to start, Sage automatically falls back to server-side sidecar endpoints. The task's `SAGE_SIDECAR_URL` will point to `{SAGE_SERVER_URL}/task/{task_id}/sidecar` instead of `127.0.0.1:54323`. The API is identical -- your code doesn't need to change.
