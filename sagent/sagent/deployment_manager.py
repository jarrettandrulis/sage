"""
Local deployment manager for sagent.

Manages persistent container deployments from a local YAML manifest.
Runs BEFORE server registration to bootstrap infrastructure services
(e.g. postgres, sage-server, sage-store).

Deployments are independent of the sage server — they start on boot,
restart on failure, and survive server outages.
"""

import asyncio
import json
import logging
import subprocess
import socket
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

logger = logging.getLogger("sagent.deployments")

DEFAULT_MANIFEST_PATH = "/etc/sage/deployments.yaml"


class Deployment:
    """Represents a single managed container deployment."""

    def __init__(self, config: Dict[str, Any]):
        self.name: str = config["name"]
        self.image: str = config["image"]
        self.restart_policy: str = config.get("restart", "always")
        self.env: Dict[str, str] = config.get("env", {})
        self.volumes: List[str] = config.get("volumes", [])
        self.ports: List[str] = [str(p) for p in config.get("ports", [])]
        self.command: Optional[List[str]] = config.get("command")
        self.depends_on: List[str] = config.get("depends_on", [])
        self.health_check: Optional[Dict[str, Any]] = config.get("health_check")
        self.memory_limit: Optional[str] = config.get("memory_limit")
        self.network: Optional[str] = config.get("network")

        # Runtime state
        self.running = False
        self.restart_count = 0
        self.last_started: Optional[datetime] = None
        self.healthy = False
        self._task: Optional[asyncio.Task] = None

    @property
    def container_name(self) -> str:
        return f"sage-deploy-{self.name}"

    def __repr__(self) -> str:
        return f"Deployment({self.name}, image={self.image}, running={self.running})"


