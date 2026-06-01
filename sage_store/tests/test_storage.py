import os
import shutil
from pathlib import Path

import pytest

from sage_store.storage import StorageManager


@pytest.fixture
def storage_manager(tmp_path):
    """Fixture for StorageManager with a temporary directory."""
    return StorageManager(base_path=str(tmp_path))


@pytest.mark.asyncio
async def test_save_artifact(storage_manager):
    """Test saving an artifact."""
    relative_path = await storage_manager.save_artifact("test.txt", b"hello world")
    assert relative_path == "test.txt"
    assert (storage_manager.base_path / "test.txt").exists()
    assert (storage_manager.base_path / "test.txt").read_text() == "hello world"


@pytest.mark.asyncio
async def test_save_artifact_sub_dir(storage_manager):
    """Test saving an artifact in a subdirectory."""
    relative_path = await storage_manager.save_artifact(
        "config.json", b'{"x": 1}', sub_dir="projects/p1"
    )
    assert relative_path == "projects/p1/config.json"
    assert (storage_manager.base_path / "projects/p1/config.json").exists()


@pytest.mark.asyncio
async def test_list_artifacts(storage_manager):
    """Test listing artifacts."""
    await storage_manager.save_artifact("f1.txt", b"1")
    await storage_manager.save_artifact("f2.txt", b"2", sub_dir="sub")

    artifacts = storage_manager.list_artifacts()
    assert len(artifacts) == 2
    assert "f1.txt" in artifacts
    assert "sub/f2.txt" in artifacts


@pytest.mark.asyncio
async def test_append_log(storage_manager):
    """Test appending to a log file."""
    await storage_manager.append_log("task-1", "line 1\n")
    await storage_manager.append_log("task-1", "line 2\n")

    log_path = storage_manager.get_log_path("task-1")
    assert log_path is not None
    assert log_path.read_text() == "line 1\nline 2\n"


@pytest.mark.asyncio
async def test_delete_artifact(storage_manager):
    """Test deleting an artifact."""
    await storage_manager.save_artifact("to_delete.txt", b"bye")
    assert storage_manager.delete_artifact("to_delete.txt") is True
    assert not (storage_manager.base_path / "to_delete.txt").exists()


# Path-traversal regression tests.
# Without these guards, an attacker controlling the multipart `filename` or
# `sub_dir` could write outside the storage root.
@pytest.mark.parametrize(
    "bad_filename",
    [
        "../escape.txt",
        "../../etc/cron.d/pwn",
        "/etc/cron.d/pwn",
        "sub/escape.txt",
        "sub\\escape.txt",
        "evil\x00.txt",
        "",
    ],
)
def test_prepare_save_path_rejects_unsafe_filenames(storage_manager, bad_filename):
    with pytest.raises(ValueError):
        storage_manager.prepare_save_path(bad_filename)


@pytest.mark.parametrize(
    "bad_sub_dir",
    [
        "..",
        "../etc",
        "projects/../../etc",
        "/etc",
        "projects\x00",
    ],
)
def test_prepare_save_path_rejects_unsafe_sub_dirs(storage_manager, bad_sub_dir):
    with pytest.raises(ValueError):
        storage_manager.prepare_save_path("ok.txt", sub_dir=bad_sub_dir)


def test_prepare_save_path_accepts_safe_inputs(storage_manager):
    file_path, rel = storage_manager.prepare_save_path(
        "config.json", sub_dir="projects/p1"
    )
    assert rel == os.path.join("projects", "p1", "config.json")
    assert str(file_path).startswith(str(storage_manager.base_path))


def test_list_artifacts_rejects_unsafe_sub_dir(storage_manager):
    with pytest.raises(ValueError):
        storage_manager.list_artifacts(sub_dir="../escape")


def test_get_artifact_path_rejects_symlink_escape(storage_manager, tmp_path):
    outside = tmp_path / "outside.txt"
    outside.write_text("secret")
    link = storage_manager.base_path / "link.txt"
    link.symlink_to(outside)

    assert storage_manager.get_artifact_path("link.txt") is None


@pytest.mark.asyncio
async def test_append_log_rejects_unsafe_task_id(storage_manager):
    with pytest.raises(ValueError):
        await storage_manager.append_log("../escape", "nope")


def test_get_log_path_rejects_unsafe_task_id(storage_manager):
    assert storage_manager.get_log_path("../escape") is None
