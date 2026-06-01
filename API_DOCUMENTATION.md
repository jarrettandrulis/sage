# Sage Distributed Compute Network - API Documentation

This document is auto-generated from the resource specifications in `sage_api/specs/`.

## Table of Contents
- [Artifact](#artifact)
- [Log](#log)
- [Message](#message)
- [Node](#node)
- [Secrets](#secrets)
- [State](#state)
- [Swarm](#swarm)
- [Task](#task)

## Artifact
**Base Path:** `/artifact`

### Upload
Upload an artifact with optional sub-directory support.

- **Method:** `POST`
- **Path:** `/artifact/upload`

#### Inputs
| Property | Type | Description |
|----------|------|-------------|
| `sub_dir` | `string` | - |

#### Outputs
| Property | Type | Description |
|----------|------|-------------|
| `status` | `string` | - |
| `path` | `string` | - |
| `url` | `string` | - |

---

### Download
Download a specific artifact.

- **Method:** `GET`
- **Path:** `/artifact/download/{path}`

#### Inputs
| Property | Type | Description |
|----------|------|-------------|
| `path` | `string` | - |

#### Outputs
`{"type": "string", "description": "Binary content of the artifact."}`

---

### List
List all artifacts.

- **Method:** `GET`
- **Path:** `/artifact/list`

#### Inputs
No input required.

#### Outputs
Array of items: `{'type': 'string'}`

---

## Log
**Base Path:** `/log`

### Append
Append logs to a specific task.

- **Method:** `POST`
- **Path:** `/log/{task_id}/append`

#### Inputs
| Property | Type | Description |
|----------|------|-------------|
| `log_line` | `string` | - |

#### Outputs
| Property | Type | Description |
|----------|------|-------------|
| `status` | `string` | - |

---

### Get
Retrieve full logs for a task.

- **Method:** `GET`
- **Path:** `/log/{task_id}`

#### Inputs
| Property | Type | Description |
|----------|------|-------------|
| `task_id` | `string` | - |

#### Outputs
`{"type": "string", "description": "The full logs content."}`

---

## Message
**Base Path:** `/message`

### Publish
Publish a message to a project channel.

- **Method:** `POST`
- **Path:** `/message/{project_name}/{channel}`

#### Inputs
| Property | Type | Description |
|----------|------|-------------|
| `project_name` | `string` | - |
| `channel` | `string` | - |
| `payload` | `object` | - |

#### Outputs
| Property | Type | Description |
|----------|------|-------------|
| `status` | `string` | - |

---

### Subscribe
Receive messages from a project channel (long-polling).

- **Method:** `GET`
- **Path:** `/message/{project_name}/{channel}`

#### Inputs
| Property | Type | Description |
|----------|------|-------------|
| `project_name` | `string` | - |
| `channel` | `string` | - |
| `last_id` | `string` | - |

#### Outputs
| Property | Type | Description |
|----------|------|-------------|
| `messages` | `array` | - |

---

## Node
**Base Path:** `/node`

### Register
Initial registration of the Sagent node with the Server.

- **Method:** `POST`
- **Path:** `/node/register`

#### Inputs
| Property | Type | Description |
|----------|------|-------------|
| `worker_id` | `string` | - |
| `hostname` | `string` | - |
| `ip_address` | `string` | - |
| `ram_gb` | `number` | - |
| `storage_gb` | `number` | - |
| `cpu_cores` | `integer` | - |
| `gpu_manufacturer` | `string` | - |
| `gpu_class` | `string` | - |
| `vram_gb` | `number` | - |
| `cuda_version` | `string` | - |
| `rocm_version` | `string` | - |

#### Outputs
| Property | Type | Description |
|----------|------|-------------|
| `status` | `string` | - |
| `worker_id` | `string` | - |

---

### Metrics
Prometheus-formatted metrics for the node.

- **Method:** `GET`
- **Path:** `/node/metrics`

#### Inputs
No input required.

#### Outputs
`{"type": "string", "description": "Prometheus-formatted metrics."}`

---

### List
List all registered nodes.

- **Method:** `GET`
- **Path:** `/node/hosts`

#### Inputs
No input required.

#### Outputs
| Property | Type | Description |
|----------|------|-------------|
| `data` | `array` | - |

---

### Topology
Return network connectivity map of all active nodes.

- **Method:** `GET`
- **Path:** `/node/topology`

#### Inputs
No input required.

#### Outputs
| Property | Type | Description |
|----------|------|-------------|
| `nodes` | `array` | - |
| `links` | `array` | - |

---

### Metrics_history
Return historical performance metrics for a specific node.

- **Method:** `GET`
- **Path:** `/node/{worker_id}/metrics/history`

#### Inputs
| Property | Type | Description |
|----------|------|-------------|
| `worker_id` | `string` | - |
| `minutes` | `integer` | - |

#### Outputs
| Property | Type | Description |
|----------|------|-------------|
| `data` | `array` | - |

---

## Secrets
**Base Path:** `/secrets`

### Set
Store a project-scoped secret.

- **Method:** `POST`
- **Path:** `/secrets/set`

#### Inputs
| Property | Type | Description |
|----------|------|-------------|
| `project_name` | `string` | - |
| `key` | `string` | - |
| `value` | `string` | - |

#### Outputs
| Property | Type | Description |
|----------|------|-------------|
| `status` | `string` | - |

---

### Get
Get all secrets for a project.

- **Method:** `GET`
- **Path:** `/secrets/{project_name}`

#### Inputs
| Property | Type | Description |
|----------|------|-------------|
| `project_name` | `string` | - |

#### Outputs
| Property | Type | Description |
|----------|------|-------------|
| `secrets` | `object` | - |

---

### Delete
Delete a specific project secret.

- **Method:** `DELETE`
- **Path:** `/secrets/{project_name}/{key}`

#### Inputs
| Property | Type | Description |
|----------|------|-------------|
| `project_name` | `string` | - |
| `key` | `string` | - |

#### Outputs
| Property | Type | Description |
|----------|------|-------------|
| `status` | `string` | - |

---

## State
**Base Path:** `/state`

### Set
Set a project-scoped key-value pair.

- **Method:** `POST`
- **Path:** `/state/{project_name}/{key}`

#### Inputs
| Property | Type | Description |
|----------|------|-------------|
| `project_name` | `string` | - |
| `key` | `string` | - |
| `value` | `string` | - |

#### Outputs
| Property | Type | Description |
|----------|------|-------------|
| `status` | `string` | - |

---

### Get
Get a project-scoped value.

- **Method:** `GET`
- **Path:** `/state/{project_name}/{key}`

#### Inputs
| Property | Type | Description |
|----------|------|-------------|
| `project_name` | `string` | - |
| `key` | `string` | - |

#### Outputs
| Property | Type | Description |
|----------|------|-------------|
| `key` | `string` | - |
| `value` | `string` | - |
| `updated_at` | `string` | - |

---

### List
List all keys for a project.

- **Method:** `GET`
- **Path:** `/state/{project_name}`

#### Inputs
| Property | Type | Description |
|----------|------|-------------|
| `project_name` | `string` | - |

#### Outputs
| Property | Type | Description |
|----------|------|-------------|
| `project_name` | `string` | - |
| `state` | `object` | - |

---

## Swarm
**Base Path:** `/swarm`

### Announce
Announce that an agent has a specific chunk of an artifact.

- **Method:** `POST`
- **Path:** `/swarm/announce`

#### Inputs
| Property | Type | Description |
|----------|------|-------------|
| `artifact_id` | `string` | - |
| `worker_id` | `string` | - |
| `piece_index` | `integer` | - |
| `ip_address` | `string` | - |
| `port` | `integer` | - |

#### Outputs
| Property | Type | Description |
|----------|------|-------------|
| `status` | `string` | - |

---

### Bitfield
Announce multiple pieces owned by an agent.

- **Method:** `POST`
- **Path:** `/swarm/bitfield`

#### Inputs
| Property | Type | Description |
|----------|------|-------------|
| `artifact_id` | `string` | - |
| `worker_id` | `string` | - |
| `pieces` | `array` | - |
| `ip_address` | `string` | - |
| `port` | `integer` | - |

#### Outputs
| Property | Type | Description |
|----------|------|-------------|
| `status` | `string` | - |

---

### Peers
Get a list of peers that have pieces of an artifact.

- **Method:** `GET`
- **Path:** `/swarm/{artifact_id}/peers`

#### Inputs
| Property | Type | Description |
|----------|------|-------------|
| `artifact_id` | `string` | - |

#### Outputs
| Property | Type | Description |
|----------|------|-------------|
| `artifact_id` | `string` | - |
| `peers` | `array` | - |

---

## Task
**Base Path:** `/task`

### Next
Request the next available task for a specific worker.

- **Method:** `GET`
- **Path:** `/task/next`

#### Inputs
| Property | Type | Description |
|----------|------|-------------|
| `worker_id` | `string` | - |

#### Outputs
| Property | Type | Description |
|----------|------|-------------|
| `task_id` | `string` | - |
| `project_name` | `string` | - |
| `command` | `string` | - |

---

### Status
Update the status of a specific task.

- **Method:** `POST`
- **Path:** `/task/{task_id}/status`

#### Inputs
| Property | Type | Description |
|----------|------|-------------|
| `status` | `string` | - |

#### Outputs
| Property | Type | Description |
|----------|------|-------------|
| `status` | `string` | - |

---

### Progress
Report real-time progress for a task.

- **Method:** `POST`
- **Path:** `/task/{task_id}/progress`

#### Inputs
| Property | Type | Description |
|----------|------|-------------|
| `progress_pct` | `number` | - |

#### Outputs
| Property | Type | Description |
|----------|------|-------------|
| `status` | `string` | - |

---

### Submit
Submit a new job consisting of one or more tasks.

- **Method:** `POST`
- **Path:** `/task/submit`

#### Inputs
| Property | Type | Description |
|----------|------|-------------|
| `project_name` | `string` | Project name |
| `job_name` | `string` | Job name (required if `tasks` is empty) |
| `package_location` | `string` | URL or path to the job package |
| `tasks` | `array` | List of task definitions for multi-task workflows |
| `master` | `boolean` | If true, generates a `master_key` allowing this task to spawn child tasks |
| `required_cpu_cores` | `integer` | Minimum CPU cores required (default: 1) |
| `required_ram_gb` | `number` | Minimum RAM in GB (default: 1.0) |
| `required_gpu_type` | `string` | GPU type required (AMD, NVIDIA, INTEL, APPLE) |
| `required_vram_gb` | `number` | Minimum VRAM in GB |
| `priority` | `integer` | Task priority, higher = more important (default: 0) |
| `env` | `object` | Environment variables to inject into the container |
| `timeout_minutes` | `integer` | Per-task timeout in minutes |
| `max_parallel_tasks` | `integer` | Maximum concurrent tasks per project |

#### Headers (for child task submission)
| Header | Description |
|--------|-------------|
| `X-Sage-Master-Key` | Master key from a running master task. Authenticates child task submissions. |

When `X-Sage-Master-Key` is provided, child tasks inherit `project_name` and `package_location` from the parent unless explicitly overridden.

#### Outputs
| Property | Type | Description |
|----------|------|-------------|
| `status` | `string` | "ok" on success |
| `task_ids` | `array` | List of created task IDs |

#### Master Task Environment Variables
When a task is submitted with `"master": true`, the container receives:
| Variable | Description |
|----------|-------------|
| `SAGE_MASTER_KEY` | Secret token for authenticating child task submissions |
| `SAGE_MASTER_ID` | The master task's own task ID |

---

### Metadata
Get metadata for a specific project.

- **Method:** `GET`
- **Path:** `/task/jobs/{project_name}/metadata`

#### Inputs
| Property | Type | Description |
|----------|------|-------------|
| `project_name` | `string` | - |

#### Outputs
| Property | Type | Description |
|----------|------|-------------|
| `latest_hash` | `string` | - |
| `package_url` | `string` | - |

---

### List
List tasks with optional filters.

- **Method:** `GET`
- **Path:** `/task/tasks`

#### Inputs
| Property | Type | Description |
|----------|------|-------------|
| `limit` | `integer` | - |
| `project_name` | `string` | - |
| `status` | `string` | - |

#### Outputs
| Property | Type | Description |
|----------|------|-------------|
| `data` | `array` | - |

---

### Topology
Get task dependency graph and worker assignments.

- **Method:** `GET`
- **Path:** `/task/topology`

#### Inputs
No input required.

#### Outputs
| Property | Type | Description |
|----------|------|-------------|
| `nodes` | `array` | - |
| `links` | `array` | - |

---
