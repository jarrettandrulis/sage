"""
Configuration for Sagent.

Supports environment variable overrides for all settings.
"""

import os

# Check if running in test mode
SAGENT_TEST_MODE = os.environ.get("SAGENT_TEST_MODE", "false").lower() == "true"

# Debug mode - enables verbose logging
SAGENT_DEBUG = os.environ.get("SAGENT_DEBUG", "false").lower() == "true"

# Dry run mode - simulate task execution without side effects
SAGENT_DRY_RUN = os.environ.get("SAGENT_DRY_RUN", "false").lower() == "true"

# Core Sagent intervals
CHECKIN_INTERVAL = int(os.environ.get("SAGENT_CHECKIN_INTERVAL", "180"))  # 3 minutes
TASK_INTERVAL = int(os.environ.get("SAGENT_TASK_INTERVAL", "15"))  # 15 seconds
HEARTBEAT_INTERVAL = int(
    os.environ.get("SAGENT_HEARTBEAT_INTERVAL", "30")
)  # 30 seconds

# Host paths
if SAGENT_TEST_MODE:
    # Use temporary directories for testing
    BASE_DIR = "/tmp/sagent_test"
elif os.name == "nt":
    BASE_DIR = os.path.join(os.environ.get("APPDATA", "C:\\"), "Sage")
elif os.uname().sysname == "Darwin" and os.getuid() != 0:
    # macOS user-mode
    BASE_DIR = os.path.expanduser("~/Library/Application Support/Sage")
else:
    # Production paths (Linux or root)
    BASE_DIR = "/etc/sage"

LOG_DIR = os.path.join(BASE_DIR, "logs")
WORKER_ID_FILE = os.path.join(BASE_DIR, "sagent_worker_id")
TASK_DIR = os.path.join(BASE_DIR, "tasks")
TASK_LOG_DIR = os.path.join(BASE_DIR, "task_logs")
PID_DIR = os.path.join(LOG_DIR, "state", "pids")

# Log file configuration
LOG_FILE = os.path.join(LOG_DIR, "sagent.log")
LOG_RETENTION_DAYS = int(os.environ.get("SAGENT_LOG_RETENTION_DAYS", "7"))

# Static Configuration Overrides
SAGE_SERVER_URL = os.environ.get("SAGE_SERVER_URL")
SAGE_STORE_URL = os.environ.get("SAGE_STORE_URL")
SAGE_UTM_TEMPLATE = os.environ.get("SAGE_UTM_TEMPLATE", "sage-macos-base")
SAGE_UTM_USER = os.environ.get("SAGE_UTM_USER", "sage")
SAGE_UTM_KEY = os.environ.get("SAGE_UTM_KEY", os.path.expanduser("~/.ssh/id_rsa"))

# Runtime limits and reliability settings
MIN_DISK_PCT = float(
    os.environ.get("SAGENT_MIN_DISK_PCT", "5.0")
)  # Minimum free disk % before rejecting tasks
TASK_TIMEOUT_MINUTES = int(
    os.environ.get("SAGENT_TASK_TIMEOUT_MINUTES", "1440")
)  # 24 hours for ML training
MAX_ARTIFACT_CACHE_GB = float(
    os.environ.get("SAGENT_MAX_CACHE_GB", "10.0")
)  # LRU cache eviction threshold
HEALTH_CHECK_TIMEOUT = int(
    os.environ.get("SAGENT_HEALTH_CHECK_TIMEOUT", "10")
)  # Seconds to wait for server health
PRESERVE_FAILED_TASKS = (
    os.environ.get("SAGENT_PRESERVE_FAILED", "false").lower() == "true"
)  # Keep work dir on failure

# Container settings
CONTAINER_STARTUP_TIMEOUT = int(
    os.environ.get("SAGENT_CONTAINER_STARTUP_TIMEOUT", "60")
)  # Seconds to wait for container start
CONTAINER_STOP_TIMEOUT = int(
    os.environ.get("SAGENT_CONTAINER_STOP_TIMEOUT", "30")
)  # Seconds for graceful shutdown
CONTAINER_HEALTH_CHECK_INTERVAL = int(
    os.environ.get("SAGENT_HEALTH_CHECK_INTERVAL", "60")
)  # Seconds between health checks

# Stale task detection
STALE_TASK_THRESHOLD_HOURS = float(
    os.environ.get("SAGENT_STALE_TASK_HOURS", "24.0")
)  # Hours before task is considered stale

# Log batching
LOG_BATCH_SIZE = int(
    os.environ.get("SAGENT_LOG_BATCH_SIZE", "50")
)  # Lines to batch before upload
LOG_BATCH_INTERVAL = int(
    os.environ.get("SAGENT_LOG_BATCH_INTERVAL", "10")
)  # Seconds between batch uploads

# System info refresh
SYSTEM_INFO_REFRESH_INTERVAL = int(
    os.environ.get("SAGENT_SYSINFO_REFRESH", "300")
)  # Seconds between full refresh

# Priority queue (higher = more important)
DEFAULT_TASK_PRIORITY = int(os.environ.get("SAGENT_DEFAULT_PRIORITY", "0"))


def get_config_summary() -> dict:
    """Return a summary of current configuration for debugging."""
    return {
        "debug": SAGENT_DEBUG,
        "dry_run": SAGENT_DRY_RUN,
        "test_mode": SAGENT_TEST_MODE,
        "base_dir": BASE_DIR,
        "checkin_interval": CHECKIN_INTERVAL,
        "task_interval": TASK_INTERVAL,
        "task_timeout_minutes": TASK_TIMEOUT_MINUTES,
        "min_disk_pct": MIN_DISK_PCT,
        "max_artifact_cache_gb": MAX_ARTIFACT_CACHE_GB,
        "stale_task_hours": STALE_TASK_THRESHOLD_HOURS,
        "log_batch_size": LOG_BATCH_SIZE,
    }
