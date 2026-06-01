# Sagent - Sage Compute Node Agent

Lightweight daemon that runs on compute nodes to register with Sage Server, execute tasks, and report results.

## Overview

Sagent runs on Linux and macOS compute nodes as a long-running daemon. It:

- Discovers Sage Server automatically via mDNS (`_sage._tcp.local.`) or the `SAGE_SERVER_URL` environment variable
- Gathers system information (CPU, RAM, GPU, storage, CUDA/ROCm versions, capabilities, labels)
- Registers with Sage Server and checks in every 3 minutes with updated metrics
- Polls for assigned tasks every 15 seconds
- Executes tasks as independent subprocesses via `task_runner.py`, surviving sagent restarts
- Runs tasks inside Podman containers with GPU passthrough when available
- Monitors running tasks via PID files and reconciles state on restart
- Streams task logs back to the server in batches
- Uploads artifacts to Sage Store on task completion
- Auto-upgrades when the server reports a newer sagent version
- Manages an LRU artifact cache with configurable eviction
- Supports lifecycle hooks (`setup.sh` / `teardown.sh`) inside task containers
- Injects `SAGE_OVERVIEW.md` into task work directories for context
- Runs as a systemd service (Linux) or launchd service (macOS)

## System Requirements

- Linux or macOS
- Python 3.9+
- Root access (for systemd service and `/etc/sage` directory access on Linux)
- Network connectivity to Sage Server (port 54321) -- discovered automatically via mDNS or set manually
- Podman (recommended, for container-based task execution)

## Quick Installation

Download and install directly from the Sage Server:

```bash
# Download from Sage Server (replace <server-ip> or rely on mDNS)
wget http://<server-ip>:54321/get-sagent -O sagent.tar.gz

# Extract and install
tar -xzf sagent.tar.gz
cd sagent
sudo make install
```

Or from the repository:

```bash
cd sage/sagent
sudo make install
```

The Makefile will:
- Create directories (`/opt/sagent`, `/etc/sage/logs`)
- Copy sagent files to `/opt/sagent`
- Create an isolated Python virtualenv at `/opt/sagent/venv`
- Install Python dependencies
- Install and start the systemd service

### Makefile Commands

```bash
sudo make install    # Install and start Sagent
sudo make upgrade    # Upgrade to latest version from server
sudo make uninstall  # Stop and remove Sagent
sudo make start      # Start the service
sudo make stop       # Stop the service
sudo make restart    # Restart the service
make status          # Check service status
make logs            # Follow logs (Ctrl+C to exit)
make clean           # Clean Python cache files
make help            # Show all commands
```

## Architecture

### Task Execution Model

Sagent uses a **subprocess-based task execution model**:

1. The main `Sagent` daemon polls the server for assigned tasks every 15 seconds (`TASK_INTERVAL`).
2. When a task is assigned, sagent spawns `task_runner.py` as an **independent subprocess**.
3. The task runner writes its PID to `PID_DIR` so the main daemon can monitor it.
4. The task runner owns the full lifecycle: package download, container execution, log streaming, artifact upload, heartbeat, and status reporting.
5. Because the task runner is a separate process, it **survives sagent restarts and upgrades**.

```
sagent (main daemon)
  |-- polls server for tasks
  |-- spawns task_runner.py (independent process)
  |       |-- downloads task package from Sage Store
  |       |-- runs setup.sh hook (if present)
  |       |-- executes command in Podman container
  |       |-- streams logs to server in batches
  |       |-- runs teardown.sh hook (if present)
  |       |-- uploads artifacts to Sage Store
  |       |-- reports COMPLETED/FAILED to server
  |-- monitors task_runner PIDs
  |-- reconciles orphaned tasks on restart
```

### Container Execution (Podman)

Tasks run inside Podman containers by default when Podman is available. The container module (`container.py`) handles:

- Building `podman run` commands with appropriate volume mounts
- GPU passthrough (NVIDIA via `--device nvidia.com/gpu=all`, AMD/ROCm via device mounts)
- SELinux mount options (`:Z` on Linux)
- Lifecycle hooks: `setup.sh` and `teardown.sh` scripts run inside the container before/after the main command
- Container health checks at configurable intervals
- Graceful container stop with configurable timeout
- Cleanup of old/orphaned containers

For AMD/ROCm hosts, rerun host preparation after installing or changing GPU
drivers:

```bash
sudo /opt/sagent/venv/bin/python3 -m sagent.main setup --amd --install-rocm --yes
```

This configures render/video groups, ROCm tools, Podman GPU base images, and
`/etc/sage/sagent.env` for the systemd service.

### PID-Based Task Monitoring

The main daemon monitors running task runners via PID files stored in `PID_DIR`:

