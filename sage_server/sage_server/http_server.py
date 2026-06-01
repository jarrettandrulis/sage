"""
HTTP server for handling Sagent registration and check-in messages.
"""

import asyncio
import io
import json
import logging
import os
import re
import socket
import tarfile
import uuid
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, Dict, List, Optional, cast

from aiohttp import web

if TYPE_CHECKING:
    from .db.backend import DatabaseBackend

from sage_api.auth import (
    build_auth_middleware,
    handle_ca_pem,
    handle_signing_pubkey,
    log_boot_posture,
    sign_bytes,
)

from .models import Response

logger = logging.getLogger(__name__)


@web.middleware
async def validate_api_request(request: web.Request, handler):
    """
    Middleware to validate incoming requests against sage_api specs.
    """
    specs = request.app.get("specs", {})
    try:
        matched_route = None
        for resource_name, spec in specs.items():
            if not request.path.startswith(spec.base_path):
                continue

            for method_name, config in spec.methods.items():
                spec_path = config["path"]
                full_spec_path = f"{spec.base_path}{spec_path}"
                is_match = False
                if "{" in spec_path:
                    prefix = full_spec_path.split("{")[0]
                    is_match = request.path.startswith(prefix)
                else:
                    is_match = request.path == full_spec_path

                if is_match and request.method == config["http_method"]:
                    matched_route = (resource_name, method_name, config)
                    break

            if matched_route:
                break

        if matched_route:
            resource_name, _, config = matched_route

            # Additional Security: Task-level access control for project state
            if resource_name == "state":
                task_id = request.headers.get("X-Sage-Task-ID")
                if not task_id:
                    logger.warning(
                        f"Access denied for {request.path}: Missing X-Sage-Task-ID"
                    )
                    return web.json_response(
                        {"error": "Unauthorized: Missing X-Sage-Task-ID"}, status=401
                    )

                db = request.app["database"]
                task = await db.get_task(task_id)
                # Note: we use request.path parts to get project_name if match_info isn't ready
                # Path format: /state/{project_name}/{key}
                path_parts = request.path.strip("/").split("/")
                project_name = None
                if len(path_parts) >= 2:
                    project_name = path_parts[1]

                if not task or (
                    project_name and task.get("project_name") != project_name
                ):
                    logger.warning(
                        f"Access denied for task {task_id} to project {project_name}"
                    )
                    return web.json_response(
                        {"error": "Forbidden: Task does not belong to project"},
                        status=403,
                    )

            required = config.get("inputs", {}).get("required", [])
            if required:
                payload: Dict[str, Any] = {}
                if (
                    request.can_read_body
                    and request.content_type
                    and request.content_type.startswith("application/json")
                ):
                    try:
                        parsed = await request.json()
                        if isinstance(parsed, dict):
                            payload.update(parsed)
                    except Exception:
                        pass

                combined = dict(request.match_info)
                combined.update(request.query)
                combined.update(payload)
                missing = [
                    field for field in required if combined.get(field) in (None, "")
                ]
                if missing:
                    logger.warning(
                        f"Validation failed for {request.path}: Missing {missing}"
                    )
                    return web.json_response(
                        {
                            "error": f"Validation failed. Missing required fields: {', '.join(missing)}"
                        },
                        status=400,
                    )
    except Exception as e:
        logger.error(f"Unexpected error in validation middleware: {e}")

    return await handler(request)


