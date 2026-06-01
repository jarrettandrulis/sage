import os
import json
import tarfile
from pathlib import Path
from unittest.mock import MagicMock, patch, call, mock_open
import pytest
from click.testing import CliRunner
from sage_cli.main import cli, parallel_tar, get_ignored_patterns, is_ignored_path


@pytest.fixture
def runner():
    return CliRunner()


def test_get_ignored_patterns_with_file(tmp_path):
    """Test reading ignored patterns from .sageignore."""
    m = mock_open(read_data="my_pattern\n# comment\n\n")
    with patch("pathlib.Path.exists", return_value=True), patch("builtins.open", m):
        patterns = get_ignored_patterns()
        assert "my_pattern" in patterns
        assert ".sage" in patterns  # Default


def test_sageignore_directory_patterns_match_nested_files():
    patterns = {"venv/", "data/raw/", "*.pt"}

    assert is_ignored_path("venv/bin/python", patterns)
    assert is_ignored_path("data/raw/train.csv", patterns)
    assert is_ignored_path("checkpoints/model.pt", patterns)
    assert not is_ignored_path("data/processed/train.csv", patterns)


def test_parallel_tar_sequential(tmp_path):
    """Test parallel_tar falls back to sequential for few files."""
    pkg_path = tmp_path / "test.tar.gz"
    f1 = tmp_path / "f1.txt"
    f1.write_text("content")

    files = [(str(f1), "f1.txt")]

    # Force sequential by setting num_processes=1
    parallel_tar(pkg_path, files, num_processes=1)

    assert pkg_path.exists()
    with tarfile.open(pkg_path, "r:gz") as tar:
        assert "f1.txt" in tar.getnames()


def test_parallel_tar_parallel(tmp_path):
    """Test parallel_tar handles multiple files."""
    pkg_path = tmp_path / "test_p.tar.gz"
    files = []
    for i in range(15):  # > 10 triggers parallel path if num_processes > 1
        f = tmp_path / f"file_{i}.txt"
        f.write_text(f"content {i}")
        files.append((str(f), f"file_{i}.txt"))

    parallel_tar(pkg_path, files, num_processes=2)

    assert pkg_path.exists()
    with tarfile.open(pkg_path, "r:gz") as tar:
        names = tar.getnames()
        for i in range(15):
            assert f"file_{i}.txt" in names


def test_compile_command_failure(runner):
    """Test compile command error handling."""
    with patch(
        "sage_script.main.compile_script", side_effect=Exception("Compile error")
    ):
        result = runner.invoke(cli, ["compile", "nonexistent.sage"])
        # If script doesn't exist, click.Path(exists=True) fails before command starts
        assert result.exit_code != 0


def test_package_command_failure(runner):
    """Test package command error handling."""
    with patch("subprocess.check_call", side_effect=Exception("Package error")):
        result = runner.invoke(cli, ["package", "--source", "."])
        assert result.exit_code != 0
        assert "Packaging failed" in result.output


def test_create_project_sagescript(runner, tmp_path):
    """Test creating a sagescript project."""
    with runner.isolated_filesystem(temp_dir=tmp_path):
        # type=sagescript, template=generic
        result = runner.invoke(
            cli,
            [
                "project",
                "create",
                "my-script",
                "--type",
                "sagescript",
                "--template",
                "generic",
            ],
        )
        assert result.exit_code == 0
        assert Path("my-script/model.sage").exists()

        with open("my-script/MANIFEST.json", "r") as f:
            manifest = json.load(f)
            assert manifest["type"] == "SAGESCRIPT"
            assert manifest["entrypoint"] == ["model.sage"]


def test_create_project_dynamic_probe(runner, tmp_path):
    """Test create command with dynamic hardware probe."""
    mock_hw = {
        "cpu_cores": 16,
        "ram_gb": 64.0,
        "gpu_manufacturer": "NVIDIA",
        "vram_gb": 24.0,
    }
    with (
        runner.isolated_filesystem(temp_dir=tmp_path),
        patch("sage_cli.main.gather_system_info", return_value=mock_hw),
    ):

        # training template uses dynamic hardware
        result = runner.invoke(
            cli,
            [
                "project",
                "create",
                "dyn-proj",
                "--type",
                "job",
                "--template",
                "training",
            ],
        )
        assert result.exit_code == 0

        with open("dyn-proj/MANIFEST.json", "r") as f:
            manifest = json.load(f)
            assert manifest["resources"]["cpu_cores"] == 16
            assert manifest["resources"]["ram_gb"] == 64.0