- On startup, sagent scans for existing PID files to discover tasks that survived a restart
- It checks whether each PID is still alive and reconciles with the server
- Stale PID files (process no longer running) trigger failure reporting
- This ensures no task is lost even if sagent itself restarts or upgrades

### Auto-Upgrade

During check-in, the server returns the latest sagent version. If it is newer than the running version:

1. Sagent initiates an upgrade by downloading the install script from the server
2. On Linux: uses `systemd-run` to run the upgrade in a transient unit
3. On macOS: spawns a background shell that waits for sagent to exit, then runs the installer
4. The upgrade replaces sagent files in-place and restarts the service
5. Running task runners are unaffected (they are independent processes)

### Service Discovery

Sagent discovers Sage Server using mDNS (Zeroconf):

- Browses for `_sage._tcp.local.` on the local network
- Falls back to `SAGE_SERVER_URL` environment variable if set
- The `ServiceDiscovery` class also handles discovering Sage Store

### State Management

`StateManager` persists task state to disk so that sagent can recover after crashes:

- Task metadata is saved as JSON files in the state directory
- `OutboxManager` queues status updates and log batches for reliable delivery (retries on network failure)

## Configuration

All settings live in `sagent/config.py` and are overridable via environment variables.

### Core Intervals

| Setting | Env Var | Default | Description |
|---------|---------|---------|-------------|
| `CHECKIN_INTERVAL` | `SAGENT_CHECKIN_INTERVAL` | `180` (3 min) | Seconds between server check-ins |
| `TASK_INTERVAL` | `SAGENT_TASK_INTERVAL` | `15` | Seconds between task poll cycles |
| `HEARTBEAT_INTERVAL` | `SAGENT_HEARTBEAT_INTERVAL` | `30` | Seconds between task heartbeats |

### Paths

| Setting | Default (Linux root) | Description |
|---------|---------------------|-------------|
| `BASE_DIR` | `/etc/sage` | Root data directory (macOS user-mode: `~/Library/Application Support/Sage`) |
| `LOG_DIR` | `<BASE_DIR>/logs` | Log files |
| `WORKER_ID_FILE` | `<BASE_DIR>/sagent_worker_id` | Persistent worker identity |
| `TASK_DIR` | `<BASE_DIR>/tasks` | Task work directories |
| `TASK_LOG_DIR` | `<BASE_DIR>/task_logs` | Task-specific log files |
| `PID_DIR` | `<BASE_DIR>/logs/state/pids` | PID files for running task runners |

### Server Discovery

| Env Var | Default | Description |
|---------|---------|-------------|
| `SAGE_SERVER_URL` | `None` (use mDNS) | Override mDNS discovery with explicit URL (e.g., `http://<server-ip>:54321`) |
| `SAGE_STORE_URL` | `None` (use mDNS) | Override Sage Store URL |

### Task Execution

| Setting | Env Var | Default | Description |
|---------|---------|---------|-------------|
| `TASK_TIMEOUT_MINUTES` | `SAGENT_TASK_TIMEOUT_MINUTES` | `1440` (24h) | Max task runtime before timeout |
| `MIN_DISK_PCT` | `SAGENT_MIN_DISK_PCT` | `5.0` | Minimum free disk % before rejecting tasks |
| `MAX_ARTIFACT_CACHE_GB` | `SAGENT_MAX_CACHE_GB` | `10.0` | LRU cache eviction threshold |
| `PRESERVE_FAILED_TASKS` | `SAGENT_PRESERVE_FAILED` | `false` | Keep work directory on task failure |
| `DEFAULT_TASK_PRIORITY` | `SAGENT_DEFAULT_PRIORITY` | `0` | Default priority for queued tasks |
| `STALE_TASK_THRESHOLD_HOURS` | `SAGENT_STALE_TASK_HOURS` | `24.0` | Hours before a task is considered stale |

### Container Settings

| Setting | Env Var | Default | Description |
|---------|---------|---------|-------------|
| `CONTAINER_STARTUP_TIMEOUT` | `SAGENT_CONTAINER_STARTUP_TIMEOUT` | `60` | Seconds to wait for container start |
| `CONTAINER_STOP_TIMEOUT` | `SAGENT_CONTAINER_STOP_TIMEOUT` | `30` | Seconds for graceful container shutdown |
| `CONTAINER_HEALTH_CHECK_INTERVAL` | `SAGENT_HEALTH_CHECK_INTERVAL` | `60` | Seconds between container health checks |

### Logging

