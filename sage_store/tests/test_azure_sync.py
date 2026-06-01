import pytest
from unittest.mock import MagicMock, patch
from pathlib import Path
import os
import shutil

from sage_store.azure_storage import AzureBlobStorageManager


@pytest.fixture
def mock_storage(tmp_path):
    local_cache = tmp_path / "cache"
    local_cache.mkdir()

    with patch("sage_store.azure_storage.BlobServiceClient") as mock_client:
        # Mock the container client
        mock_container = MagicMock()
        mock_client.from_connection_string.return_value.get_container_client.return_value = (
            mock_container
        )
        mock_container.exists.return_value = True

        manager = AzureBlobStorageManager(
            connection_string="UseDevelopmentStorage=true",
            container_name="test-container",
            local_cache_path=str(local_cache),
        )
        # Manually set local_cache.base_path because the real StorageManager will use absolute path
        manager.local_cache.base_path = local_cache

        yield manager, mock_container, local_cache


def test_reconcile_identifies_missing_blobs(mock_storage):
    manager, mock_container, local_cache = mock_storage

    # Create some local files
    artifact_dir = local_cache / "T1"
    artifact_dir.mkdir()
    (artifact_dir / "file1.bin").write_bytes(b"data1")
    (artifact_dir / "file2.bin").write_bytes(b"data2")

    # Mock Azure listing - only file1.bin exists
    mock_blob1 = MagicMock()
    mock_blob1.name = "T1/file1.bin"
    mock_container.list_blobs.return_value = [mock_blob1]

    # Mock upload_from_file to track calls
    manager.upload_from_file = MagicMock(return_value=True)

    # Run reconciliation
    reconciled_count = manager.reconcile_with_azure()

    assert reconciled_count == 1
    manager.upload_from_file.assert_called_once()
    args, _ = manager.upload_from_file.call_args
    # The second argument to upload_from_file should be the blob name
    assert args[1] == "T1/file2.bin"


def test_reconcile_handles_empty_local_cache(mock_storage):
    manager, mock_container, local_cache = mock_storage

    # No local files

    # Mock Azure listing
    mock_container.list_blobs.return_value = []

    manager.upload_from_file = MagicMock(return_value=True)

    reconciled_count = manager.reconcile_with_azure()

    assert reconciled_count == 0
    manager.upload_from_file.assert_not_called()


def test_reconcile_skips_logs_directory(mock_storage):
    manager, mock_container, local_cache = mock_storage

    # Create logs directory (should be skipped)
    log_dir = local_cache / "logs"
    log_dir.mkdir()
    (log_dir / "task1.log").write_bytes(b"log data")

    # Create a real artifact
    artifact_dir = local_cache / "T1"
    artifact_dir.mkdir()
    (artifact_dir / "file1.bin").write_bytes(b"data1")

    # Mock Azure listing - nothing in Azure
    mock_container.list_blobs.return_value = []

    manager.upload_from_file = MagicMock(return_value=True)

    reconciled_count = manager.reconcile_with_azure()

    # Only file1.bin should be reconciled
    assert reconciled_count == 1
    manager.upload_from_file.assert_called_once()
    args, _ = manager.upload_from_file.call_args
    assert args[1] == "T1/file1.bin"
