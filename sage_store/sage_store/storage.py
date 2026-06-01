"""
Storage management for Sage Store.
"""

import logging
import os
import time
import asyncio
import aiofiles
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any, List, Optional

logger = logging.getLogger(__name__)


class StorageManager:
    """
    Manages physical storage of artifacts.
    """

    def __init__(self, base_path: str = "artifacts"):
        """
        Initialize storage manager.

        Args:
            base_path: Base directory for storing artifacts
        """
        self.base_path = Path(base_path).absolute()
        self._ensure_base_path()
        logger.info(f"StorageManager initialized at {self.base_path}")

    def _ensure_base_path(self):
        """Ensure the base storage directory exists."""
        os.makedirs(self.base_path, exist_ok=True)

    @staticmethod
    def _reject_unsafe_segment(value: str, label: str) -> None:
        """Raise ValueError if `value` would escape the storage root.

        Rejects: empty strings, absolute paths, NUL bytes, parent traversal
        (`..` as any path component), and Windows-style drive prefixes.
        """
        if not value:
            raise ValueError(f"{label} must not be empty")
        if "\x00" in value:
            raise ValueError(f"{label} contains a null byte: {value!r}")
        # Reject anything that's absolute or has a Windows drive component.
        if os.path.isabs(value) or (len(value) > 1 and value[1] == ":"):
            raise ValueError(f"{label} must be a relative path: {value!r}")
        posix_parts = PurePosixPath(value).parts
        windows_parts = PureWindowsPath(value).parts
        if any(part == ".." for part in posix_parts + windows_parts):
            raise ValueError(f"{label} must not contain '..': {value!r}")

    def prepare_save_path(
        self, filename: str, sub_dir: Optional[str] = None
    ) -> tuple[Path, str]:
        """
        Prepare the directory and return paths for saving an artifact.

        Returns:
            Tuple of (absolute_file_path, relative_path)

        Raises:
            ValueError: if filename or sub_dir would escape the storage root.
        """
        # filename must be a leaf, not a path. sub_dir may have nesting but
        # must not escape upward. Both checks happen before any FS work.
        self._reject_unsafe_segment(filename, "filename")
        if "/" in filename or "\\" in filename or os.sep in filename:
            raise ValueError(f"filename must not contain path separators: {filename!r}")

        target_dir = self.base_path
        if sub_dir:
            self._reject_unsafe_segment(sub_dir, "sub_dir")
            target_dir = target_dir / sub_dir
            # Defense in depth: ensure the resolved path is still inside base.
            resolved = target_dir.resolve()
            if (
                self.base_path.resolve() not in resolved.parents
                and resolved != self.base_path.resolve()
            ):
                raise ValueError(f"sub_dir resolves outside storage root: {sub_dir!r}")
            os.makedirs(target_dir, exist_ok=True)

        file_path = target_dir / filename
        relative_path = os.path.relpath(file_path, self.base_path)
        return file_path, relative_path

    async def save_artifact(
        self, filename: str, data: bytes, sub_dir: Optional[str] = None
    ) -> str:
        """
        Save an artifact to storage (Async).

        Args:
            filename: Name of the file
            data: Binary content
            sub_dir: Optional subdirectory (e.g., project name)

        Returns:
            The relative path to the saved artifact
        """
        file_path, relative_path = await asyncio.to_thread(
            self.prepare_save_path, filename, sub_dir
        )

        async with aiofiles.open(file_path, "wb") as f:
            await f.write(data)

        logger.info(f"Saved artifact (async): {relative_path}")
        return relative_path

    async def stream_artifact(
        self, filename: str, stream, sub_dir: Optional[str] = None
    ) -> str:
        """
        Stream data from an async iterator to an artifact file.

        Args:
            filename: Name of the file
            stream: Async iterable yielding bytes
            sub_dir: Optional subdirectory

        Returns:
            The relative path to the saved artifact
        """
        file_path, relative_path = await asyncio.to_thread(
            self.prepare_save_path, filename, sub_dir
        )

        async with aiofiles.open(file_path, "wb") as f:
            async for chunk in stream:
                if chunk:
                    await f.write(chunk)

        logger.info(f"Streamed artifact: {relative_path}")
        return relative_path

    def get_artifact_path(self, relative_path: str) -> Optional[Path]:
        """
        Get the absolute path to an artifact.

        Args:
            relative_path: Relative path returned by save_artifact

        Returns:
            Absolute Path object if exists, None otherwise
        """
        try:
            self._reject_unsafe_segment(relative_path, "relative_path")
        except ValueError:
            logger.warning(f"Illegal path access attempted: {relative_path}")
            return None

        base = self.base_path.resolve()
        candidate = base / relative_path
        if candidate.is_symlink():
            logger.warning(f"Artifact path is a symlink: {relative_path}")
            return None

        file_path = candidate.resolve()

        if file_path.exists() and file_path.is_file():
            # Resolve symlinks before containment checks so a symlink inside the
            # artifact tree cannot expose files outside it.
            if base in file_path.parents:
                return file_path

        logger.warning(f"Artifact not found: {relative_path}")
        return None

    def list_artifacts(
        self,
        sub_dir: Optional[str] = None,
        include_details: bool = False,
        limit: Optional[int] = None,
    ) -> List:
        """
        List artifacts, optionally filtered by subdirectory and capped to
        `limit` entries.

        The `logs/` subtree is excluded — task logs live alongside artifacts on
        disk for convenience but are not artifacts and can grow into thousands
        of entries that bog down a full walk. Pass `sub_dir="logs"` explicitly
        if you really want them.

        With `limit`, the walk stops as soon as that many entries have been
        collected — important for large stores where a full enumeration can
        take many seconds.

        Args:
            sub_dir: Optional subdirectory filter
            include_details: If True, return list of dicts with name, size, modified
                           If False, return list of relative paths (legacy behavior)
            limit: Max entries to return. None = unlimited.
        """
        target_dir = self.base_path
        if sub_dir:
            self._reject_unsafe_segment(sub_dir, "sub_dir")
            target_dir = target_dir / sub_dir

        if not target_dir.exists():
            return []

        if limit is not None and limit <= 0:
            return []

        # Skip the logs/ directory unless the caller explicitly asked for it.
        skip_logs = not sub_dir or not str(sub_dir).startswith("logs")

        artifacts: List[Any] = []
        for root, dirs, files in os.walk(target_dir):
            if skip_logs and root == str(self.base_path):
                # Prune top-level "logs" so os.walk doesn't descend into it.
                dirs[:] = [d for d in dirs if d != "logs"]
            for file in files:
                full_path = Path(root) / file
                rel_path = os.path.relpath(full_path, self.base_path)

                if include_details:
                    try:
                        stat = full_path.stat()
                        artifacts.append(
                            {
                                "name": rel_path,
                                "size": stat.st_size,
                                "modified": stat.st_mtime,
                            }
                        )
                    except OSError:
                        artifacts.append({"name": rel_path, "size": 0, "modified": 0})
                else:
                    artifacts.append(rel_path)

                if limit is not None and len(artifacts) >= limit:
                    return artifacts

        return artifacts

    def delete_artifact(self, relative_path: str) -> bool:
        """Delete an artifact."""
        path = self.get_artifact_path(relative_path)
        if path:
            os.remove(path)
            logger.info(f"Deleted artifact: {relative_path}")
            return True
        return False

    async def append_log(self, task_id: str, data: str):
        """
        Append log data for a task (Async).

        Args:
            task_id: Unique task identifier
            data: Log text to append
        """
        self._reject_unsafe_segment(task_id, "task_id")
        if "/" in task_id or "\\" in task_id or os.sep in task_id:
            raise ValueError(f"task_id must not contain path separators: {task_id!r}")

        log_dir = self.base_path / "logs"
        await asyncio.to_thread(os.makedirs, log_dir, exist_ok=True)

        log_file = log_dir / f"{task_id}.log"
        async with aiofiles.open(log_file, "a") as f:
            await f.write(data)

    def get_log_path(self, task_id: str) -> Optional[Path]:
        """Get the absolute path to a task's log file."""
        try:
            self._reject_unsafe_segment(task_id, "task_id")
        except ValueError:
            return None
        if "/" in task_id or "\\" in task_id or os.sep in task_id:
            return None

        base = self.base_path.resolve()
        log_file = (base / "logs" / f"{task_id}.log").resolve()
        if base not in log_file.parents:
            return None
        if log_file.exists():
            return log_file
        return None

    def cleanup_old_artifacts(self, retention_days: int) -> int:
        """
        Delete artifacts older than retention_days.

        Args:
            retention_days: Number of days to keep files.

        Returns:
            Number of files deleted.
        """
        if retention_days <= 0:
            return 0

        deleted_count = 0
        cutoff_time = time.time() - (retention_days * 86400)

        logger.info(f"Starting artifact cleanup (Retention: {retention_days} days)")

        try:
            for root, dirs, files in os.walk(self.base_path):
                for file in files:
                    file_path = Path(root) / file
                    # Ensure we don't delete logs if retention policy differs, but here we assume same policy.
                    # Or check extensions? Let's just do time-based for everything in artifacts/.

                    try:
                        mtime = os.path.getmtime(file_path)
                        if mtime < cutoff_time:
                            os.remove(file_path)
                            deleted_count += 1
                            logger.debug(f"Deleted old artifact: {file_path}")
                    except OSError as e:
                        logger.warning(f"Error checking/deleting {file_path}: {e}")

            # Cleanup empty directories
            for root, dirs, files in os.walk(self.base_path, topdown=False):
                for name in dirs:
                    try:
                        p = Path(root) / name
                        if not any(p.iterdir()):
                            os.rmdir(p)
                    except OSError:
                        pass

            if deleted_count > 0:
                logger.info(
                    f"Cleanup complete. Deleted {deleted_count} stale artifacts."
                )
            else:
                logger.info("Cleanup complete. No stale artifacts found.")

            return deleted_count

        except Exception as e:
            logger.error(f"Failed to cleanup artifacts: {e}")
            return 0