class HTTPServer:
    """
    Aiohttp-based HTTP server that handles requests from Sagent nodes.
    Supports REST endpoints: GET /health, POST /register
    """

    DEFAULT_PORT = 54321

    def __init__(
        self,
        database: "DatabaseBackend",
        port: int = DEFAULT_PORT,
        heartbeat_buffer: Optional[Any] = None,
    ):
        """
        Initialize HTTP server.

        Args:
            database: DatabaseBackend instance for storing host information
            port: HTTP port to listen on
            heartbeat_buffer: HeartbeatBuffer for batching pure heartbeats.
                Optional — when None, heartbeats go straight to the DB.
        """
        self.database = database
        self.port = port
        self.heartbeat_buffer = heartbeat_buffer
        log_boot_posture("sage-server")
        # auth middleware first so unauthorized requests never reach handlers
        self.app = web.Application(
            middlewares=[build_auth_middleware(), validate_api_request]
        )
        self.app["database"] = database
        self.message_hubs: Dict[tuple, List[asyncio.Queue]] = {}

        # Load specs into app state
        import sys
        from pathlib import Path

        possible_roots = [
            Path(__file__).parent.parent.parent,
            Path(__file__).parent.parent,
            Path.cwd(),
        ]

        for root in possible_roots:
            if (root / "sage_api").is_dir() and str(root) not in sys.path:
                sys.path.insert(0, str(root))

        try:
            from sage_api.loader import load_specs

            self.app["specs"] = load_specs()
            logger.debug("Successfully loaded API specs")
        except ImportError:
            logger.error("Failed to load API specs from any possible location")
            self.app["specs"] = {}

        self.runner = None
        self.site = None

        # Routes
        self.app.router.add_get("/health", self.handle_health)
        # TLS bootstrap — serves the cluster CA so new clients can pin it.
        # 404s when SAGE_TLS_CA_PATH is unset (plain-HTTP deploys).
        self.app.router.add_get("/ca.pem", handle_ca_pem)
        # Package-signing public key, for sagent's `upgrade` TOFU pin.
        # 404 when SAGE_SIGNING_KEY is unset.
        self.app.router.add_get("/signing-pubkey", handle_signing_pubkey)
        self.app.router.add_get("/hosts", self.handle_get_hosts)
        self.app.router.add_post(
            "/hosts/{worker_id}/labels", self.handle_update_host_labels
        )
        self.app.router.add_delete("/hosts/{worker_id}", self.handle_delete_host)
        self.app.router.add_post("/hosts/{worker_id}/reboot", self.handle_reboot_host)
        self.app.router.add_post("/hosts/{worker_id}/cordon", self.handle_cordon_host)
        self.app.router.add_post(
            "/hosts/{worker_id}/uncordon", self.handle_uncordon_host
        )
        self.app.router.add_get("/tasks", self.handle_get_tasks)
        self.app.router.add_post("/register", self.handle_register)

        # New sage_api routes
        self.app.router.add_post("/node/register", self.handle_register)
        self.app.router.add_get("/node/metrics", self.handle_metrics)
        self.app.router.add_get("/node/hosts", self.handle_get_hosts)
        self.app.router.add_get("/node/topology", self.handle_get_node_topology)
        self.app.router.add_get(
            "/node/{worker_id}/metrics/history", self.handle_get_metrics_history
        )
        self.app.router.add_delete("/node/{worker_id}", self.handle_delete_host)
        self.app.router.add_post("/node/{worker_id}/cordon", self.handle_cordon_host)
        self.app.router.add_post(
            "/node/{worker_id}/uncordon", self.handle_uncordon_host
        )

        self.app.router.add_get("/task/next", self.handle_get_next_task)
        self.app.router.add_post(
            "/task/{task_id}/status", self.handle_update_task_status
        )
        self.app.router.add_post(
            "/task/{task_id}/progress", self.handle_update_task_status
        )

        # Server-side sidecar endpoints — callable directly from inside task containers.
        # Containers reach these via SAGE_SERVER_URL (guaranteed outbound connectivity).
        # This avoids the host-network / subprocess sidecar approach entirely.
        self.app.router.add_post(
            "/task/{task_id}/sidecar/progress", self.handle_sidecar_progress
        )
        self.app.router.add_post("/task/{task_id}/sidecar/log", self.handle_sidecar_log)
        self.app.router.add_post(
            "/task/{task_id}/sidecar/status", self.handle_sidecar_status
        )
        self.app.router.add_post("/task/submit", self.handle_submit_job)
        self.app.router.add_get("/task/tasks", self.handle_get_tasks)
        self.app.router.add_get("/task/topology", self.handle_get_task_topology)
        self.app.router.add_get(
            "/task/jobs/{project_name}/metadata", self.handle_get_job_metadata
        )
        self.app.router.add_post(
            "/task/jobs/{project_name}/metadata", self.handle_update_job_metadata
        )

        # Task metrics routes
        self.app.router.add_post(
            "/task/{task_id}/metrics", self.handle_post_task_metrics
        )
        self.app.router.add_get("/task/{task_id}/metrics", self.handle_get_task_metrics)
        self.app.router.add_get(
            "/task/jobs/{project_name}/resource-profile",
            self.handle_get_resource_profile,
        )

        # State routes
        self.app.router.add_post("/state/{project_name}/{key}", self.handle_set_state)
        self.app.router.add_get("/state/{project_name}/{key}", self.handle_get_state)
        self.app.router.add_get("/state/{project_name}", self.handle_list_state)

        # Swarm routes
        self.app.router.add_post("/swarm/announce", self.handle_swarm_announce)
        self.app.router.add_post("/swarm/bitfield", self.handle_swarm_bitfield)
        self.app.router.add_get("/swarm/{artifact_id}/peers", self.handle_swarm_peers)

        # Message routes
        self.app.router.add_post(
            "/message/{project_name}/{channel}", self.handle_publish
        )
        self.app.router.add_get(
            "/message/{project_name}/{channel}", self.handle_subscribe
        )

        self.app.router.add_get("/get-sagent", self.handle_get_sagent)
        self.app.router.add_get("/get-sagent.sig", self.handle_get_sagent_sig)
        self.app.router.add_get("/get-sagent/pyz", self.handle_get_sagent_pyz)
        self.app.router.add_get("/get-sagent/{version}", self.handle_get_sagent_version)
        self.app.router.add_post("/upload-sagent", self.handle_upload_sagent)
        self.app.router.add_get("/install-cli", self.handle_install_cli)
        self.app.router.add_get("/get-cli", self.handle_get_cli)
        self.app.router.add_post("/upload-cli", self.handle_upload_cli)
        self.app.router.add_get("/install", self.handle_install_script)

        # Task management routes
        self.app.router.add_get("/tasks/next", self.handle_get_next_task)
        self.app.router.add_post(
            "/tasks/{task_id}/status", self.handle_update_task_status
        )
        self.app.router.add_post("/tasks/{task_id}/cancel", self.handle_cancel_task)
        self.app.router.add_post(
            "/projects/{project_name}/cancel", self.handle_cancel_project_tasks
        )
        self.app.router.add_get("/tasks/status", self.handle_get_task_status)
        self.app.router.add_get(
            "/tasks/{task_id}/children", self.handle_get_child_tasks
        )
        self.app.router.add_post("/submit", self.handle_submit_job)

        # Observability
        self.app.router.add_get("/metrics", self.handle_metrics)

        # Job metadata and upload
        self.app.router.add_get(
            "/jobs/{project_name}/metadata", self.handle_get_job_metadata
        )
        self.app.router.add_post(
            "/jobs/{project_name}/metadata", self.handle_update_job_metadata
        )
        self.app.router.add_post("/jobs/upload", self.handle_upload_job)

        # Secrets management
        self.app.router.add_post("/secrets/set", self.handle_set_secret)
        self.app.router.add_get("/secrets/{project_name}", self.handle_get_secrets)
        self.app.router.add_delete(
            "/secrets/{project_name}/{key}", self.handle_delete_secret
        )

        # Schedule management routes
        self.app.router.add_post("/schedules", self.handle_create_schedule)
        self.app.router.add_get("/schedules", self.handle_list_schedules)
        self.app.router.add_get("/schedules/{schedule_id}", self.handle_get_schedule)
        self.app.router.add_put("/schedules/{schedule_id}", self.handle_update_schedule)
        self.app.router.add_delete(
            "/schedules/{schedule_id}", self.handle_delete_schedule
        )
        self.app.router.add_post(
            "/schedules/{schedule_id}/trigger", self.handle_trigger_schedule
        )

        # Serve job packages
        project_root = Path(__file__).parent.parent.parent
        self.jobs_dir = project_root / "jobs"
        if not self.jobs_dir.exists():
            self.jobs_dir.mkdir(parents=True, exist_ok=True)
        self.app.router.add_static("/jobs", self.jobs_dir)

    def _get_latest_sagent_version(self) -> Optional[str]:
        """
        Get the latest sagent version from packages directory.
        Favors the 'sagent-latest.tgz' symlink if it exists.

        Returns:
            Latest version string or None if not found
        """
        try:
            # Get project root and packages directory
            base_dir = Path(__file__).parent.parent
            packages_dir = base_dir / "packages"

            if not packages_dir.exists():
                packages_dir = base_dir.parent / "sage_server" / "packages"

            if not packages_dir.exists():
                return None

            # 1. Check for 'sagent-latest.tgz' symlink first
            latest_link = packages_dir / "sagent-latest.tgz"
            if latest_link.exists() and latest_link.is_symlink():
                target = latest_link.resolve().name
                match = re.search(r"sagent-v([\d.]+)\.tgz", target)
                if match:
                    return match.group(1)

            # 2. Fallback to finding the highest version number
            versions = []
            for package_file in packages_dir.glob("sagent-v*.tgz"):
                match = re.search(r"sagent-v([\d.]+)\.tgz", package_file.name)
                if match:
                    versions.append(match.group(1))

            if not versions:
                return None

            # Return the latest version
            latest = sorted(versions, key=lambda v: [int(x) for x in v.split(".")])[-1]
            return latest

        except Exception as e:
            logger.error(f"Error getting latest sagent version: {e}")
            return None

    async def handle_get_sagent_pyz(self, request: web.Request) -> web.StreamResponse:
        """Serve the sagent.pyz single-file executable."""
        try:
            # Look in packages directory
            base_dir = Path(__file__).parent.parent
            packages_dir = base_dir / "packages"
            if not packages_dir.exists():
                packages_dir = base_dir.parent / "sage_server" / "packages"

            pyz_path = packages_dir / "sagent.pyz"

            if not pyz_path.exists():
                # Fallback to root sagent dir if in native dev
                repo_root = Path(__file__).parent.parent.parent
                pyz_path = repo_root / "dist" / "sagent.pyz"

            if pyz_path.exists():
                return web.FileResponse(pyz_path)

            return web.Response(status=404, text="sagent.pyz not found")
        except Exception as e:
            logger.error(f"Error serving sagent.pyz: {e}")
            return web.Response(status=500, text=str(e))

    async def handle_install_script(self, request: web.Request) -> web.Response:
        """
        Handle GET /install - serve a shell script for quick installation.
        """
        client_ip = request.remote
        logger.info(f"Install script requested by {client_ip}")

        # Determine server address for script
        adv_ip = os.environ.get("ADVERTISE_IP")
        host_header = request.headers.get("Host")

        if adv_ip:
            server_host = f"{adv_ip}:{self.port}"
            host_ip = adv_ip
        elif host_header:
            server_host = host_header
            host_ip = host_header.split(":")[0]
        else:
            # Absolute fallback to local address or common dev address
            try:
                # Try to get LAN IP
                s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                s.connect(("8.8.8.8", 80))
                local_ip = s.getsockname()[0]
                s.close()
                host_ip = local_ip
            except Exception:
                host_ip = "localhost"
            server_host = f"{host_ip}:{self.port}"

        # Create install script
        install_script = f"""#!/bin/bash
# Sage Sagent Install Script
# Auto-generated by Sage Server

set -e

# Configuration. SAGE_SERVER_URL/SAGE_STORE_URL let operators override the
# advertised address when mDNS, NAT, or a reverse proxy is involved.
SAGE_SERVER="${{SAGE_SERVER_URL:-http://{server_host}}}"
SAGE_STORE="${{SAGE_STORE_URL:-http://{host_ip}:54322}}"
OS_TYPE=$(uname -s)

if [ "$OS_TYPE" == "Darwin" ]; then
    INSTALL_DIR="${{HOME}}/.sage"
    echo "Detected macOS installation..."
else
    INSTALL_DIR="/opt/sagent"
    echo "Detected Linux installation (using /opt/sagent)..."
fi

SAGENT_DIR="${{INSTALL_DIR}}"

echo "=== Sage Sagent Installer ==="
echo "Server: $SAGE_SERVER"
echo "Store:  $SAGE_STORE"
echo "Install location: $SAGENT_DIR"
echo ""

# Create directories
if [ "$OS_TYPE" == "Darwin" ]; then
    mkdir -p "$SAGENT_DIR"
    # Ensure current user owns it (in case it was previously sudo-created)
    if [ -d "$SAGENT_DIR" ]; then
        sudo chown "$USER" "$SAGENT_DIR" || true
    fi
    cd "$SAGENT_DIR"
else
    sudo mkdir -p "$SAGENT_DIR"
    sudo chown "$USER" "$SAGENT_DIR"
    cd "$SAGENT_DIR"
fi

# Fetch the install package. Linux installations need the Makefile and service
# template, so use the tarball there. macOS can use the single-file pyz.
if [ "$OS_TYPE" == "Darwin" ]; then
    echo "Checking for sagent.pyz..."
    if curl -sfL "${{SAGE_SERVER}}/get-sagent/pyz" -o sagent.pyz.tmp; then
        echo "Using sagent.pyz binary..."
        mv sagent.pyz.tmp sagent.pyz
        chmod +x sagent.pyz
    else
        echo "sagent.pyz unavailable; falling back to tarball."
    fi
fi

if [ "$OS_TYPE" != "Darwin" ] || [ ! -f "sagent.pyz" ]; then
    echo "Downloading sagent tarball..."
    if ! curl -sfL "${{SAGE_SERVER}}/get-sagent" -o sagent.tar.gz; then
        echo "Error: Failed to download sagent package from ${{SAGE_SERVER}}/get-sagent"
        exit 1
    fi

    # Extract
    echo "Extracting..."
    tar -xzf sagent.tar.gz
    rm sagent.tar.gz

    # Use the inner directory if the tarball was wrapped
    if [ -d "sagent" ] && [ ! -f "Makefile" ]; then
        mv sagent/* .
        rmdir sagent
    fi

    # Setup Python Virtual Environment
    echo "Setting up Python virtual environment..."
    python3 -m venv venv
    ./venv/bin/pip install --upgrade pip
    ./venv/bin/pip install -r requirements.txt
fi

# Platform specific installation
if [ "$OS_TYPE" == "Darwin" ]; then
    # macOS Specific
    echo "Performing macOS specific setup..."

    # Check for UTM
    if [ ! -d "/Applications/UTM.app" ] && ! command -v utmctl &> /dev/null; then
        echo "Warning: UTM not found. UTM is required for macOS virtualization tasks."
        echo "Please install it from https://getutm.app/"
    fi

    # Run macOS service installer script
    if [ -f "sagent.pyz" ]; then
        # If we have the .pyz, we can use it to install the service
        # (Assuming sagent.pyz supports 'scripts install-mac')
        ./sagent.pyz scripts install-mac \\
            --server-url "$SAGE_SERVER" \\
            --store-url "$SAGE_STORE" \\
            --install-dir "$SAGENT_DIR"
    elif [ -f "scripts/install_sagent_mac.py" ]; then
        ./venv/bin/python3 scripts/install_sagent_mac.py \\
            --server-url "$SAGE_SERVER" \\
            --store-url "$SAGE_STORE" \\
            --install-dir "$SAGENT_DIR"
    else
        echo "Error: installation script not found in package."
        exit 1
    fi
else
    # Linux Specific
    echo "Performing Linux specific setup..."
    if ! command -v make >/dev/null 2>&1; then
        echo "Installing make..."
        sudo apt-get update -qq && sudo apt-get install -y make
    fi
    if systemctl is-active sagent >/dev/null 2>&1 || [ -f /etc/systemd/system/sagent.service ]; then
        echo "Existing installation detected — running upgrade..."
        sudo make upgrade SAGE_SERVER_URL="$SAGE_SERVER" SAGE_STORE_URL="$SAGE_STORE"
    else
        sudo make install SAGE_SERVER_URL="$SAGE_SERVER" SAGE_STORE_URL="$SAGE_STORE"
    fi
fi

echo ""
echo "=== Installation Complete ==="
if [ "$OS_TYPE" == "Darwin" ]; then
    echo "Sagent is running as a LaunchAgent."
    echo "Check logs: tail -f ~/Library/Application\\\\ Support/Sage/logs/sagent.launchd.stdout.log"
else
    echo "Sagent is running as a systemd service."
    echo "Check status: systemctl status sagent"
fi
echo ""
"""

        return web.Response(
            text=install_script,
            content_type="text/x-shellscript",
            headers={"Content-Disposition": 'attachment; filename="install.sh"'},
        )

    async def handle_health(self, request: web.Request) -> web.Response:
        """
        Handle GET /health - health check endpoint with statistics.
        """
        try:
            all_hosts = await self.database.get_all_hosts()
            active_hosts = [h for h in all_hosts if h.get("is_active")]

            all_tasks = await self.database.get_all_tasks(limit=1000)
            task_counts = {
                "pending": len([t for t in all_tasks if t.get("status") == "CREATED"]),
                "running": len(
                    [t for t in all_tasks if t.get("status") in ("STARTED", "RUNNING")]
                ),
                "completed": len(
                    [t for t in all_tasks if t.get("status") == "COMPLETED"]
                ),
                "failed": len([t for t in all_tasks if t.get("status") == "FAILED"]),
            }

            db_connected = await self.database.is_connected()

            return web.json_response(
                {
                    "status": "ok",
                    "message": "HEALTHY",
                    "active_nodes": len(active_hosts),
                    "total_nodes": len(all_hosts),
                    "tasks": task_counts,
                    "db_connected": db_connected,
                },
                status=200,
            )
        except Exception as e:
            logger.error(f"Health check error: {e}")
            return web.json_response(
                {"status": "degraded", "message": str(e), "db_connected": False},
                status=200,
            )

    def _serialize_datetime_dict(self, d: dict) -> dict:
        """Helper to convert datetime objects to ISO strings for JSON."""
        return {
            k: v.isoformat() if hasattr(v, "isoformat") else v for k, v in d.items()
        }

    async def handle_get_hosts(self, request: web.Request) -> web.Response:
        """List all registered hosts."""
        try:
            hosts = await self.database.get_all_hosts()
            serializable_hosts = [self._serialize_datetime_dict(h) for h in hosts]
            return web.json_response({"status": "ok", "data": serializable_hosts})
        except Exception as e:
            logger.error(f"Error in handle_get_hosts: {e}")
            return web.json_response({"status": "error", "message": str(e)}, status=500)

    async def handle_get_tasks(self, request: web.Request) -> web.Response:
        """List all tasks, optionally filtered by project name or assigned node."""
        try:
            project_name = request.query.get("project_name")
            assigned_node_id = request.query.get("assigned_node_id")
            limit_str = request.query.get("limit", "50")
            try:
                limit = int(limit_str)
            except ValueError:
                limit = 50

            tasks = await self.database.get_all_tasks(
                project_name=project_name,
                assigned_node_id=assigned_node_id,
                limit=limit,
            )
            serializable_tasks = [self._serialize_datetime_dict(t) for t in tasks]

            return web.json_response({"status": "ok", "data": serializable_tasks})
        except Exception as e:
            logger.error(f"Error in handle_get_tasks: {e}")
            return web.json_response({"status": "error", "message": str(e)}, status=500)

    async def handle_register(self, request: web.Request) -> web.Response:
        """
        Handle POST /register - register or update a host.
        """
        addr = request.remote
        from .models import HostInfo

        try:
            data = await request.json()
            host_info = HostInfo.model_validate(data)
            data = host_info.model_dump()
        except Exception as e:
            logger.error(f"Invalid registration data from {addr}: {e}")
            response = Response(status="error", message=f"Invalid data: {str(e)}")
            return web.json_response(response.model_dump(), status=400)

        success = await self.database.upsert_host(data)

        if success:
            logger.info(f"Registered/updated host {data['worker_id']} from {addr}")
            latest_version = self._get_latest_sagent_version()
            signals = await self.database.get_worker_signals(data["worker_id"])

            # Build response with latest_sagent_version at the top level
            # so the agent can find it without digging into data.
            resp: Dict[str, Any] = {
                "status": "ok",
                "message": "registered",
            }
            if latest_version:
                resp["latest_sagent_version"] = latest_version
            if signals:
                resp["signals"] = signals

            return web.json_response(resp, status=200)
        else:
            logger.error(f"Failed to register host from {addr}")
            response = Response(status="error", message="Failed to register host")
            return web.json_response(response.model_dump(), status=500)

    def _create_sagent_package(self, sagent_dir: Path, files_to_include: list) -> bytes:
        """Create Sagent tarball."""
        tar_buffer = io.BytesIO()
        with tarfile.open(fileobj=tar_buffer, mode="w:gz") as tar:
            for source_path, archive_name in files_to_include:
                tar.add(source_path, arcname=archive_name)
        tar_buffer.seek(0)
        return tar_buffer.read()

    async def handle_get_sagent_sig(self, request: web.Request) -> web.Response:
        """GET /get-sagent.sig — Ed25519 signature for the latest tarball.

        404s when the server isn't configured to sign ($SAGE_SIGNING_KEY
        unset) or the on-disk .sig is missing. Agents call this alongside
        /get-sagent in their upgrade pre-flight.
        """
        latest_version = self._get_latest_sagent_version()
        if not latest_version:
            return web.Response(status=404, text="No sagent package available")
        base_dir = Path(__file__).parent.parent
        packages_dir = base_dir / "packages"
        if not packages_dir.exists():
            packages_dir = base_dir.parent / "sage_server" / "packages"
        sig_path = packages_dir / f"sagent-v{latest_version}.tgz.sig"
        if not sig_path.exists():
            return web.Response(status=404, text="Signature not available")
        try:
            return web.Response(
                body=await asyncio.to_thread(sig_path.read_bytes),
                content_type="application/octet-stream",
            )
        except OSError as e:
            return web.Response(status=500, text=f"Could not read signature: {e}")

    async def handle_get_sagent(self, request: web.Request) -> web.Response:
        """
        Handle GET /get-sagent - serve Sagent installation package.
        """
        try:
            latest_version = self._get_latest_sagent_version()

            if latest_version:
                base_dir = Path(__file__).parent.parent
                packages_dir = base_dir / "packages"
                if not packages_dir.exists():
                    packages_dir = base_dir.parent / "sage_server" / "packages"

                package_path = packages_dir / f"sagent-v{latest_version}.tgz"

                if package_path.exists():
                    package_bytes = await asyncio.to_thread(package_path.read_bytes)
                    return web.Response(
                        body=package_bytes,
                        content_type="application/gzip",
                        headers={
                            "Content-Disposition": f'attachment; filename="sagent-v{latest_version}.tgz"'
                        },
                    )

            # Fallback dynamic creation
            current_file = Path(__file__).resolve()
            repo_root = current_file.parent.parent.parent
            sagent_dir = repo_root / "sagent"

            if not sagent_dir.exists():
                return web.json_response(
                    {"status": "error", "message": "Sagent source not found"},
                    status=404,
                )

            files_to_include = []
            for item in sagent_dir.rglob("*"):
                if item.is_file() and "__pycache__" not in str(item):
                    archive_path = item.relative_to(sagent_dir)
                    files_to_include.append((str(item), str(archive_path)))

            # Include sage_sidecar package so nodes can install it into their venv
            sidecar_dir = repo_root / "sage_sidecar"
            if sidecar_dir.exists():
                for item in sidecar_dir.rglob("*"):
                    if item.is_file() and "__pycache__" not in str(item):
                        archive_path = Path("sage_sidecar") / item.relative_to(
                            sidecar_dir
                        )
                        files_to_include.append((str(item), str(archive_path)))

            package_bytes = await asyncio.to_thread(
                self._create_sagent_package, sagent_dir, files_to_include
            )
            return web.Response(
                body=package_bytes,
                content_type="application/gzip",
                headers={"Content-Disposition": 'attachment; filename="sagent.tar.gz"'},
            )

        except Exception as e:
            logger.error(f"Error serving sagent package: {e}")
            return web.json_response({"status": "error", "message": str(e)}, status=500)

    async def handle_get_sagent_version(self, request: web.Request) -> web.Response:
        """Handle GET /get-sagent/{version}."""
        try:
            version = request.match_info.get("version", "").lstrip("v")
            base_dir = Path(__file__).parent.parent
            packages_dir = base_dir / "packages"
            if not packages_dir.exists():
                packages_dir = base_dir.parent / "sage_server" / "packages"

            package_path = packages_dir / f"sagent-v{version}.tgz"

            if not package_path.exists():
                return web.json_response(
                    {"status": "error", "message": f"Version {version} not found"},
                    status=404,
                )

            package_bytes = await asyncio.to_thread(package_path.read_bytes)
            return web.Response(
                body=package_bytes,
                content_type="application/gzip",
                headers={
                    "Content-Disposition": f'attachment; filename="sagent-v{version}.tgz"'
                },
            )
        except Exception as e:
            logger.error(f"Error serving sagent version: {e}")
            return web.json_response({"status": "error", "message": str(e)}, status=500)

    async def handle_upload_sagent(self, request: web.Request) -> web.Response:
        """
        POST /upload-sagent
        Upload a new sagent package. Accepts multipart/form-data with a 'file' field.
        Automatically creates the 'latest' symlink.
        """
        try:
            reader = await request.multipart()
            file_part = None

            while True:
                part = await reader.next()
                if part is None:
                    break
                if part.name == "file":  # type: ignore[union-attr]
                    file_part = part
                    break

            if not file_part or not file_part.filename:  # type: ignore[union-attr]
                return web.json_response(
                    {"status": "error", "message": "No file provided"},
                    status=400,
                )

            filename = file_part.filename  # type: ignore[union-attr]

            # Determine packages directory
            base_dir = Path(__file__).parent.parent
            packages_dir = base_dir / "packages"
            if not packages_dir.exists():
                packages_dir.mkdir(parents=True, exist_ok=True)

            # Save the file
            file_path = packages_dir / filename
            size = 0
            with open(file_path, "wb") as f:
                while True:
                    chunk = await file_part.read_chunk(8192)  # type: ignore[union-attr]
                    if not chunk:
                        break
                    f.write(chunk)
                    size += len(chunk)

            # Update latest symlink
            latest_link = packages_dir / "sagent-latest.tgz"
            if latest_link.exists() or latest_link.is_symlink():
                latest_link.unlink()
            latest_link.symlink_to(filename)

            # Extract version from filename
            version = "unknown"
            match = re.search(r"sagent-v([\d.]+)\.tgz", filename)
            if match:
                version = match.group(1)

            # Sign the tarball if SAGE_SIGNING_KEY is configured. The agent
            # fetches <filename>.sig alongside the package on upgrade and
            # verifies it against the pinned public key.
            signed = False
            try:
                payload = file_path.read_bytes()
                sig = sign_bytes(payload)
                if sig is not None:
                    sig_path = packages_dir / f"{filename}.sig"
                    sig_path.write_bytes(sig)
                    latest_sig = packages_dir / "sagent-latest.tgz.sig"
                    if latest_sig.exists() or latest_sig.is_symlink():
                        latest_sig.unlink()
                    latest_sig.symlink_to(f"{filename}.sig")
                    signed = True
            except Exception as e:
                logger.error("Failed to sign %s: %s", filename, e)

            logger.info(
                "Uploaded sagent package: %s (%d KB, version %s, signed=%s)",
                filename,
                size / 1024,
                version,
                signed,
            )

            return web.json_response(
                {
                    "status": "ok",
                    "version": version,
                    "filename": filename,
                    "size": size,
                }
            )
        except Exception as e:
            logger.error(f"Error uploading sagent package: {e}")
            return web.json_response({"status": "error", "message": str(e)}, status=500)

    async def handle_install_cli(self, request: web.Request) -> web.Response:
        """Serve a shell script that installs sage-cli from this server."""
        adv_ip = os.environ.get("ADVERTISE_IP")
        host_header = request.headers.get("Host")

        if adv_ip:
            server_host = f"{adv_ip}:{self.port}"
        elif host_header:
            server_host = host_header
        else:
            try:
                s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                s.connect(("8.8.8.8", 80))
                server_host = f"{s.getsockname()[0]}:{self.port}"
                s.close()
            except Exception:
                server_host = f"localhost:{self.port}"

        host_ip = server_host.split(":")[0]

        script = f"""#!/bin/bash
# Sage CLI Installer
# Auto-generated by Sage Server at {server_host}
set -e

SAGE_SERVER="http://{server_host}"

echo "=== Sage CLI Installer ==="
echo "Server: $SAGE_SERVER"
echo ""

# Determine install location
if [ -w "/usr/local/lib" ]; then
    INSTALL_DIR="/usr/local/lib/sage-cli"
    BIN_DIR="/usr/local/bin"
else
    INSTALL_DIR="$HOME/.local/lib/sage-cli"
    BIN_DIR="$HOME/.local/bin"
    mkdir -p "$BIN_DIR"
fi

echo "Installing to: $INSTALL_DIR"

# Download CLI package
echo "Downloading sage-cli..."
TMPDIR=$(mktemp -d)
if ! curl -sfL "$SAGE_SERVER/get-cli" -o "$TMPDIR/sage-cli.tar.gz"; then
    echo "Error: Failed to download sage-cli from $SAGE_SERVER/get-cli"
    rm -rf "$TMPDIR"
    exit 1
fi

# Extract
echo "Extracting..."
mkdir -p "$INSTALL_DIR"
cd "$INSTALL_DIR"
tar -xzf "$TMPDIR/sage-cli.tar.gz"
rm -rf "$TMPDIR"

# Setup venv and install
echo "Setting up Python environment..."
python3 -m venv "$INSTALL_DIR/venv" 2>/dev/null || python3 -m venv "$INSTALL_DIR/venv"
"$INSTALL_DIR/venv/bin/pip" install --upgrade pip -q
"$INSTALL_DIR/venv/bin/pip" install -e "$INSTALL_DIR" -q

# Create symlink
ln -sf "$INSTALL_DIR/venv/bin/sage" "$BIN_DIR/sage"

# Write server config so discovery works without mDNS (e.g. WSL)
mkdir -p "$HOME/.sage"
cat > "$HOME/.sage/config" << SAGECONF
SAGE_SERVER_URL=$SAGE_SERVER
SAGE_STORE_URL=http://{host_ip}:54322
SAGECONF
echo "Config written to ~/.sage/config"

echo ""
echo "=========================================="
echo "Sage CLI installed successfully!"
echo "Run 'sage --help' to get started."
echo "=========================================="

# Verify
if command -v sage >/dev/null 2>&1; then
    sage version 2>/dev/null || echo "Installed: sage -> $BIN_DIR/sage"
else
    echo "Note: Add $BIN_DIR to your PATH if 'sage' is not found."
fi
"""
        return web.Response(text=script, content_type="text/plain")

    async def handle_get_cli(self, request: web.Request) -> web.Response:
        """Serve the latest sage-cli tarball."""
        try:
            base_dir = Path(__file__).parent.parent
            packages_dir = base_dir / "packages"
            if not packages_dir.exists():
                packages_dir = base_dir.parent / "sage_server" / "packages"

            cli_path = packages_dir / "sage-cli-latest.tgz"
            if not cli_path.exists():
                return web.json_response(
                    {"status": "error", "message": "sage-cli package not found"},
                    status=404,
                )

            package_bytes = await asyncio.to_thread(cli_path.read_bytes)
            return web.Response(
                body=package_bytes,
                content_type="application/gzip",
                headers={
                    "Content-Disposition": 'attachment; filename="sage-cli-latest.tgz"'
                },
            )
        except Exception as e:
            return web.json_response({"status": "error", "message": str(e)}, status=500)

    async def handle_upload_cli(self, request: web.Request) -> web.Response:
        """Upload a new sage-cli package."""
        try:
            reader = await request.multipart()
            file_part = None

            while True:
                part = await reader.next()
                if part is None:
                    break
                if part.name == "file":  # type: ignore[union-attr]
                    file_part = part
                    break

            if not file_part or not file_part.filename:  # type: ignore[union-attr]
                return web.json_response(
                    {"status": "error", "message": "No file provided"},
                    status=400,
                )

            filename = file_part.filename  # type: ignore[union-attr]

            base_dir = Path(__file__).parent.parent
            packages_dir = base_dir / "packages"
            packages_dir.mkdir(parents=True, exist_ok=True)

            file_path = packages_dir / filename
            size = 0
            with open(file_path, "wb") as f:
                while True:
                    chunk = await file_part.read_chunk(8192)  # type: ignore[union-attr]
                    if not chunk:
                        break
                    f.write(chunk)
                    size += len(chunk)

            # Update latest symlink
            latest_link = packages_dir / "sage-cli-latest.tgz"
            if latest_link.exists() or latest_link.is_symlink():
                latest_link.unlink()
            latest_link.symlink_to(filename)

            logger.info(f"Uploaded sage-cli package: {filename} ({size / 1024:.0f} KB)")

            return web.json_response(
                {"status": "ok", "filename": filename, "size": size}
            )
        except Exception as e:
            logger.error(f"Error uploading sage-cli: {e}")
            return web.json_response({"status": "error", "message": str(e)}, status=500)

    async def handle_get_next_task(self, request: web.Request) -> web.Response:
        """Handle Sagent polling for next task."""
        worker_id = request.query.get("worker_id")
        if not worker_id:
            return web.json_response(
                {"status": "error", "message": "Missing worker_id"}, status=400
            )

        is_active = await self.database.is_worker_active(worker_id)
        if not is_active:
            return web.json_response(
                {"status": "error", "message": "Worker not registered"}, status=412
            )

        task = await self.database.get_next_task(worker_id)
        latest_version = self._get_latest_sagent_version()

        if task:
            # Log scheduling latency
            created_at = task.get("created_at")
            scheduled_at = task.get("scheduled_at")
            if created_at and scheduled_at:
                if isinstance(created_at, str):
                    created_at = datetime.fromisoformat(created_at)
                if isinstance(scheduled_at, str):
                    scheduled_at = datetime.fromisoformat(scheduled_at)

                latency = (scheduled_at - created_at).total_seconds()
                logger.info(
                    f"Task {task['task_id']} scheduled to {worker_id}. Latency: {latency:.2f}s"
                )

            serializable_task = self._serialize_datetime_dict(task)
            response_data = {"status": "ok", "data": serializable_task}
            if latest_version:
                response_data["latest_sagent_version"] = latest_version
            return web.json_response(response_data)

        no_task_resp: Dict[str, Any] = {
            "status": "ok",
            "message": "No tasks",
            "data": None,
        }
        if latest_version:
            no_task_resp["latest_sagent_version"] = latest_version
        return web.json_response(no_task_resp)

    async def handle_update_task_status(self, request: web.Request) -> web.Response:
        """Handle status updates."""
        task_id = cast(str, request.match_info.get("task_id"))
        try:
            data = await request.json()
            is_heartbeat = data.get("heartbeat", False)

            # Pure heartbeat (no other state change): enqueue and ack
            # immediately. Lets one bulk UPDATE replace per-request writes.
            if (
                is_heartbeat
                and self.heartbeat_buffer is not None
                and data.get("status") is None
                and data.get("exit_code") is None
                and data.get("progress") is None
                and data.get("progress_message") is None
                and data.get("failure_reason") is None
                and data.get("completion_status") is None
                and data.get("ready") is None
            ):
                self.heartbeat_buffer.record(task_id)
                return web.json_response({"status": "ok"})

            success = await self.database.update_task_status(
                task_id,
                data.get("status"),
                data.get("exit_code"),
                is_heartbeat,
                progress=data.get("progress"),
                progress_message=data.get("progress_message"),
                failure_reason=data.get("failure_reason"),
                completion_status=data.get("completion_status"),
                ready=data.get("ready"),
            )
            if success:
                return web.json_response({"status": "ok"})
            elif is_heartbeat:
                # Heartbeat on a reaped/terminal task — return 200 so the agent
                # doesn't log errors.  It will discover the real status via polling.
                return web.json_response({"status": "ok", "stale": True})
            else:
                return web.json_response(
                    {"status": "error", "message": "Task not found"}, status=404
                )
        except Exception as e:
            return web.json_response({"status": "error", "message": str(e)}, status=500)

    async def handle_sidecar_progress(self, request: web.Request) -> web.Response:
        """
        POST /task/{task_id}/sidecar/progress
        Body: {"progress_pct": 0-100}
        Called directly from inside task containers via SAGE_SERVER_URL.
        """
        task_id = cast(str, request.match_info.get("task_id"))
        try:
            data = await request.json()
            progress_pct = float(data.get("progress_pct", 0.0))
            # Database stores progress as 0.0-1.0
            progress = max(0.0, min(1.0, progress_pct / 100.0))
            await self.database.update_task_status(
                task_id, status=None, exit_code=None, heartbeat=False, progress=progress
            )
            return web.json_response({"status": "ok"})
        except Exception as e:
            return web.json_response({"status": "error", "message": str(e)}, status=500)

    async def handle_sidecar_log(self, request: web.Request) -> web.Response:
        """
        POST /task/{task_id}/sidecar/log
        Body: {"line": "..."}
        Accepts task log lines from inside containers. Logged server-side.
        """
        task_id = cast(str, request.match_info.get("task_id"))
        try:
            data = await request.json()
            line = data.get("line", "")
            logger.debug(f"[task-log] {task_id}: {line}")
            return web.json_response({"status": "ok"})
        except Exception as e:
            return web.json_response({"status": "error", "message": str(e)}, status=500)

    async def handle_sidecar_status(self, request: web.Request) -> web.Response:
        """
        POST /task/{task_id}/sidecar/status
        Body: {"completion_status": "Epoch 3/10 - loss: 0.42"}
        Allows tasks to report a human-readable completion status.
        """
        task_id = cast(str, request.match_info.get("task_id"))
        try:
            data = await request.json()
            completion_status = str(data.get("completion_status", ""))[:200]
            await self.database.update_task_status(
                task_id,
                status=None,
                exit_code=None,
                heartbeat=False,
                completion_status=completion_status,
            )
            return web.json_response({"status": "ok"})
        except Exception as e:
            return web.json_response({"status": "error", "message": str(e)}, status=500)

    async def handle_post_task_metrics(self, request: web.Request) -> web.Response:
        """
        POST /task/{task_id}/metrics
        Body: {"samples": [{"cpu_percent": 45.2, "memory_mb": 2048, ...}, ...]}
        Batch-ingest container resource usage samples from sagent.
        """
        task_id = cast(str, request.match_info.get("task_id"))
        try:
            data = await request.json()
            samples = data.get("samples", [])
            if not samples:
                return web.json_response(
                    {"status": "error", "message": "No samples"}, status=400
                )
            count = await self.database.insert_task_metrics(task_id, samples)
            return web.json_response({"status": "ok", "inserted": count})
        except Exception as e:
            return web.json_response({"status": "error", "message": str(e)}, status=500)

    async def handle_get_task_metrics(self, request: web.Request) -> web.Response:
        """
        GET /task/{task_id}/metrics?minutes=30
        Returns time-series metric samples for a task.
        """
        task_id = cast(str, request.match_info.get("task_id"))
        minutes = int(request.query.get("minutes", "60"))
        try:
            rows = await self.database.get_task_metrics(task_id, minutes=minutes)
            serialized = [self._serialize_datetime_dict(r) for r in rows]
            return web.json_response({"status": "ok", "data": serialized})
        except Exception as e:
            return web.json_response({"status": "error", "message": str(e)}, status=500)

    async def handle_get_resource_profile(self, request: web.Request) -> web.Response:
        """
        GET /task/jobs/{project_name}/resource-profile
        Returns aggregated resource usage profile across recent completed runs.
        """
        project_name = cast(str, request.match_info.get("project_name"))
        try:
            profile = await self.database.get_project_resource_profile(project_name)
            return web.json_response({"status": "ok", "data": profile})
        except Exception as e:
            return web.json_response({"status": "error", "message": str(e)}, status=500)

    @staticmethod
    def _sanitize_path_component(value: str) -> str:
        sanitized = re.sub(r"[^A-Za-z0-9._-]+", "-", value.strip())
        return sanitized.strip(".-") or "unnamed"

    @staticmethod
    def _coerce_labels(labels: Any) -> Dict[str, Any]:
        if isinstance(labels, dict):
            return labels
        if isinstance(labels, str):
            try:
                parsed = json.loads(labels)
                if isinstance(parsed, dict):
                    return parsed
            except Exception:
                pass
        return {}

    @staticmethod
    def _normalize_version(version: Optional[str]) -> Optional[List[int]]:
        if not version:
            return None
        parts: List[int] = []
        for piece in version.split("."):
            match = re.match(r"(\d+)", piece)
            if not match:
                return None
            parts.append(int(match.group(1)))
        return parts

    @classmethod
    def _version_satisfies(
        cls, host_version: Optional[str], required_version: Optional[str]
    ) -> bool:
        if not required_version:
            return True
        if not host_version:
            return False

        host_parts = cls._normalize_version(host_version)
        required_parts = cls._normalize_version(required_version)
        if host_parts is None or required_parts is None:
            return host_version == required_version

        width = max(len(host_parts), len(required_parts))
        host_parts.extend([0] * (width - len(host_parts)))
        required_parts.extend([0] * (width - len(required_parts)))
        return host_parts >= required_parts

    @staticmethod
    def _gpu_type_satisfies(
        gpu_manufacturer: Optional[str], required_gpu_type: Optional[str]
    ) -> bool:
        if not required_gpu_type:
            return True
        if not gpu_manufacturer:
            return False

        required = required_gpu_type.upper()
        actual = gpu_manufacturer.upper()
        if required == "ANY":
            return True
        return required in actual or actual == required

    @classmethod
    def _host_matches_task(cls, host: Dict[str, Any], task: Dict[str, Any]) -> bool:
        assigned_node_id = task.get("assigned_node_id")
        if assigned_node_id and host.get("worker_id") != assigned_node_id:
            return False

        if int(task.get("required_cpu_cores", 1) or 1) > int(
            host.get("cpu_cores") or 0
        ):
            return False

        required_ram = float(task.get("required_ram_gb", 1.0) or 0.0)
        host_ram = float(host.get("ram_gb") or 0.0)
        if required_ram > host_ram * 1.05:
            return False

        required_vram = float(task.get("required_vram_gb") or 0.0)
        host_vram = float(host.get("vram_gb") or 0.0)
        if required_vram > 0 and (host_vram <= 0 or required_vram > host_vram * 1.05):
            return False

        if not cls._gpu_type_satisfies(
            cast(Optional[str], host.get("gpu_manufacturer")),
            cast(Optional[str], task.get("required_gpu_type")),
        ):
            return False

        if not cls._version_satisfies(
            cast(Optional[str], host.get("cuda_version")),
            cast(Optional[str], task.get("required_cuda_version")),
        ):
            return False

        if not cls._version_satisfies(
            cast(Optional[str], host.get("rocm_version")),
            cast(Optional[str], task.get("required_rocm_version")),
        ):
            return False

        affinity = task.get("affinity") or {}
        if affinity:
            labels = cls._coerce_labels(host.get("labels"))
            for key, value in affinity.items():
                if labels.get(key) != value:
                    return False

        return True

    async def _resolve_submission_package_location(
        self, data: Dict[str, Any]
    ) -> Optional[str]:
        package_location = data.get("package_location")
        project_name = data.get("project_name")
        if package_location or not project_name:
            return package_location

        metadata = await self.database.get_job_metadata(project_name)
        if metadata and metadata.get("package_url"):
            logger.info(
                "Retrieved package_location from metadata for %s: %s",
                project_name,
                metadata.get("package_url"),
            )
            return cast(Optional[str], metadata.get("package_url"))

        return None

    async def _prepare_submission_data(self, data: Dict[str, Any]) -> Dict[str, Any]:
        prepared = dict(data)
        package_location = await self._resolve_submission_package_location(prepared)
        if package_location:
            prepared["package_location"] = package_location
        return prepared

    @staticmethod
    def _submission_task_specs(data: Dict[str, Any]) -> List[Dict[str, Any]]:
        if data.get("tasks"):
            return cast(List[Dict[str, Any]], data["tasks"])
        return [data]

    def _summarize_task_constraints(self, task: Dict[str, Any]) -> str:
        parts = [
            f"cpu>={task.get('required_cpu_cores', 1)}",
            f"ram>={task.get('required_ram_gb', 1.0)}GB",
        ]
        if task.get("required_vram_gb"):
            parts.append(f"vram>={task['required_vram_gb']}GB")
        if task.get("required_gpu_type"):
            parts.append(f"gpu={task['required_gpu_type']}")
        if task.get("required_cuda_version"):
            parts.append(f"cuda>={task['required_cuda_version']}")
        if task.get("required_rocm_version"):
            parts.append(f"rocm>={task['required_rocm_version']}")
        if task.get("assigned_node_id"):
            parts.append(f"node={task['assigned_node_id']}")
        if task.get("affinity"):
            parts.append(f"affinity={task['affinity']}")
        return ", ".join(parts)

    async def _validate_submission(
        self, data: Dict[str, Any]
    ) -> Optional[web.Response]:
        prepared = await self._prepare_submission_data(data)
        active_hosts = [
            h for h in await self.database.get_all_hosts() if h.get("is_active")
        ]
        if not active_hosts:
            return web.json_response(
                {
                    "status": "error",
                    "message": "No active compute nodes available to process this job",
                },
                status=503,
            )

        tasks = self._submission_task_specs(prepared)
        inherited_package_location = prepared.get("package_location")
        missing_package = [
            task.get("job_name", task.get("task_id", "task"))
            for task in tasks
            if not (task.get("package_location") or inherited_package_location)
        ]
        if missing_package:
            return web.json_response(
                {
                    "status": "error",
                    "message": (
                        "No package_location was provided and no project metadata package "
                        "is available for: " + ", ".join(missing_package)
                    ),
                },
                status=400,
            )

        infeasible = []
        for task in tasks:
            merged = dict(task)
            for key in (
                "assigned_node_id",
                "required_cpu_cores",
                "required_ram_gb",
                "required_gpu_type",
                "required_cuda_version",
                "required_rocm_version",
                "required_vram_gb",
                "affinity",
            ):
                merged.setdefault(key, prepared.get(key))

            eligible_hosts = [
                h.get("worker_id")
                for h in active_hosts
                if self._host_matches_task(h, merged)
            ]
            if not eligible_hosts:
                infeasible.append(
                    {
                        "job_name": merged.get(
                            "job_name", merged.get("task_id", "task")
                        ),
                        "constraints": self._summarize_task_constraints(merged),
                    }
                )

        if infeasible:
            return web.json_response(
                {
                    "status": "error",
                    "message": "No active compute node can satisfy one or more tasks",
                    "errors": infeasible,
                },
                status=422,
            )

        data.clear()
        data.update(prepared)
        return None

    async def _execute_job_submission(self, data: dict) -> List[str]:
        """Create tasks from a validated JobSubmission dict. Returns task_ids.

        This is the shared core used by handle_submit_job and the scheduler.
        If data contains 'master': True, a master_key is generated for the task.
        If data contains 'parent_task_id', child tasks are linked to the parent.
        """
        # Ensure package_location is available
        package_location = data.get("package_location")
        project_name = data.get("project_name")
        if not package_location and project_name:
            metadata = await self.database.get_job_metadata(project_name)
            if metadata and metadata.get("package_url"):
                package_location = metadata.get("package_url")
                logger.info(
                    f"Retrieved package_location from metadata for {project_name}: {package_location}"
                )

        created_tasks = []
        is_master = data.get("master", False)
        parent_task_id = data.get("parent_task_id")

        # Generate a master key if this is a master/control task
        master_key = None
        if is_master:
            import secrets as _secrets

            master_key = _secrets.token_urlsafe(32)

        # 1. Process Multi-task Workflow
        if data.get("tasks"):
            for t in data["tasks"]:
                task_id = t.get("task_id") or str(uuid.uuid4())

                # Tasks with dependencies start in WAITING
                initial_status = "WAITING" if t.get("depends_on") else "CREATED"

                task_data = {
                    "task_id": task_id,
                    "job_name": t["job_name"],
                    "project_name": project_name,
                    "package_location": t.get("package_location") or package_location,
                    "type": t.get("type", "JOB"),
                    "assigned_node_id": t.get("assigned_node_id")
                    or data.get("assigned_node_id"),
                    "required_cpu_cores": t.get("required_cpu_cores", 1),
                    "required_ram_gb": t.get("required_ram_gb", 1.0),
                    "required_gpu_type": t.get("required_gpu_type"),
                    "required_cuda_version": t.get("required_cuda_version")
                    or data.get("required_cuda_version"),
                    "required_rocm_version": t.get("required_rocm_version")
                    or data.get("required_rocm_version"),
                    "required_vram_gb": t.get("required_vram_gb"),
                    "affinity": t.get("affinity") or data.get("affinity"),
                    "priority": t.get("priority", 0),
                    "depends_on": t.get("depends_on"),
                    "artifacts": t.get("artifacts") or data.get("artifacts"),
                    "volumes": t.get("volumes") or data.get("volumes"),
                    "ports": t.get("ports"),
                    "env": t.get("env"),
                    "status": initial_status,
                    "max_parallel_tasks": data.get("max_parallel_tasks"),
                    "timeout_minutes": t.get("timeout_minutes")
                    or data.get("timeout_minutes"),
                    "parent_task_id": parent_task_id,
                    "master_key": master_key if is_master else None,
                    "execution_mode": t.get("execution_mode")
                    or data.get("execution_mode", "container"),
                    "image": t.get("image") or data.get("image"),
                    "restart_policy": t.get("restart_policy")
                    or data.get("restart_policy"),
                    "health_check": t.get("health_check") or data.get("health_check"),
                    "health_endpoint": t.get("health_endpoint")
                    or data.get("health_endpoint"),
                }
                result = await self.database.create_task(task_data)
                if result is None:
                    raise RuntimeError(f"Failed to persist task {task_id}")
                created_tasks.append(task_id)

        # 2. Process Legacy Single-task Job
        else:
            for i in range(data.get("count", 1)):
                task_id = str(uuid.uuid4())

                # Legacy jobs can also have depends_on at top level
                initial_status = "WAITING" if data.get("depends_on") else "CREATED"

                task_data = {
                    "task_id": task_id,
                    "job_name": data.get("job_name", "job"),
                    "project_name": project_name,
                    "package_location": package_location,
                    "type": data.get("type", "JOB"),
                    "required_cpu_cores": data.get("required_cpu_cores", 1),
                    "required_ram_gb": data.get("required_ram_gb", 1.0),
                    "required_gpu_type": data.get("required_gpu_type"),
                    "required_vram_gb": data.get("required_vram_gb"),
                    "required_cuda_version": data.get("required_cuda_version"),
                    "required_rocm_version": data.get("required_rocm_version"),
                    "priority": data.get("priority", 0),
                    "affinity": data.get("affinity"),
                    "artifacts": data.get("artifacts"),
                    "volumes": data.get("volumes"),
                    "ports": data.get("ports"),
                    "env": data.get("env"),
                    "depends_on": data.get("depends_on"),
                    "status": initial_status,
                    "max_parallel_tasks": data.get("max_parallel_tasks"),
                    "timeout_minutes": data.get("timeout_minutes"),
                    "parent_task_id": parent_task_id,
                    "master_key": master_key if is_master else None,
                    "execution_mode": data.get("execution_mode", "container"),
                    "assigned_node_id": data.get("assigned_node_id"),
                    "image": data.get("image"),
                    "restart_policy": data.get("restart_policy"),
                    "health_check": data.get("health_check"),
                    "health_endpoint": data.get("health_endpoint"),
                }
                result = await self.database.create_task(task_data)
                if result is None:
                    raise RuntimeError(f"Failed to persist task {task_id}")
                created_tasks.append(task_id)

        return created_tasks

    async def handle_submit_job(self, request: web.Request) -> web.Response:
        """Handle job submission.

        Supports two auth modes:
        1. Normal submission (no header) - creates tasks directly
        2. Master task submission (X-Sage-Master-Key header) - a running task
           spawns child tasks, inheriting project/package from the parent
        """
        from pydantic import ValidationError

        from .models import JobSubmission

        try:
            # Check for master key authentication
            master_key = request.headers.get("X-Sage-Master-Key")
            parent_task = None
            if master_key:
                parent_task = await self.database.validate_master_key(master_key)
                if not parent_task:
                    return web.json_response(
                        {"status": "error", "message": "Invalid or expired master key"},
                        status=403,
                    )

            try:
                data = await request.json()
                submission = JobSubmission.model_validate(data)
            except (ValidationError, ValueError) as e:
                return web.json_response(
                    {"status": "error", "message": str(e)}, status=400
                )

            data = submission.model_dump()

            # If submitted by a master task, inherit parent context
            if parent_task:
                data["parent_task_id"] = parent_task["task_id"]
                # Inherit project and package from parent if not specified
                if not data.get("project_name"):
                    data["project_name"] = parent_task.get("project_name")
                if not data.get("package_location"):
                    data["package_location"] = parent_task.get("package_location")

            validation_error = await self._validate_submission(data)
            if validation_error is not None:
                return validation_error

            created_tasks = await self._execute_job_submission(data)
            return web.json_response({"status": "ok", "task_ids": created_tasks})
        except Exception as e:
            logger.error(f"Error in handle_submit_job: {e}")
            return web.json_response({"status": "error", "message": str(e)}, status=500)

    async def handle_get_task_status(self, request: web.Request) -> web.Response:
        task_id = request.query.get("task_id")
        project_name = request.query.get("project_name")
        task = (
            await self.database.get_task(task_id)
            if task_id
            else await self.database.get_latest_project_task(cast(str, project_name))
        )
        if not task:
            return web.json_response(
                {"status": "error", "message": "Not found"}, status=404
            )
        return web.json_response(
            {"status": "ok", "data": self._serialize_datetime_dict(task)}
        )

    async def handle_get_child_tasks(self, request: web.Request) -> web.Response:
        """Get child tasks spawned by a master task."""
        task_id = request.match_info.get("task_id")
        try:
            children = await self.database.get_child_tasks(cast(str, task_id))
            serialized = [self._serialize_datetime_dict(t) for t in children]
            return web.json_response({"status": "ok", "data": serialized})
        except Exception as e:
            return web.json_response({"status": "error", "message": str(e)}, status=500)

    async def handle_get_job_metadata(self, request: web.Request) -> web.Response:
        project_name = cast(str, request.match_info.get("project_name"))
        metadata = await self.database.get_job_metadata(project_name)
        if metadata:
            return web.json_response(
                {"status": "ok", "data": self._serialize_datetime_dict(metadata)}
            )
        return web.json_response(
            {"status": "error", "message": "Not found"}, status=404
        )

    async def handle_update_job_metadata(self, request: web.Request) -> web.Response:
        from pydantic import ValidationError

        from .models import JobMetadataUpdate

        project_name = cast(str, request.match_info.get("project_name"))
        try:
            payload = JobMetadataUpdate.model_validate(await request.json())
        except (ValidationError, ValueError) as e:
            return web.json_response({"status": "error", "message": str(e)}, status=400)

        version_hash = payload.latest_hash or payload.version_hash
        package_location = payload.package_location or payload.package_url
        success = await self.database.update_job_metadata(
            project_name,
            cast(str, version_hash),
            package_location,
        )
        if not success:
            return web.json_response(
                {"status": "error", "message": "Failed to update metadata"},
                status=500,
            )

        metadata = await self.database.get_job_metadata(project_name)
        if metadata:
            return web.json_response(
                {"status": "ok", "data": self._serialize_datetime_dict(metadata)}
            )
        return web.json_response(
            {
                "status": "ok",
                "data": {
                    "project_name": project_name,
                    "latest_hash": version_hash,
                    "package_url": package_location,
                },
            }
        )

    # =========================================================================
    # Project State Handlers
    # =========================================================================

    async def handle_set_state(self, request: web.Request) -> web.Response:
        project_name = request.match_info.get("project_name")
        key = request.match_info.get("key")
        try:
            data = await request.json()
            value = data.get("value")
            if value is None:
                return web.json_response(
                    {"status": "error", "message": "Missing value"}, status=400
                )

            success = await self.database.set_project_state(
                cast(str, project_name), cast(str, key), str(value)
            )
            return web.json_response({"status": "ok" if success else "error"})
        except Exception as e:
            return web.json_response({"status": "error", "message": str(e)}, status=500)

    async def handle_get_state(self, request: web.Request) -> web.Response:
        project_name = request.match_info.get("project_name")
        key = request.match_info.get("key")
        state = await self.database.get_project_state(
            cast(str, project_name), cast(str, key)
        )
        if state:
            return web.json_response(
                {"status": "ok", "data": self._serialize_datetime_dict(state)}
            )
        return web.json_response(
            {"status": "error", "message": "Not found"}, status=404
        )

    async def handle_list_state(self, request: web.Request) -> web.Response:
        project_name = request.match_info.get("project_name")
        state = await self.database.list_project_state(cast(str, project_name))
        return web.json_response(
            {"status": "ok", "project_name": project_name, "state": state}
        )

    # =========================================================================
    # Swarm Tracking Handlers
    # =========================================================================

    async def handle_swarm_announce(self, request: web.Request) -> web.Response:
        try:
            data = await request.json()
            required = ["artifact_id", "worker_id", "piece_index", "ip_address", "port"]
            if not all(k in data for k in required):
                return web.json_response(
                    {"status": "error", "message": "Missing fields"}, status=400
                )

            success = await self.database.announce_piece(
                data["artifact_id"],
                data["worker_id"],
                data["piece_index"],
                data["ip_address"],
                data["port"],
            )
            return web.json_response({"status": "ok" if success else "error"})
        except Exception as e:
            return web.json_response({"status": "error", "message": str(e)}, status=500)

    async def handle_swarm_bitfield(self, request: web.Request) -> web.Response:
        try:
            data = await request.json()
            required = ["artifact_id", "worker_id", "pieces", "ip_address", "port"]
            if not all(k in data for k in required):
                return web.json_response(
                    {"status": "error", "message": "Missing fields"}, status=400
                )

            success = await self.database.announce_pieces(
                data["artifact_id"],
                data["worker_id"],
                data["pieces"],
                data["ip_address"],
                data["port"],
            )
            return web.json_response({"status": "ok" if success else "error"})
        except Exception as e:
            return web.json_response({"status": "error", "message": str(e)}, status=500)

    async def handle_swarm_peers(self, request: web.Request) -> web.Response:
        artifact_id = request.match_info.get("artifact_id")
        peers = await self.database.get_peers(cast(str, artifact_id))
        return web.json_response(
            {"status": "ok", "artifact_id": artifact_id, "peers": peers}
        )

    # =========================================================================
    # Messaging Handlers
    # =========================================================================

    async def handle_publish(self, request: web.Request) -> web.Response:
        project_name = request.match_info.get("project_name")
        channel = request.match_info.get("channel")
        task_id = request.headers.get("X-Sage-Task-ID")

        try:
            data = await request.json()
            payload = data.get("payload")

            message = {
                "id": str(uuid.uuid4()),
                "sender_task_id": task_id,
                "payload": payload,
                "timestamp": datetime.now().isoformat(),
            }

            key = (project_name, channel)
            if key in self.message_hubs:
                for queue in self.message_hubs[key]:
                    await queue.put(message)

            return web.json_response({"status": "ok"})
        except Exception as e:
            return web.json_response({"status": "error", "message": str(e)}, status=500)

    async def handle_subscribe(self, request: web.Request) -> web.Response:
        project_name = request.match_info.get("project_name")
        channel = request.match_info.get("channel")

        queue: asyncio.Queue = asyncio.Queue()
        key = (project_name, channel)

        if key not in self.message_hubs:
            self.message_hubs[key] = []
        self.message_hubs[key].append(queue)

        try:
            # Wait for a message with timeout (long-polling)
            message = await asyncio.wait_for(queue.get(), timeout=30.0)
            return web.json_response({"status": "ok", "messages": [message]})
        except asyncio.TimeoutError:
            return web.json_response({"status": "ok", "messages": []})
        finally:
            if key in self.message_hubs:
                try:
                    self.message_hubs[key].remove(queue)
                    if not self.message_hubs[key]:
                        # Use pop to avoid race condition between checking empty and deleting
                        self.message_hubs.pop(key, None)
                except (ValueError, KeyError):
                    # Queue already removed or key already deleted
                    pass

    async def handle_upload_job(self, request: web.Request) -> web.Response:
        try:
            try:
                reader = await request.multipart()
            except (AssertionError, TypeError):
                return web.json_response(
                    {"status": "error", "message": "Multipart content required"},
                    status=400,
                )

            project_name = None
            version_hash = None
            package_part = None

            while True:
                part = await reader.next()
                if part is None:
                    break

                if part.name in ("package", "file"):  # type: ignore[union-attr, operator]
                    package_part = part
                elif part.name == "project_name":  # type: ignore[union-attr]
                    project_name = (await part.text()).strip()  # type: ignore[union-attr]
                elif part.name in ("version_hash", "latest_hash"):  # type: ignore[union-attr, operator]
                    version_hash = (await part.text()).strip()  # type: ignore[union-attr]

            if not project_name or not version_hash or package_part is None:
                return web.json_response(
                    {
                        "status": "error",
                        "message": "Fields 'project_name', 'version_hash', and package file are required",
                    },
                    status=400,
                )

            filename = Path(package_part.filename or "package.tgz").name  # type: ignore[union-attr]
            if not filename:
                filename = "package.tgz"

            safe_project = self._sanitize_path_component(project_name)
            safe_hash = self._sanitize_path_component(version_hash)
            target_dir = self.jobs_dir / safe_project / safe_hash
            target_dir.mkdir(parents=True, exist_ok=True)

            package_path = target_dir / filename
            size = 0
            with open(package_path, "wb") as f:
                while True:
                    chunk = await package_part.read_chunk(8192)  # type: ignore[union-attr]
                    if not chunk:
                        break
                    f.write(chunk)
                    size += len(chunk)

            package_location = f"/jobs/{safe_project}/{safe_hash}/{filename}"
            success = await self.database.update_job_metadata(
                project_name,
                version_hash,
                package_location,
            )
            if not success:
                return web.json_response(
                    {"status": "error", "message": "Failed to update job metadata"},
                    status=500,
                )

            return web.json_response(
                {
                    "status": "ok",
                    "project_name": project_name,
                    "latest_hash": version_hash,
                    "package_url": package_location,
                    "package_location": package_location,
                    "filename": filename,
                    "size": size,
                }
            )
        except Exception as e:
            return web.json_response({"status": "error", "message": str(e)}, status=500)

    async def start(self):
        self.runner = web.AppRunner(self.app)
        await self.runner.setup()
        # Bind to $SAGE_BIND_ADDR if set; otherwise 127.0.0.1 when a TLS
        # reverse proxy is in front of us, else 0.0.0.0 for back-compat.
        bind_addr = os.environ.get("SAGE_BIND_ADDR")
        if not bind_addr:
            bind_addr = (
                "127.0.0.1" if os.environ.get("SAGE_TLS_PROXY") == "1" else "0.0.0.0"
            )
        self.site = web.TCPSite(self.runner, bind_addr, self.port)
        await self.site.start()
        logger.info("HTTP server listening on %s:%d", bind_addr, self.port)

    async def stop(self):
        if self.site:
            await self.site.stop()
        if self.runner:
            await self.runner.cleanup()

    async def handle_set_secret(self, request: web.Request) -> web.Response:
        data = await request.json()
        project_name = data.get("project_name")
        key = data.get("key")
        value = data.get("value")
        if not all([project_name, key, value]):
            return web.json_response(
                {"status": "error", "message": "Missing required fields"}, status=400
            )
        success = await self.database.set_secret(project_name, key, value)
        return web.json_response({"status": "ok" if success else "error"})

    async def handle_get_secrets(self, request: web.Request) -> web.Response:
        project_name = cast(str, request.match_info.get("project_name"))
        secrets = await self.database.get_secrets(project_name)
        return web.json_response({"status": "ok", "secrets": secrets})

    async def handle_delete_secret(self, request: web.Request) -> web.Response:
        project_name = cast(str, request.match_info.get("project_name"))
        key = cast(str, request.match_info.get("key"))
        success = await self.database.delete_secret(project_name, key)
        return web.json_response({"status": "ok" if success else "error"})

    async def handle_cancel_task(self, request: web.Request) -> web.Response:
        task_id = cast(str, request.match_info.get("task_id"))
        success = await self.database.cancel_task(task_id)
        return web.json_response({"status": "ok" if success else "error"})

    async def handle_cancel_project_tasks(self, request: web.Request) -> web.Response:
        project_name = cast(str, request.match_info.get("project_name"))
        cancelled = await self.database.cancel_project_tasks(project_name, [])
        return web.json_response({"status": "ok", "cancelled": cancelled})

    async def handle_update_host_labels(self, request: web.Request) -> web.Response:
        worker_id = cast(str, request.match_info.get("worker_id"))
        labels = await request.json()
        success = await self.database.update_host_labels(worker_id, labels)
        return web.json_response({"status": "ok" if success else "error"})

    async def handle_cordon_host(self, request: web.Request) -> web.Response:
        """Mark a host as unschedulable. Running tasks are unaffected."""
        worker_id = cast(str, request.match_info.get("worker_id"))
        success = await self.database.set_host_cordoned(worker_id, True)
        if not success:
            return web.json_response(
                {"status": "error", "message": f"Host {worker_id} not found"},
                status=404,
            )
        return web.json_response({"status": "ok", "cordoned": True})

    async def handle_uncordon_host(self, request: web.Request) -> web.Response:
        """Restore a host to schedulable state."""
        worker_id = cast(str, request.match_info.get("worker_id"))
        success = await self.database.set_host_cordoned(worker_id, False)
        if not success:
            return web.json_response(
                {"status": "error", "message": f"Host {worker_id} not found"},
                status=404,
            )
        return web.json_response({"status": "ok", "cordoned": False})

    async def handle_delete_host(self, request: web.Request) -> web.Response:
        worker_id = cast(str, request.match_info.get("worker_id"))
        success = await self.database.delete_host(worker_id)
        if success:
            return web.json_response(
                {"status": "ok", "message": f"Host {worker_id} deleted successfully"}
            )
        else:
            return web.json_response(
                {"status": "error", "message": f"Failed to delete host {worker_id}"},
                status=404,
            )

    async def handle_reboot_host(self, request: web.Request) -> web.Response:
        """Handle POST /hosts/{worker_id}/reboot — request a node reboot."""
        worker_id = cast(str, request.match_info.get("worker_id"))
        success = await self.database.request_reboot(worker_id)
        if success:
            return web.json_response(
                {"status": "ok", "message": f"Reboot requested for {worker_id}"}
            )
        return web.json_response(
            {"status": "error", "message": f"Node {worker_id} not found"}, status=404
        )

    async def handle_metrics(self, request: web.Request) -> web.Response:
        """Prometheus-compatible metrics endpoint."""
        try:
            # Limit to 1000 tasks for status counts to prevent memory spikes
            tasks = await self.database.get_all_tasks(limit=1000)
            hosts = await self.database.get_all_hosts()

            # Count tasks by status
            status_counts: Dict[str, int] = {}
            for t in tasks:
                s = t.get("status", "UNKNOWN")
                status_counts[s] = status_counts.get(s, 0) + 1

            active_nodes = sum(1 for h in hosts if h.get("is_active"))
            total_nodes = len(hosts)

            # Calculate scheduling latency (created_at -> scheduled_at)
            latency_sum = 0.0
            latency_count = 0
            for t in tasks:
                created = t.get("created_at")
                scheduled = t.get("scheduled_at")
                if created and scheduled:
                    # Some databases/adapters might return string, some datetime
                    if isinstance(created, str):
                        created = datetime.fromisoformat(created)
                    if isinstance(scheduled, str):
                        scheduled = datetime.fromisoformat(scheduled)

                    latency = (scheduled - created).total_seconds()
                    if latency >= 0:
                        latency_sum += latency
                        latency_count += 1

            avg_latency = latency_sum / latency_count if latency_count > 0 else 0.0

            lines = [
                "# HELP sage_tasks_total Total number of tasks by status",
                "# TYPE sage_tasks_total gauge",
            ]
            for status, count in sorted(status_counts.items()):
                lines.append(f'sage_tasks_total{{status="{status}"}} {count}')

            lines.extend(
                [
                    "",
                    "# HELP sage_tasks_scheduling_latency_seconds Average time from submission to scheduling",
                    "# TYPE sage_tasks_scheduling_latency_seconds gauge",
                    f"sage_tasks_scheduling_latency_seconds {avg_latency}",
                    "",
                    "# HELP sage_nodes_active Number of active compute nodes",
                    "# TYPE sage_nodes_active gauge",
                    f"sage_nodes_active {active_nodes}",
                    "",
                    "# HELP sage_nodes_total Total number of registered nodes",
                    "# TYPE sage_nodes_total gauge",
                    f"sage_nodes_total {total_nodes}",
                    "",
                ]
            )

            return web.Response(
                text="\n".join(lines) + "\n",
                content_type="text/plain; version=0.0.4; charset=utf-8",
            )
        except Exception as e:
            logger.error(f"Error generating metrics: {e}")
            return web.Response(text=f"# Error: {e}\n", status=500)

    async def handle_get_task_topology(self, request: web.Request) -> web.Response:
        """
        Handle GET /task/topology - return task dependencies and assignments.
        """
        try:
            topology = await self.database.get_task_topology()
            return web.json_response({"status": "ok", "data": topology})
        except Exception as e:
            logger.error(f"Error getting task topology: {e}")
            return web.json_response({"status": "error", "message": str(e)}, status=500)

    async def handle_get_node_topology(self, request: web.Request) -> web.Response:
        """
        Handle GET /node/topology - return network connectivity map.
        """
        try:
            topology = await self.database.get_node_topology()
            return web.json_response({"status": "ok", "data": topology})
        except Exception as e:
            logger.error(f"Error getting node topology: {e}")
            return web.json_response({"status": "error", "message": str(e)}, status=500)

    async def handle_get_metrics_history(self, request: web.Request) -> web.Response:
        """
        Handle GET /node/{worker_id}/metrics/history - return historical metrics.
        """
        worker_id = request.match_info.get("worker_id")
        if not worker_id:
            return web.json_response(
                {"status": "error", "message": "Missing worker_id"}, status=400
            )

        minutes = int(request.query.get("minutes", 60))

        try:
            history = await self.database.get_historical_metrics(worker_id, minutes)
            # Serialize datetimes
            for entry in history:
                if isinstance(entry["timestamp"], datetime):
                    entry["timestamp"] = entry["timestamp"].isoformat()

            return web.json_response({"status": "ok", "data": history})
        except Exception as e:
            logger.error(f"Error getting metrics history for {worker_id}: {e}")
            return web.json_response({"status": "error", "message": str(e)}, status=500)

    # =========================================================================
    # Schedule Management
    # =========================================================================

    def _serialize_schedule(self, schedule: Dict[str, Any]) -> Dict[str, Any]:
        """Serialize a schedule dict for JSON response."""
        for key in ("last_run_at", "next_run_at", "created_at", "updated_at"):
            if isinstance(schedule.get(key), datetime):
                schedule[key] = schedule[key].isoformat()
        return schedule

    async def handle_create_schedule(self, request: web.Request) -> web.Response:
        """Handle POST /schedules — create a new schedule."""
        from pydantic import ValidationError

        from .cron_utils import compute_next_run, validate_expression
        from .models import ScheduleCreate

        try:
            data = await request.json()
            try:
                create_data = ScheduleCreate.model_validate(data)
            except (ValidationError, ValueError) as e:
                return web.json_response(
                    {"status": "error", "message": str(e)}, status=400
                )

            # Validate the cron expression
            try:
                validate_expression(create_data.cron_expression)
            except (ValueError, ImportError) as e:
                return web.json_response(
                    {"status": "error", "message": str(e)}, status=400
                )

            next_run = compute_next_run(create_data.cron_expression)

            schedule_data = {
                "name": create_data.name,
                "project_name": create_data.project_name,
                "cron_expression": create_data.cron_expression,
                "job_template": create_data.job_template.model_dump(),
                "max_runs": create_data.max_runs,
                "next_run_at": next_run,
            }

            schedule_id = await self.database.create_schedule(schedule_data)
            return web.json_response(
                {"status": "ok", "schedule_id": schedule_id}, status=201
            )
        except Exception as e:
            logger.error(f"Error creating schedule: {e}")
            return web.json_response({"status": "error", "message": str(e)}, status=500)

    async def handle_list_schedules(self, request: web.Request) -> web.Response:
        """Handle GET /schedules — list schedules."""
        project_name = request.query.get("project_name")
        active_only = request.query.get("active_only", "").lower() == "true"

        try:
            schedules = await self.database.list_schedules(
                project_name=project_name, active_only=active_only
            )
            return web.json_response(
                {
                    "status": "ok",
                    "data": [self._serialize_schedule(s) for s in schedules],
                }
            )
        except Exception as e:
            logger.error(f"Error listing schedules: {e}")
            return web.json_response({"status": "error", "message": str(e)}, status=500)

    async def handle_get_schedule(self, request: web.Request) -> web.Response:
        """Handle GET /schedules/{schedule_id}."""
        schedule_id = request.match_info["schedule_id"]

        schedule = await self.database.get_schedule(schedule_id)
        if not schedule:
            return web.json_response(
                {"status": "error", "message": "Schedule not found"}, status=404
            )

        return web.json_response(
            {
                "status": "ok",
                "data": self._serialize_schedule(schedule),
            }
        )

    async def handle_update_schedule(self, request: web.Request) -> web.Response:
        """Handle PUT /schedules/{schedule_id}."""
        schedule_id = request.match_info["schedule_id"]

        try:
            data = await request.json()

            # If cron_expression is being updated, validate and recompute next_run
            if "cron_expression" in data:
                from .cron_utils import compute_next_run, validate_expression

                try:
                    validate_expression(data["cron_expression"])
                except (ValueError, ImportError) as e:
                    return web.json_response(
                        {"status": "error", "message": str(e)}, status=400
                    )
                data["next_run_at"] = compute_next_run(data["cron_expression"])

            updated = await self.database.update_schedule(schedule_id, data)
            if not updated:
                return web.json_response(
                    {"status": "error", "message": "Schedule not found"}, status=404
                )

            return web.json_response({"status": "ok"})
        except Exception as e:
            logger.error(f"Error updating schedule {schedule_id}: {e}")
            return web.json_response({"status": "error", "message": str(e)}, status=500)

    async def handle_delete_schedule(self, request: web.Request) -> web.Response:
        """Handle DELETE /schedules/{schedule_id}."""
        schedule_id = request.match_info["schedule_id"]

        deleted = await self.database.delete_schedule(schedule_id)
        if not deleted:
            return web.json_response(
                {"status": "error", "message": "Schedule not found"}, status=404
            )

        return web.json_response({"status": "ok"})

    async def handle_trigger_schedule(self, request: web.Request) -> web.Response:
        """Handle POST /schedules/{schedule_id}/trigger — run a schedule immediately."""
        schedule_id = request.match_info["schedule_id"]

        schedule = await self.database.get_schedule(schedule_id)
        if not schedule:
            return web.json_response(
                {"status": "error", "message": "Schedule not found"}, status=404
            )

        try:
            template = schedule["job_template"]
            validation_error = await self._validate_submission(template)
            if validation_error is not None:
                return validation_error
            task_ids = await self._execute_job_submission(template)

            # Update run tracking
            from .cron_utils import compute_next_run

            next_run = compute_next_run(schedule["cron_expression"])
            await self.database.mark_schedule_run(schedule_id, next_run)

            # Auto-deactivate if max_runs reached
            if schedule.get("max_runs"):
                new_count = schedule.get("run_count", 0) + 1
                if new_count >= schedule["max_runs"]:
                    await self.database.update_schedule(
                        schedule_id, {"is_active": False}
                    )

            return web.json_response(
                {
                    "status": "ok",
                    "task_ids": task_ids,
                }
            )
        except Exception as e:
            logger.error(f"Error triggering schedule {schedule_id}: {e}")
            return web.json_response({"status": "error", "message": str(e)}, status=500)
