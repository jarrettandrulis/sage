"""
PostgreSQL backend implementing DatabaseBackend interface.
Uses asyncpg for native async connection pooling.
"""

import json
import logging
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

try:
    import asyncpg
except ImportError:
    asyncpg = None

from .backend import DatabaseBackend

logger = logging.getLogger(__name__)


class PostgresBackend(DatabaseBackend):
    """
    PostgreSQL implementation of DatabaseBackend.
    Uses asyncpg for native async database operations with connection pooling.
    """

    def __init__(self, database_url: str):
        """
        Initialize PostgreSQL backend.

        Args:
            database_url: PostgreSQL connection URL.
        """
        if asyncpg is None:
            raise ImportError(
                "asyncpg is required for PostgreSQL backend. Install with: pip install asyncpg"
            )

        self.database_url = database_url
        self.pool: Optional[asyncpg.Pool] = None

    @property
    def _pool(self) -> "asyncpg.Pool":
        """Get the connection pool, ensuring it is initialized."""
        assert (
            self.pool is not None
        ), "PostgresBackend connection pool is not initialized"
        return self.pool

    # =========================================================================
    # Connection Management
    # =========================================================================

    async def connect(self) -> None:
        """Establish connection pool and create tables."""
        self.pool = await asyncpg.create_pool(
            self.database_url, min_size=2, max_size=20, command_timeout=60
        )
        await self._create_tables()
        logger.info("PostgreSQL connection pool established")

    async def close(self) -> None:
        """Close connection pool."""
        if self.pool:
            await self.pool.close()
            logger.info("PostgreSQL connection pool closed")

    async def is_connected(self) -> bool:
        return self.pool is not None and not self.pool._closed

    async def _create_tables(self):
        """Create tables if they don't exist."""
        async with self._pool.acquire() as conn:
            await conn.execute("""
            CREATE TABLE IF NOT EXISTS hosts (
                worker_id TEXT PRIMARY KEY,
                last_checkin TIMESTAMP,
                is_active BOOLEAN,
                ip_address TEXT,
                hostname TEXT,
                ram_gb REAL,
                vram_gb REAL,
                available_vram_gb REAL,
                storage_gb REAL,
                cpu_cores INTEGER,
                gpu_class TEXT,
                gpu_manufacturer TEXT,
                cpu_speed_ghz REAL,
                gpu_speed_mhz REAL,
                memory_bandwidth_gbps REAL,
                additional_info TEXT,
                sagent_version TEXT,
                macos_vms BOOLEAN DEFAULT FALSE,
                cuda_version TEXT,
                rocm_version TEXT,
                labels TEXT,
                cordoned BOOLEAN NOT NULL DEFAULT FALSE
            )
            """)

            await conn.execute("""
            CREATE TABLE IF NOT EXISTS config (
                key TEXT PRIMARY KEY,
                value TEXT,
                updated_at TIMESTAMP
            )
            """)

            await conn.execute("""
            CREATE TABLE IF NOT EXISTS tasks (
                task_id TEXT PRIMARY KEY,
                job_name TEXT,
                project_name TEXT,
                status TEXT,
                exit_code INTEGER,
                assigned_node_id TEXT,
                package_location TEXT,
                type TEXT DEFAULT 'JOB',
                count INTEGER DEFAULT 1,
                required_cpu_cores INTEGER,
                required_ram_gb REAL,
                required_gpu_type TEXT,
                required_vram_gb REAL,
                required_cuda_version TEXT,
                required_rocm_version TEXT,
                priority INTEGER DEFAULT 0,
                volumes TEXT,
                artifacts TEXT,
                max_retries INTEGER DEFAULT 0,
                retry_count INTEGER DEFAULT 0,
                retry_delay_seconds INTEGER DEFAULT 5,
                progress INTEGER,
                progress_message TEXT,
                completion_status TEXT,
                heartbeat TIMESTAMP,
                updated_at TIMESTAMP,
                created_at TIMESTAMP,
                depends_on TEXT,
                checkpoint_interval_minutes INTEGER,
                node_count INTEGER DEFAULT 1,
                node_rank INTEGER,
                master_addr TEXT,
                input_artifacts TEXT,
                output_artifacts TEXT,
                metrics TEXT,
                affinity TEXT,
                failure_reason TEXT,
                started_at TIMESTAMP,
                scheduled_at TIMESTAMP,
                max_parallel_tasks INTEGER,
                env TEXT,
                timeout_minutes INTEGER,
                parent_task_id TEXT,
                master_key TEXT,
                ports TEXT,
                execution_mode TEXT NOT NULL DEFAULT 'container',
                restart_policy TEXT,
                health_check TEXT,
                health_endpoint TEXT,
                ready BOOLEAN,
                image TEXT
            )
            """)

            await conn.execute("""
            CREATE TABLE IF NOT EXISTS jobs_metadata (
                project_name TEXT PRIMARY KEY,
                latest_hash TEXT,
                package_url TEXT,
                version INTEGER,
                updated_at TIMESTAMP
            )
            """)

            await conn.execute("""
            CREATE TABLE IF NOT EXISTS secrets (
                project_name TEXT,
                key TEXT,
                value TEXT,
                updated_at TIMESTAMP,
                PRIMARY KEY (project_name, key)
            )
            """)

            await conn.execute("""
            CREATE TABLE IF NOT EXISTS project_state (
                project_name TEXT,
                key TEXT,
                value TEXT,
                updated_at TIMESTAMP,
                PRIMARY KEY (project_name, key)
            )
            """)

            await conn.execute("""
            CREATE TABLE IF NOT EXISTS swarm_pieces (
                artifact_id TEXT,
                worker_id TEXT,
                piece_index INTEGER,
                ip_address TEXT,
                port INTEGER,
                updated_at TIMESTAMP,
                PRIMARY KEY (artifact_id, worker_id, piece_index)
            )
            """)

            await conn.execute("""
            CREATE TABLE IF NOT EXISTS host_metrics (
                id SERIAL PRIMARY KEY,
                worker_id TEXT NOT NULL,
                timestamp TIMESTAMP NOT NULL,
                cpu_percent REAL,
                ram_percent REAL,
                gpu_percent REAL,
                vram_percent REAL,
                disk_usage_percent REAL,
                network_throughput_mbps REAL,
                disk_throughput_mbps REAL
            )
            """)

            await conn.execute("""
            CREATE TABLE IF NOT EXISTS schedules (
                schedule_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                project_name TEXT,
                cron_expression TEXT NOT NULL,
                job_template TEXT NOT NULL,
                is_active BOOLEAN DEFAULT TRUE,
                last_run_at TIMESTAMP,
                next_run_at TIMESTAMP,
                run_count INTEGER DEFAULT 0,
                max_runs INTEGER,
                created_at TIMESTAMP,
                updated_at TIMESTAMP
            )
            """)

            await conn.execute("""
            CREATE TABLE IF NOT EXISTS task_metrics (
                id SERIAL PRIMARY KEY,
                task_id TEXT NOT NULL,
                timestamp TIMESTAMP NOT NULL,
                cpu_percent REAL,
                memory_mb REAL,
                memory_limit_mb REAL,
                gpu_memory_mb REAL,
                gpu_util_percent REAL
            )
            """)

            # Create indexes for common queries
            await conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_host_metrics_worker ON host_metrics(worker_id)"
            )
            await conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_host_metrics_timestamp ON host_metrics(timestamp)"
            )
            await conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_tasks_status ON tasks(status)"
            )
            await conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_tasks_project ON tasks(project_name)"
            )
            await conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_tasks_node ON tasks(assigned_node_id)"
            )
            await conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_hosts_active ON hosts(is_active)"
            )
            await conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_state_project ON project_state(project_name)"
            )
            await conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_swarm_artifact ON swarm_pieces(artifact_id)"
            )
            await conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_schedules_active ON schedules(is_active)"
            )
            await conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_schedules_next_run ON schedules(next_run_at)"
            )
            # Composite index for get_next_task: covers the critical
            # WHERE status='CREATED' ORDER BY priority DESC, created_at ASC path
            await conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_tasks_scheduling ON tasks(status, priority DESC, created_at ASC) WHERE status = 'CREATED'"
            )
            # Composite index for concurrency subquery and used_resources CTE
            await conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_tasks_project_status ON tasks(project_name, status)"
            )
            # Composite index for heartbeat-based reaper
            await conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_tasks_active_heartbeat ON tasks(status, heartbeat) WHERE status IN ('STARTED', 'RUNNING')"
            )
            # Task metrics indexes
            await conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_task_metrics_task ON task_metrics(task_id, timestamp)"
            )

            # Add missing columns if they don't exist (manual migration)
            try:
                # Hosts table columns
                await conn.execute(
                    "ALTER TABLE hosts ADD COLUMN IF NOT EXISTS cuda_version TEXT"
                )
                await conn.execute(
                    "ALTER TABLE hosts ADD COLUMN IF NOT EXISTS rocm_version TEXT"
                )
                await conn.execute(
                    "ALTER TABLE hosts ADD COLUMN IF NOT EXISTS labels TEXT"
                )
                await conn.execute(
                    "ALTER TABLE hosts ADD COLUMN IF NOT EXISTS macos_vms BOOLEAN DEFAULT FALSE"
                )
                await conn.execute(
                    "ALTER TABLE hosts ADD COLUMN IF NOT EXISTS vram_gb REAL"
                )
                await conn.execute(
                    "ALTER TABLE hosts ADD COLUMN IF NOT EXISTS available_vram_gb REAL"
                )
                await conn.execute(
                    "ALTER TABLE hosts ADD COLUMN IF NOT EXISTS storage_gb REAL"
                )
                await conn.execute(
                    "ALTER TABLE hosts ADD COLUMN IF NOT EXISTS gpu_class TEXT"
                )
                await conn.execute(
                    "ALTER TABLE hosts ADD COLUMN IF NOT EXISTS gpu_manufacturer TEXT"
                )
                await conn.execute(
                    "ALTER TABLE hosts ADD COLUMN IF NOT EXISTS cpu_speed_ghz REAL"
                )
                await conn.execute(
                    "ALTER TABLE hosts ADD COLUMN IF NOT EXISTS gpu_speed_mhz REAL"
                )
                await conn.execute(
                    "ALTER TABLE hosts ADD COLUMN IF NOT EXISTS memory_bandwidth_gbps REAL"
                )
                await conn.execute(
                    "ALTER TABLE hosts ADD COLUMN IF NOT EXISTS additional_info TEXT"
                )
                await conn.execute(
                    "ALTER TABLE hosts ADD COLUMN IF NOT EXISTS sagent_version TEXT"
                )
                await conn.execute(
                    "ALTER TABLE hosts ADD COLUMN IF NOT EXISTS reboot_requested BOOLEAN DEFAULT FALSE"
                )
                await conn.execute(
                    "ALTER TABLE hosts ADD COLUMN IF NOT EXISTS cordoned BOOLEAN NOT NULL DEFAULT FALSE"
                )

                # Tasks table columns
                await conn.execute(
                    "ALTER TABLE tasks ADD COLUMN IF NOT EXISTS required_cuda_version TEXT"
                )
                await conn.execute(
                    "ALTER TABLE tasks ADD COLUMN IF NOT EXISTS required_rocm_version TEXT"
                )
                await conn.execute(
                    "ALTER TABLE tasks ADD COLUMN IF NOT EXISTS failure_reason TEXT"
                )
                await conn.execute(
                    "ALTER TABLE tasks ADD COLUMN IF NOT EXISTS started_at TIMESTAMP"
                )
                await conn.execute(
                    "ALTER TABLE tasks ADD COLUMN IF NOT EXISTS scheduled_at TIMESTAMP"
                )
                await conn.execute(
                    "ALTER TABLE tasks ADD COLUMN IF NOT EXISTS max_parallel_tasks INTEGER"
                )
                await conn.execute(
                    "ALTER TABLE tasks ADD COLUMN IF NOT EXISTS depends_on TEXT"
                )
                await conn.execute(
                    "ALTER TABLE tasks ADD COLUMN IF NOT EXISTS checkpoint_interval_minutes INTEGER"
                )
                await conn.execute(
                    "ALTER TABLE tasks ADD COLUMN IF NOT EXISTS node_count INTEGER DEFAULT 1"
                )
                await conn.execute(
                    "ALTER TABLE tasks ADD COLUMN IF NOT EXISTS node_rank INTEGER"
                )
                await conn.execute(
                    "ALTER TABLE tasks ADD COLUMN IF NOT EXISTS master_addr TEXT"
                )
                await conn.execute(
                    "ALTER TABLE tasks ADD COLUMN IF NOT EXISTS input_artifacts TEXT"
                )
                await conn.execute(
                    "ALTER TABLE tasks ADD COLUMN IF NOT EXISTS output_artifacts TEXT"
                )
                await conn.execute(
                    "ALTER TABLE tasks ADD COLUMN IF NOT EXISTS metrics TEXT"
                )
                await conn.execute(
                    "ALTER TABLE tasks ADD COLUMN IF NOT EXISTS affinity TEXT"
                )
                await conn.execute(
                    "ALTER TABLE tasks ADD COLUMN IF NOT EXISTS env TEXT"
                )
                await conn.execute(
                    "ALTER TABLE tasks ADD COLUMN IF NOT EXISTS timeout_minutes INTEGER"
                )
                await conn.execute(
                    "ALTER TABLE tasks ADD COLUMN IF NOT EXISTS execution_mode TEXT NOT NULL DEFAULT 'container'"
                )
                await conn.execute(
                    "ALTER TABLE tasks ADD COLUMN IF NOT EXISTS completion_status TEXT"
                )
                await conn.execute(
                    "ALTER TABLE tasks ADD COLUMN IF NOT EXISTS metrics_summary TEXT"
                )
                await conn.execute(
                    "ALTER TABLE tasks ADD COLUMN IF NOT EXISTS restart_policy TEXT"
                )
                await conn.execute(
                    "ALTER TABLE tasks ADD COLUMN IF NOT EXISTS health_check TEXT"
                )
                await conn.execute(
                    "ALTER TABLE tasks ADD COLUMN IF NOT EXISTS health_endpoint TEXT"
                )
                await conn.execute(
                    "ALTER TABLE tasks ADD COLUMN IF NOT EXISTS ready BOOLEAN"
                )
                await conn.execute(
                    "ALTER TABLE tasks ADD COLUMN IF NOT EXISTS image TEXT"
                )
                logger.info("Database schema migrations completed successfully")
            except Exception as e:
                logger.warning(f"Database schema migration warning: {e}")

        logger.debug("PostgreSQL tables created/verified")

    # =========================================================================
    # Host Management
    # =========================================================================

    async def upsert_host(self, host_data: dict) -> bool:
        try:
            async with self._pool.acquire() as conn:
                labels_json = (
                    json.dumps(host_data.get("labels"))
                    if host_data.get("labels")
                    else None
                )
                await conn.execute(
                    """
                    INSERT INTO hosts (
                        worker_id, last_checkin, is_active, ip_address, hostname, ram_gb, vram_gb,
                        available_vram_gb, labels, storage_gb, cpu_cores, gpu_class, gpu_manufacturer,
                        cpu_speed_ghz, gpu_speed_mhz, memory_bandwidth_gbps, additional_info, sagent_version,
                        macos_vms, cuda_version, rocm_version
                    ) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, $14, $15, $16, $17, $18, $19, $20, $21)
                    ON CONFLICT (worker_id) DO UPDATE SET
                        last_checkin = EXCLUDED.last_checkin,
                        is_active = EXCLUDED.is_active,
                        ip_address = EXCLUDED.ip_address,
                        hostname = EXCLUDED.hostname,
                        ram_gb = EXCLUDED.ram_gb,
                        vram_gb = EXCLUDED.vram_gb,
                        available_vram_gb = COALESCE(EXCLUDED.available_vram_gb, hosts.available_vram_gb, EXCLUDED.vram_gb),
                        labels = COALESCE(EXCLUDED.labels, hosts.labels),
                        storage_gb = EXCLUDED.storage_gb,
                        cpu_cores = EXCLUDED.cpu_cores,
                        gpu_class = EXCLUDED.gpu_class,
                        gpu_manufacturer = EXCLUDED.gpu_manufacturer,
                        cpu_speed_ghz = EXCLUDED.cpu_speed_ghz,
                        gpu_speed_mhz = EXCLUDED.gpu_speed_mhz,
                        memory_bandwidth_gbps = EXCLUDED.memory_bandwidth_gbps,
                        additional_info = EXCLUDED.additional_info,
                        sagent_version = EXCLUDED.sagent_version,
                        macos_vms = EXCLUDED.macos_vms,
                        cuda_version = EXCLUDED.cuda_version,
                        rocm_version = EXCLUDED.rocm_version
                """,
                    host_data.get("worker_id"),
                    datetime.now(),
                    True,
                    host_data.get("ip_address"),
                    host_data.get("hostname", "unknown"),
                    host_data.get("ram_gb"),
                    host_data.get("vram_gb"),
                    host_data.get("available_vram_gb"),
                    labels_json,
                    host_data.get("storage_gb"),
                    host_data.get("cpu_cores"),
                    host_data.get("gpu_class"),
                    host_data.get("gpu_manufacturer"),
                    host_data.get("cpu_speed_ghz"),
                    host_data.get("gpu_speed_mhz"),
                    host_data.get("memory_bandwidth_gbps"),
                    host_data.get("additional_info"),
                    host_data.get("sagent_version"),
                    host_data.get("macos_vms", False),
                    host_data.get("cuda_version"),
                    host_data.get("rocm_version"),
                )

                # Store historical metrics if present
                metrics = host_data.get("metrics")
                if metrics:
                    # Calculate disk usage if possible
                    disk_usage = metrics.get("disk_usage_percent")

                    # Handle multiple GPUs by averaging load for historical view
                    gpu_load = 0.0
                    vram_usage = 0.0
                    gpus = metrics.get("gpus", [])
                    if gpus:
                        gpu_load = sum(g.get("load_percent", 0) for g in gpus) / len(
                            gpus
                        )
                        # VRAM % = (used / total) * 100
                        vram_used = sum(g.get("memory_used_mb", 0) for g in gpus)
                        vram_total = sum(g.get("memory_total_mb", 0) for g in gpus)
                        if vram_total > 0:
                            vram_usage = (vram_used / vram_total) * 100

                    await conn.execute(
                        """
                        INSERT INTO host_metrics (
                            worker_id, timestamp, cpu_percent, ram_percent, gpu_percent, vram_percent,
                            disk_usage_percent
                        ) VALUES ($1, $2, $3, $4, $5, $6, $7)
                        """,
                        host_data.get("worker_id"),
                        datetime.now(),
                        metrics.get("cpu_usage_percent"),
                        metrics.get("memory_usage_percent"),
                        gpu_load,
                        vram_usage,
                        disk_usage,
                    )

            return True
        except Exception as e:
            logger.error(f"Error upserting host: {e}")
            return False

    async def get_task_topology(self) -> List[Dict[str, Any]]:
        """
        Retrieve task dependencies and their current host assignments.
        """
        try:
            async with self._pool.acquire() as conn:
                rows = await conn.fetch("""
                    SELECT task_id, job_name, project_name, status, assigned_node_id, depends_on
                    FROM tasks
                    WHERE status != 'COMPLETED' AND status != 'CANCELLED'
                """)
                tasks = []
                for row in rows:
                    task = dict(row)
                    # Parse depends_on JSON list
                    if task["depends_on"]:
                        try:
                            task["depends_on"] = json.loads(task["depends_on"])
                        except Exception:
                            task["depends_on"] = []
                    else:
                        task["depends_on"] = []
                    tasks.append(task)
                return tasks
        except Exception as e:
            logger.error(f"Error getting task topology: {e}")
            return []

    async def get_node_topology(self) -> Dict[str, Any]:
        """
        Retrieve network connectivity and estimated latency between nodes.
        Currently returns nodes and edges.
        """
        try:
            hosts = await self.get_all_hosts(active_only=True)
            nodes = []
            for host in hosts:
                nodes.append(
                    {
                        "worker_id": host["worker_id"],
                        "hostname": host["hostname"],
                        "ip_address": host["ip_address"],
                        "is_active": host["is_active"],
                        "labels": json.loads(host["labels"]) if host["labels"] else {},
                    }
                )

            # Simple edge derivation: nodes in the same /24 subnet are "connected"
            edges = []
            for i, h1 in enumerate(nodes):
                for h2 in nodes[i + 1 :]:
                    ip1_parts = h1["ip_address"].split(".")
                    ip2_parts = h2["ip_address"].split(".")
                    if len(ip1_parts) == 4 and len(ip2_parts) == 4:
                        if ip1_parts[:3] == ip2_parts[:3]:
                            edges.append(
                                {
                                    "source": h1["worker_id"],
                                    "target": h2["worker_id"],
                                    "type": "lan",
                                    "latency_ms": 1.0,  # Estimated
                                }
                            )

            return {"nodes": nodes, "edges": edges}
        except Exception as e:
            logger.error(f"Error getting node topology: {e}")
            return {"nodes": [], "edges": []}

    async def get_historical_metrics(
        self, worker_id: str, minutes: int = 60
    ) -> List[Dict[str, Any]]:
        """
        Retrieve historical utilization data for a specific worker.
        """
        try:
            async with self._pool.acquire() as conn:
                start_time = datetime.now() - timedelta(minutes=minutes)
                rows = await conn.fetch(
                    """
                    SELECT timestamp, cpu_percent, ram_percent, gpu_percent, vram_percent, disk_usage_percent
                    FROM host_metrics
                    WHERE worker_id = $1 AND timestamp >= $2
                    ORDER BY timestamp ASC
                """,
                    worker_id,
                    start_time,
                )
                return [dict(row) for row in rows]
        except Exception as e:
            logger.error(f"Error getting historical metrics for {worker_id}: {e}")
            return []

    async def prune_historical_metrics(self, older_than_minutes: int = 60) -> int:
        """
        Remove historical metrics older than the specified threshold.
        """
        try:
            async with self._pool.acquire() as conn:
                cutoff = datetime.now() - timedelta(minutes=older_than_minutes)
                result = await conn.execute(
                    "DELETE FROM host_metrics WHERE timestamp < $1", cutoff
                )
                # result is "DELETE n"
                count = int(result.split(" ")[1])
                return count
        except Exception as e:
            logger.error(f"Error pruning historical metrics: {e}")
            return 0

    async def get_all_hosts(self, active_only: bool = False) -> List[Dict[str, Any]]:
        try:
            async with self._pool.acquire() as conn:
                if active_only:
                    rows = await conn.fetch(
                        "SELECT * FROM hosts WHERE is_active = TRUE"
                    )
                else:
                    rows = await conn.fetch("SELECT * FROM hosts")
                return [dict(row) for row in rows]
        except Exception as e:
            logger.error(f"Error querying hosts: {e}")
            return []

    async def update_host_labels(self, worker_id: str, labels: Dict[str, str]) -> bool:
        try:
            async with self._pool.acquire() as conn:
                # 1. Fetch current labels
                row = await conn.fetchrow(
                    "SELECT labels FROM hosts WHERE worker_id = $1", worker_id
                )
                if not row:
                    return False

                current_labels = {}
                if row["labels"]:
                    try:
                        current_labels = json.loads(row["labels"])
                    except Exception:
                        pass

                # 2. Merge labels
                current_labels.update(labels)
                labels_json = json.dumps(current_labels)

                # 3. Update database
                result = await conn.execute(
                    "UPDATE hosts SET labels = $1 WHERE worker_id = $2",
                    labels_json,
                    worker_id,
                )
                return "UPDATE 1" in result
        except Exception as e:
            logger.error(f"Error updating host labels for {worker_id}: {e}")
            return False

    async def set_host_cordoned(self, worker_id: str, cordoned: bool) -> bool:
        """Mark a host as cordoned (unschedulable) or uncordon it.

        Cordoned hosts are skipped by the scheduler for new task assignments.
        Tasks already running on the host continue to completion.
        """
        try:
            async with self._pool.acquire() as conn:
                result = await conn.execute(
                    "UPDATE hosts SET cordoned = $1 WHERE worker_id = $2",
                    cordoned,
                    worker_id,
                )
                return "UPDATE 1" in result
        except Exception as e:
            logger.error(f"Error setting cordoned={cordoned} for {worker_id}: {e}")
            return False

    async def delete_host(self, worker_id: str) -> bool:
        """Permanently delete a host record from the database."""
        try:
            async with self._pool.acquire() as conn:
                result = await conn.execute(
                    "DELETE FROM hosts WHERE worker_id = $1", worker_id
                )
                return "DELETE 1" in result
        except Exception as e:
            logger.error(f"Error deleting host {worker_id}: {e}")
            return False

    async def request_reboot(self, worker_id: str) -> bool:
        """Set the reboot_requested flag for a host."""
        try:
            async with self._pool.acquire() as conn:
                result = await conn.execute(
                    "UPDATE hosts SET reboot_requested = TRUE WHERE worker_id = $1",
                    worker_id,
                )
                return result.split()[-1] != "0"
        except Exception as e:
            logger.error(f"Error requesting reboot for {worker_id}: {e}")
            return False

    async def clear_reboot(self, worker_id: str) -> bool:
        """Clear the reboot_requested flag for a host."""
        try:
            async with self._pool.acquire() as conn:
                await conn.execute(
                    "UPDATE hosts SET reboot_requested = FALSE WHERE worker_id = $1",
                    worker_id,
                )
                return True
        except Exception as e:
            logger.error(f"Error clearing reboot for {worker_id}: {e}")
            return False

    async def is_worker_active(self, worker_id: str) -> bool:
        try:
            async with self._pool.acquire() as conn:
                row = await conn.fetchrow(
                    "SELECT is_active FROM hosts WHERE worker_id = $1", worker_id
                )
                return bool(row and row["is_active"])
        except Exception as e:
            logger.error(f"Error checking worker {worker_id}: {e}")
            return False

    async def get_best_host(self) -> Optional[Dict[str, Any]]:
        try:
            async with self._pool.acquire() as conn:
                row = await conn.fetchrow(
                    "SELECT * FROM hosts WHERE is_active = TRUE ORDER BY COALESCE(cpu_cores, 0) DESC LIMIT 1"
                )
                return dict(row) if row else None
        except Exception as e:
            logger.error(f"Error getting best host: {e}")
            return None

    async def mark_inactive_hosts(self, inactive_threshold_minutes: int = 30) -> int:
        try:
            threshold = datetime.now() - timedelta(minutes=inactive_threshold_minutes)
            async with self._pool.acquire() as conn:
                result = await conn.execute(
                    "UPDATE hosts SET is_active = FALSE WHERE last_checkin < $1 AND is_active = TRUE",
                    threshold,
                )
                # Parse "UPDATE X" to get count
                return int(result.split()[-1]) if result else 0
        except Exception as e:
            logger.error(f"Error marking inactive hosts: {e}")
            return 0

    # =========================================================================
    # Task Management
    # =========================================================================

    async def create_task(self, task_data: dict) -> Optional[str]:
        try:
            now = datetime.now()
            volumes_json = (
                json.dumps(task_data["volumes"]) if task_data.get("volumes") else None
            )
            ports_json = (
                json.dumps(task_data["ports"]) if task_data.get("ports") else None
            )
            artifacts_json = (
                json.dumps(task_data["artifacts"])
                if task_data.get("artifacts")
                else None
            )
            depends_on_json = (
                json.dumps(task_data["depends_on"])
                if task_data.get("depends_on")
                else None
            )
            input_artifacts_json = (
                json.dumps(task_data["input_artifacts"])
                if task_data.get("input_artifacts")
                else None
            )
            output_artifacts_json = (
                json.dumps(task_data["output_artifacts"])
                if task_data.get("output_artifacts")
                else None
            )
            metrics_json = (
                json.dumps(task_data["metrics"]) if task_data.get("metrics") else None
            )
            affinity_json = (
                json.dumps(task_data["affinity"]) if task_data.get("affinity") else None
            )
            env_json = json.dumps(task_data["env"]) if task_data.get("env") else None

            # Tasks with dependencies start in WAITING status
            initial_status = task_data.get("status", "CREATED")
            if task_data.get("depends_on"):
                initial_status = "WAITING"

            async with self._pool.acquire() as conn:
                await conn.execute(
                    """
                    INSERT INTO tasks (
                        task_id, job_name, project_name, status, assigned_node_id, package_location,
                        type, count, required_cpu_cores, required_ram_gb, required_gpu_type, required_vram_gb,
                        required_cuda_version, required_rocm_version,
                        priority, volumes, artifacts, max_retries, retry_count, retry_delay_seconds,
                        created_at, updated_at, depends_on, checkpoint_interval_minutes, node_count,
                        node_rank, master_addr, input_artifacts, output_artifacts, metrics, affinity, max_parallel_tasks,
                        env, timeout_minutes, parent_task_id, master_key, ports, execution_mode,
                        restart_policy, health_check, health_endpoint, image
                    ) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, $14, $15, $16, $17, $18, $19, $20, $21, $22, $23, $24, $25, $26, $27, $28, $29, $30, $31, $32, $33, $34, $35, $36, $37, $38, $39, $40, $41, $42)
                """,
                    task_data["task_id"],
                    task_data["job_name"],
                    task_data.get("project_name"),
                    initial_status,
                    task_data.get("assigned_node_id"),
                    task_data["package_location"],
                    task_data.get("type", "JOB"),
                    task_data.get("count", 1),
                    task_data.get("required_cpu_cores", 1),
                    task_data.get("required_ram_gb", 1.0),
                    task_data.get("required_gpu_type"),
                    task_data.get("required_vram_gb"),
                    task_data.get("required_cuda_version"),
                    task_data.get("required_rocm_version"),
                    task_data.get("priority", 0),
                    volumes_json,
                    artifacts_json,
                    task_data.get("max_retries", 0),
                    task_data.get("retry_count", 0),
                    task_data.get("retry_delay_seconds", 5),
                    now,
                    now,
                    depends_on_json,
                    task_data.get("checkpoint_interval_minutes"),
                    task_data.get("node_count", 1),
                    task_data.get("node_rank"),
                    task_data.get("master_addr"),
                    input_artifacts_json,
                    output_artifacts_json,
                    metrics_json,
                    affinity_json,
                    task_data.get("max_parallel_tasks"),
                    env_json,
                    task_data.get("timeout_minutes"),
                    task_data.get("parent_task_id"),
                    task_data.get("master_key"),
                    ports_json,
                    task_data.get("execution_mode", "container"),
                    task_data.get("restart_policy"),
                    (
                        json.dumps(task_data["health_check"])
                        if task_data.get("health_check")
                        else None
                    ),
                    task_data.get("health_endpoint"),
                    task_data.get("image"),
                )
            return task_data["task_id"]
        except Exception as e:
            logger.error(f"Error creating task: {e}")
            return None

    async def get_child_tasks(self, parent_task_id: str) -> List[Dict[str, Any]]:
        """Get all child tasks of a parent task."""
        try:
            async with self._pool.acquire() as conn:
                rows = await conn.fetch(
                    "SELECT * FROM tasks WHERE parent_task_id = $1 ORDER BY created_at",
                    parent_task_id,
                )
                return [dict(r) for r in rows]
        except Exception as e:
            logger.error(f"Error getting child tasks for {parent_task_id}: {e}")
            return []

    async def validate_master_key(self, master_key: str) -> Optional[Dict[str, Any]]:
        """Validate a master key and return the parent task info if valid."""
        try:
            async with self._pool.acquire() as conn:
                row = await conn.fetchrow(
                    "SELECT task_id, project_name, package_location, status FROM tasks WHERE master_key = $1",
                    master_key,
                )
                if row and row["status"] in ("STARTED", "RUNNING"):
                    return dict(row)
                return None
        except Exception as e:
            logger.error(f"Error validating master key: {e}")
            return None

    async def get_task(self, task_id: str) -> Optional[Dict[str, Any]]:
        try:
            async with self._pool.acquire() as conn:
                row = await conn.fetchrow(
                    "SELECT * FROM tasks WHERE task_id = $1", task_id
                )
                if row:
                    return dict(row)
                # Prefix match for short IDs
                if len(task_id) < 36:
                    row = await conn.fetchrow(
                        "SELECT * FROM tasks WHERE task_id LIKE $1 LIMIT 1",
                        task_id + "%",
                    )
                    return dict(row) if row else None
                return None
        except Exception as e:
            logger.error(f"Error getting task {task_id}: {e}")
            return None

    async def get_all_tasks(
        self,
        project_name: Optional[str] = None,
        assigned_node_id: Optional[str] = None,
        limit: int = 50,
    ) -> List[Dict[str, Any]]:
        try:
            active_statuses = (
                "('CREATED','QUEUED','WAITING','STARTED',"
                "'RUNNING','SUSPENDED','RETRY')"
            )
            params: List[Any] = []
            conditions = []
            idx = 1

            if project_name:
                conditions.append(f"project_name = ${idx}")
                params.append(project_name)
                idx += 1
            if assigned_node_id:
                conditions.append(f"assigned_node_id = ${idx}")
                params.append(assigned_node_id)
                idx += 1

            where = (" WHERE " + " AND ".join(conditions)) if conditions else ""
            active_where = (
                f"{where} AND status IN {active_statuses}"
                if where
                else f" WHERE status IN {active_statuses}"
            )
            terminal_where = (
                f"{where} AND status NOT IN {active_statuses}"
                if where
                else f" WHERE status NOT IN {active_statuses}"
            )

            query = (
                f"(SELECT * FROM tasks{active_where} ORDER BY created_at DESC)"
                f" UNION ALL "
                f"(SELECT * FROM tasks{terminal_where} ORDER BY created_at DESC LIMIT ${idx})"
            )
            params.append(limit)

            async with self._pool.acquire() as conn:
                rows = await conn.fetch(query, *params)
                tasks = []
                for row in rows:
                    task = dict(row)
                    for field in ["volumes", "artifacts", "env", "ports"]:
                        if task.get(field):
                            try:
                                task[field] = json.loads(task[field])
                            except Exception:
                                pass
                    tasks.append(task)
                return tasks
        except Exception as e:
            logger.error(f"Error querying tasks: {e}")
            return []

    async def get_next_task(self, worker_id: str) -> Optional[Dict[str, Any]]:
        try:
            now = datetime.now()
            async with self._pool.acquire() as conn:
                # Guard against slow scans — abort if this takes more than 5s
                await conn.execute("SET LOCAL statement_timeout = '5s'")

                # Use a single atomic query to find and claim the next available task
                # that matches this worker's resources and constraints.
                query = """
                WITH worker_stats AS (
                    SELECT
                        cpu_cores, ram_gb, vram_gb, gpu_manufacturer,
                        labels, cuda_version, rocm_version
                    FROM hosts
                    WHERE worker_id = $1
                      AND COALESCE(cordoned, FALSE) = FALSE
                ),
                used_resources AS (
                    SELECT
                        COALESCE(SUM(required_cpu_cores), 0) as used_cpu,
                        COALESCE(SUM(required_ram_gb), 0) as used_ram,
                        COALESCE(SUM(COALESCE(required_vram_gb, 0)), 0) as used_vram
                    FROM tasks
                    WHERE assigned_node_id = $1 AND status IN ('STARTED', 'RUNNING')
                ),
                project_concurrency AS (
                    SELECT project_name, COUNT(*) as active_count
                    FROM tasks
                    WHERE status IN ('STARTED', 'RUNNING')
                    AND project_name IS NOT NULL
                    GROUP BY project_name
                ),
                used_ports AS (
                    -- Collect all host ports bound by active tasks on this worker.
                    -- Ports are stored as JSON text: [{"host":8080,"container":8080}] or [8080]
                    SELECT COALESCE(
                        array_agg(DISTINCT
                            CASE
                                WHEN jsonb_typeof(elem) = 'object' THEN (elem->>'host')::int
                                ELSE elem::int
                            END
                        ),
                        ARRAY[]::int[]
                    ) AS bound_ports
                    FROM tasks,
                         jsonb_array_elements(
                             CASE WHEN ports IS NOT NULL AND ports != '' AND ports != '[]'
                                  THEN ports::jsonb ELSE '[]'::jsonb END
                         ) AS elem
                    WHERE assigned_node_id = $1 AND status IN ('STARTED', 'RUNNING')
                ),
                candidate_task AS (
                    SELECT t.task_id
                    FROM tasks t
                    CROSS JOIN worker_stats w
                    CROSS JOIN used_resources r
                    CROSS JOIN used_ports up
                    LEFT JOIN project_concurrency pc ON pc.project_name = t.project_name
                    WHERE t.status = 'CREATED'
                    AND (t.assigned_node_id IS NULL OR t.assigned_node_id = $1)
                    -- Resource matching (5% tolerance on RAM/VRAM for OS overhead)
                    AND t.required_cpu_cores <= (w.cpu_cores - r.used_cpu)
                    AND t.required_ram_gb <= (w.ram_gb - r.used_ram) * 1.05
                    AND (COALESCE(t.required_vram_gb, 0) <= 0 OR (w.vram_gb > 0 AND COALESCE(t.required_vram_gb, 0) <= (w.vram_gb - r.used_vram) * 1.05))
                    -- GPU Type check
                    AND (
                        t.required_gpu_type IS NULL
                        OR (UPPER(t.required_gpu_type) = 'ANY' AND w.gpu_manufacturer IS NOT NULL)
                        OR UPPER(w.gpu_manufacturer) LIKE '%' || UPPER(t.required_gpu_type) || '%'
                        OR UPPER(t.required_gpu_type) = UPPER(w.gpu_manufacturer)
                    )
                    -- CUDA/ROCm check (semver >= comparison: host version must meet or exceed required)
                    AND (
                        t.required_cuda_version IS NULL
                        OR w.cuda_version IS NOT NULL AND string_to_array(w.cuda_version, '.')::int[]
                            >= string_to_array(t.required_cuda_version, '.')::int[]
                    )
                    AND (
                        t.required_rocm_version IS NULL
                        OR w.rocm_version IS NOT NULL AND string_to_array(w.rocm_version, '.')::int[]
                            >= string_to_array(t.required_rocm_version, '.')::int[]
                    )
                    -- Concurrency check (uses pre-computed CTE instead of correlated subquery)
                    AND (
                        t.project_name IS NULL
                        OR COALESCE(pc.active_count, 0) < COALESCE(t.max_parallel_tasks, 10)
                    )
                    -- Affinity check: all required labels must match
                    AND (
                        t.affinity IS NULL
                        OR t.affinity = ''
                        OR (w.labels IS NOT NULL AND w.labels::jsonb @> t.affinity::jsonb)
                    )
                    -- Port conflict check: no task port may overlap with already-bound ports
                    AND (
                        t.ports IS NULL
                        OR t.ports = ''
                        OR t.ports = '[]'
                        OR NOT (up.bound_ports && (
                            SELECT COALESCE(array_agg(DISTINCT
                                CASE
                                    WHEN jsonb_typeof(e) = 'object' THEN (e->>'host')::int
                                    ELSE e::int
                                END
                            ), ARRAY[]::int[])
                            FROM jsonb_array_elements(t.ports::jsonb) AS e
                        ))
                    )
                    ORDER BY t.priority DESC, t.created_at ASC
                    LIMIT 1
                    FOR UPDATE SKIP LOCKED
                )
                UPDATE tasks
                SET
                    assigned_node_id = $1,
                    status = 'STARTED',
                    scheduled_at = $2,
                    started_at = $2,
                    updated_at = $2,
                    failure_reason = NULL
                WHERE task_id = (SELECT task_id FROM candidate_task)
                RETURNING *
                """

                row = await conn.fetchrow(query, worker_id, now)

                if not row:
                    # Optional: High-priority task preemption logic could go here
                    # If we didn't find a task that fits, check if there's a high-priority
                    # task that *would* fit if we suspended lower priority tasks.
                    return None

                task = dict(row)
                logger.info(f"Assigned task {task['task_id']} to host {worker_id}")

                # Parse JSON fields before returning
                for field in [
                    "volumes",
                    "artifacts",
                    "depends_on",
                    "input_artifacts",
                    "output_artifacts",
                    "metrics",
                    "affinity",
                    "env",
                    "ports",
                    "health_check",
                ]:
                    if task.get(field) and isinstance(task[field], str):
                        try:
                            task[field] = json.loads(task[field])
                        except Exception:
                            pass
                return task

        except Exception as e:
            logger.error(f"Error getting next task: {e}")
            return None

    async def update_task_status(
        self,
        task_id: str,
        status: Optional[str],
        exit_code: Optional[int] = None,
        heartbeat: bool = False,
        progress: Optional[float] = None,
        progress_message: Optional[str] = None,
        metrics: Optional[Dict[str, Any]] = None,
        failure_reason: Optional[str] = None,
        completion_status: Optional[str] = None,
        ready: Optional[bool] = None,
    ) -> bool:
        try:
            now = datetime.now()
            async with self._pool.acquire() as conn:
                # 0. Fetch current status for idempotency and regression checks
                current = await conn.fetchrow(
                    "SELECT status, retry_count, max_retries FROM tasks WHERE task_id = $1",
                    task_id,
                )
                if not current:
                    return False

                curr_status = current["status"]

                # Idempotency: if already in target status and no other updates, return success
                if (
                    status is not None
                    and curr_status == status
                    and not (
                        heartbeat
                        or progress is not None
                        or progress_message is not None
                        or metrics is not None
                        or failure_reason is not None
                        or completion_status is not None
                        or ready is not None
                    )
                ):
                    return True

                # Prevent regression from terminal states
                if (
                    curr_status in ("COMPLETED", "FAILED", "CANCELLED")
                    and status is not None
                    and status != "RETRY"
                ):
                    if status != curr_status:
                        if heartbeat:
                            logger.debug(
                                f"Ignoring heartbeat for task {task_id} (already {curr_status})"
                            )
                        else:
                            logger.warning(
                                f"Prevented status regression for task {task_id} from {curr_status} to {status}"
                            )
                        return False
                    return True

                # Handle RETRY status
                if status == "RETRY":
                    if current["retry_count"] < current["max_retries"]:
                        await conn.execute(
                            """
                            UPDATE tasks SET
                                status = 'CREATED',
                                assigned_node_id = NULL,
                                retry_count = retry_count + 1,
                                updated_at = $1,
                                exit_code = $2
                            WHERE task_id = $3
                        """,
                            now,
                            exit_code,
                            task_id,
                        )
                        return True
                    status = "FAILED"

                # Build dynamic update
                sets = ["updated_at = $1"]
                params: list = [now]
                idx = 2

                if status is not None:
                    sets.append(f"status = ${idx}")
                    params.append(status)
                    idx += 1

                if exit_code is not None:
                    sets.append(f"exit_code = ${idx}")
                    params.append(exit_code)
                    idx += 1
                if heartbeat:
                    sets.append(f"heartbeat = ${idx}")
                    params.append(now)
                    idx += 1
                if progress is not None:
                    sets.append(f"progress = ${idx}")
                    params.append(progress)
                    idx += 1
                if progress_message is not None:
                    sets.append(f"progress_message = ${idx}")
                    params.append(progress_message)
                    idx += 1
                if metrics is not None:
                    sets.append(f"metrics = ${idx}")
                    params.append(json.dumps(metrics))
                    idx += 1
                if failure_reason is not None:
                    sets.append(f"failure_reason = ${idx}")
                    params.append(failure_reason)
                    idx += 1
                if completion_status is not None:
                    sets.append(f"completion_status = ${idx}")
                    params.append(completion_status)
                    idx += 1
                if ready is not None:
                    sets.append(f"ready = ${idx}")
                    params.append(ready)
                    idx += 1

                # Reset ready flag when task reaches a terminal state — a stopped task
                # cannot be "ready" regardless of the last probe result.
                if status in ("COMPLETED", "FAILED", "CANCELLED"):
                    sets.append(f"ready = ${idx}")
                    params.append(False)
                    idx += 1

                # Set started_at when transitioning to STARTED
                if status == "STARTED":
                    sets.append(f"started_at = ${idx}")
                    params.append(now)
                    idx += 1

                params.append(task_id)
                await conn.execute(
                    f"UPDATE tasks SET {', '.join(sets)} WHERE task_id = ${idx}",
                    *params,
                )

                # If task completed, unblock waiting tasks
                if status == "COMPLETED":
                    await self._unblock_waiting_tasks(task_id, conn)
                elif status in ("FAILED", "CANCELLED"):
                    await self._propagate_task_failure(task_id, conn)

            # Compute metrics summary when task reaches terminal status
            # (outside the conn context to avoid holding the transaction)
            if status in ("COMPLETED", "FAILED", "CANCELLED"):
                try:
                    await self.summarize_task_metrics(task_id)
                except Exception as e:
                    logger.debug(f"Metrics summary skipped for {task_id}: {e}")

            return True
        except Exception as e:
            logger.error(f"Error updating task {task_id}: {e}")
            return False

    async def flush_heartbeats(self, task_ids: list, at: datetime) -> int:
        """Batch-update the `heartbeat` column for the given task_ids.

        Only STARTED/RUNNING rows are touched; everything else is silently
        skipped because the reaper doesn't look at terminal tasks.
        """
        if not task_ids:
            return 0
        try:
            async with self._pool.acquire() as conn:
                result = await conn.execute(
                    """
                    UPDATE tasks
                    SET heartbeat = $1
                    WHERE task_id = ANY($2::text[])
                      AND status IN ('STARTED', 'RUNNING')
                    """,
                    at,
                    task_ids,
                )
            try:
                return int(result.split()[-1])
            except (ValueError, AttributeError):
                return 0
        except Exception as e:
            logger.error("flush_heartbeats failed: %s", e)
            return 0

    # Use Postgres's recursive CTE to walk the transitive closure of a
    # failed task in one query instead of a Python loop that re-scans the
    # whole WAITING set per level (was O(W × depth × deps_per_row)).
    _PROPAGATE_FAILURE_SQL = """
    WITH RECURSIVE downstream(task_id) AS (
        SELECT task_id
        FROM tasks
        WHERE status = 'WAITING'
          AND depends_on IS NOT NULL
          AND depends_on::jsonb ? $1
        UNION
        SELECT t.task_id
        FROM tasks t
        JOIN downstream d ON t.depends_on::jsonb ? d.task_id
        WHERE t.status = 'WAITING'
          AND t.depends_on IS NOT NULL
    )
    UPDATE tasks
    SET status = 'CANCELLED',
        failure_reason = $2,
        updated_at = $3
    WHERE task_id IN (SELECT task_id FROM downstream)
    RETURNING task_id
    """

    async def _propagate_task_failure(self, failed_task_id: str, conn) -> int:
        """Mark downstream WAITING tasks (transitive) as CANCELLED."""
        try:
            rows = await conn.fetch(
                self._PROPAGATE_FAILURE_SQL,
                failed_task_id,
                f"Upstream task {failed_task_id} failed or was cancelled",
                datetime.now(),
            )
            for row in rows:
                logger.info(
                    "Propagated failure: cancelled task %s due to dependency %s",
                    row["task_id"],
                    failed_task_id,
                )
            return len(rows)
        except Exception as e:
            logger.error(f"Error propagating task failure: {e}")
            return 0

    # Single query that promotes WAITING → CREATED for every task whose
    # direct deps now all sit in COMPLETED. Replaces the previous N+1
    # fetchrow-per-dependency pattern.
    _UNBLOCK_SQL = """
    WITH candidates AS (
        SELECT task_id, depends_on::jsonb AS deps
        FROM tasks
        WHERE status = 'WAITING'
          AND depends_on IS NOT NULL
          AND depends_on::jsonb ? $1
    )
    UPDATE tasks
    SET status = 'CREATED', updated_at = $2
    WHERE task_id IN (
        SELECT c.task_id
        FROM candidates c
        WHERE NOT EXISTS (
            SELECT 1
            FROM jsonb_array_elements_text(c.deps) AS dep(dep_id)
            LEFT JOIN tasks t ON t.task_id = dep.dep_id
            WHERE t.status IS DISTINCT FROM 'COMPLETED'
        )
    )
    RETURNING task_id
    """

    async def _unblock_waiting_tasks(self, completed_task_id: str, conn) -> int:
        """Unblock direct dependents of `completed_task_id` whose other deps are also done."""
        try:
            rows = await conn.fetch(
                self._UNBLOCK_SQL, completed_task_id, datetime.now()
            )
            for row in rows:
                logger.info("Unblocked task %s (dependencies complete)", row["task_id"])
            return len(rows)
        except Exception as e:
            logger.error(f"Error unblocking waiting tasks: {e}")
            return 0

    async def get_latest_project_task(
        self, project_name: str
    ) -> Optional[Dict[str, Any]]:
        try:
            async with self._pool.acquire() as conn:
                row = await conn.fetchrow(
                    "SELECT * FROM tasks WHERE project_name = $1 ORDER BY created_at DESC LIMIT 1",
                    project_name,
                )
                return dict(row) if row else None
        except Exception as e:
            logger.error(f"Error getting latest task: {e}")
            return None

    async def get_project_tasks(
        self, project_name: str, status: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        try:
            async with self._pool.acquire() as conn:
                if status:
                    rows = await conn.fetch(
                        "SELECT * FROM tasks WHERE project_name = $1 AND status = $2",
                        project_name,
                        status,
                    )
                else:
                    rows = await conn.fetch(
                        "SELECT * FROM tasks WHERE project_name = $1", project_name
                    )
                return [dict(row) for row in rows]
        except Exception as e:
            logger.error(f"Error getting project tasks: {e}")
            return []

    async def cancel_task(self, task_id: str) -> bool:
        try:
            async with self._pool.acquire() as conn:
                # Resolve prefix if needed
                if len(task_id) < 36:
                    row = await conn.fetchrow(
                        "SELECT task_id FROM tasks WHERE task_id LIKE $1 LIMIT 1",
                        task_id + "%",
                    )
                    if row:
                        task_id = row["task_id"]
                await conn.execute(
                    "UPDATE tasks SET status = 'CANCELLED', updated_at = $1 WHERE task_id = $2 AND status NOT IN ('COMPLETED', 'FAILED', 'CANCELLED')",
                    datetime.now(),
                    task_id,
                )
            return True
        except Exception as e:
            logger.error(f"Error cancelling task: {e}")
            return False

    async def cancel_project_tasks(
        self, project_name: str, except_task_ids: List[str]
    ) -> int:
        try:
            async with self._pool.acquire() as conn:
                result = await conn.execute(
                    """
                    UPDATE tasks
                    SET status = 'CANCELLED', updated_at = $1
                    WHERE project_name = $2
                    AND status NOT IN ('COMPLETED', 'FAILED', 'CANCELLED')
                    AND task_id != ALL($3::text[])
                """,
                    datetime.now(),
                    project_name,
                    except_task_ids,
                )
                return int(result.split()[-1]) if result else 0
        except Exception as e:
            logger.error(f"Error cancelling project tasks: {e}")
            return 0

    async def suspend_task(self, task_id: str) -> bool:
        try:
            async with self._pool.acquire() as conn:
                result = await conn.execute(
                    "UPDATE tasks SET status = 'SUSPENDED', updated_at = $1 WHERE task_id = $2",
                    datetime.now(),
                    task_id,
                )
                return "UPDATE 1" in result
        except Exception as e:
            logger.error(f"Error suspending task {task_id}: {e}")
            return False

    async def resume_task(self, task_id: str) -> bool:
        try:
            async with self._pool.acquire() as conn:
                result = await conn.execute(
                    "UPDATE tasks SET status = 'STARTED', updated_at = $1 WHERE task_id = $2",
                    datetime.now(),
                    task_id,
                )
                return "UPDATE 1" in result
        except Exception as e:
            logger.error(f"Error resuming task {task_id}: {e}")
            return False

    async def get_preemptible_tasks(
        self, worker_id: str, priority_threshold: int
    ) -> List[Dict[str, Any]]:
        try:
            async with self._pool.acquire() as conn:
                rows = await conn.fetch(
                    "SELECT * FROM tasks WHERE assigned_node_id = $1 AND status IN ('STARTED', 'RUNNING') AND priority < $2 ORDER BY priority ASC",
                    worker_id,
                    priority_threshold,
                )
                return [dict(row) for row in rows]
        except Exception as e:
            logger.error(f"Error getting preemptible tasks for {worker_id}: {e}")
            return []

    async def get_worker_signals(self, worker_id: str) -> Dict[str, Any]:
        try:
            signals: Dict[str, Any] = {"suspend": [], "resume": [], "cancel": []}
            async with self._pool.acquire() as conn:
                # Check host-level reboot flag
                host_row = await conn.fetchrow(
                    "SELECT reboot_requested FROM hosts WHERE worker_id = $1",
                    worker_id,
                )
                if host_row and host_row["reboot_requested"]:
                    signals["reboot"] = True
                    # Clear the flag so it's only delivered once
                    await conn.execute(
                        "UPDATE hosts SET reboot_requested = FALSE WHERE worker_id = $1",
                        worker_id,
                    )
                # Find tasks that need notification
                # Suspend: status=SUSPENDED, last_notified_status!=SUSPENDED
                # Resume: status=STARTED, last_notified_status=SUSPENDED
                # Cancel: status=CANCELLED, last_notified_status!=CANCELLED

                rows = await conn.fetch(
                    """
                    SELECT task_id, status, last_notified_status
                    FROM tasks
                    WHERE assigned_node_id = $1
                    AND (
                        (status = 'SUSPENDED' AND (last_notified_status IS NULL OR last_notified_status != 'SUSPENDED'))
                        OR (status = 'STARTED' AND last_notified_status = 'SUSPENDED')
                        OR (status = 'CANCELLED' AND (last_notified_status IS NULL OR last_notified_status != 'CANCELLED'))
                    )
                """,
                    worker_id,
                )

                for row in rows:
                    task_id = row["task_id"]
                    status = row["status"]
                    last_notified = row["last_notified_status"]

                    if status == "SUSPENDED":
                        signals["suspend"].append(task_id)
                    elif status == "STARTED" and last_notified == "SUSPENDED":
                        signals["resume"].append(task_id)
                    elif status == "CANCELLED":
                        signals["cancel"].append(task_id)

                    # Update last_notified_status
                    await conn.execute(
                        "UPDATE tasks SET last_notified_status = $1 WHERE task_id = $2",
                        status,
                        task_id,
                    )

                return signals
        except Exception as e:
            logger.error(f"Error getting worker signals for {worker_id}: {e}")
            return {"suspend": [], "resume": [], "cancel": []}

    async def reconcile_workflows(self) -> int:
        """Periodic cleanup and recovery for the task DAG."""
        try:
            async with self._pool.acquire() as conn:
                # Find all WAITING tasks
                rows = await conn.fetch(
                    "SELECT task_id, depends_on FROM tasks WHERE status = 'WAITING' AND depends_on IS NOT NULL"
                )
                reconciled = 0
                for row in rows:
                    task_id = row["task_id"]
                    deps = json.loads(row["depends_on"]) if row["depends_on"] else []
                    if not deps:
                        # Should not be WAITING if no deps, move to CREATED
                        await conn.execute(
                            "UPDATE tasks SET status = 'CREATED', updated_at = $1 WHERE task_id = $2",
                            datetime.now(),
                            task_id,
                        )
                        reconciled += 1
                        continue

                    # Check dependency statuses
                    dep_rows = await conn.fetch(
                        "SELECT status FROM tasks WHERE task_id = ANY($1::text[])", deps
                    )
                    statuses = [r["status"] for r in dep_rows]

                    # 1. If any dependency failed/cancelled, propagate failure
                    if any(s in ("FAILED", "CANCELLED") for s in statuses) or len(
                        statuses
                    ) < len(deps):
                        await self._propagate_task_failure(task_id, conn)
                        reconciled += 1
                    # 2. If all dependencies are completed, unblock
                    elif all(s == "COMPLETED" for s in statuses):
                        await conn.execute(
                            "UPDATE tasks SET status = 'CREATED', updated_at = $1 WHERE task_id = $2",
                            datetime.now(),
                            task_id,
                        )
                        reconciled += 1
                        logger.info(f"Reconciler unblocked task {task_id}")

                return reconciled
        except Exception as e:
            logger.error(f"Error reconciling workflows: {e}")
            return 0

    async def reap_stale_tasks(self, heartbeat_timeout_minutes: int = 5) -> int:
        """
        Detect tasks stuck in STARTED/RUNNING with no heartbeat and reset them
        to CREATED so they can be reassigned.

        A task is considered stale if:
        - Status is STARTED or RUNNING
        - No heartbeat has ever been received, AND started_at is older than threshold
        - OR last heartbeat is older than threshold
        """
        try:
            threshold = datetime.now() - timedelta(minutes=heartbeat_timeout_minutes)
            async with self._pool.acquire() as conn:
                # Find stale tasks: no heartbeat ever and started long ago,
                # or heartbeat is stale
                rows = await conn.fetch(
                    """
                    SELECT task_id, status, assigned_node_id, retry_count, max_retries, heartbeat
                    FROM tasks
                    WHERE status IN ('STARTED', 'RUNNING')
                    AND type != 'DEPLOYMENT'
                    AND (
                        (heartbeat IS NULL AND started_at < $1)
                        OR (heartbeat IS NOT NULL AND heartbeat < $1)
                    )
                    """,
                    threshold,
                )

                reaped = 0
                for row in rows:
                    task_id = row["task_id"]
                    retry_count = row["retry_count"] or 0
                    max_retries = row["max_retries"] or 0
                    never_ran = row["heartbeat"] is None

                    # If the task never received a heartbeat, it was orphaned
                    # at assignment time (sagent never picked it up). Always
                    # requeue — don't burn a retry for an infra failure.
                    if never_ran or retry_count < max_retries:
                        reason = (
                            "Reaped: never picked up by agent"
                            if never_ran
                            else "Reaped: no heartbeat (stale task)"
                        )
                        await conn.execute(
                            """
                            UPDATE tasks SET
                                status = 'CREATED',
                                assigned_node_id = NULL,
                                retry_count = retry_count + (CASE WHEN $3 THEN 0 ELSE 1 END),
                                heartbeat = NULL,
                                started_at = NULL,
                                updated_at = $1,
                                failure_reason = $4
                            WHERE task_id = $2
                            """,
                            datetime.now(),
                            task_id,
                            never_ran,
                            reason,
                        )
                        logger.warning(
                            f"Reaped task {task_id} (was {row['status']} on "
                            f"{row['assigned_node_id']}), reset to CREATED"
                            f"{'' if never_ran else f' (retry {retry_count + 1}/{max_retries})'}"
                        )
                    else:
                        # Exhausted retries — mark as FAILED
                        await conn.execute(
                            """
                            UPDATE tasks SET
                                status = 'FAILED',
                                updated_at = $1,
                                failure_reason = 'Reaped: no heartbeat after max retries'
                            WHERE task_id = $2
                            """,
                            datetime.now(),
                            task_id,
                        )
                        logger.warning(
                            f"Reaped stale task {task_id} as FAILED (no retries left)"
                        )
                        await self._propagate_task_failure(task_id, conn)

                    reaped += 1

                if reaped > 0:
                    logger.info(f"Task reaper: recovered {reaped} stale task(s)")
                return reaped
        except Exception as e:
            logger.error(f"Error reaping stale tasks: {e}")
            return 0

    # =========================================================================
    # Task Metrics (per-container resource usage)
    # =========================================================================

    async def insert_task_metrics(
        self, task_id: str, samples: List[Dict[str, Any]]
    ) -> int:
        """Batch-insert metric samples for a task. Returns count inserted."""
        if not samples:
            return 0
        try:
            async with self._pool.acquire() as conn:
                # Use the DB clock for timestamps to avoid timezone mismatches
                # between agents (local TZ) and the DB (UTC in container).
                # Cast to naive timestamp to match the column type.
                now = await conn.fetchval("SELECT NOW()::timestamp")
                rows = [
                    (
                        task_id,
                        now,
                        s.get("cpu_percent"),
                        s.get("memory_mb"),
                        s.get("memory_limit_mb"),
                        s.get("gpu_memory_mb"),
                        s.get("gpu_util_percent"),
                    )
                    for s in samples
                ]
                await conn.executemany(
                    """
                    INSERT INTO task_metrics
                        (task_id, timestamp, cpu_percent, memory_mb,
                         memory_limit_mb, gpu_memory_mb, gpu_util_percent)
                    VALUES ($1, $2, $3, $4, $5, $6, $7)
                    """,
                    rows,
                )
                return len(rows)
        except Exception as e:
            logger.error(f"Error inserting task metrics for {task_id}: {e}")
            return 0

    async def get_task_metrics(
        self,
        task_id: str,
        minutes: int = 60,
        limit: int = 500,
    ) -> List[Dict[str, Any]]:
        """Retrieve recent metric samples for a task."""
        try:
            async with self._pool.acquire() as conn:
                # Use the DB server's clock (NOW()) instead of Python's
                # datetime.now() to avoid timezone mismatches between the
                # Python process and the database / remote agents.
                rows = await conn.fetch(
                    """
                    SELECT timestamp, cpu_percent, memory_mb,
                           memory_limit_mb, gpu_memory_mb, gpu_util_percent
                    FROM task_metrics
                    WHERE task_id = $1
                    AND timestamp > (NOW() - MAKE_INTERVAL(mins => $2))
                    ORDER BY timestamp ASC
                    LIMIT $3
                    """,
                    task_id,
                    minutes,
                    limit,
                )
                return [dict(r) for r in rows]
        except Exception as e:
            logger.error(f"Error getting task metrics for {task_id}: {e}")
            return []

    async def summarize_task_metrics(self, task_id: str) -> Optional[Dict[str, Any]]:
        """
        Compute peak/avg/p95 resource summary for a task and store it
        on the task row.  Called when a task reaches terminal status.
        Returns the summary dict or None if no data.
        """
        try:
            async with self._pool.acquire() as conn:
                row = await conn.fetchrow(
                    """
                    SELECT
                        COUNT(*) as samples,
                        AVG(cpu_percent) as cpu_avg,
                        MAX(cpu_percent) as cpu_peak,
                        PERCENTILE_CONT(0.95) WITHIN GROUP (ORDER BY cpu_percent) as cpu_p95,
                        AVG(memory_mb) as mem_avg_mb,
                        MAX(memory_mb) as mem_peak_mb,
                        PERCENTILE_CONT(0.95) WITHIN GROUP (ORDER BY memory_mb) as mem_p95_mb,
                        MAX(memory_limit_mb) as mem_limit_mb,
                        AVG(gpu_memory_mb) FILTER (WHERE gpu_memory_mb IS NOT NULL) as gpu_mem_avg_mb,
                        MAX(gpu_memory_mb) as gpu_mem_peak_mb,
                        AVG(gpu_util_percent) FILTER (WHERE gpu_util_percent IS NOT NULL) as gpu_util_avg,
                        MAX(gpu_util_percent) as gpu_util_peak
                    FROM task_metrics
                    WHERE task_id = $1
                    """,
                    task_id,
                )

                if not row or row["samples"] == 0:
                    return None

                summary = {
                    "samples": row["samples"],
                    "cpu_avg": round(row["cpu_avg"] or 0, 1),
                    "cpu_peak": round(row["cpu_peak"] or 0, 1),
                    "cpu_p95": round(row["cpu_p95"] or 0, 1),
                    "mem_avg_mb": round(row["mem_avg_mb"] or 0, 0),
                    "mem_peak_mb": round(row["mem_peak_mb"] or 0, 0),
                    "mem_p95_mb": round(row["mem_p95_mb"] or 0, 0),
                    "mem_limit_mb": round(row["mem_limit_mb"] or 0, 0),
                    "gpu_mem_avg_mb": (
                        round(row["gpu_mem_avg_mb"] or 0, 0)
                        if row["gpu_mem_avg_mb"]
                        else None
                    ),
                    "gpu_mem_peak_mb": (
                        round(row["gpu_mem_peak_mb"] or 0, 0)
                        if row["gpu_mem_peak_mb"]
                        else None
                    ),
                    "gpu_util_avg": (
                        round(row["gpu_util_avg"] or 0, 1)
                        if row["gpu_util_avg"]
                        else None
                    ),
                    "gpu_util_peak": (
                        round(row["gpu_util_peak"] or 0, 1)
                        if row["gpu_util_peak"]
                        else None
                    ),
                }

                # Store summary on the task row
                await conn.execute(
                    "UPDATE tasks SET metrics_summary = $1 WHERE task_id = $2",
                    json.dumps(summary),
                    task_id,
                )

                # Purge raw time-series data now that summary is stored
                await conn.execute(
                    "DELETE FROM task_metrics WHERE task_id = $1", task_id
                )

                logger.info(
                    f"Task {task_id} metrics summary: CPU peak={summary['cpu_peak']}%, "
                    f"RAM peak={summary['mem_peak_mb']}MB"
                )
                return summary
        except Exception as e:
            logger.error(f"Error summarizing task metrics for {task_id}: {e}")
            return None

    async def get_project_resource_profile(
        self, project_name: str, limit: int = 20
    ) -> Dict[str, Any]:
        """
        Aggregate metrics_summary across recent completed tasks for a project.
        Returns resource profile with recommendations for right-sizing.
        """
        try:
            async with self._pool.acquire() as conn:
                rows = await conn.fetch(
                    """
                    SELECT task_id, job_name, metrics_summary,
                           required_cpu_cores, required_ram_gb, required_vram_gb,
                           started_at, updated_at
                    FROM tasks
                    WHERE project_name = $1
                    AND metrics_summary IS NOT NULL
                    AND status = 'COMPLETED'
                    ORDER BY created_at DESC
                    LIMIT $2
                    """,
                    project_name,
                    limit,
                )

                if not rows:
                    return {"project_name": project_name, "runs": 0}

                summaries = []
                for r in rows:
                    try:
                        s = json.loads(r["metrics_summary"])
                        s["task_id"] = r["task_id"]
                        s["job_name"] = r["job_name"]
                        s["requested_cpu"] = r["required_cpu_cores"]
                        s["requested_ram_gb"] = r["required_ram_gb"]
                        s["requested_vram_gb"] = r["required_vram_gb"]
                        summaries.append(s)
                    except Exception:
                        continue

                if not summaries:
                    return {"project_name": project_name, "runs": 0}

                # Aggregate across runs
                cpu_peaks = [s["cpu_peak"] for s in summaries]
                mem_peaks = [s["mem_peak_mb"] for s in summaries]
                gpu_peaks = [
                    s["gpu_mem_peak_mb"] for s in summaries if s.get("gpu_mem_peak_mb")
                ]

                profile = {
                    "project_name": project_name,
                    "runs": len(summaries),
                    "cpu_peak_avg": round(sum(cpu_peaks) / len(cpu_peaks), 1),
                    "cpu_peak_max": round(max(cpu_peaks), 1),
                    "mem_peak_avg_mb": round(sum(mem_peaks) / len(mem_peaks), 0),
                    "mem_peak_max_mb": round(max(mem_peaks), 0),
                    "mem_peak_p95_mb": (
                        round(sorted(mem_peaks)[int(len(mem_peaks) * 0.95)], 0)
                        if len(mem_peaks) > 1
                        else round(mem_peaks[0], 0)
                    ),
                }

                if gpu_peaks:
                    profile["gpu_mem_peak_avg_mb"] = round(
                        sum(gpu_peaks) / len(gpu_peaks), 0
                    )
                    profile["gpu_mem_peak_max_mb"] = round(max(gpu_peaks), 0)

                # Recommendations: 20% headroom over p95
                recommended_ram_gb = round(profile["mem_peak_p95_mb"] * 1.2 / 1024, 1)
                profile["recommended_ram_gb"] = max(1.0, recommended_ram_gb)

                if gpu_peaks:
                    recommended_vram_gb = round(max(gpu_peaks) * 1.2 / 1024, 1)
                    profile["recommended_vram_gb"] = max(0.5, recommended_vram_gb)

                profile["recent_runs"] = summaries[:5]

                return profile
        except Exception as e:
            logger.error(f"Error getting resource profile for {project_name}: {e}")
            return {"project_name": project_name, "runs": 0, "error": str(e)}

    # =========================================================================
    # Job Metadata
    # =========================================================================

    async def get_job_metadata(self, project_name: str) -> Optional[Dict[str, Any]]:
        try:
            async with self._pool.acquire() as conn:
                row = await conn.fetchrow(
                    "SELECT * FROM jobs_metadata WHERE project_name = $1", project_name
                )
                return dict(row) if row else None
        except Exception as e:
            logger.error(f"Error getting job metadata: {e}")
            return None

    async def update_job_metadata(
        self, project_name: str, version_hash: str, package_url: Optional[str] = None
    ) -> bool:
        try:
            now = datetime.now()
            async with self._pool.acquire() as conn:
                existing = await conn.fetchrow(
                    "SELECT version FROM jobs_metadata WHERE project_name = $1",
                    project_name,
                )
                if existing:
                    new_version = existing["version"] + 1
                    await conn.execute(
                        """
                        UPDATE jobs_metadata
                        SET latest_hash = $1, package_url = COALESCE($2, package_url), version = $3, updated_at = $4
                        WHERE project_name = $5
                    """,
                        version_hash,
                        package_url,
                        new_version,
                        now,
                        project_name,
                    )
                else:
                    await conn.execute(
                        """
                        INSERT INTO jobs_metadata (project_name, latest_hash, package_url, version, updated_at)
                        VALUES ($1, $2, $3, $4, $5)
                    """,
                        project_name,
                        version_hash,
                        package_url,
                        1,
                        now,
                    )
            return True
        except Exception as e:
            logger.error(f"Error updating job metadata: {e}")
            return False

    # =========================================================================
    # Configuration
    # =========================================================================

    async def get_config(self, key: str) -> Optional[str]:
        try:
            async with self._pool.acquire() as conn:
                row = await conn.fetchrow(
                    "SELECT value FROM config WHERE key = $1", key
                )
                return row["value"] if row else None
        except Exception as e:
            logger.error(f"Error getting config: {e}")
            return None

    async def set_config(self, key: str, value: str) -> bool:
        try:
            async with self._pool.acquire() as conn:
                await conn.execute(
                    """
                    INSERT INTO config (key, value, updated_at)
                    VALUES ($1, $2, $3)
                    ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = EXCLUDED.updated_at
                """,
                    key,
                    value,
                    datetime.now(),
                )
            return True
        except Exception as e:
            logger.error(f"Error setting config: {e}")
            return False

    # =========================================================================
    # Secrets
    # =========================================================================

    async def set_secret(self, project_name: str, key: str, value: str) -> bool:
        try:
            async with self._pool.acquire() as conn:
                await conn.execute(
                    """
                    INSERT INTO secrets (project_name, key, value, updated_at)
                    VALUES ($1, $2, $3, $4)
                    ON CONFLICT (project_name, key) DO UPDATE SET value = EXCLUDED.value, updated_at = EXCLUDED.updated_at
                """,
                    project_name,
                    key,
                    value,
                    datetime.now(),
                )
            return True
        except Exception as e:
            logger.error(f"Error setting secret: {e}")
            return False

    async def get_secrets(self, project_name: str) -> Dict[str, str]:
        try:
            async with self._pool.acquire() as conn:
                rows = await conn.fetch(
                    "SELECT key, value FROM secrets WHERE project_name = $1",
                    project_name,
                )
                return {row["key"]: row["value"] for row in rows}
        except Exception as e:
            logger.error(f"Error getting secrets: {e}")
            return {}

    async def delete_secret(self, project_name: str, key: str) -> bool:
        try:
            async with self._pool.acquire() as conn:
                await conn.execute(
                    "DELETE FROM secrets WHERE project_name = $1 AND key = $2",
                    project_name,
                    key,
                )
            return True
        except Exception as e:
            logger.error(f"Error deleting secret: {e}")
            return False

    # =========================================================================
    # Project State (Shared KV)
    # =========================================================================

    async def set_project_state(self, project_name: str, key: str, value: str) -> bool:
        try:
            async with self._pool.acquire() as conn:
                await conn.execute(
                    """
                    INSERT INTO project_state (project_name, key, value, updated_at)
                    VALUES ($1, $2, $3, $4)
                    ON CONFLICT (project_name, key) DO UPDATE SET
                        value = EXCLUDED.value,
                        updated_at = EXCLUDED.updated_at
                """,
                    project_name,
                    key,
                    value,
                    datetime.now(),
                )
                return True
        except Exception as e:
            logger.error(f"Error setting project state {key} for {project_name}: {e}")
            return False

    async def get_project_state(
        self, project_name: str, key: str
    ) -> Optional[Dict[str, Any]]:
        try:
            async with self._pool.acquire() as conn:
                row = await conn.fetchrow(
                    "SELECT * FROM project_state WHERE project_name = $1 AND key = $2",
                    project_name,
                    key,
                )
                return dict(row) if row else None
        except Exception as e:
            logger.error(f"Error getting project state {key} for {project_name}: {e}")
            return None

    async def list_project_state(self, project_name: str) -> Dict[str, str]:
        try:
            async with self._pool.acquire() as conn:
                rows = await conn.fetch(
                    "SELECT key, value FROM project_state WHERE project_name = $1",
                    project_name,
                )
                return {row["key"]: row["value"] for row in rows}
        except Exception as e:
            logger.error(f"Error listing project state for {project_name}: {e}")
            return {}

    # =========================================================================
    # P2P Swarm Tracking
    # =========================================================================

    async def announce_piece(
        self, artifact_id: str, worker_id: str, piece_index: int, ip: str, port: int
    ) -> bool:
        try:
            async with self._pool.acquire() as conn:
                await conn.execute(
                    """
                    INSERT INTO swarm_pieces (artifact_id, worker_id, piece_index, ip_address, port, updated_at)
                    VALUES ($1, $2, $3, $4, $5, $6)
                    ON CONFLICT (artifact_id, worker_id, piece_index) DO UPDATE SET
                        ip_address = EXCLUDED.ip_address,
                        port = EXCLUDED.port,
                        updated_at = EXCLUDED.updated_at
                """,
                    artifact_id,
                    worker_id,
                    piece_index,
                    ip,
                    port,
                    datetime.now(),
                )
                return True
        except Exception as e:
            logger.error(f"Error announcing piece {piece_index} for {artifact_id}: {e}")
            return False

    async def announce_pieces(
        self, artifact_id: str, worker_id: str, pieces: List[int], ip: str, port: int
    ) -> bool:
        try:
            now = datetime.now()
            async with self._pool.acquire() as conn:
                # We can use a single multi-row insert or loop
                # loop is safer for ON CONFLICT in some cases but slower
                # let's use a batch approach
                params = [(artifact_id, worker_id, p, ip, port, now) for p in pieces]
                await conn.executemany(
                    """
                    INSERT INTO swarm_pieces (artifact_id, worker_id, piece_index, ip_address, port, updated_at)
                    VALUES ($1, $2, $3, $4, $5, $6)
                    ON CONFLICT (artifact_id, worker_id, piece_index) DO UPDATE SET
                        ip_address = EXCLUDED.ip_address,
                        port = EXCLUDED.port,
                        updated_at = EXCLUDED.updated_at
                """,
                    params,
                )
                return True
        except Exception as e:
            logger.error(f"Error announcing bitfield for {artifact_id}: {e}")
            return False

    async def get_peers(self, artifact_id: str) -> List[Dict[str, Any]]:
        try:
            async with self._pool.acquire() as conn:
                # Group pieces by worker
                rows = await conn.fetch(
                    """
                    SELECT worker_id, ip_address, port, array_agg(piece_index) as pieces
                    FROM swarm_pieces
                    WHERE artifact_id = $1
                    AND updated_at > $2
                    GROUP BY worker_id, ip_address, port
                """,
                    artifact_id,
                    datetime.now() - timedelta(minutes=30),  # Stale peer timeout
                )
                return [dict(row) for row in rows]
        except Exception as e:
            logger.error(f"Error getting peers for {artifact_id}: {e}")
            return []

    # =========================================================================
    # Schedule Management
    # =========================================================================

    async def create_schedule(self, data: dict) -> str:
        import uuid

        schedule_id = data.get("schedule_id") or str(uuid.uuid4())
        now = datetime.now()
        try:
            async with self._pool.acquire() as conn:
                await conn.execute(
                    """
                    INSERT INTO schedules
                        (schedule_id, name, project_name, cron_expression,
                         job_template, is_active, next_run_at, run_count,
                         max_runs, created_at, updated_at)
                    VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11)
                    """,
                    schedule_id,
                    data["name"],
                    data.get("project_name"),
                    data["cron_expression"],
                    (
                        data["job_template"]
                        if isinstance(data["job_template"], str)
                        else json.dumps(data["job_template"])
                    ),
                    data.get("is_active", True),
                    data.get("next_run_at", now),
                    data.get("run_count", 0),
                    data.get("max_runs"),
                    now,
                    now,
                )
            return schedule_id
        except Exception as e:
            logger.error(f"Error creating schedule: {e}")
            raise

    async def get_schedule(self, schedule_id: str) -> Optional[Dict[str, Any]]:
        try:
            async with self._pool.acquire() as conn:
                row = await conn.fetchrow(
                    "SELECT * FROM schedules WHERE schedule_id = $1", schedule_id
                )
                if row:
                    result = dict(row)
                    if isinstance(result.get("job_template"), str):
                        result["job_template"] = json.loads(result["job_template"])
                    return result
                return None
        except Exception as e:
            logger.error(f"Error getting schedule {schedule_id}: {e}")
            return None

    async def list_schedules(
        self,
        project_name: Optional[str] = None,
        active_only: bool = False,
    ) -> List[Dict[str, Any]]:
        try:
            async with self._pool.acquire() as conn:
                query = "SELECT * FROM schedules WHERE 1=1"
                params: list = []
                idx = 1

                if project_name:
                    query += f" AND project_name = ${idx}"
                    params.append(project_name)
                    idx += 1

                if active_only:
                    query += " AND is_active = TRUE"

                query += " ORDER BY created_at DESC"
                rows = await conn.fetch(query, *params)
                results = []
                for row in rows:
                    r = dict(row)
                    if isinstance(r.get("job_template"), str):
                        r["job_template"] = json.loads(r["job_template"])
                    results.append(r)
                return results
        except Exception as e:
            logger.error(f"Error listing schedules: {e}")
            return []

    # Whitelist of columns the public update_schedule API may modify.
    # Anything else (including arbitrary keys submitted by an HTTP client) is
    # silently dropped. Without this guard, attacker-controlled keys flowed
    # straight into the SET clause via f-string interpolation.
    _SCHEDULE_UPDATABLE_COLUMNS = frozenset(
        {
            "name",
            "project_name",
            "cron_expression",
            "job_template",
            "is_active",
            "last_run_at",
            "next_run_at",
            "run_count",
            "max_runs",
        }
    )

    async def update_schedule(self, schedule_id: str, updates: dict) -> bool:
        try:
            async with self._pool.acquire() as conn:
                sets = []
                params: list = []
                idx = 1
                for key, value in updates.items():
                    if key not in self._SCHEDULE_UPDATABLE_COLUMNS:
                        logger.warning(
                            f"update_schedule: ignoring non-whitelisted column {key!r}"
                        )
                        continue
                    if key == "job_template" and not isinstance(value, str):
                        value = json.dumps(value)
                    sets.append(f"{key} = ${idx}")
                    params.append(value)
                    idx += 1

                if not sets:
                    return False

                sets.append(f"updated_at = ${idx}")
                params.append(datetime.now())
                idx += 1

                params.append(schedule_id)
                query = (
                    f"UPDATE schedules SET {', '.join(sets)} WHERE schedule_id = ${idx}"
                )

                result = await conn.execute(query, *params)
                return result.split()[-1] != "0"
        except Exception as e:
            logger.error(f"Error updating schedule {schedule_id}: {e}")
            return False

    async def delete_schedule(self, schedule_id: str) -> bool:
        try:
            async with self._pool.acquire() as conn:
                result = await conn.execute(
                    "DELETE FROM schedules WHERE schedule_id = $1", schedule_id
                )
                return result.split()[-1] != "0"
        except Exception as e:
            logger.error(f"Error deleting schedule {schedule_id}: {e}")
            return False

    async def get_due_schedules(self) -> List[Dict[str, Any]]:
        try:
            async with self._pool.acquire() as conn:
                rows = await conn.fetch(
                    """
                    SELECT * FROM schedules
                    WHERE is_active = TRUE AND next_run_at <= $1
                    ORDER BY next_run_at ASC
                    """,
                    datetime.now(),
                )
                results = []
                for row in rows:
                    r = dict(row)
                    if isinstance(r.get("job_template"), str):
                        r["job_template"] = json.loads(r["job_template"])
                    results.append(r)
                return results
        except Exception as e:
            logger.error(f"Error getting due schedules: {e}")
            return []

    async def mark_schedule_run(self, schedule_id: str, next_run_at: datetime) -> bool:
        try:
            async with self._pool.acquire() as conn:
                result = await conn.execute(
                    """
                    UPDATE schedules
                    SET last_run_at = $1,
                        next_run_at = $2,
                        run_count = run_count + 1,
                        updated_at = $1
                    WHERE schedule_id = $3
                    """,
                    datetime.now(),
                    next_run_at,
                    schedule_id,
                )
                return result.split()[-1] != "0"
        except Exception as e:
            logger.error(f"Error marking schedule run {schedule_id}: {e}")
            return False
