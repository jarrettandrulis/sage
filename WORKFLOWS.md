# Sage Workflows (DAG Engine)

Sage Workflows allow you to define complex compute pipelines with multiple interdependent tasks. The system automatically manages execution order and parallelizes independent branches.

## Concurrency Control

You can limit the number of parallel tasks in a workflow using the `--max-parallel` flag during deployment (coming soon to CLI) or via the API. By default, Sage allows up to 10 parallel tasks per project.

## Failure Propagation

- If a task **fails** (exits with non-zero and exhausts retries), all downstream tasks that depend on it will be automatically **CANCELLED**.
- This prevents wasting resources on tasks that cannot succeed due to missing upstream data.

## CLI Commands

### View Workflow Status
Visualize the DAG and real-time progress:
```bash
sage workflow status [project_name]
```

Example Output:
```
Workflow: ml-pipeline
Server: http://localhost:54321
------------------------------------------------------------
 [COMPLETED] preparation 532f1f8 (node-1)
 └── [STARTED]   training ce999ce (node-2)
 └── [WAITING]   evaluation 91f3a2b
```

## Master Tasks (Application-Level Orchestration)

For dynamic workflows where the task graph isn't known upfront, use **master tasks**. A master task is a control process that programmatically spawns child tasks at runtime.

### Submitting a Master Task

```bash
sage task submit --master \
  --job-name "orchestrator" \
  --project "my-project"
```

Or via REST API:

```json
POST /task/submit
{
  "job_name": "orchestrator",
  "project_name": "my-project",
  "master": true,
  "required_cpu_cores": 1,
  "required_ram_gb": 2
}
```

### Spawning Child Tasks from Inside a Master Task

The master task container receives `SAGE_MASTER_KEY` and `SAGE_MASTER_ID` environment variables. Use these to submit child tasks:

```python
import os, requests, time

server = os.environ["SAGE_SERVER_URL"]
key = os.environ["SAGE_MASTER_KEY"]
headers = {"X-Sage-Master-Key": key}

# Spawn child tasks dynamically
regions = ["us-east", "us-west", "eu-central"]
child_ids = []

for region in regions:
    resp = requests.post(f"{server}/task/submit", headers=headers, json={
        "job_name": f"train-{region}",
        "required_gpu_type": "AMD",
        "required_ram_gb": 32,
        "env": {"REGION": region},
    })
    child_ids.extend(resp.json()["task_ids"])

# Monitor children until all complete
while True:
    all_done = True
    for tid in child_ids:
        status = requests.get(f"{server}/task/status", params={"task_id": tid}).json()
        if status["data"]["status"] not in ("COMPLETED", "FAILED"):
            all_done = False
    if all_done:
        break
    time.sleep(30)
```

Child tasks inherit `project_name` and `package_location` from the parent unless overridden. They are fully independent — scheduled on any available node and tracked separately.

### Key Differences from DAG Workflows

| Feature | DAG Workflow | Master Task |
|---------|-------------|-------------|
| Task graph | Static, defined at submission | Dynamic, decided at runtime |
| Dependencies | `depends_on` declarations | Master polls child status |
| Use case | Fixed pipelines | Adaptive orchestration, fan-out |
| Failure handling | Automatic cascade cancellation | Master decides how to handle |

## Architecture

1. **Submission**: All tasks are stored in the Sage Server database.
2. **Scheduling**: Tasks with no dependencies start as `CREATED`. Tasks with dependencies start as `WAITING`.
3. **Unblocking**: When a task completes, the server scans for dependent tasks. If all dependencies for a task are met, it moves from `WAITING` to `CREATED`.
4. **Execution**: Sagent nodes poll for `CREATED` tasks that match their resource availability and affinity labels.
5. **Master Tasks**: A running master task can submit new tasks via the API using its `SAGE_MASTER_KEY`. Child tasks are linked via `parent_task_id`.
