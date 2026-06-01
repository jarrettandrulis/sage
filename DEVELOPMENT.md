# Development Guide

This file documents the repository layout, development commands, and common
implementation patterns for Sage contributors.

## Overview

Sage is a distributed compute network system consisting of:
- **Sage Server** - Central coordinator (REST API, port 54321)
- **Sage Store** - Artifact storage service (port 54322)
- **Sagent** - Lightweight agent running on compute nodes
- **Sage CLI** - Command-line interface for users
- **Sage API** - Auto-generated client/server code from YAML specs

## Development Commands

### Building and Testing

```bash
# Run all tests with the current coverage gate
make test

# Reconcile requirements across all components and run tests
make build

# Run quality checks (black, flake8, mypy, pytest)
./check.sh

# Run checks in release mode (stricter validation)
./check.sh --release
```

### Running Services

```bash
# Run Server + Store + Postgres with Podman Compose
make run-local-container

# Stop local services
make stop

# View logs
podman compose logs -f
```

### Sagent Package Management

```bash
# Build sagent package (auto-increment patch version)
make build-sagent

# Build sagent with specific version
make build-sagent VERSION=1.2.0

# Package is created in: sage_server/packages/sagent-v{VERSION}.tgz
# Symlink created: sage_server/packages/sagent-latest.tgz
```

### CLI and Packaging

```bash
# Install Sage CLI globally
make install-cli

# Package all components as .pyz files
make package
# Creates: dist/sage.pyz, dist/sage-server.pyz, dist/sage-store.pyz
```

## Architecture

### Component Structure

```
sage/
├── sage_server/          # Central coordinator (aiohttp REST API)
│   ├── sage_server/
│   │   ├── main.py              # Entry point and orchestration
│   │   ├── http_server.py       # REST API endpoints
│   │   ├── models.py            # Pydantic data models
│   │   ├── db/
│   │   │   ├── backend.py       # Database interface
│   │   │   └── postgres_backend.py  # PostgreSQL implementation
│   │   └── service_discovery.py # mDNS announcer
│   ├── alembic.ini             # Database migrations config
│   └── packages/               # Built sagent packages
├── sage_store/           # Artifact storage (aiohttp)
│   ├── sage_store/
│   │   ├── main.py             # Entry point
│   │   ├── http_server.py      # Upload/download endpoints
│   │   ├── storage.py          # Local filesystem storage
│   │   └── azure_storage.py    # Azure Blob backup
│   └── Dockerfile
├── sagent/               # Lightweight compute node agent
│   ├── sagent/
│   │   ├── main.py             # Daemon process
│   │   ├── system_info.py      # Hardware detection
│   │   ├── task_runner.py      # Task execution engine
│   │   └── deployment_manager.py # Local service deployment
│   ├── Makefile               # Installation automation
│   └── sagent.service         # Systemd service
├── sage_cli/             # Command-line interface (Click)
│   └── sage_cli/
│       ├── main.py            # CLI commands
│       ├── discovery.py       # mDNS service discovery
│       └── ui.py              # Terminal formatting helpers
├── sage_api/             # Auto-generated API clients
│   ├── specs/                 # YAML resource specifications
│   │   ├── node.yaml
│   │   ├── task.yaml
│   │   ├── artifact.yaml
│   │   └── log.yaml
│   ├── generator.py           # Client code generator
│   └── generated_clients.py   # Auto-generated (do not edit)
└── sage_packager/        # .pyz packaging tool
    └── sage_packager/
        └── main.py
```

### API Client Generation

The `sage_api/` module uses a YAML-driven approach to define REST API resources. Client code is auto-generated from specs.

**Workflow:**
1. Define/modify resource specs in `sage_api/specs/*.yaml`
2. Run `python -m sage_api.generator` to regenerate `generated_clients.py`
3. Import clients in application code: `from sage_api.generated_clients import NodeClient, TaskClient`

**Key files:**
- `sage_api/specs/*.yaml` - Resource specifications (inputs, outputs, paths)
- `sage_api/loader.py` - YAML spec loader
- `sage_api/generator.py` - Code generator (sync and async clients)
- `sage_api/generated_clients.py` - Generated code (do not manually edit)

When adding/modifying API endpoints:
1. Update the corresponding YAML spec file
2. Regenerate clients
3. Update `sage_server/sage_server/http_server.py` to handle the new endpoint
4. Update `API_DOCUMENTATION.md` by running the doc generator