class DeploymentManager:
    """
    Manages local container deployments from a YAML manifest.

    Lifecycle:
    1. Load manifest on sagent startup
    2. Start deployments in dependency order
    3. Wait for health checks before proceeding
    4. Monitor and restart failed containers
    5. Clean shutdown on sagent stop
    """

    def __init__(self, manifest_path: str = DEFAULT_MANIFEST_PATH):
        self.manifest_path = Path(manifest_path)
        self.deployments: Dict[str, Deployment] = {}
        self.running = False
        self._monitor_task: Optional[asyncio.Task] = None
        self._zeroconf = None
        self._mdns_infos: List[Any] = []

    def load_manifest(self) -> bool:
        """Load deployment definitions from YAML manifest."""
        if not self.manifest_path.exists():
            logger.debug(f"No deployment manifest at {self.manifest_path}")
            return False

        try:
            with open(self.manifest_path) as f:
                data = yaml.safe_load(f)

            if not data or "deployments" not in data:
                logger.debug("Empty or invalid deployment manifest")
                return False

            for config in data["deployments"]:
                dep = Deployment(config)
                self.deployments[dep.name] = dep

            logger.info(
                f"Loaded {len(self.deployments)} deployment(s) from {self.manifest_path}"
            )
            return True
        except Exception as e:
            logger.error(f"Failed to load deployment manifest: {e}")
            return False

    async def start_all(self) -> bool:
        """
        Start all deployments in dependency order.
        Waits for health checks before starting dependents.
        Returns True if all deployments started successfully.
        """
        self.running = True

        if not self.deployments:
            return True

        # Topological sort by depends_on
        order = self._resolve_order()
        logger.info(f"Starting deployments in order: {[d.name for d in order]}")

        for dep in order:
            if not self.running:
                return False

            # Wait for dependencies to be healthy
            for dep_name in dep.depends_on:
                parent = self.deployments.get(dep_name)
                if parent:
                    logger.info(
                        f"Waiting for {dep_name} to be healthy "
                        f"before starting {dep.name}..."
                    )
                    if not await self._wait_for_healthy(parent, timeout=60):
                        logger.error(
                            f"Dependency {dep_name} not healthy, "
                            f"starting {dep.name} anyway"
                        )

            await self._start_deployment(dep)

        # Start background monitor
        self._monitor_task = asyncio.create_task(self._monitor_loop())

        # If we deployed sage-server and it's healthy, announce via mDNS
        # so all nodes on the LAN auto-discover this server.
        server_dep = self.deployments.get("sage-server")
        store_dep = self.deployments.get("sage-store")
        if server_dep and server_dep.running:
            # Wait for server to be healthy before announcing
            if await self._wait_for_healthy(server_dep, timeout=60):
                await self._start_mdns_announcer(server_dep, store_dep)
            else:
                logger.warning("sage-server not healthy, skipping mDNS announcement")

        logger.info("All deployments started")
        return True

    async def _start_mdns_announcer(
        self,
        server_dep: Deployment,
        store_dep: Optional[Deployment] = None,
    ):
        """Announce sage-server (and optionally sage-store) via mDNS."""
        try:
            from zeroconf import ServiceInfo
            from zeroconf.asyncio import AsyncZeroconf

            # Detect LAN IP
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("8.8.8.8", 80))
            local_ip = s.getsockname()[0]
            s.close()

            self._zeroconf = AsyncZeroconf()  # type: ignore[assignment]

            # Parse server port from deployment config
            server_port = 54321
            for p in server_dep.ports:
                try:
                    host_port = str(p).split(":")[0]
                    server_port = int(host_port)
                    break
                except (ValueError, IndexError):
                    pass

            server_info = ServiceInfo(
                "_sage._tcp.local.",
                "Sage Server._sage._tcp.local.",
                addresses=[socket.inet_aton(local_ip)],
                port=server_port,
                properties={b"version": b"1.0"},
                server=f"{socket.gethostname()}.local.",
            )
            await self._zeroconf.async_register_service(  # type: ignore[attr-defined]
                server_info, allow_name_change=True
            )
            self._mdns_infos.append(server_info)
            logger.info(f"mDNS: announcing Sage Server at {local_ip}:{server_port}")

            # Announce store if deployed
            if store_dep:
                store_port = 54322
                for p in store_dep.ports:
                    try:
                        host_port = str(p).split(":")[0]
                        store_port = int(host_port)
                        break
                    except (ValueError, IndexError):
                        pass

                store_info = ServiceInfo(
                    "_sage-store._tcp.local.",
                    "Sage Store._sage-store._tcp.local.",
                    addresses=[socket.inet_aton(local_ip)],
                    port=store_port,
                    properties={b"version": b"1.0"},
                    server=f"{socket.gethostname()}.local.",
                )
                await self._zeroconf.async_register_service(  # type: ignore[attr-defined]
                    store_info, allow_name_change=True
                )
                self._mdns_infos.append(store_info)
                logger.info(f"mDNS: announcing Sage Store at {local_ip}:{store_port}")

        except ImportError as e:
            logger.warning(f"zeroconf not installed, skipping mDNS: {e}")
        except Exception as e:
            logger.warning(
                f"mDNS announcer failed: {type(e).__name__}: {e}", exc_info=True
            )

    async def _stop_mdns_announcer(self):
        """Unregister mDNS services."""
        if self._zeroconf:
            try:
                for info in self._mdns_infos:
                    await self._zeroconf.async_unregister_service(info)
                await self._zeroconf.async_close()
                logger.info("mDNS announcer stopped")
            except Exception as e:
                logger.debug(f"mDNS cleanup error: {e}")
            self._zeroconf = None
            self._mdns_infos = []

    async def stop_all(self):
        """Stop the deployment monitor but leave containers running.

        Deployment containers are persistent — they survive sagent
        restarts, upgrades, and crashes. Only explicit `podman stop`
        or a full system shutdown stops them.
        """
        self.running = False

        await self._stop_mdns_announcer()

        if self._monitor_task:
            self._monitor_task.cancel()
            try:
                await self._monitor_task
            except asyncio.CancelledError:
                pass

        logger.info(
            f"Deployment monitor stopped. "
            f"{len(self.deployments)} container(s) continue running."
        )

    async def _start_deployment(self, dep: Deployment):
        """Start a single deployment container."""
        # Check if already running from a previous sagent session
        if await self._is_container_running(dep):
            dep.running = True
            dep.healthy = await self._check_health(dep)
            logger.info(
                f"Deployment {dep.name} already running " f"(healthy={dep.healthy})"
            )
            return

        logger.info(f"Starting deployment: {dep.name} ({dep.image})")

        # Remove stopped container if present (but not running ones)
        await self._run_cmd(["podman", "rm", "-f", dep.container_name])

        # Determine if this is a local image or a registry image.
        # Images loaded via `podman load` get a localhost/ prefix.
        # We use --pull=never for local images to avoid podman treating
        # localhost/ as a registry URL.
        image = dep.image
        is_local = False

        # Check if image exists locally (try both with and without localhost/)
        check = await self._run_cmd(["podman", "image", "exists", image])
        if check.returncode == 0:
            is_local = True
        else:
            prefixed = f"localhost/{image}"
            check2 = await self._run_cmd(["podman", "image", "exists", prefixed])
            if check2.returncode == 0:
                image = prefixed
                is_local = True
                logger.debug(f"Resolved {dep.image} → {image}")

        # Build podman run command
        # Use --restart=always so containers survive sagent crashes/restarts.
        # The deployment manager monitors health but podman handles restarts.
        cmd = [
            "podman",
            "run",
            "-d",
            "--name",
            dep.container_name,
            "--restart",
            "always",
        ]

        # For local images, prevent podman from trying to pull from a registry
        if is_local:
            cmd.extend(["--pull", "never"])

        # Environment variables
        for k, v in dep.env.items():
            cmd.extend(["-e", f"{k}={v}"])

        # Volumes
        for vol in dep.volumes:
            cmd.extend(["-v", vol])

        # Network: use host networking on Linux to avoid netavark/nftables
        # dependency. Port bindings are ignored with host networking (all
        # container ports are directly on the host).
        import platform

        if dep.network:
            cmd.extend(["--network", dep.network])
        elif platform.system() == "Linux":
            cmd.extend(["--network", "host"])
        else:
            # Non-Linux: use port bindings with default bridge network
            for port in dep.ports:
                cmd.extend(["-p", str(port)])

        # Memory limit
        if dep.memory_limit:
            cmd.extend(["--memory", dep.memory_limit])

        # Image (use resolved name)
        cmd.append(image)

        # Command override
        if dep.command:
            cmd.extend(dep.command)

        # Longer timeout for first run (image pull can be slow)
        result = await self._run_cmd(cmd, timeout=120)
        if result.returncode == 0:
            dep.running = True
            dep.last_started = datetime.now()
            logger.info(
                f"Deployment {dep.name} started (container {dep.container_name})"
            )
        else:
            # Filter out image pull progress from stderr — only log actual errors
            stderr_lines = [
                ln
                for ln in (result.stderr or "").strip().split("\n")
                if ln
                and not ln.startswith("Trying to pull")
                and not ln.startswith("Getting image")
                and not ln.startswith("Copying blob")
                and not ln.startswith("Copying config")
                and not ln.startswith("Writing manifest")
            ]
            error_msg = "\n".join(stderr_lines) or result.stderr
            logger.error(f"Failed to start {dep.name}: {error_msg}")
            dep.running = False

    async def _stop_deployment(self, dep: Deployment):
        """Stop a deployment container."""
        logger.info(f"Stopping deployment: {dep.name}")
        await self._run_cmd(["podman", "stop", "-t", "30", dep.container_name])
        await self._run_cmd(["podman", "rm", "-f", dep.container_name])
        dep.running = False
        dep.healthy = False

    async def _check_health(self, dep: Deployment) -> bool:
        """Check if a deployment is healthy."""
        if not dep.health_check:
            # No health check configured — check if container is running
            result = await self._run_cmd(
                [
                    "podman",
                    "inspect",
                    "--format",
                    "{{.State.Running}}",
                    dep.container_name,
                ]
            )
            return result.returncode == 0 and "true" in result.stdout.lower()

        hc = dep.health_check

        # HTTP health check
        if "http" in hc:
            try:
                result = await self._run_cmd(
                    [
                        "curl",
                        "-sf",
                        "--max-time",
                        str(hc.get("timeout", 5)),
                        hc["http"],
                    ],
                    timeout=hc.get("timeout", 5) + 2,
                )
                return result.returncode == 0
            except Exception:
                return False

        # Command health check
        if "command" in hc:
            try:
                result = await self._run_cmd(
                    ["podman", "exec", dep.container_name, "sh", "-c", hc["command"]],
                    timeout=hc.get("timeout", 10),
                )
                return result.returncode == 0
            except Exception:
                return False

        return False

    async def _wait_for_healthy(self, dep: Deployment, timeout: int = 60) -> bool:
        """Wait for a deployment to become healthy."""
        interval = dep.health_check.get("interval", 5) if dep.health_check else 3
        deadline = time.time() + timeout

        while time.time() < deadline and self.running:
            if await self._check_health(dep):
                dep.healthy = True
                logger.info(f"Deployment {dep.name} is healthy")
                return True
            await asyncio.sleep(interval)

        logger.warning(f"Deployment {dep.name} not healthy after {timeout}s")
        return False

    async def _monitor_loop(self):
        """Monitor deployments and restart failed ones."""
        logger.info("Deployment monitor started")

        while self.running:
            try:
                await asyncio.sleep(15)

                for dep in self.deployments.values():
                    if not self.running:
                        break
                    if dep.restart_policy == "never":
                        continue

                    is_running = await self._is_container_running(dep)

                    if not is_running and dep.running:
                        # Container died — restart it
                        dep.running = False
                        dep.healthy = False
                        dep.restart_count += 1

                        # Exponential backoff: 2s, 4s, 8s, ... max 60s
                        delay = min(2 ** min(dep.restart_count, 6), 60)
                        logger.warning(
                            f"Deployment {dep.name} died "
                            f"(restart #{dep.restart_count}), "
                            f"restarting in {delay}s..."
                        )
                        await asyncio.sleep(delay)

                        if self.running:
                            await self._start_deployment(dep)

                    elif is_running and not dep.healthy:
                        # Check if it became healthy
                        if await self._check_health(dep):
                            dep.healthy = True
                            dep.restart_count = 0  # Reset backoff on healthy

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Deployment monitor error: {e}")
                await asyncio.sleep(10)

        logger.info("Deployment monitor stopped")

    async def _is_container_running(self, dep: Deployment) -> bool:
        """Check if a container is running."""
        result = await self._run_cmd(
            ["podman", "inspect", "--format", "{{.State.Running}}", dep.container_name]
        )
        return result.returncode == 0 and "true" in result.stdout.lower()

    def _resolve_order(self) -> List[Deployment]:
        """Topological sort of deployments by depends_on."""
        visited = set()
        order = []

        def visit(name: str):
            if name in visited:
                return
            visited.add(name)
            dep = self.deployments.get(name)
            if not dep:
                return
            for parent_name in dep.depends_on:
                visit(parent_name)
            order.append(dep)

        for name in self.deployments:
            visit(name)

        return order

    async def _run_cmd(
        self, cmd: List[str], timeout: int = 30
    ) -> subprocess.CompletedProcess:
        """Run a command asynchronously."""
        try:
            result = await asyncio.to_thread(
                subprocess.run,
                cmd,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            return result
        except subprocess.TimeoutExpired:
            return subprocess.CompletedProcess(
                cmd, returncode=1, stdout="", stderr="timeout"
            )
        except Exception as e:
            return subprocess.CompletedProcess(
                cmd, returncode=1, stdout="", stderr=str(e)
            )

    def get_status(self) -> List[Dict[str, Any]]:
        """Get status of all deployments."""
        return [
            {
                "name": dep.name,
                "image": dep.image,
                "container": dep.container_name,
                "running": dep.running,
                "healthy": dep.healthy,
                "restart_count": dep.restart_count,
                "last_started": (
                    dep.last_started.isoformat() if dep.last_started else None
                ),
            }
            for dep in self._resolve_order()
        ]
