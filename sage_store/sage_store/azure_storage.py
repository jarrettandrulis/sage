"""
Azure Blob Storage backend with local caching for Sage Store.
"""

import logging
import os
import random
import time
from pathlib import Path
from typing import List, Optional, Tuple

from azure.core.exceptions import AzureError, ResourceNotFoundError
from azure.storage.blob import BlobServiceClient

from .storage import StorageManager

logger = logging.getLogger(__name__)


def load_protected_src(path: str) -> dict:
    """
    Load key=value pairs from a protected.src file.

    Args:
        path: Path to the .src file

    Returns:
        Dictionary of key-value pairs
    """
    config: dict[str, str] = {}
    src_path = Path(path)

    if not src_path.exists():
        logger.warning(f"Protected source file not found: {path}")
        return config

    with open(src_path, "r") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if "=" in line:
                key, value = line.split("=", 1)
                config[key.strip()] = value.strip()

    return config


class AzureBlobStorageManager:
    """
    Hybrid storage manager using Azure Blob as primary storage
    with local filesystem as a read-through cache.
    """

    def __init__(
        self,
        connection_string: str,
        container_name: str,
        local_cache_path: str = "artifacts",
        account_name: Optional[str] = None,
        access_key: Optional[str] = None,
        azure_region: Optional[str] = None,
    ):
        """
        Initialize Azure Blob storage with local cache.

        Args:
            connection_string: Azure Storage connection string
            container_name: Blob container name
            local_cache_path: Local directory for caching
            account_name: Optional account name (for logging/fallback)
            access_key: Optional access key (for fallback auth)
            azure_region: Optional Azure region name
        """
        self.container_name = container_name
        self.account_name = account_name
        self.azure_region = azure_region

        # Initialize local cache using existing StorageManager
        self.local_cache = StorageManager(base_path=local_cache_path)
        self.base_path = self.local_cache.base_path  # For health check compatibility

        # Initialize Azure client
        try:
            if connection_string:
                self.blob_service = BlobServiceClient.from_connection_string(
                    connection_string
                )
            elif account_name and access_key:
                account_url = f"https://{account_name}.blob.core.windows.net"
                self.blob_service = BlobServiceClient(
                    account_url, credential=access_key
                )
            else:
                raise ValueError(
                    "Either connection_string or (account_name + access_key) required"
                )

            self.container_client = self.blob_service.get_container_client(
                container_name
            )

            # Ensure container exists
            if not self.container_client.exists():
                self.container_client.create_container()
                logger.info(f"Created Azure container: {container_name}")

            logger.info(
                f"AzureBlobStorageManager initialized: container={container_name}, cache={local_cache_path}"
            )

        except AzureError as e:
            logger.error(f"Failed to initialize Azure Blob client: {e}")
            raise

    def prepare_save_path(
        self, filename: str, sub_dir: Optional[str] = None
    ) -> Tuple[Path, str]:
        """Prepare local cache path for streaming uploads."""
        return self.local_cache.prepare_save_path(filename, sub_dir)

    async def save_artifact(
        self, filename: str, data: bytes, sub_dir: Optional[str] = None
    ) -> str:
        """
        Save artifact to Azure Blob (primary) and local cache (secondary).
        Write-through caching pattern.
        """
        # Build blob name
        if sub_dir:
            blob_name = f"{sub_dir}/{filename}"
        else:
            blob_name = filename

        def _upload():
            blob_client = self.container_client.get_blob_client(blob_name)
            blob_client.upload_blob(data, overwrite=True)
            return True

        try:
            # Upload to Azure first (primary)
            self._execute_with_retry(_upload)
            logger.info(f"Uploaded to Azure: {blob_name}")

            # Write to local cache (secondary)
            await self.local_cache.save_artifact(filename, data, sub_dir)

            return blob_name

        except AzureError as e:
            logger.error(f"Azure upload failed for {blob_name} after retries: {e}")
            raise

    def upload_from_file(self, local_path: Path, blob_name: str) -> bool:
        """
        Upload a file from local path to Azure Blob.
        Used after streaming uploads write to local cache first.
        """

        def _upload():
            blob_client = self.container_client.get_blob_client(blob_name)
            with open(local_path, "rb") as f:
                blob_client.upload_blob(f, overwrite=True)
            return True

        try:
            self._execute_with_retry(_upload)
            logger.info(f"Synced to Azure: {blob_name}")
            return True
        except AzureError as e:
            logger.error(f"Failed to sync {blob_name} to Azure after retries: {e}")
            return False

    def get_artifact_path(self, relative_path: str) -> Optional[Path]:
        """
        Get artifact, checking local cache first, fetching from Azure if needed.
        Read-through caching pattern.
        """
        # Security check (inherited from local cache)
        if ".." in relative_path or relative_path.startswith("/"):
            logger.warning(f"Illegal path access attempted: {relative_path}")
            return None

        # Check local cache first
        local_path = self.local_cache.get_artifact_path(relative_path)
        if local_path:
            logger.debug(f"Cache hit: {relative_path}")
            return local_path

        # Cache miss - fetch from Azure
        logger.info(f"Cache miss, fetching from Azure: {relative_path}")

        def _download():
            blob_client = self.container_client.get_blob_client(relative_path)

            # Prepare local cache path
            parts = relative_path.rsplit("/", 1)
            if len(parts) == 2:
                sub_dir, filename = parts
            else:
                sub_dir, filename = None, parts[0]

            file_path, _ = self.local_cache.prepare_save_path(filename, sub_dir)

            # Download to cache
            with open(file_path, "wb") as f:
                download_stream = blob_client.download_blob()
                f.write(download_stream.readall())
            return file_path

        try:
            return self._execute_with_retry(_download)
        except ResourceNotFoundError:
            logger.warning(f"Artifact not found in Azure: {relative_path}")
            return None
        except AzureError as e:
            logger.error(
                f"Azure download failed for {relative_path} after retries: {e}"
            )
            return None

    def list_artifacts(
        self,
        sub_dir: Optional[str] = None,
        include_details: bool = False,
        limit: Optional[int] = None,
    ) -> List:
        """List artifacts in Azure container."""

        def _list():
            prefix = f"{sub_dir}/" if sub_dir else None
            blobs = self.container_client.list_blobs(name_starts_with=prefix)
            artifacts = []
            if limit is not None and limit <= 0:
                return artifacts

            for blob in blobs:
                if include_details:
                    size = getattr(blob, "size", 0) or 0
                    if not isinstance(size, (int, float)):
                        size = 0

                    modified = getattr(blob, "last_modified", 0) or 0
                    if hasattr(modified, "timestamp"):
                        modified = modified.timestamp()
                    elif not isinstance(modified, (int, float, str)):
                        modified = 0

                    artifacts.append(
                        {
                            "name": blob.name,
                            "size": size,
                            "modified": modified,
                        }
                    )
                else:
                    artifacts.append(blob.name)

                if limit is not None and len(artifacts) >= limit:
                    break

            return artifacts

        try:
            return self._execute_with_retry(_list)
        except AzureError as e:
            logger.error(f"Failed to list Azure blobs after retries: {e}")
            return []

    def delete_artifact(self, relative_path: str) -> bool:
        """Delete from both Azure and local cache."""
        success = True

        def _delete():
            blob_client = self.container_client.get_blob_client(relative_path)
            blob_client.delete_blob()
            return True

        # Delete from Azure
        try:
            self._execute_with_retry(_delete)
            logger.info(f"Deleted from Azure: {relative_path}")
        except ResourceNotFoundError:
            pass  # Already gone
        except AzureError as e:
            logger.error(f"Azure delete failed for {relative_path} after retries: {e}")
            success = False

        # Delete from local cache
        self.local_cache.delete_artifact(relative_path)

        return success

    async def append_log(self, task_id: str, data: str):
        """Append log data (local only for performance)."""
        await self.local_cache.append_log(task_id, data)

    def get_log_path(self, task_id: str) -> Optional[Path]:
        """Get log path from local cache."""
        return self.local_cache.get_log_path(task_id)

    def cleanup_old_artifacts(self, retention_days: int) -> int:
        """
        Cleanup old artifacts from local cache only.
        Azure lifecycle management should handle blob cleanup.
        """
        return self.local_cache.cleanup_old_artifacts(retention_days)

    def _execute_with_retry(self, operation, *args, **kwargs):
        """Execute an operation with exponential backoff and jitter."""
        max_retries = 3
        base_delay = 1.0
        max_delay = 30.0

        retries = 0
        while True:
            try:
                return operation(*args, **kwargs)
            except AzureError as e:
                # Some errors should not be retried (e.g. 404)
                if isinstance(e, ResourceNotFoundError):
                    raise

                if retries >= max_retries:
                    logger.error(
                        f"Azure operation failed after {max_retries} retries: {e}"
                    )
                    raise

                delay = min(max_delay, base_delay * (2**retries))
                # Add jitter
                delay = delay * (0.5 + random.random())
                logger.warning(
                    f"Azure operation failed: {e}. Retrying in {delay:.2f}s... (Attempt {retries+1}/{max_retries})"
                )
                time.sleep(delay)
                retries += 1

    def reconcile_with_azure(self) -> int:
        """
        Scan local cache and ensure all artifacts are backed up to Azure.
        Skips 'logs' directory.

        Returns:
            Number of artifacts uploaded during reconciliation.
        """
        logger.info("Starting Azure reconciliation scan...")

        # 1. Get list of local artifacts
        local_files = self.local_cache.list_artifacts()

        # Filter out logs
        local_files = [
            f
            for f in local_files
            if not f.startswith("logs" + os.sep) and not f.startswith("logs/")
        ]

        if not local_files:
            logger.info("No local artifacts to reconcile.")
            return 0

        # 2. Get list of Azure blobs
        try:
            azure_blobs = set(self.list_artifacts())
        except Exception as e:
            logger.error(f"Failed to list Azure blobs for reconciliation: {e}")
            return 0

        # 3. Identify missing blobs
        missing_files = [f for f in local_files if f not in azure_blobs]

        if not missing_files:
            logger.info("Azure is up to date. No reconciliation needed.")
            return 0

        logger.info(
            f"Found {len(missing_files)} artifacts missing from Azure. Starting upload..."
        )

        uploaded_count = 0
        for rel_path in missing_files:
            abs_path = self.local_cache.get_artifact_path(rel_path)
            if abs_path:
                try:
                    if self.upload_from_file(abs_path, rel_path):
                        uploaded_count += 1
                except Exception as e:
                    logger.error(
                        f"Permanent failure uploading {rel_path} during reconciliation: {e}"
                    )

        logger.info(f"Reconciliation complete. Uploaded {uploaded_count} artifacts.")
        return uploaded_count