### Database and Migrations

**Database:** PostgreSQL. Set `DATABASE_URL` in the environment or pass `--database-url`. No default is shipped — generate a random password with `openssl rand -hex 24`.

**Migrations:** Alembic is configured in `sage_server/alembic.ini`

```bash
cd sage_server

# Create a new migration
alembic revision -m "description"

# Apply migrations
alembic upgrade head

# Downgrade
alembic downgrade -1
```

**Key tables:**
- `hosts` - Registered compute nodes (worker_id, specs, last_checkin, is_active)
- `tasks` - Compute tasks (task_id, status, project_name, command, dependencies)
- `jobs` - Job groupings (job_id, project_name, created_at)
- `logs` - Task execution logs (task_id, log_line, timestamp)
- `artifacts` - Artifact metadata (path, size, created_at)

### Workflow DAG System

Sage supports task dependencies via `depends_on` declarations. The server automatically:
1. Creates tasks in `WAITING` status if they have dependencies
2. Monitors task completion and unblocks dependent tasks
3. Cancels downstream tasks if upstream tasks fail

Tasks move through states: `CREATED` → `WAITING` → `STARTED` → `COMPLETED`/`FAILED`

See `WORKFLOWS.md` for detailed workflow examples.

### Service Discovery

**mDNS:** Sage Server advertises itself as `_sage._tcp.local.` on port 54321

Sagent nodes and CLI tools use Zeroconf to discover the server automatically on the local network.

**Manual override:** Set `SAGE_SERVER_URL` environment variable to skip discovery.

### Real-time Communication

WebSocket endpoint: `ws://localhost:54321/ws` — used by sagent for control
signals.

## Testing Strategy

```bash
# Component-level tests
cd sage_server && pytest tests/
cd sage_store && pytest tests/
cd sagent && pytest tests/

# Full test suite with coverage
make test

# Raise the gate locally when working on coverage
make test COVERAGE_FAIL_UNDER=75

# Integration tests (requires Docker/Podman)
docker-compose -f docker-compose.integration.yml up --abort-on-container-exit
```

## Code Quality Tools

**Configuration files:**
- `.flake8` - Linting rules
- `.mypy.ini` - Type checking configuration
- `pyproject.toml` - Black formatting (if present)

**Running checks:**
```bash
./check.sh              # Run all checks
./check.sh --release    # Strict mode for releases
```

## Environment Variables

- `DATABASE_URL` - PostgreSQL connection string
- `SAGE_SERVER_URL` - Override mDNS discovery
- `ADVERTISE_IP` - IP address for mDNS announcements
- `DATA_HOME` - Data directory (default: `~/Library/Application Support/Sage` on macOS, `~/.local/share/Sage` on Linux)

## Important Patterns

### Adding a New API Endpoint

1. Define the endpoint in the appropriate YAML spec (`sage_api/specs/*.yaml`)
2. Regenerate clients: `python -m sage_api.generator`
3. Implement handler in `sage_server/sage_server/http_server.py`
4. Add database methods in `sage_server/sage_server/db/postgres_backend.py` if needed
5. Add tests in `sage_server/tests/`
6. Update `API_DOCUMENTATION.md`

### Adding a New Component

Each installable Python component should have:
- `setup.py` - Package definition
- `requirements.txt` - Dependencies
- `tests/` - Test suite
- `Makefile` - Local dev tasks (optional)
- `Dockerfile` - Container build (for services)

Add the component to:
- Root `Makefile` in the `test` target
- `scripts/reconcile_requirements.py` for dependency management
- `check.sh` component list

### Database Schema Changes

1. Create Alembic migration: `cd sage_server && alembic revision -m "description"`
2. Edit the generated migration file in `sage_server/alembic/versions/`
3. Apply: `alembic upgrade head`
4. Update `models.py` Pydantic models to match
5. Update database backend queries in `postgres_backend.py`
6. Test migration both up and down

## Common Gotchas

- **Generated code:** Never manually edit `sage_api/generated_clients.py` - always regenerate from specs
- **PYTHONPATH:** When running components directly from the repo, use the repo
  root plus the component package, for example `PYTHONPATH=.:sage_server`.
- **Port conflicts:** Sage Server (54321) and Sage Store (54322) must be available
- **Database:** PostgreSQL must be running and accessible before starting Sage Server
- **mDNS on containers:** When running in Podman/Docker, mDNS announcer runs on the host side (see `scripts/announce_mdns.py`)
