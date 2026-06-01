"""
Main entry point for Sage Server.
Orchestrates HTTP server and database operations.
"""

import argparse
import asyncio
import logging
import os
import signal
import sys
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Optional

if TYPE_CHECKING:
    from .db.backend import DatabaseBackend

from .heartbeat_buffer import HeartbeatBuffer
from .http_server import HTTPServer
from .service_discovery import ServiceDiscovery, get_ip_address

# Configure logging defaults
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)

logger = logging.getLogger(__name__)


def create_database_backend(database_url: str) -> "DatabaseBackend":
    """
    Create database backend based on URL scheme.

    Args:
        database_url: PostgreSQL connection URL

    Returns:
        DatabaseBackend instance

    Raises:
        ValueError: If database_url is not a PostgreSQL URL
    """
    if database_url.startswith("postgresql://") or database_url.startswith(
        "postgres://"
    ):
        from .db.postgres_backend import PostgresBackend

        return PostgresBackend(database_url)
    else:
        raise ValueError(
            f"Invalid database URL: {database_url}. "
            "Sage requires a PostgreSQL connection URL."
        )


class SageServer:
    """
    Main Sage Server orchestrator.
    """

    def __init__(self, database_url: str, http_port: int):
        """
        Initialize Sage Server components.

        Args:
            database_url: PostgreSQL connection URL
            http_port: HTTP port for registration server
        """
        self.database_url = database_url
        self.http_port = http_port

        # Initialize components
        self.database: Optional["DatabaseBackend"] = None
        self.http_server: Optional[HTTPServer] = None
        self.service_discovery: Optional[ServiceDiscovery] = None
        self.heartbeat_buffer: Optional[HeartbeatBuffer] = None

        # Background tasks
        self.inactive_marker_task = None
        self.workflow_reconciler_task = None
        self.schedule_executor_task = None
        self.task_reaper_task = None
        self.running = False
        # Set to epoch so grace periods are satisfied immediately in tests.
        # start() overwrites this with the real startup time.
        self._started_at: datetime = datetime(2000, 1, 1)

    async def mark_inactive_hosts_periodically(self):
        """
        Background task that periodically marks inactive hosts.
        Runs every 60 seconds.

        Waits until the server has been up long enough for nodes to
        re-register after a server restart (same grace period as reaper).
        """
        grace_minutes = 5
        logger.info(f"Started inactive host marker (grace period={grace_minutes}m)")

        while self.running:
            try:
                await asyncio.sleep(60)
                if not (self.running and self.database):
                    continue

                # Don't mark hosts inactive until grace period expires
                uptime = datetime.now() - self._started_at
                if uptime < timedelta(minutes=grace_minutes):
                    continue

                await self.database.mark_inactive_hosts(inactive_threshold_minutes=30)
            except asyncio.CancelledError:
                logger.info("Inactive host marker task cancelled")
                break
            except Exception as e:
                logger.error(f"Error in inactive host marker: {e}")

    async def reconcile_workflows_periodically(self):
        """
        Background task that periodically reconciles workflow DAGs.
        Runs every 60 seconds.
        """
        logger.info("Started workflow reconciler task")

        while self.running:
            try:
                await asyncio.sleep(60)  # Check every minute
                if self.running and self.database:
                    await self.database.reconcile_workflows()
            except asyncio.CancelledError:
                logger.info("Workflow reconciler task cancelled")
                break
            except Exception as e:
                logger.error(f"Error in workflow reconciler: {e}")

    async def reap_stale_tasks_periodically(self):
        """
        Background task that detects tasks stuck in STARTED/RUNNING with no
        heartbeat and resets them for reassignment.  Runs every 60 seconds.

        Waits until the server has been up for at least the heartbeat timeout
        before reaping.  This prevents false reaps after a server restart —
        tasks need time to send a fresh heartbeat once the server is back.
        """
        heartbeat_timeout = 15  # minutes
        logger.info(
            f"Started stale task reaper (timeout={heartbeat_timeout}m, "
            f"grace period={heartbeat_timeout}m after startup)"
        )

        while self.running:
            try:
                await asyncio.sleep(60)
                if not (self.running and self.database):
                    continue

                # Don't reap until the server has been up long enough for
                # agents to reconnect and send fresh heartbeats
                uptime = datetime.now() - self._started_at
                if uptime < timedelta(minutes=heartbeat_timeout):
                    remaining = heartbeat_timeout - (uptime.total_seconds() / 60)
                    logger.debug(f"Reaper grace period: {remaining:.0f}m remaining")
                    continue

                await self.database.reap_stale_tasks(
                    heartbeat_timeout_minutes=heartbeat_timeout
                )
            except asyncio.CancelledError:
                logger.info("Stale task reaper cancelled")
                break
            except Exception as e:
                logger.error(f"Error in stale task reaper: {e}")

    async def execute_schedules_periodically(self):
        """
        Background task that checks for due schedules and executes them.
        Runs every 30 seconds.
        """
        logger.info("Started schedule executor task")

        while self.running:
            try:
                await asyncio.sleep(30)
                if not (self.running and self.database and self.http_server):
                    continue

                due = await self.database.get_due_schedules()
                for schedule in due:
                    try:
                        template = schedule["job_template"]
                        task_ids = await self.http_server._execute_job_submission(
                            template
                        )
                        logger.info(
                            f"Schedule '{schedule['name']}' triggered, "
                            f"created tasks: {task_ids}"
                        )

                        # Compute next run
                        from .cron_utils import compute_next_run

                        next_run = compute_next_run(schedule["cron_expression"])
                        await self.database.mark_schedule_run(
                            schedule["schedule_id"], next_run
                        )

                        # Auto-deactivate if max_runs reached
                        if schedule.get("max_runs"):
                            new_count = schedule.get("run_count", 0) + 1
                            if new_count >= schedule["max_runs"]:
                                await self.database.update_schedule(
                                    schedule["schedule_id"], {"is_active": False}
                                )
                                logger.info(
                                    f"Schedule '{schedule['name']}' deactivated "
                                    f"(max_runs={schedule['max_runs']} reached)"
                                )
                    except Exception as e:
                        logger.error(
                            f"Error executing schedule '{schedule.get('name')}': {e}"
                        )
            except asyncio.CancelledError:
                logger.info("Schedule executor task cancelled")
                break
            except Exception as e:
                logger.error(f"Error in schedule executor: {e}")

    async def start(self):
        """
        Start all Sage Server components.
        """
        try:
            self.running = True
            self._started_at = datetime.now()

            # Initialize database backend
            logger.info(f"Initializing database: {self.database_url}")
            self.database = create_database_backend(self.database_url)
            await self.database.connect()

            # Start background tasks
            self.inactive_marker_task = asyncio.create_task(
                self.mark_inactive_hosts_periodically()
            )
            self.workflow_reconciler_task = asyncio.create_task(
                self.reconcile_workflows_periodically()
            )
            self.schedule_executor_task = asyncio.create_task(
                self.execute_schedules_periodically()
            )
            self.task_reaper_task = asyncio.create_task(
                self.reap_stale_tasks_periodically()
            )

            # Start the heartbeat buffer — coalesces pure heartbeats into one
            # batched UPDATE every few seconds instead of an UPDATE per POST.
            self.heartbeat_buffer = HeartbeatBuffer(self.database)
            await self.heartbeat_buffer.start()

            # Start HTTP server
            logger.info(f"Starting HTTP server on port {self.http_port}")
            self.http_server = HTTPServer(
                self.database, self.http_port, heartbeat_buffer=self.heartbeat_buffer
            )
            await self.http_server.start()

            # Register service for discovery
            logger.info("Registering service for discovery...")
            self.service_discovery = ServiceDiscovery(port=self.http_port)
            await self.service_discovery.register_service()

            logger.info("=" * 60)
            logger.info("Sage Server started successfully!")
            logger.info(f"  Database: PostgreSQL")
            logger.info(f"  HTTP Port: {self.http_port}")
            server_ip = get_ip_address()
            if server_ip:
                logger.info(f"  Server Address: {server_ip}:{self.http_port}")
            logger.info("  Service Discovery: Enabled (_sage._tcp.local.)")
            logger.info("=" * 60)

            # Keep server running
            while self.running:
                await asyncio.sleep(1)

        except Exception as e:
            logger.error(f"Error starting Sage Server: {e}")
            await self.stop()
            raise

    async def stop(self):
        """
        Gracefully stop all Sage Server components.
        """
        logger.info("Shutting down Sage Server...")
        self.running = False

        # Unregister service discovery
        if self.service_discovery:
            await self.service_discovery.unregister_service()

        # Drain any pending heartbeats before tearing the DB down.
        if self.heartbeat_buffer:
            await self.heartbeat_buffer.stop()

        # Cancel background tasks
        for task in [
            self.inactive_marker_task,
            self.workflow_reconciler_task,
            self.schedule_executor_task,
            self.task_reaper_task,
        ]:
            if task:
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass

        # Stop HTTP server
        if self.http_server:
            await self.http_server.stop()

        # Close database
        if self.database:
            await self.database.close()

        logger.info("Sage Server stopped")