| Setting | Env Var | Default | Description |
|---------|---------|---------|-------------|
| `LOG_RETENTION_DAYS` | `SAGENT_LOG_RETENTION_DAYS` | `7` | Days to keep rotated log files |
| `LOG_BATCH_SIZE` | `SAGENT_LOG_BATCH_SIZE` | `50` | Lines to batch before uploading to server |
| `LOG_BATCH_INTERVAL` | `SAGENT_LOG_BATCH_INTERVAL` | `10` | Seconds between log batch uploads |
| `SYSTEM_INFO_REFRESH_INTERVAL` | `SAGENT_SYSINFO_REFRESH` | `300` (5 min) | Seconds between full system info refresh |

### UTM (macOS Virtual Machines)

| Setting | Env Var | Default | Description |
|---------|---------|---------|-------------|
| `SAGE_UTM_TEMPLATE` | `SAGE_UTM_TEMPLATE` | `sage-macos-base` | UTM VM template name |
| `SAGE_UTM_USER` | `SAGE_UTM_USER` | `sage` | SSH user for UTM VMs |
| `SAGE_UTM_KEY` | `SAGE_UTM_KEY` | `~/.ssh/id_rsa` | SSH key for UTM VMs |

### Debug / Test Modes

| Env Var | Default | Description |
|---------|---------|-------------|
| `SAGENT_DEBUG` | `false` | Enable verbose debug logging |
| `SAGENT_DRY_RUN` | `false` | Simulate task execution without side effects |
| `SAGENT_TEST_MODE` | `false` | Use `/tmp/sagent_test` as base directory |
| `SAGENT_HEALTH_CHECK_TIMEOUT` | `10` | Seconds to wait for server health check |

## System Information Collected

Sagent gathers and reports the following to the server:

### Always Reported

- **worker_id** -- Deterministic UUID based on MAC address (persisted in `WORKER_ID_FILE`)
- **ip_address** -- Primary network IP
- **hostname** -- System hostname
- **ram_gb** -- Total system RAM in GB
- **storage_gb** -- Available storage on root partition in GB
- **cpu_cores** -- Number of physical CPU cores
- **sagent_version** -- Running sagent version (e.g., `1.0.32`)
- **labels** -- User-defined labels from `/etc/sage/CONFIG`
- **capabilities** -- Auto-detected: `podman`, `docker`, `macos_vms` (UTM)

### Conditional (GPU present)

- **vram_gb** / **available_vram_gb** -- Total / available GPU VRAM
- **gpu_class** -- GPU model name (e.g., "NVIDIA RTX 4090")
- **gpu_manufacturer** -- NVIDIA, AMD, or Intel
- **gpu_speed_mhz** -- GPU clock speed
- **memory_bandwidth_gbps** -- GPU memory bandwidth
- **cuda_version** -- CUDA toolkit version (NVIDIA only)
- **rocm_version** -- ROCm version (AMD only)
- **unified_memory** -- Boolean, detected for AMD APUs with shared VRAM+RAM pools
- **memory_pool_gb** -- Total shared memory pool size (if unified)

### Optional

- **cpu_speed_ghz** -- CPU clock speed

## Project Structure

```
sagent/
├── sagent/
│   ├── __init__.py            # Package init, exports __version__
│   ├── config.py              # All configuration constants (env var overrides)
│   ├── main.py                # Sagent daemon class, startup, check-in loop, auto-upgrade
│   ├── client.py              # HTTP client for Sage Server API
│   ├── system_info.py         # Hardware detection (CPU, RAM, GPU, CUDA, ROCm, labels)
│   ├── task_runner.py         # Independent subprocess for task lifecycle
│   ├── container.py           # Podman container management and GPU passthrough
│   ├── state_manager.py       # Persistent task state and outbox for reliable delivery
│   ├── service_discovery.py   # mDNS (Zeroconf) server/store discovery
│   ├── resource_monitor.py    # Memory/disk threshold monitoring
│   ├── cache_manager.py       # LRU artifact cache eviction
│   ├── metrics.py             # Metrics collection
│   ├── utm.py                 # UTM virtual machine management (macOS)
│   └── p2p.py                 # Peer-to-peer node communication
├── tests/                     # Test suite
├── Makefile                   # Install/upgrade/uninstall automation
├── sagent.service             # Systemd service unit file
├── requirements.txt           # Python dependencies
└── VERSION                    # Current version (e.g., 1.0.32)
```

## How It Works

### Startup Sequence

1. **Directory creation** -- Creates `BASE_DIR`, `LOG_DIR`, `TASK_DIR`, `TASK_LOG_DIR`, `PID_DIR`
2. **Logging setup** -- Initializes logging with daily rotation and 7-day retention
3. **Worker ID** -- Loads or generates a deterministic worker ID based on MAC address
4. **Service discovery** -- Discovers Sage Server via mDNS (or uses `SAGE_SERVER_URL`)
5. **Health check** -- Verifies Sage Server is reachable (retries with backoff)
6. **System info** -- Gathers full hardware inventory
7. **Registration** -- Posts to `POST /register` on the server
8. **PID reconciliation** -- Scans `PID_DIR` for running task runners from before restart
9. **Async event loop** -- Starts concurrent tasks for check-in, task polling, outbox processing, and subprocess monitoring

