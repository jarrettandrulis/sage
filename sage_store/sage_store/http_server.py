"""
HTTP server for Sage Store.
"""

import asyncio
import logging
import os
import shutil
from pathlib import Path

from aiohttp import web

from sage_api.auth import build_auth_middleware, handle_ca_pem, log_boot_posture

from .storage import StorageManager

logger = logging.getLogger(__name__)


@web.middleware
async def validate_api_request(request: web.Request, handler):
    """
    Middleware to validate incoming requests against sage_api specs.
    """
    specs = request.app.get("specs", {})
    try:
        # Find matching spec by path
        for resource_name, spec in specs.items():
            if request.path.startswith(spec.base_path):
                # Check methods
                for method_name, config in spec.methods.items():
                    # Simple path matching
                    full_spec_path = f"{spec.base_path}{config['path']}"

                    if (
                        request.path == full_spec_path
                        and request.method == config["http_method"]
                    ):
                        # Validation logic can go here for store specific resources
                        pass
    except Exception as e:
        logger.error(f"Unexpected error in validation middleware: {e}")

    return await handler(request)


@web.middleware
async def cors_middleware(request, handler):
    """CORS middleware for cross-origin requests."""
    if request.method == "OPTIONS":
        response = web.Response()
    else:
        response = await handler(request)

    response.headers["Access-Control-Allow-Origin"] = "*"
    response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    response.headers["Access-Control-Allow-Headers"] = "Content-Type, Range"
    response.headers["Access-Control-Expose-Headers"] = (
        "Content-Range, Accept-Ranges, Content-Length"
    )
    return response


