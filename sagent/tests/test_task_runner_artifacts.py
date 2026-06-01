import io
import tarfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from sagent.task_runner import TaskRunner, _merge_task_resources


def make_runner(tmp_path: Path) -> TaskRunner:
    config = {
        "task_id": "task-1",
        "job_name": "job",
        "package_location": "image://test",
        "task_dir": str(tmp_path / "tasks"),
        "task_log_dir": str(tmp_path / "logs"),
        "pid_dir": str(tmp_path / "pid"),
        "cache_dir": str(tmp_path / "cache"),
        "server_url": "http://server:54321",
        "store_url": "http://store:54322",
    }
    runner = TaskRunner(config)
    runner.client = MagicMock()
    return runner


@pytest.mark.asyncio
async def test_download_artifacts_cache_key_uses_full_reference(tmp_path):
    runner = make_runner(tmp_path)

    def fake_download(reference, output_path):
        Path(output_path).write_text(reference)
        return True

    runner.client.download_artifact.side_effect = fake_download

    await runner.download_artifacts(["proj-a/model.bin", "proj-b/model.bin"])

    cache_files = sorted(p.name for p in runner.cache_dir.iterdir())
    assert len(cache_files) == 2
    assert cache_files[0] != cache_files[1]


@pytest.mark.asyncio
async def test_download_artifacts_preserves_mount_path(tmp_path):
    runner = make_runner(tmp_path)

    def fake_download(reference, output_path):
        Path(output_path).write_text(reference)
        return True

    runner.client.download_artifact.side_effect = fake_download

    await runner.download_artifacts(
        [{"store_path": "proj/model.bin", "mount_path": "models/final/model.bin"}]
    )

    assert (runner.task_artifacts_dir / "models" / "final" / "model.bin").exists()


def test_safe_extract_archive_rejects_path_traversal(tmp_path):
    archive_path = tmp_path / "bad.tgz"
    target_dir = tmp_path / "extract"
    target_dir.mkdir()

    with tarfile.open(archive_path, "w:gz") as tar:
        payload = b"bad"
        info = tarfile.TarInfo("../escape.txt")
        info.size = len(payload)
        tar.addfile(info, io.BytesIO(payload))

    with pytest.raises(RuntimeError):
        TaskRunner._safe_extract_archive(archive_path, target_dir)


def test_merge_task_resources_accepts_nested_and_legacy_image():
    task_config = {
        "required_cpu_cores": 2,
        "required_ram_gb": 4.0,
        "required_gpu_type": "AMD",
        "required_vram_gb": 16,
    }

    resources = _merge_task_resources(
        task_config,
        {"image": "legacy-image:latest", "resources": {"ram_gb": 8.0}},
    )

    assert resources["image"] == "legacy-image:latest"
    assert resources["cpu_cores"] == 2
    assert resources["ram_gb"] == 8.0
    assert resources["gpu_type"] == "AMD"
    assert resources["gpu_vram_gb"] == 16

    nested = _merge_task_resources(
        task_config,
        {"image": "legacy-image:latest", "resources": {"image": "nested:latest"}},
    )
    assert nested["image"] == "nested:latest"


@pytest.mark.asyncio
async def test_stream_logs_final_appends_only_unstreamed_tail(tmp_path):
    runner = make_runner(tmp_path)
    runner.store_url = "http://store:54322"
    runner.log_file = tmp_path / "output.log"
    runner.log_file.write_text("already sent\nremaining\n")
    runner.log_stream_offset = len("already sent\n")

    response = MagicMock(status_code=200)
    with patch("sagent.task_runner.requests.post", return_value=response) as mock_post:
        await runner.stream_logs_final()

    assert mock_post.call_args.kwargs["data"] == "remaining\n"
    assert runner.log_stream_offset == len("already sent\nremaining\n")

    await runner.stream_logs_final()
    assert mock_post.call_count == 1
