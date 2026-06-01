"""
Artifact cache management for Sagent.

Implements LRU (Least Recently Used) cache eviction to prevent
disk exhaustion from accumulated artifact downloads.
"""

import logging
from pathlib import Path

logger = logging.getLogger(__name__)


def get_cache_size_bytes(cache_dir: Path) -> int:
    """Get total size of all files in cache directory."""
    if not cache_dir.exists():
        return 0

    total = 0
    try:
        for f in cache_dir.rglob("*"):
            if f.is_file():
                try:
                    total += f.stat().st_size
                except OSError:
                    pass
    except Exception as e:
        logger.warning(f"Error calculating cache size: {e}")

    return total


def get_cache_files_by_access_time(cache_dir: Path) -> list:
    """
    Get all files in cache sorted by last access time (oldest first).

    Returns:
        List of (file_path, size_bytes, atime) tuples, oldest access first
    """
    files: list = []

    if not cache_dir.exists():
        return files

    try:
        for f in cache_dir.rglob("*"):
            if f.is_file():
                try:
                    stat = f.stat()
                    files.append((f, stat.st_size, stat.st_atime))
                except OSError:
                    pass
    except Exception as e:
        logger.warning(f"Error listing cache files: {e}")

    # Sort by access time, oldest first
    files.sort(key=lambda x: x[2])
    return files


def evict_old_artifacts(
    cache_dir: Path, max_size_gb: float, target_pct: float = 0.8
) -> int:
    """
    Remove oldest artifacts when cache exceeds max size.

    Args:
        cache_dir: Directory containing cached artifacts
        max_size_gb: Maximum cache size in GB before eviction
        target_pct: Target size as percentage of max after eviction (default 80%)

    Returns:
        Number of files evicted
    """
    max_bytes = max_size_gb * (1024**3)
    target_bytes = max_bytes * target_pct

    current_size = get_cache_size_bytes(cache_dir)

    if current_size <= max_bytes:
        logger.debug(
            f"Cache size {current_size / 1e9:.2f}GB is below limit {max_size_gb}GB"
        )
        return 0

    logger.info(
        f"Cache size {current_size / 1e9:.2f}GB exceeds limit {max_size_gb}GB. Starting eviction..."
    )

    files = get_cache_files_by_access_time(cache_dir)
    evicted = 0

    for file_path, size, atime in files:
        if current_size <= target_bytes:
            break

        try:
            file_path.unlink()
            current_size -= size
            evicted += 1
            logger.debug(f"Evicted: {file_path.name} ({size / 1e6:.1f}MB)")
        except OSError as e:
            logger.warning(f"Failed to evict {file_path}: {e}")

    logger.info(f"Evicted {evicted} files. New cache size: {current_size / 1e9:.2f}GB")

    # Clean up empty directories
    cleanup_empty_dirs(cache_dir)

    return evicted


def cleanup_empty_dirs(cache_dir: Path) -> int:
    """Remove empty directories within the cache, bottom-up."""
    removed = 0

    if not cache_dir.exists():
        return 0

    try:
        # Walk bottom-up to remove empty dirs
        for dirpath in sorted(cache_dir.rglob("*"), reverse=True):
            if dirpath.is_dir():
                try:
                    dirpath.rmdir()  # Only succeeds if empty
                    removed += 1
                except OSError:
                    pass  # Not empty, skip
    except Exception as e:
        logger.warning(f"Error cleaning empty dirs: {e}")

    return removed


def get_cache_stats(cache_dir: Path) -> dict:
    """Get statistics about the artifact cache."""
    if not cache_dir.exists():
        return {
            "exists": False,
            "size_bytes": 0,
            "file_count": 0,
        }

    file_count = 0
    total_size = 0
    oldest_access = None
    newest_access = None

    try:
        for f in cache_dir.rglob("*"):
            if f.is_file():
                try:
                    stat = f.stat()
                    file_count += 1
                    total_size += stat.st_size
                    if oldest_access is None or stat.st_atime < oldest_access:
                        oldest_access = stat.st_atime
                    if newest_access is None or stat.st_atime > newest_access:
                        newest_access = stat.st_atime
                except OSError:
                    pass
    except Exception as e:
        logger.warning(f"Error getting cache stats: {e}")

    return {
        "exists": True,
        "size_bytes": total_size,
        "size_gb": total_size / (1024**3),
        "file_count": file_count,
        "oldest_access_time": oldest_access,
        "newest_access_time": newest_access,
    }