### Check-in Loop (every 3 minutes)

1. Gathers fresh system information (dynamic metrics only between full refreshes)
2. Sends check-in to Sage Server
3. Receives latest sagent version from server; triggers auto-upgrade if newer
4. Cleans up old log files

### Task Polling Loop (every 15 seconds)

1. Polls server for tasks assigned to this worker
2. Downloads task package from Sage Store
3. Spawns `task_runner.py` as an independent subprocess
4. Records PID file for monitoring

### Task Runner Lifecycle

1. Reads task config JSON (server URL, task ID, work directory, command, image, etc.)
2. Downloads and extracts task package from Sage Store
3. Injects `SAGE_OVERVIEW.md` into the work directory
4. Runs `setup.sh` lifecycle hook inside the container (if present)
5. Executes the main command inside a Podman container
6. Streams stdout/stderr to the server in batches
7. Runs `teardown.sh` lifecycle hook (if present)
8. Uploads artifacts to Sage Store
9. Reports final status (COMPLETED or FAILED) to the server
10. Cleans up work directory (unless `PRESERVE_FAILED_TASKS` is set and task failed)

## Upgrading

### Automatic Upgrade

Sagent auto-upgrades when the server reports a newer version during check-in. The upgrade:
- Downloads the install script from the server
- Runs it in a separate process (survives sagent shutdown)
- Running task runners are unaffected

### Manual Upgrade

```bash
sudo make upgrade
```

This will download the latest package from the server, back up the current installation, replace files, update dependencies, and restart the service.

**Rollback (if needed):**
```bash
sudo systemctl stop sagent
sudo rm -rf /opt/sagent/sagent
sudo mv /opt/sagent/sagent.backup.YYYYMMDD_HHMMSS /opt/sagent/sagent
sudo systemctl start sagent
```

## Logging

- **Location:** `/etc/sage/logs/sagent.log` (Linux root), `~/Library/Application Support/Sage/logs/sagent.log` (macOS user-mode)
- **Rotation:** Daily at midnight, format `sagent.log.YYYY-MM-DD`
- **Retention:** 7 days (configurable via `SAGENT_LOG_RETENTION_DAYS`)
- **Task logs:** Stored separately in `TASK_LOG_DIR`, streamed to server in batches

## Troubleshooting

### Service Won't Start

```bash
sudo systemctl status sagent
sudo journalctl -u sagent -n 50
ls -la /etc/sage/logs/
ls -la /opt/sagent/
```

### Can't Connect to Sage Server

```bash
# If using mDNS, ensure Zeroconf/Avahi is working
avahi-browse -rt _sage._tcp

# Or set the server URL explicitly
export SAGE_SERVER_URL=http://<server-ip>:54321

# Test connectivity
curl http://<server-ip>:54321/health
```

### GPU Not Detected

```bash
# NVIDIA
nvidia-smi
sudo /opt/sagent/venv/bin/pip install GPUtil

# AMD
rocm-smi

sudo systemctl restart sagent
```

### Orphaned Task Runners

```bash
# Check for running task runners
ls /etc/sage/logs/state/pids/
ps aux | grep task_runner

# Sagent will reconcile automatically on restart
sudo systemctl restart sagent
```

## Files and Directories

### Application Files
- `/opt/sagent/` -- Installation directory
- `/opt/sagent/sagent/` -- Python module
- `/opt/sagent/venv/` -- Python virtual environment
- `/opt/sagent/requirements.txt` -- Dependencies

### Data Files
- `/etc/sage/sagent_worker_id` -- Persistent worker ID
- `/etc/sage/CONFIG` -- Optional labels file
- `/etc/sage/tasks/` -- Task work directories
- `/etc/sage/task_logs/` -- Task-specific logs
- `/etc/sage/logs/sagent.log` -- Main sagent log
- `/etc/sage/logs/state/` -- Persisted task state and outbox
- `/etc/sage/logs/state/pids/` -- PID files for active task runners

### System Files
- `/etc/systemd/system/sagent.service` -- Systemd service file (Linux)

## Uninstallation

```bash
sudo make uninstall
```

Or manually:

```bash
sudo systemctl stop sagent
sudo systemctl disable sagent
sudo rm /etc/systemd/system/sagent.service
sudo systemctl daemon-reload
sudo rm -rf /opt/sagent

# Optional: remove data and logs
sudo rm -rf /etc/sage
```

## License

MIT
