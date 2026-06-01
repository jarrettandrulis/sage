import json
import os
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from click.testing import CliRunner

from sage_cli.main import cli


@pytest.fixture
def runner():
    return CliRunner()


def test_project_create_dynamic_resources(runner, tmp_path):
    """
    Test that 'sage project create' uses detected hardware for manifest defaults.
    """
    with runner.isolated_filesystem(temp_dir=tmp_path):
        # Mock system_info to return specific hardware
        mock_info = {
            "cpu_cores": 16,
            "ram_gb": 64.0,
            "gpu_manufacturer": "NVIDIA",
            "vram_gb": 24.0,
            "gpu_class": "RTX 4090",
        }

        # We need to find where gather_system_info is imported/called in sage_cli.main
        with patch("sage_cli.main.gather_system_info", return_value=mock_info):
            # Create a training project
            result = runner.invoke(
                cli,
                [
                    "project",
                    "create",
                    "ai-project",
                    "--type",
                    "job",
                    "--template",
                    "training",
                ],
                input="\n",
            )
            assert result.exit_code == 0

            manifest_path = Path("ai-project/MANIFEST.json")
            assert manifest_path.exists()

            with open(manifest_path, "r") as f:
                manifest = json.load(f)

            # Verify that manifest has dynamic values (this should fail initially)
            assert manifest["resources"]["cpu_cores"] == 16
            assert manifest["resources"]["ram_gb"] == 64.0
            assert manifest["resources"]["gpu_type"] == "NVIDIA"
            assert manifest["resources"]["gpu_vram_gb"] == 24.0
            assert manifest["resources"]["image"].startswith("pytorch/pytorch:")
            assert "image" not in manifest


def test_project_create_readme_hardware(runner, tmp_path):
    """
    Test that 'sage project create' generates hardware-specific info in README.md.
    """
    with runner.isolated_filesystem(temp_dir=tmp_path):
        mock_info = {
            "cpu_cores": 16,
            "ram_gb": 64.0,
            "gpu_manufacturer": "NVIDIA",
            "vram_gb": 24.0,
            "gpu_class": "RTX 4090",
        }

        with patch("sage_cli.main.gather_system_info", return_value=mock_info):
            runner.invoke(
                cli,
                [
                    "project",
                    "create",
                    "ai-project",
                    "--type",
                    "job",
                    "--template",
                    "training",
                ],
                input="\n",
            )

            readme_path = Path("ai-project/README.md")
            assert readme_path.exists()

            content = readme_path.read_text()
            assert "Detected Hardware Context" in content
            assert "RTX 4090" in content
            assert "64.0G RAM" in content


def test_project_create_metadata_dir(runner, tmp_path):
    """
    Test that 'sage project create' generates .sage/metadata directory.
    """
    with runner.isolated_filesystem(temp_dir=tmp_path):
        runner.invoke(cli, ["project", "create", "meta-project"], input="\n\n\n")

        meta_dir = Path("meta-project/.sage/metadata")
        assert meta_dir.is_dir()

        context_json = meta_dir / "context.json"
        assert context_json.exists()

        with open(context_json, "r") as f:
            data = json.load(f)
            assert data["project_name"] == "meta-project"


def test_sage_init_current_directory_creates_runnable_generic_project(runner, tmp_path):
    with runner.isolated_filesystem(temp_dir=tmp_path):
        project_dir = Path("empty-project")
        project_dir.mkdir()
        os.chdir(project_dir)

        result = runner.invoke(cli, ["init", "--type", "job", "--template", "generic"])
        assert result.exit_code == 0
        assert Path("MANIFEST.json").exists()
        assert Path("main.py").exists()
        assert Path(".sageignore").exists()
        assert "cd empty-project" not in result.output

        with open("MANIFEST.json", "r") as f:
            manifest = json.load(f)
        assert manifest["name"] == "empty-project"
        assert manifest["type"] == "JOB"

        run_result = runner.invoke(cli, ["run"])
        assert run_result.exit_code == 0
        assert "Local run completed successfully" in run_result.output


def test_project_create_defaults_to_generic_template(runner, tmp_path):
    with runner.isolated_filesystem(temp_dir=tmp_path):
        result = runner.invoke(
            cli, ["project", "create", "default-project"], input="\n\n"
        )
        assert result.exit_code == 0

        with open("default-project/MANIFEST.json", "r") as f:
            manifest = json.load(f)
        assert manifest["template"] == "generic"
        assert "torch" not in Path("default-project/main.py").read_text()


def test_project_create_daemon_generates_valid_job_manifest(runner, tmp_path):
    with runner.isolated_filesystem(temp_dir=tmp_path):
        result = runner.invoke(
            cli,
            ["project", "create", "api-service", "--type", "daemon"],
            input="\n",
        )
        assert result.exit_code == 0

        with open("api-service/MANIFEST.json", "r") as f:
            manifest = json.load(f)
        assert manifest["type"] == "JOB"
        assert manifest["health_endpoint"] == "/health"
        assert manifest["ports"][0]["host"] == 8000
        assert "ThreadingHTTPServer" in Path("api-service/main.py").read_text()


def test_project_create_pytorch_lightning_imports_os(runner, tmp_path):
    with runner.isolated_filesystem(temp_dir=tmp_path):
        result = runner.invoke(
            cli,
            [
                "project",
                "create",
                "lightning-project",
                "--type",
                "job",
                "--template",
                "training",
                "--framework",
                "pytorch-lightning",
            ],
        )
        assert result.exit_code == 0
        assert "import os" in Path("lightning-project/main.py").read_text()