def parse_args():
    """
    Parse command-line arguments.

    Returns:
        Parsed arguments
    """
    parser = argparse.ArgumentParser(
        description="Sage Server - Registration server for distributed compute nodes",
        add_help=False,
    )

    parser.add_argument(
        "-h", "--help", action="help", help="Show this help message and exit"
    )

    parser.add_argument(
        "--database-url",
        type=str,
        default=os.environ.get("DATABASE_URL"),
        help=(
            "PostgreSQL connection URL. Falls back to $DATABASE_URL. "
            "No default is shipped so a stray launch can't pick up a known "
            "password — set this explicitly."
        ),
    )

    parser.add_argument(
        "--http-port",
        type=int,
        default=54321,
        help="HTTP port for registration server (default: 54321)",
    )

    parser.add_argument(
        "--log-level",
        type=str,
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"],
        help="Logging level (default: INFO)",
    )

    parser.add_argument(
        "--log-file",
        type=str,
        help="Path to log file. If set, enables log rotation (10MB, 5 backups).",
    )

    return parser.parse_args()


async def main():
    """
    Main entry point.
    """
    args = parse_args()

    if not args.database_url:
        sys.stderr.write(
            "Error: --database-url not set and $DATABASE_URL not in environment.\n"
            "Example: postgresql://sage:$(openssl rand -hex 24)@localhost:5432/sage\n"
        )
        sys.exit(2)

    # Set log level
    logging.getLogger().setLevel(getattr(logging, args.log_level))

    # Setup file logging if requested
    if args.log_file:
        from logging.handlers import RotatingFileHandler

        file_handler = RotatingFileHandler(
            args.log_file, maxBytes=10 * 1024 * 1024, backupCount=5  # 10MB
        )
        file_handler.setFormatter(
            logging.Formatter("%(asctime)s - %(name)s - %(levelname)s - %(message)s")
        )
        logging.getLogger().addHandler(file_handler)
        logger.info(f"Logging to file: {args.log_file}")

    # Create server instance
    server = SageServer(database_url=args.database_url, http_port=args.http_port)

    # Setup signal handlers
    loop = asyncio.get_event_loop()

    def handle_shutdown_signal():
        logger.info("Received shutdown signal")
        asyncio.create_task(server.stop())
        loop.stop()

    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, handle_shutdown_signal)

    try:
        await server.start()
    except KeyboardInterrupt:
        logger.info("Keyboard interrupt received")
    except Exception as e:
        logger.error(f"Fatal error: {e}")
        raise
    finally:
        await server.stop()


def run_main():
    """Console script entry point."""
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("Exiting...")
        sys.exit(0)


if __name__ == "__main__":
    run_main()
