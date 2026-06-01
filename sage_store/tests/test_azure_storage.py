import pytest
from unittest.mock import MagicMock, patch
from pathlib import Path
from sage_store.azure_storage import AzureBlobStorageManager


@pytest.fixture
def mock_azure():
    with patch("sage_store.azure_storage.BlobServiceClient") as mock_client:
        # Mock container client
        mock_container = MagicMock()
        mock_container.exists.return_value = True
        mock_client.from_connection_string.return_value.get_container_client.return_value = (
            mock_container
        )
        yield mock_container


@pytest.mark.asyncio
async def test_azure_save_artifact(mock_azure, tmp_path):
    """Test saving artifact to both Azure and local cache."""
    cache_path = tmp_path / "cache"
    manager = AzureBlobStorageManager(
        connection_string="UseDevelopmentStorage=true",
        container_name="test-container",
        local_cache_path=str(cache_path),
        azure_region="eastus",
    )

    # Mock blob client
    mock_blob = MagicMock()
    mock_azure.get_blob_client.return_value = mock_blob

    # Save
    await manager.save_artifact("test.txt", b"hello world", sub_dir="tasks/1")

    # Verify Azure upload
    mock_azure.get_blob_client.assert_called_with("tasks/1/test.txt")
    mock_blob.upload_blob.assert_called_with(b"hello world", overwrite=True)

    # Verify local cache
    assert (cache_path / "tasks" / "1" / "test.txt").exists()
    assert (cache_path / "tasks" / "1" / "test.txt").read_bytes() == b"hello world"
    assert manager.azure_region == "eastus"


@pytest.mark.asyncio
async def test_azure_read_through_cache(mock_azure, tmp_path):
    """Test fetching from Azure on cache miss."""
    cache_path = tmp_path / "cache"
    manager = AzureBlobStorageManager(
        connection_string="fake-string",
        container_name="test-container",
        local_cache_path=str(cache_path),
    )

    # Simulate cache miss (no file in cache_path)

    # Mock Azure download
    mock_blob = MagicMock()
    mock_azure.get_blob_client.return_value = mock_blob
    mock_download = MagicMock()
    mock_download.readall.return_value = b"remote content"
    mock_blob.download_blob.return_value = mock_download

    # Get artifact
    path = manager.get_artifact_path("remote.txt")

    # Verify downloaded to cache
    assert path is not None
    assert path.exists()
    assert path.read_bytes() == b"remote content"
    mock_blob.download_blob.assert_called_once()