class StoreHTTPServer:
    """
    HTTP Server for managing artifacts.
    """

    def __init__(
        self, storage_manager: StorageManager, host: str = "0.0.0.0", port: int = 54322
    ):
        self.storage_manager = storage_manager
        # SAGE_BIND_ADDR overrides the constructor-passed host; with a TLS
        # proxy in front (SAGE_TLS_PROXY=1) default to 127.0.0.1.
        env_bind = os.environ.get("SAGE_BIND_ADDR")
        if env_bind:
            self.host = env_bind
        elif os.environ.get("SAGE_TLS_PROXY") == "1":
            self.host = "127.0.0.1"
        else:
            self.host = host
        self.port = port
        log_boot_posture("sage-store")
        # Disable client max size limit for large uploads (100GB+)
        self.app = web.Application(
            client_max_size=0,
            middlewares=[
                build_auth_middleware(),
                validate_api_request,
                cors_middleware,
            ],
        )

        # Load specs into app state
        try:
            from sage_api.loader import load_specs

            self.app["specs"] = load_specs()
        except ImportError:
            # Fallback for development if sage_api is not in path
            import sys

            possible_roots = [
                Path(__file__).parent.parent.parent,
                Path(__file__).parent.parent,
                Path.cwd(),
            ]

            specs_loaded = False
            for root in possible_roots:
                if (root / "sage_api").is_dir():
                    sys.path.append(str(root))
                    try:
                        from sage_api.loader import load_specs

                        self.app["specs"] = load_specs()
                        specs_loaded = True
                        break
                    except Exception:
                        continue

            if not specs_loaded:
                logger.error("Failed to load API specs from any possible location")
                self.app["specs"] = {}

        self.runner = None
        self._setup_routes()

    def _setup_routes(self):
        # Sage API routes
        self.app.router.add_post("/artifact/upload", self.handle_upload)
        self.app.router.add_get("/artifact/download/{path:.*}", self.handle_download)
        self.app.router.add_get("/artifact/manifest/{path:.*}", self.handle_manifest)
        self.app.router.add_get("/artifact/list", self.handle_list)

        self.app.router.add_post("/log/{task_id}/append", self.handle_log_append)
        self.app.router.add_get("/log/{task_id}", self.handle_log_get)

        # Legacy/Internal routes
        self.app.router.add_get("/health", self.handle_health)
        # TLS bootstrap — same fingerprint as sage-server when both sit
        # behind the same Caddy CA. 404s when SAGE_TLS_CA_PATH is unset.
        self.app.router.add_get("/ca.pem", handle_ca_pem)

        # Backwards compatibility
        self.app.router.add_post("/artifacts/upload", self.handle_upload)
        self.app.router.add_get("/artifacts/download/{path:.*}", self.handle_download)
        self.app.router.add_get("/artifacts/list", self.handle_list)
        self.app.router.add_delete("/artifacts/{path:.*}", self.handle_delete)
        self.app.router.add_post("/logs/{task_id}/append", self.handle_log_append)
        self.app.router.add_get("/logs/{task_id}", self.handle_log_get)

    async def handle_health(self, request):
        """Health check with cheap disk-space monitoring.

        Keep this route independent of artifact enumeration. Cluster discovery
        and deployment health checks call it frequently, so it must remain fast
        on large or busy artifact volumes.
        """
        try:
            disk_usage = shutil.disk_usage(self.storage_manager.base_path)
            total_gb = disk_usage.total / (1024**3)
            free_gb = disk_usage.free / (1024**3)
            used_gb = disk_usage.used / (1024**3)
            pct_free = (disk_usage.free / disk_usage.total) * 100

            status = (
                "ok" if pct_free > 10 else "warning" if pct_free > 5 else "critical"
            )

            response_data = {
                "status": status,
                "service": "sage-store",
                "disk": {
                    "total_gb": round(total_gb, 2),
                    "used_gb": round(used_gb, 2),
                    "free_gb": round(free_gb, 2),
                    "pct_free": round(pct_free, 1),
                },
                "artifacts": None,
                "artifacts_counted": False,
            }

            # Add Azure info if available
            if hasattr(self.storage_manager, "azure_region"):
                response_data["azure_region"] = getattr(
                    self.storage_manager, "azure_region"
                )

            return web.json_response(response_data)
        except Exception as e:
            logger.error(f"Health check failed: {e}")
            return web.json_response(
                {"status": "error", "service": "sage-store", "message": str(e)},
                status=500,
            )

    async def handle_upload(self, request):
        """
        Handle artifact upload with streaming support.
        Expects multipart/form-data.
        'sub_dir' can be a query param or a form field (must appear before 'file' field).
        """
        try:
            reader = await request.multipart()
        except (AssertionError, TypeError):
            return web.json_response(
                {"status": "error", "message": "Multipart content required"}, status=400
            )

        # Check query param for sub_dir first
        sub_dir = request.query.get("sub_dir")
        filename = None
        relative_path = None

        file_path = None

        while True:
            part = await reader.next()
            if part is None:
                break

            if part.name == "sub_dir":
                # Only use form field if query param wasn't set
                if not sub_dir:
                    sub_dir = (await part.read()).decode("utf-8")

            elif part.name == "file":
                filename = part.filename
                if not filename:
                    return web.json_response(
                        {"status": "error", "message": "No filename provided"},
                        status=400,
                    )

                # We have the filename and potentially sub_dir, prepare path
                try:
                    file_path, relative_path = self.storage_manager.prepare_save_path(
                        filename, sub_dir
                    )
                except ValueError as e:
                    logger.warning(
                        f"Rejected upload (filename={filename!r}, sub_dir={sub_dir!r}): {e}"
                    )
                    return web.json_response(
                        {"status": "error", "message": f"Invalid path: {e}"},
                        status=400,
                    )

                logger.info(f"Receiving streaming upload for {relative_path}")

                import time

                start_time = time.time()
                bytes_received = 0

                # Stream to file using StorageManager.stream_artifact
                try:

                    async def chunk_generator():
                        nonlocal bytes_received
                        while True:
                            chunk = await part.read_chunk()
                            if not chunk:
                                break
                            bytes_received += len(chunk)
                            yield chunk

                    await self.storage_manager.stream_artifact(
                        filename, chunk_generator(), sub_dir
                    )

                    duration = time.time() - start_time
                    if duration > 0:
                        throughput_mbs = (bytes_received / (1024 * 1024)) / duration
                        logger.info(
                            f"Upload complete: {relative_path}. "
                            f"Size: {bytes_received / (1024 * 1024):.2f} MB, "
                            f"Duration: {duration:.2f}s, "
                            f"Throughput: {throughput_mbs:.2f} MB/s"
                        )
                except Exception as e:
                    logger.error(f"Error writing file {relative_path}: {e}")
                    # Clean up partial file (StorageManager doesn't do this on error in stream_artifact yet)
                    file_path = self.storage_manager.base_path / relative_path
                    if file_path.exists():
                        os.remove(file_path)
                    return web.json_response(
                        {"status": "error", "message": f"Upload failed: {e}"},
                        status=500,
                    )

        if not relative_path:
            return web.json_response(
                {"status": "error", "message": "No file field found"}, status=400
            )

        # If using Azure storage, sync to blob
        if hasattr(self.storage_manager, "upload_from_file"):
            try:
                self.storage_manager.upload_from_file(file_path, relative_path)
            except Exception as e:
                logger.error(f"Azure sync failed for {relative_path}: {e}")
                # Don't fail the request - local cache is still valid

        # Construct the full URL for the client
        protocol = "https" if request.secure else "http"

        # Use ADVERTISE_IP if available to ensure reachable URLs for remote agents
        adv_ip = os.environ.get("ADVERTISE_IP")
        if adv_ip:
            # Preserve the port from request.host if present
            if ":" in request.host:
                port = request.host.split(":")[-1]
                host = f"{adv_ip}:{port}"
            else:
                host = adv_ip
        else:
            host = request.host

        download_url = f"{protocol}://{host}/artifacts/download/{relative_path}"

        logger.info(f"Upload complete: {relative_path}")

        return web.json_response(
            {"status": "ok", "path": relative_path, "url": download_url}
        )

    async def handle_download(self, request):
        """Handle artifact download with Range header support for resumable downloads."""
        path = request.match_info.get("path")
        if not path:
            return web.json_response(
                {"status": "error", "message": "No path provided"}, status=400
            )

        file_path = self.storage_manager.get_artifact_path(path)

        if not file_path:
            return web.json_response(
                {"status": "error", "message": "Artifact not found"}, status=404
            )

        # aiohttp.web.FileResponse automatically handles:
        # 1. Range headers (Partial Content 206)
        # 2. Content-Type guessing
        # 3. Efficient streaming (using sendfile where available)
        return web.FileResponse(file_path)

    async def handle_manifest(self, request):
        """Generate and serve artifact manifest (chunk hashes)."""
        path = request.match_info.get("path")
        if not path:
            return web.json_response(
                {"status": "error", "message": "No path provided"}, status=400
            )

        file_path = self.storage_manager.get_artifact_path(path)
        if not file_path:
            return web.json_response(
                {"status": "error", "message": "Artifact not found"}, status=404
            )

        try:
            from sage_api.utils import get_artifact_manifest

            manifest = get_artifact_manifest(file_path)
            return web.json_response({"status": "ok", "manifest": manifest})
        except Exception as e:
            logger.error(f"Error generating manifest for {path}: {e}")
            return web.json_response({"status": "error", "message": str(e)}, status=500)

    async def handle_list(self, request):
        """List available artifacts with details.

        Walking the artifact tree is sync filesystem I/O — offload to a worker
        thread so a slow disk doesn't block the event loop and stall every
        other request (heartbeats, log appends, downloads, etc.) on this
        process.

        Results are capped at `limit` entries (default 1000). Set `limit=0`
        for unlimited. The walk stops as soon as the cap is reached, so a
        scoped or capped listing returns in milliseconds even on stores with
        tens of thousands of files.
        """
        sub_dir = request.query.get("sub_dir") or request.query.get("prefix")
        try:
            limit_raw = int(request.query.get("limit", "1000"))
        except ValueError:
            limit_raw = 1000
        limit = None if limit_raw <= 0 else limit_raw

        files = await asyncio.to_thread(
            self.storage_manager.list_artifacts,
            sub_dir,
            include_details=True,
            limit=limit,
        )
        truncated = limit is not None and len(files) >= limit
        return web.json_response(
            {
                "status": "ok",
                "files": files,
                "count": len(files),
                "truncated": truncated,
                "limit": limit,
            }
        )

    async def handle_delete(self, request):
        """Delete an artifact by path."""
        path = request.match_info.get("path")
        if not path:
            return web.json_response(
                {"status": "error", "message": "No path provided"}, status=400
            )

        deleted = self.storage_manager.delete_artifact(path)
        if deleted:
            return web.json_response({"status": "ok", "path": path})
        else:
            return web.json_response(
                {"status": "error", "message": "Artifact not found"}, status=404
            )

    async def handle_log_append(self, request):
        """Append log data for a task."""
        task_id = request.match_info.get("task_id")
        data = await request.text()

        if not data:
            return web.json_response(
                {"status": "error", "message": "No data provided"}, status=400
            )

        try:
            await self.storage_manager.append_log(task_id, data)
        except ValueError as e:
            logger.warning(f"Rejected log append for task_id={task_id!r}: {e}")
            return web.json_response(
                {"status": "error", "message": f"Invalid task id: {e}"}, status=400
            )
        return web.json_response({"status": "ok"})

    async def handle_log_get(self, request):
        """Get or stream task logs."""
        task_id = request.match_info.get("task_id")
        log_path = self.storage_manager.get_log_path(task_id)

        if not log_path:
            return web.json_response(
                {"status": "error", "message": "Log not found"}, status=404
            )

        return web.FileResponse(log_path)

    async def start(self):
        """Start the HTTP server."""
        self.runner = web.AppRunner(self.app)
        await self.runner.setup()
        site = web.TCPSite(self.runner, self.host, self.port)
        await site.start()
        logger.info(f"Sage Store HTTP server listening on {self.host}:{self.port}")

    async def stop(self):
        """Stop the HTTP server."""
        if self.runner:
            await self.runner.cleanup()
            logger.info("Sage Store HTTP server stopped")
