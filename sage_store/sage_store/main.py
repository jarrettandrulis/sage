"""
Main entry point for Sage Store.
"""

import argparse
import asyncio
import logging
import signal

from .http_server import StoreHTTPServer
from .service_discovery import StoreServiceDiscovery
from .storage import StorageManager

# Configure logging
logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger("sage_store")


async def main():
    parser = argparse.ArgumentParser(
        description="Sage Store - Artifact Repository", add_help=False
    )
    parser.add_argument(
        "-h", "--help", action="help", help="Show this help message and exit"
    )
    parser.add_argument("--port", type=int, default=54322, help="Port to listen on")
    parser.add_argument(
        "--storage",
        type=str,
        default="artifacts",
        help="Directory for storing artifacts/cache",
    )
    parser.add_argument(
        "--log-file", type=str, help="Path to log file. If set, enables log rotation."
    )
    parser.add_argument(
        "--log-level",
        type=str,
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        help="Logging level",
    )
    parser.add_argument(
        "--retention-days",
        type=int,
        default=30,
        help="Days to keep artifacts (default: 30)",
    )
    parser.add_argument(
        "--cleanup-interval-hours",
        type=float,
        default=24.0,
        help="Hours between artifact cleanup scans (default: 24)",
    )
    parser.add_argument(
        "--cleanup-initial-delay-seconds",
        type=float,
        default=None,
        help=(
            "Seconds to wait before the first artifact cleanup scan. "
            "Defaults to one cleanup interval."
        ),
    )

    # Azure Blob Storage options
    parser.add_argument(
        "--azure",
        action="store_true",
        help="Enable Azure Blob Storage as primary backend",
    )
    parser.add_argument(
        "--azure-container",
        type=str,
        default="sage-artifacts",
        help="Azure Blob container name",
    )
    parser.add_argument(
        "--azure-credentials",
        type=str,
        default="protected.src",
        help="Path to credentials file (key=value format)",
    )
    parser.add_argument(
        "--azure-region",
        type=str,
        help="Azure region for backup/primary storage",
    )
    parser.add_argument(
        "--azure-reconcile-interval",
        type=float,
        default=6.0,
        help="Azure reconciliation interval in hours (default: 6.0)",
    )

    args = parser.parse_args()

    # Reconfigure logging
    logging.getLogger().setLevel(getattr(logging, args.log_level))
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

    # Create storage manager based on mode
    if args.azure:
        from .azure_storage import AzureBlobStorageManager, load_protected_src

        # Load credentials
        creds = load_protected_src(args.azure_credentials)
        conn_string = creds.get("AZURE_STORE_CONN_STRING", "")
        acct_name = creds.get("AZURE_STORE_ACCT_NAME", "")
        access_key = creds.get("AZURE_STORE_ACCESS_KEY", "")

        if not conn_string and not (acct_name and access_key):
            logger.error(
                "Azure mode requires AZURE_STORE_CONN_STRING or AZURE_STORE_ACCT_NAME + AZURE_STORE_ACCESS_KEY"
            )
            return

        storage_manager = AzureBlobStorageManager(
            connection_string=conn_string,
            container_name=args.azure_container,
            local_cache_path=args.storage,
            account_name=acct_name,
            access_key=access_key,
            azure_region=args.azure_region,
        )
        logger.info(f"Azure Blob Storage enabled: container={args.azure_container}")
    else:
        storage_manager = StorageManager(base_path=args.storage)

    # Create HTTP server
    server = StoreHTTPServer(storage_manager, port=args.port)

    # Create service discovery
    discovery = StoreServiceDiscovery(port=args.port)

    # Setup signal handlers for graceful shutdown
    loop = asyncio.get_running_loop()
    stop_event = asyncio.Event()

    def signal_handler():
        logger.info("Shutdown signal received")
        stop_event.set()

    # Background tasks
    async def sleep_until_stop(seconds: float):
        deadline = max(0.0, seconds)
        while deadline > 0 and not stop_event.is_set():
            sleep_for = min(deadline, 60.0)
            await asyncio.sleep(sleep_for)
            deadline -= sleep_for

    async def cleanup_loop():
        if args.retention_days <= 0:
            logger.info("Artifact cleanup disabled (retention-days <= 0)")
            return

        interval_seconds = max(60.0, args.cleanup_interval_hours * 3600)
        initial_delay = (
            interval_seconds
            if args.cleanup_initial_delay_seconds is None
            else max(0.0, args.cleanup_initial_delay_seconds)
        )

        logger.info(
            "Artifact cleanup scheduled "
            f"(retention={args.retention_days} days, "
            f"interval={interval_seconds:.0f}s, "
            f"initial_delay={initial_delay:.0f}s)"
        )
        await sleep_until_stop(initial_delay)

        while not stop_event.is_set():
            try:
                # Run cleanup (sync method) in executor
                await loop.run_in_executor(
                    None, storage_manager.cleanup_old_artifacts, args.retention_days
                )

                await sleep_until_stop(interval_seconds)
            except Exception as e:
                logger.error(f"Error in cleanup task: {e}")
                await sleep_until_stop(300)  # Retry after 5 mins on error

    async def reconcile_loop():
        if not args.azure:
            return

        logger.info(
            f"Starting Azure reconciliation task (Interval: {args.azure_reconcile_interval} hours)"
        )
        # Trigger first reconciliation soon after startup (but let server start first)
        await asyncio.sleep(10)

        while not stop_event.is_set():
            try:
                # Trigger reconciliation (sync method) in executor
                await loop.run_in_executor(None, storage_manager.reconcile_with_azure)

                # Sleep based on interval
                interval_seconds = int(args.azure_reconcile_interval * 3600)
                # Check for cancellation every minute
                for _ in range(max(1, interval_seconds // 60)):
                    if stop_event.is_set():
                        return
                    await asyncio.sleep(60)
            except Exception as e:
                logger.error(f"Error in Azure reconciliation task: {e}")
                await asyncio.sleep(300)  # Retry after 5 mins on error

    cleanup_task = asyncio.create_task(cleanup_loop())
    reconcile_task = asyncio.create_task(reconcile_loop())

    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, signal_handler)

    try:
        # Start server
        await server.start()

        # Register service over mDNS
        await discovery.register_service()

        logger.info("==========================================")
        logger.info("Sage Store service started successfully!")
        logger.info(f"  Storage Path: {storage_manager.base_path}")
        logger.info(f"  Listening on: {server.host}:{server.port}")
        logger.info("==========================================")

        # Wait until shutdown signal
        await stop_event.wait()

    except Exception as e:
        logger.error(f"Failed to start Sage Store: {e}")
    finally:
        # Cleanup
        logger.info("Shutting down...")
        cleanup_task.cancel()
        reconcile_task.cancel()
        try:
            await asyncio.gather(cleanup_task, reconcile_task, return_exceptions=True)
        except asyncio.CancelledError:
            pass

        await discovery.unregister_service()
        await server.stop()
        logger.info("Sage Store stopped")


def run_main():
    """Console script entry point."""
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    run_main()
