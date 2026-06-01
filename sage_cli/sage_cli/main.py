import fnmatch
import hashlib
import json
import logging
import os
import shutil
import subprocess
import sys
import tarfile
import time
import asyncio
import multiprocessing
import tempfile
from functools import update_wrapper
from pathlib import Path
from typing import Any, Optional

import click
import requests
import httpx

from sage_cli import _http

# Make every `requests.get/post/...` call in this module pick up
# Authorization and verify= defaults from ~/.sage. Opt-in: with no token
# configured, no Authorization header is added.
_http.install_default_auth(requests)

from rich.console import Console  # noqa: E402
from rich.table import Table
from rich.live import Live
from rich.panel import Panel
from rich.layout import Layout
from rich import box

possible_roots = [
    Path(__file__).parent.parent.parent,
    Path(__file__).parent.parent,
    Path.cwd(),
]

for root in possible_roots:
    if (root / "sage_api").is_dir() and str(root) not in sys.path:
        sys.path.insert(0, str(root))

# Initialize system_info
possible_sagent_roots = [Path(__file__).parent.parent.parent, Path.cwd()]

gather_system_info: Any = None
for root in possible_sagent_roots:
    if (root / "sagent").is_dir() and str(root) not in sys.path:
        sys.path.insert(0, str(root))
        try:
            from sagent.system_info import gather_system_info as _gather

            gather_system_info = _gather
            break
        except ImportError:
            continue

from . import ui
from ._helpers import _find_by_prefix  # noqa: F401 — re-exported for tests
from .discovery import discover_server, discover_store, discover_p2p

logger = logging.getLogger(__name__)


def coro(f):
    def wrapper(*args, **kwargs):
        return asyncio.run(f(*args, **kwargs))

    return update_wrapper(wrapper, f)


async def _upload_to_store(
    client: httpx.AsyncClient,
    store_url: str,
    file_path: Path,
    sub_dir: str,
    semaphore: asyncio.Semaphore,
):
    """Internal helper for streaming uploads to Sage Store."""
    async with semaphore:
        url = f"{store_url.rstrip('/')}/artifacts/upload"
        # We use standard open with httpx for streaming large files
        with open(file_path, "rb") as f:
            files = {"file": (file_path.name, f)}
            params = {"sub_dir": sub_dir}
            r = await client.post(url, files=files, params=params, timeout=None)
            r.raise_for_status()
            return r.json()


def get_ignored_patterns():
    """Read .sageignore and return a list of patterns."""
    patterns = {".sage", "dist", ".git", "__pycache__", ".sageignore"}

    def add_pattern(raw_pattern):
        pattern = raw_pattern.strip().replace("\\", "/")
        if not pattern or pattern.startswith("#"):
            return
        if pattern.startswith("./"):
            pattern = pattern[2:]
        patterns.add(pattern)
        if pattern.endswith("/"):
            patterns.add(pattern.rstrip("/"))

    if Path(".sageignore").exists():
        with open(".sageignore", "r") as f:
            for line in f:
                add_pattern(line)
    return patterns


def is_ignored_path(path, ignored_patterns):
    """Return True if path should be omitted from a Sage build package."""
    relative_path = str(path).replace("\\", "/")
    if relative_path.startswith("./"):
        relative_path = relative_path[2:]
    parts = Path(relative_path).parts

    for raw_pattern in ignored_patterns:
        pattern = str(raw_pattern).strip().replace("\\", "/")
        if not pattern:
            continue
        if pattern.startswith("./"):
            pattern = pattern[2:]
        directory_pattern = pattern.rstrip("/")

        if "/" in directory_pattern:
            if (
                relative_path == directory_pattern
                or relative_path.startswith(directory_pattern + "/")
                or fnmatch.fnmatch(relative_path, directory_pattern)
                or fnmatch.fnmatch(relative_path, directory_pattern + "/*")
            ):
                return True
            continue

        if any(fnmatch.fnmatch(part, directory_pattern) for part in parts):
            return True
        if fnmatch.fnmatch(relative_path, directory_pattern):
            return True

    return False


def _run_optional_formatter(command, label):
    """Run a formatter when installed, but do not make packaging depend on it."""
    executable = command[0]
    if not shutil.which(executable):
        click.echo(f"Skipping {label}: {executable} is not installed.")
        return

    result = subprocess.run(
        command,
        check=False,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    returncode = getattr(result, "returncode", 0)
    if not isinstance(returncode, int):
        returncode = 0
    if returncode:
        click.echo(f"[WARN] {label} exited with {returncode}; continuing build.")
        output = getattr(result, "stdout", "")
        if output:
            click.echo(output.strip())


def _sage_script_entrypoint(entrypoint):
    if isinstance(entrypoint, list) and len(entrypoint) == 1:
        candidate = str(entrypoint[0])
    elif isinstance(entrypoint, str):
        candidate = entrypoint.strip()
    else:
        return None
    return candidate if candidate.endswith(".sage") else None


def _compiled_sage_task_dir(build_dir):
    build_dir = Path(build_dir)
    if (build_dir / "MANIFEST.json").exists():
        return build_dir

    task_dirs = [
        path
        for path in build_dir.iterdir()
        if path.is_dir() and (path / "MANIFEST.json").exists()
    ]
    if len(task_dirs) == 1:
        return task_dirs[0]
    if len(task_dirs) > 1:
        raise RuntimeError(
            f"Script produced multiple tasks. Package one compiled task from {build_dir}."
        )
    raise RuntimeError(
        f"Script compilation did not produce a runnable MANIFEST.json in {build_dir}."
    )


def _prepare_compiled_sagescript_task(compiled_dir, source_manifest):
    compiled_dir = Path(compiled_dir)
    manifest_path = compiled_dir / "MANIFEST.json"
    with open(manifest_path, "r") as f:
        compiled_manifest = json.load(f)

    for key in ("name", "version", "type", "env", "artifacts", "volumes", "ports"):
        if key in source_manifest and key not in compiled_manifest:
            compiled_manifest[key] = source_manifest[key]
    if "name" not in compiled_manifest:
        compiled_manifest["name"] = source_manifest.get("name", compiled_dir.name)
    if "version" not in compiled_manifest:
        compiled_manifest["version"] = source_manifest.get("version", "0.1.0")
    if "type" not in compiled_manifest:
        compiled_manifest["type"] = "SAGESCRIPT"

    resources = dict(compiled_manifest.get("resources") or {})
    resources.update(source_manifest.get("resources") or {})
    if source_manifest.get("image") and "image" not in resources:
        resources["image"] = source_manifest["image"]
    compiled_manifest["resources"] = resources

    for key in ("health_endpoint", "max_retries", "priority"):
        if key in source_manifest and key not in compiled_manifest:
            compiled_manifest[key] = source_manifest[key]

    with open(manifest_path, "w") as f:
        json.dump(compiled_manifest, f, indent=4)

    install_script = compiled_dir / "install_deps.sh"
    setup_script = compiled_dir / "setup.sh"
    if install_script.exists() and not setup_script.exists():
        setup_script.write_text(
            "#!/bin/bash\nset -e\nbash ./install_deps.sh\n", encoding="utf-8"
        )
        os.chmod(setup_script, 0o755)
    if install_script.exists():
        os.chmod(install_script, 0o755)


def _compile_sage_script_for_run(script, backend):
    click.echo(f"Compiling Sage Script: {script} (backend: {backend})...")
    try:
        from sage_script.main import compile_script as run_compiler

        build_dir = Path(f"build_{Path(script).stem}")
        run_compiler(script, str(build_dir), backend)
        run_dir = _compiled_sage_task_dir(build_dir)

        os.chdir(run_dir)
        return True
    except Exception as e:
        click.echo(f"[ERROR] Script compilation failed: {e}")
        return False


def _create_tar_chunk(args):
    """Helper for parallel_tar: packages a chunk of files into an uncompressed tar."""
    files_to_add, chunk_id, temp_dir = args
    chunk_path = Path(temp_dir) / f"chunk_{chunk_id}.tar"
    with tarfile.open(chunk_path, "w") as tar:
        for p, arcname in files_to_add:
            if Path(p).is_file():
                tar.add(p, arcname=arcname)
    return chunk_path


def parallel_tar(pkg_path, files_to_add, num_processes=None):
    """Packages files into a tar.gz using multiprocessing for the gathering phase."""
    if num_processes is None:
        # Use at most 4 processes to avoid overhead/resource contention
        num_processes = min(4, multiprocessing.cpu_count())

    if len(files_to_add) < 10 or num_processes < 2:
        with tarfile.open(pkg_path, "w:gz") as tar:
            with click.progressbar(files_to_add, label="Packaging artifacts") as bar:
                for p, arcname in bar:
                    if Path(p).is_file():
                        tar.add(p, arcname=arcname)
        return

    chunk_size = max(1, len(files_to_add) // num_processes)
    chunks = [
        files_to_add[i : i + chunk_size]
        for i in range(0, len(files_to_add), chunk_size)
    ]

    with tempfile.TemporaryDirectory() as tmpdir:
        chunk_args = [(chunks[i], i, tmpdir) for i in range(len(chunks))]
        with multiprocessing.Pool(processes=num_processes) as pool:
            chunk_results = []
            # Progress indicator for parallel phase
            with click.progressbar(
                length=len(chunks), label="Parallel packaging"
            ) as bar:
                for chunk_path in pool.imap_unordered(_create_tar_chunk, chunk_args):
                    chunk_results.append(chunk_path)
                    bar.update(1)

            # Merge chunks sequentially into compressed tar
            with tarfile.open(pkg_path, "w:gz") as final_tar:
                with click.progressbar(
                    chunk_results, label="Finalizing archive"
                ) as bar:
                    for chunk_path in bar:
                        with tarfile.open(chunk_path, "r") as chunk_tar:
                            for member in chunk_tar.getmembers():
                                f = chunk_tar.extractfile(member)
                                if f:
                                    final_tar.addfile(member, f)


@click.group(context_settings={"help_option_names": ["-h", "--help"]})
def cli():
    """Sage Distributed Compute Network CLI."""
    pass


# Register extracted command groups (sage_cli/commands/). Done immediately
# after `cli` is defined so the surface is identical to the pre-split layout.
from sage_cli.commands import register_all as _register_all  # noqa: E402

_register_all(cli)


@cli.command(name="package")
@click.option("--source", "-s", default=".", help="Source directory to package")
@click.option("--output", "-o", default="dist/app.pyz", help="Output .pyz file path")
@click.option("--entry-point", "-e", help="Entry point (module:function)")
@click.option("--config", "-c", default="pyproject.toml", help="Config file path")
def package(source, output, entry_point, config):
    """Package a Python application into a single-file executable."""
    try:
        # Invoke sage_packager as a subprocess
        cmd = [
            sys.executable,
            "-m",
            "sage.sage_packager.main",
            "build",
            "--source",
            source,
            "--output",
            output,
            "--config",
            config,
        ]

        if entry_point:
            cmd.extend(["--entry-point", entry_point])

        subprocess.check_call(cmd)

    except subprocess.CalledProcessError as e:
        click.echo(f"Packaging failed with exit code {e.returncode}")
        sys.exit(e.returncode)
    except Exception as e:
        click.echo(f"Packaging failed: {e}")
        sys.exit(1)


@cli.group(context_settings={"help_option_names": ["-h", "--help"]})
def project():
    """Create and manage Sage projects."""
    pass


@cli.command()
def version():
    """Show the Sage version."""
    import sage_cli

    val = getattr(sage_cli, "__version__", "1.0.0")
    click.echo(f"Sage CLI version {val}")


def _derive_store_url(server_url: str) -> str:
    if ":54321" in server_url:
        return server_url.replace(":54321", ":54322", 1)
    return "http://<hub-ip>:54322"


def _print_setup_block(
    console: Console,
    title: str,
    machine: str,
    commands: list[str],
    note: str | None = None,
) -> None:
    table = Table(show_header=False, box=box.SIMPLE, expand=True)
    table.add_column("Field", style="bold")
    table.add_column("Value")
    table.add_row("Machine", machine)
    if note:
        table.add_row("Note", note)
    table.add_row("Commands", "\n".join(commands))
    console.print(Panel(table, title=title, border_style="cyan"))


@cli.command(name="setup")
@click.option(
    "--role",
    type=click.Choice(["full", "hub", "node"], case_sensitive=False),
    default=None,
    help="Setup path to show.",
)
@click.option("--server", "server_url", default=None, help="Sage Server URL.")
@click.option("--store", "store_url", default=None, help="Sage Store URL.")
@click.option("--node-host", default="<node-ip-or-host>", show_default=True)
@click.option("--node-user", default="sage", show_default=True)
@click.option("--ubuntu-version", default="26.04", show_default=True)
@click.option("--amd/--no-amd", default=None, help="Include AMD/ROCm node setup.")
@click.option(
    "--non-interactive",
    is_flag=True,
    help="Print the default runbook without prompts.",
)
def setup(
    role,
    server_url,
    store_url,
    node_host,
    node_user,
    ubuntu_version,
    amd,
    non_interactive,
):
    """Interactive runbook for bringing up a Sage hub and worker node."""
    console = Console()

    if non_interactive:
        role = (role or "full").lower()
        server_url = server_url or "http://<hub-ip>:54321"
        store_url = store_url or _derive_store_url(server_url)
        include_amd = bool(amd)
    else:
        role = (
            role
            or click.prompt(
                "Setup path",
                type=click.Choice(["full", "hub", "node"], case_sensitive=False),
                default="full",
            )
        ).lower()
        server_url = server_url or click.prompt(
            "Sage Server URL",
            default="http://<hub-ip>:54321",
        )
        store_url = store_url or click.prompt(
            "Sage Store URL",
            default=_derive_store_url(server_url),
        )
        include_amd = amd
        if include_amd is None:
            include_amd = click.confirm("Include AMD/ROCm worker setup?", default=False)

    console.print(
        Panel(
            (
                f"Sage setup runbook\n\n"
                f"Ubuntu Server {ubuntu_version} LTS is the default server OS here. "
                "Use the current LTS ISO from https://ubuntu.com/download/server."
            ),
            title="sage setup",
            border_style="green",
        )
    )

    overview = Table(title="Setup Flow", box=box.SIMPLE_HEAVY)
    overview.add_column("Step")
    overview.add_column("Machine")
    overview.add_column("Purpose")
    if role in ("full", "hub"):
        overview.add_row("1", "hub", "Start sage-server and sage-store")
    if role in ("full", "node"):
        overview.add_row("2", "node console", "Install Ubuntu and enable SSH")
        overview.add_row("3", "admin machine", "SSH into the node")
        overview.add_row("4", "node shell", "Install and configure sagent")
        if include_amd:
            overview.add_row("5", "node shell", "Prepare AMD/ROCm runtime")
    console.print(overview)

    if role in ("full", "hub"):
        _print_setup_block(
            console,
            "Hub",
            "hub",
            [
                "sudo apt update",
                "sudo apt install -y git curl openssh-server podman",
                "sudo systemctl enable --now ssh",
                "cd /path/to/sage",
                "cp .env.example .env",
                "${EDITOR:-nano} .env",
                "make run-local-container",
                "curl -fsS http://localhost:54321/health",
                "curl -fsS http://localhost:54322/health",
            ],
            "Set POSTGRES_PASSWORD in .env before starting containers.",
        )

    if role in ("full", "node"):
        _print_setup_block(
            console,
            "Node OS",
            "node console",
            [
                f"Install Ubuntu Server {ubuntu_version} LTS",
                "Select the installer option to install OpenSSH server",
                "sudo apt update",
                "sudo apt install -y openssh-server curl ca-certificates",
                "sudo systemctl enable --now ssh",
                "ip -br addr",
            ],
            "If SSH was not selected during install, run the commands from the local console.",
        )
        _print_setup_block(
            console,
            "SSH",
            "admin machine",
            [
                f"ssh {node_user}@{node_host}",
                "hostnamectl",
                "podman --version || true",
            ],
            "Use the IP printed by `ip -br addr` until DNS is configured.",
        )
        _print_setup_block(
            console,
            "Sagent",
            "node shell",
            [
                f'export SAGE_SERVER_URL="{server_url}"',
                f'export SAGE_STORE_URL="{store_url}"',
                'curl -fsSL "${SAGE_SERVER_URL}/install" | sudo -E bash',
                "sudo systemctl status sagent --no-pager",
                f'sage node list --server "{server_url}"',
            ],
            "The server install script preserves the exported URLs when run with sudo -E.",
        )
        if include_amd:
            _print_setup_block(
                console,
                "AMD/ROCm",
                "node shell",
                [
                    (
                        "sudo /opt/sagent/venv/bin/python3 -m sagent.main setup "
                        "--amd --install-rocm --yes"
                    ),
                    "sudo reboot",
                    "rocminfo | head",
                    "rocm-smi || amd-smi static",
                    f'sage node show <node-id> --server "{server_url}"',
                ],
                "The setup command configures render/video groups, ROCm tools, Podman images, and sagent.env.",
            )

    console.print("")
    console.print(
        "After setup, submit a small task with `sage deploy` and check it with `sage task list`."
    )


@project.command(name="create")
@click.argument("project_name", required=False)
@click.option(
    "--type",
    "-t",
    "project_type",
    type=click.Choice(["job", "daemon", "cli", "sagescript"], case_sensitive=False),
    help="Project type",
)
@click.option(
    "--template",
    "template",
    help="Template (training/preprocess/inference/sagescript/generic for job)",
)
@click.option(
    "--framework",
    "-f",
    type=click.Choice(
        ["pytorch", "pytorch-lightning", "tensorflow", "none"], case_sensitive=False
    ),
    help="AI Framework for boilerplate",
)
@click.option(
    "--here",
    is_flag=True,
    help="Initialize the current directory instead of creating a subdirectory.",
)
def create(project_name, project_type, template, framework, here):
    """Create a new Sage project."""
    # 0. Probe local hardware for dynamic defaults
    hw_info = {}
    if gather_system_info:
        try:
            # We don't need a worker_id file for just probing
            hw_info = gather_system_info(worker_id_file="/tmp/sage_probe")
        except Exception as e:
            logger.debug(f"Hardware probe failed: {e}")

    # Select GPU-appropriate PyTorch image based on detected hardware
    gpu_mfr = (hw_info.get("gpu_manufacturer") or "").upper()
    if gpu_mfr == "AMD":
        rocm_ver = hw_info.get("rocm_version", "7.2")
        rocm_major_minor = ".".join(rocm_ver.split(".")[:2]) if rocm_ver else "7.2"
        _pytorch_image = os.environ.get(
            "SAGE_ROCM_IMAGE",
            f"rocm/pytorch:rocm{rocm_major_minor}_ubuntu24.04_py3.12_pytorch_release_2.8.0",
        )
    elif gpu_mfr == "NVIDIA":
        cuda_ver = hw_info.get("cuda_version", "13.1")
        cuda_major_minor = ".".join(cuda_ver.split(".")[:2]) if cuda_ver else "13.1"
        _pytorch_image = os.environ.get(
            "SAGE_CUDA_IMAGE",
            f"pytorch/pytorch:2.8.0-cuda{cuda_major_minor}-cudnn9-runtime",
        )
    else:
        _pytorch_image = "sage-base-gpu:latest"

    # Template definitions
    # 'dynamic' means use probed hardware value or fallback to a conservative default
    TEMPLATES = {
        "job": {
            "training": {
                "cpu": hw_info.get("cpu_cores", 8),
                "ram": hw_info.get("ram_gb", 32.0),
                "gpu": hw_info.get("gpu_manufacturer", "NVIDIA"),
                "vram": hw_info.get("vram_gb", 24.0),
                "image": _pytorch_image,
            },
            "preprocess": {
                "cpu": 4,
                "ram": 16.0,
                "gpu": None,
                "vram": None,
                "image": None,
            },
            "inference": {
                "cpu": 4,
                "ram": 16.0,
                "gpu": hw_info.get("gpu_manufacturer", "NVIDIA"),
                "vram": hw_info.get("vram_gb", 16.0),
                "image": _pytorch_image,
            },
            "sagescript": {
                "cpu": 4,
                "ram": 16.0,
                "gpu": "ANY",
                "vram": 8,
                "image": _pytorch_image,
            },
            "generic": {"cpu": 2, "ram": 4.0, "gpu": None, "vram": None, "image": None},
        },
        "sagescript": {
            "generic": {
                "cpu": 4,
                "ram": 16.0,
                "gpu": "ANY",
                "vram": 8,
                "image": _pytorch_image,
            },
        },
        "cli": {
            "generic": None,  # CLI has no resources
        },
        "daemon": {
            "generic": {
                "cpu": 1,
                "ram": 2.0,
                "gpu": None,
                "vram": None,
                "image": None,
                "ports": [{"host": 8000, "container": 8000, "protocol": "tcp"}],
            },
        },
    }

    if project_name == ".":
        here = True
        project_name = Path.cwd().name

    if here and not project_name:
        project_name = Path.cwd().name

    if not project_name:
        while True:
            project_name = click.prompt("Enter project name")
            if len(project_name) >= 3:
                break
            click.echo("Error: Project name must be at least 3 characters long.")

    # Stage 1: Select type
    if not project_type:
        project_type = click.prompt(
            "Select project type",
            type=click.Choice(
                ["job", "daemon", "cli", "sagescript"], case_sensitive=False
            ),
            default="job",
        ).lower()
    else:
        project_type = project_type.lower()

    # Stage 2: Select template based on type
    available_templates = list(TEMPLATES[project_type].keys())
    if not template:
        default_template = (
            "generic" if "generic" in available_templates else available_templates[0]
        )
        template = click.prompt(
            "Select template",
            type=click.Choice(available_templates, case_sensitive=False),
            default=default_template,
        ).lower()
    else:
        template = template.lower()
        if template not in available_templates:
            click.echo(
                f"Error: Template '{template}' not valid for type '{project_type}'. Choose from: {available_templates}"
            )
            return

    template_config = TEMPLATES[project_type][template]

    # If sagescript template selected for job, treat as sagescript type
    if template == "sagescript" and project_type == "job":
        project_type = "sagescript"

    # Determine ML framework and base image for the generated project guide.
    if not framework:
        if template == "training" or template == "inference":
            framework = "pytorch"
        else:
            framework = "none"
    else:
        framework = framework.lower()

    selected_image = "sage-base:latest"
    ai_image = framework
    if template_config and "image" in template_config:
        selected_image = template_config["image"]
        if framework == "pytorch-lightning":
            selected_image = _pytorch_image
        elif framework == "tensorflow":
            if gpu_mfr == "AMD":
                selected_image = "rocm/tensorflow:rocm6.3.3-py3.10-tf2.18.0"
            else:
                selected_image = "tensorflow/tensorflow:latest-gpu"

    project_dir = Path(".") if here else Path(project_name)
    if here:
        files_to_create = [
            "MANIFEST.json",
            "README.md",
            "requirements.txt",
            "setup.sh",
            "teardown.sh",
            "Makefile",
            ".sageignore",
        ]
        files_to_create.append(
            "model.sage" if project_type.lower() == "sagescript" else "main.py"
        )
        existing = [name for name in files_to_create if (project_dir / name).exists()]
        if existing:
            click.echo(
                "Error: Current directory already contains Sage project files: "
                + ", ".join(existing)
            )
            return
    elif project_dir.exists():
        click.echo(f"Error: Directory {project_name} already exists.")
        return

    project_dir.mkdir(exist_ok=here)
    (project_dir / ".sage").mkdir(exist_ok=True)
    (project_dir / ".sage" / "metadata").mkdir(exist_ok=True)

    # Create project metadata for local tooling and future automation.
    project_context = {
        "project_name": project_name,
        "type": project_type,
        "framework": framework,
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "probed_hardware": hw_info,
    }
    with open(project_dir / ".sage" / "metadata" / "context.json", "w") as f:
        json.dump(project_context, f, indent=4)

    # Build manifest based on type/template
    if project_type.lower() == "sagescript":
        manifest_type = "SAGESCRIPT"
    elif template in ("training", "preprocess", "inference"):
        manifest_type = template.upper()
    else:
        manifest_type = "JOB"

    manifest_data = {
        "name": project_name,
        "version": "0.1.0",
        "type": manifest_type,
        "template": template,
        "env": {"LOG_LEVEL": "INFO"},
    }
    if project_type.lower() == "daemon":
        manifest_data["env"]["PORT"] = "8000"
        manifest_data["health_endpoint"] = "/health"

    # Custom entrypoint for Sage Script
    if project_type.lower() == "sagescript":
        manifest_data["entrypoint"] = ["model.sage"]
    else:
        manifest_data["entrypoint"] = ["python3", "-u", "main.py"]

    # Add resources only for Job and App (not CLI)
    if template_config is not None:
        manifest_data["resources"] = {
            "cpu_cores": template_config["cpu"],
            "ram_gb": template_config["ram"],
        }
        if template_config["gpu"]:
            manifest_data["resources"]["gpu_type"] = template_config["gpu"]
            manifest_data["resources"]["gpu_vram_gb"] = template_config["vram"]
        if template_config["image"]:
            manifest_data["resources"]["image"] = selected_image
        if template_config.get("ports"):
            manifest_data["ports"] = template_config["ports"]

    # Create manifest
    with open(project_dir / "MANIFEST.json", "w") as f:
        json.dump(manifest_data, f, indent=4)

    if project_type.lower() == "sagescript":
        with open(project_dir / "model.sage", "w") as f:
            f.write("""plugin "pytorch"

model MyModel {
    input(1, 28, 28)
    flatten()
    dense(128, activation="relu")
    dense(10, activation="softmax")
}

train {
    optimizer: "adam"
    epochs: 5
    batch_size: 32
}
""")
    else:
        with open(project_dir / "main.py", "w") as f:
            if project_type.lower() == "daemon":
                f.write("""#!/usr/bin/env python3
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Handler(BaseHTTPRequestHandler):
    def _send_json(self, status, payload):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/health":
            self._send_json(200, {"status": "ok"})
        else:
            self._send_json(200, {"message": "Hello from Sage"})


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8000"))
    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    print(f"Serving on 0.0.0.0:{port}", flush=True)
    server.serve_forever()
""")
            elif framework == "pytorch-lightning":
                f.write("""#!/usr/bin/env python3
import os
import torch
from torch import nn
from torch.utils.data import DataLoader, random_split
from torchvision.datasets import MNIST
from torchvision import transforms
import pytorch_lightning as pl

class LitAutoEncoder(pl.LightningModule):
    def __init__(self):
        super().__init__()
        self.encoder = nn.Sequential(nn.Linear(28 * 28, 64), nn.ReLU(), nn.Linear(64, 3))
        self.decoder = nn.Sequential(nn.Linear(3, 64), nn.ReLU(), nn.Linear(64, 28 * 28))

    def forward(self, x):
        embedding = self.encoder(x.view(x.size(0), -1))
        return embedding

    def training_step(self, batch, batch_idx):
        x, y = batch
        x = x.view(x.size(0), -1)
        z = self.encoder(x)
        x_hat = self.decoder(z)
        loss = nn.functional.mse_loss(x_hat, x)
        self.log("train_loss", loss)
        return loss

    def configure_optimizers(self):
        return torch.optim.Adam(self.parameters(), lr=1e-3)

if __name__ == "__main__":
    dataset = MNIST(os.getcwd(), train=True, download=True, transform=transforms.ToTensor())
    train_loader = DataLoader(dataset, batch_size=32)
    model = LitAutoEncoder()
    trainer = pl.Trainer(accelerator="auto", devices=1, max_epochs=3)
    trainer.fit(model, train_loader)
""")
            elif framework == "pytorch":
                f.write("""#!/usr/bin/env python3
import torch
import torch.nn as nn
import torch.optim as optim

class SimpleModel(nn.Module):
    def __init__(self):
        super(SimpleModel, self).__init__()
        self.fc = nn.Linear(10, 1)

    def forward(self, x):
        return self.fc(x)

if __name__ == "__main__":
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print(f"Using device: {device}")
    model = SimpleModel().to(device)
    optimizer = optim.Adam(model.parameters(), lr=0.001)
    print("PyTorch model initialized.")
""")
            else:
                f.write('''#!/usr/bin/env python3
"""Sage Task Entrypoint"""
import os

task_id = os.environ.get('SAGE_TASK_ID', 'local')
project = os.environ.get('SAGE_PROJECT_NAME', 'unknown')

print(f"Hello from Sage! Task: {task_id}, Project: {project}")

# Your task logic here
''')

    with open(project_dir / "requirements.txt", "w") as f:
        f.write("# Add your dependencies here\n")

    with open(project_dir / ".sageignore", "w") as f:
        f.write("""# Local development files
.env
.git/
.DS_Store
.venv/
venv/
__pycache__/
*.pyc
.mypy_cache/
.pytest_cache/
.ruff_cache/
.ipynb_checkpoints/

# Build outputs
dist/
build/

# Large local data and checkpoints should live in Sage Store
data/raw/
data/cache/
checkpoints/
*.pt
*.pth
*.safetensors
""")

    with open(project_dir / "setup.sh", "w") as f:
        f.write(f"""#!/bin/bash
# setup.sh - Runs BEFORE your main entrypoint
# Exit 0 for success, non-zero aborts the task

echo "=== Sage Environment Validation ==="

# Hardware check. Keep this advisory so local CPU-only runs still work.
REQ_GPU_TYPE="{manifest_data.get('resources', {}).get('gpu_type') or ''}"
REQ_VRAM_GB="{manifest_data.get('resources', {}).get('gpu_vram_gb') or 0}"
if [ -n "$REQ_GPU_TYPE" ] && [ "$REQ_GPU_TYPE" != "None" ]; then
    echo "Requested GPU: $REQ_GPU_TYPE ($REQ_VRAM_GB GB VRAM)"
    if command -v nvidia-smi >/dev/null 2>&1; then
        VRAM_MB=$(nvidia-smi --query-gpu=memory.total --format=csv,noheader,nounits | head -n 1)
        python3 - <<PY || true
required = float("$REQ_VRAM_GB")
available = float("${{VRAM_MB:-0}}") / 1024
print(f"NVIDIA VRAM: {{available:.1f}} GB")
if required and available < required:
    print(f"Warning: requested {{required:.1f}} GB VRAM but detected {{available:.1f}} GB")
PY
    elif command -v rocm-smi >/dev/null 2>&1 || command -v amd-smi >/dev/null 2>&1; then
        echo "AMD/ROCm tools detected"
    else
        echo "Warning: GPU tools not found; skipping local GPU validation"
    fi
fi

echo "=== Setup Phase ==="
# Download datasets, install extra packages, etc.
# pip install -r requirements.txt
exit 0
""")

    with open(project_dir / "teardown.sh", "w") as f:
        f.write("""#!/bin/bash
# teardown.sh - Runs AFTER your main entrypoint (even on failure)
# Use for cleanup, artifact compression, etc.

echo "=== Teardown Phase ==="
# rm -rf /app/cache
exit 0
""")

    with open(project_dir / "Makefile", "w") as f:
        if project_type.lower() == "sagescript":
            run_cmd = "sage run model.sage"
        else:
            run_cmd = "python3 -u main.py"
        f.write(f"""run:
\t{run_cmd}

build:
\tsage build

deploy:
\tsage deploy
""")

    # Initial state
    with open(project_dir / ".sage" / "state", "w") as f:
        json.dump(
            {"project_name": project_name, "last_build": None, "last_task_id": None}, f
        )

    # Make hook scripts executable
    os.chmod(project_dir / "setup.sh", 0o755)
    os.chmod(project_dir / "teardown.sh", 0o755)

    # Create a project README with Sage-specific operating guidance.
    # We construct this in sections to avoid f-string syntax errors with massive literals
    def _hardware_gb_label(value, label):
        if value in (None, "", "Unknown", "N/A"):
            return "Unknown"
        return f"{value}G {label}"

    cpu_label = hw_info.get("cpu_cores") or "Unknown"
    ram_label = _hardware_gb_label(hw_info.get("ram_gb"), "RAM")
    gpu_label = hw_info.get("gpu_class") or "None"
    gpu_mfr_label = hw_info.get("gpu_manufacturer") or "N/A"
    vram_label = _hardware_gb_label(hw_info.get("vram_gb"), "VRAM")
    cuda_label = hw_info.get("cuda_version") or "N/A"

    # 1. Header & Overview
    guide_content = [f"""# Sage Task Project: {project_name}

This guide explains how to build, deploy, monitor, and maintain this Sage
compute task.

---

## Detected Hardware Context
These values were recorded from the local environment during project creation.
Use them as a starting point when sizing resources for local tests.

- **CPU Cores**: {cpu_label}
- **System RAM**: {ram_label}
- **GPU Detected**: {gpu_label} ({gpu_mfr_label})
- **GPU VRAM**: {vram_label}
- **CUDA Version**: {cuda_label}

---

## Table of Contents
1. [Quick Reference](#quick-reference)
2. [Architecture Overview](#architecture-overview)
3. [Project Structure](#project-structure)
4. [File Reference](#file-reference)
5. [Best Practices](#best-practices)
6. [Environment Variables](#environment-variables-available-at-runtime)
7. [Exit Code Conventions](#exit-code-conventions)
8. [Artifacts and Sage Store](#artifacts--sage-store)
9. [Secrets Management](#secrets-management)
10. [Task Lifecycle](#task-lifecycle)
11. [CLI Reference](#full-cli-reference)
12. [Troubleshooting](#troubleshooting)
13. [Anti-Patterns to Avoid](#anti-patterns-to-avoid)
14. [Production Checklist](#production-checklist)
15. [Examples](#examples)
"""]

    # Add Training Link if applicable
    if ai_image and ai_image != "none":
        guide_content.append(
            f"16. [ML Training Configuration](#ml-training-configuration-framework-{ai_image})\n"
        )

    guide_content.append("""
---

## Quick Reference

| Command | Description |
|---------|-------------|
| `sage run` | Run the entrypoint locally for a fast smoke test |
| `sage build` | Package current directory into deployable tarball |
| `sage deploy` | Deploy to Sage Network (uploads to Store -> Server) |
| `sage logs <task-id> -f` | Stream live logs from the running container |
| `sage status` | Check status (CREATED, RUNNING, COMPLETED, FAILED) |
| `sage node list` | See available compute nodes and their potential |
| `sage job cancel` | Cancel running task |

First loop:

```bash
sage run
sage build
sage deploy
sage task list
```

---

## Architecture Overview

Sage is a distributed compute network with four main components:

```
+---------------+         +---------------+         +---------------+
|   Sage CLI    | ------> |  Sage Server  | ------> |    Sagent     |
|  (your dev)   |         |   (hub/API)   |         |   (worker)    |
+---------------+         +---------------+         +---------------+
        |                         |                         |
        |                         v                         v
        |                 +---------------+         +---------------+
        +---------------> |  Sage Store   | <------ |   Container   |
                          |  (artifacts)  |         |  (your task)  |
                          +---------------+         +---------------+
```

**How it works:**
1. You build a task package with `sage build`
2. You deploy it with `sage deploy` -> uploaded to Sage Server
3. Sage Server queues the task and schedules it to a worker (Sagent)
4. Sagent pulls the package, creates a container, runs your code
5. Output logs stream back to Server; artifacts go to Sage Store
6. You monitor with `sage logs` and `sage status`

**Runtime model**: Your code runs inside a Podman container on a remote node.
You have full control over the container filesystem at `/app/`, but no access to the host.
Environment variables are your primary interface for configuration and secrets.

---

## Project Structure

Your Sage task is defined by a few key files. Use standard layout:

```text
my-project/
├── MANIFEST.json       # [REQUIRED] Task identity, configuration, artifacts
├── main.py             # [REQUIRED] Entrypoint script (your logic)
├── setup.sh            # [OPTIONAL] Pre-run hook (install deps, download data)
├── teardown.sh         # [OPTIONAL] Post-run hook (cleanup, upload results)
├── requirements.txt    # [OPTIONAL] Python dependencies
└── .sageignore         # [OPTIONAL] Files to exclude from build (like .gitignore)
```

**Important**:
- All files in this directory (except those in `.sageignore`) are zipped and sent to the worker.
- **Do not** include large datasets in the build. Use Sage Store artifacts instead.
- **Do not** include secrets in `MANIFEST.json` or code. Use `sage secret set`.

---

## File Reference

### MANIFEST.json (Required)

This is the most important file. It defines your task identity and execution.

```json
{
  "name": "project_name",
  "version": "0.1.0",
  "type": "JOB",
  "count": 1,
  "entrypoint": ["python3", "-u", "main.py"],
  "resources": {
    "cpu_cores": 1,
    "ram_gb": 1.0,
    "gpu_type": "NVIDIA",
    "gpu_vram_gb": 8
  },
  "env": {
    "LOG_LEVEL": "INFO",
    "DEBUG_MODE": "false"
  },
  "max_retries": 3,
  "priority": 0
}
```

**Task Types:**
| Type | Default Timeout | Priority Impact | Use Case |
|------|----------------|-----------------|----------|
| `JOB` | 8 hours | Normal | Standard batch processing, ETL |
| `TRAINING` | 24 hours | +10 | ML model training |
| `PREPROCESS` | 12 hours | +10 | Data ETL, preprocessing |
| `INFERENCE` | 1 hour | None | Model serving, predictions |

**Best Practices for MANIFEST.json:**
1. **Use `-u` flag with Python** - Ensures unbuffered output for real-time logs
2. **Use array for entrypoint** - `["python3", "main.py"]` not `"python3 main.py"`
3. **Increment version on changes** - Helps with debugging and rollback
4. **Start with max_retries: 0** - For debugging, add retries in production
5. **Set priority for urgent tasks** - But do not overuse, or all tasks become "priority"

### Resources Object (contracts hardware)

Defines hardware requirements nested under `"resources"`.

| Field | Type | Description |
|-------|------|-------------|
| `cpu_cores` | int | Minimum CPU cores required |
| `ram_gb` | float | Minimum RAM in gigabytes |
| `gpu_type` | string | GPU manufacturer: `NVIDIA`, `AMD`, or `ANY`. `null` matches any host (CPU/GPU). |
| `gpu_vram_gb` | int | Minimum VRAM in GB (e.g., 24 for Llama-70B) |
| `cuda_version` | string | Minimum CUDA version for NVIDIA (e.g., "12.1") |
| `rocm_version` | string | Minimum ROCm version for AMD (e.g., "5.7") |

**Best Practices for Resources:**
1. **Be specific with VRAM** - 8GB vs 24GB VRAM dramatically affects scheduling
2. **Do not over-request** - Reduces available nodes

### Environment Variables (`env` object)

Simple key-value pairs in `"env"` that become environment variables in the container.

> **SECURITY WARNING**: NEVER put API keys, passwords, or tokens in `env`.
> These files are committed to version control. Use `sage secret set` instead.

### setup.sh and teardown.sh (Optional)

Lifecycle hooks are powerful scripts run inside the container.

**setup.sh (Pre-Run)**:
- Runs *before* entrypoint.
- Use for: Downloading large data, installing apt packages, validating environment.
- If this fails (non-zero exit), the task FAILS immediately.

**teardown.sh (Post-Run)**:
- Runs *after* entrypoint finishes (success OR failure).
- Use for: Uploading logs, cleaning up temp files, notifying external webhooks.
- Can check `$SAGE_EXIT_CODE` to see if main task succeeded.

---

## Best Practices

### Logging
- **Print to stdout/stderr**: Sage captures standard output. No need for complex file logging.
- **Use JSON logs**: For machine-parsable logs (e.g., `{"level": "INFO", "msg": "..."}`).
- **Flush output**: Python buffers output. Use `print(..., flush=True)` or `python -u`.

### File System
- **Ephemeral Storage**: The container is destroyed after the task. Data in `/app` is LOST.
- **Persist Data**: Upload output to Sage Store or S3 bucket before exit.
- **Use /tmp for scratch**: `/tmp` is usually fast (sometimes RAM-backed).

### Memory Management

**DO:**
```python
# Stream large files instead of loading into memory
with open("large_file.txt") as f:
    for line in f:
        process(line)

# Delete large objects when done
del large_data
import gc
gc.collect()
```

**DO NOT:**
```python
# Load everything into memory
data = open("10gb_file.txt").read()
results = data.split("\\n")  # Now you have 20GB in memory
```

---

## Environment Variables Available at Runtime

### Standard Variables

| Variable | Example | Description |
|----------|---------|-------------|
| `SAGE_TASK_ID` | `f47ac10b...` | Unique UUID for this execution |
| `SAGE_PROJECT_NAME` | `my_task` | Project name from MANIFEST |
| `SAGE_JOB_NAME` | `my_task` | Job/package name |
| `SAGE_NODE_ID` | `node-abc123` | Worker node ID |
| `SAGE_RETRY_COUNT` | `0` | Current retry attempt (0 = first run) |
| `SAGE_SERVER_URL` | `http://10.0...` | URL of Sage Server API |
| `SAGE_STORE_URL` | `http://10.0...` | URL of Sage Store |

### Training-Specific Variables (TRAINING type only)

| Variable | Description |
|----------|-------------|
| `MASTER_ADDR` | IP address of rank 0 node for distributed training |
| `MASTER_PORT` | Port for distributed communication (default: 29500) |
| `WORLD_SIZE` | Total number of processes in distributed training |
| `RANK` | Global rank of this process (0 to WORLD_SIZE-1) |
| `LOCAL_RANK` | Local GPU index on this node (0 to num_gpus-1) |

### How to Use

```python
import os

# Get with default fallback
task_id = os.environ.get('SAGE_TASK_ID', 'local-test')
retry_count = int(os.environ.get('SAGE_RETRY_COUNT', '0'))

# Check if this is a retry
if retry_count > 0:
    print("Resuming from previous failure...")
```

---

## Exit Code Conventions

Sage uses exit codes to determine task status and retry behavior.

| Code | Status | Meaning | Action |
|------|--------|---------|--------|
| `0` | `COMPLETED` | Success | Task finishes successfully |
| `1-99` | `FAILED` | Application Error | Task failed, standard error |
| `100` | `RETRY` | Transient Error | Task will be RETRIED immediately |
| `101` | `FAILED` | Fatal Error | Task failed, DO NOT RETRY |
| `137` | `FAILED` | OOM Killed | Task consumed too much memory |

**Example - Robust Retry Logic:**
```python
import sys
import time

try:
    connect_to_db()
except ConnectionError:
    print("Database unavailable, requesting retry...")
    sys.exit(100)  # Sage will retry this task
except ValueError:
    print("Invalid configuration, failing fatal.")
    sys.exit(101)  # Sage will NOT retry
```

---

## Artifacts and Sage Store

Sage Store is an internal blob storage for datasets, models, and results.

### 1. Declaring Dependencies (Input)
In `MANIFEST.json`, list artifacts to download automatically at startup:
```json
"artifacts": [
  {
    "name": "training-data-v1",
    "store_path": "datasets/wiki_dump.xml",
    "mount_path": "/data/wiki.xml"
  }
]
```

### 2. Uploading Results (Output)
Use the CLI or API to save results.

**CLI upload:**
```bash
# In teardown.sh
sage artifact upload ./results/model.pt --dir models
```

**Python API upload (Recommended for code):**
```python
import requests
import os

def upload_artifact(filepath, sub_dir="results"):
    url = f"{os.environ['SAGE_STORE_URL']}/artifacts/upload"
    with open(filepath, 'rb') as f:
        files = {'file': (os.path.basename(filepath), f)}
        data = {'sub_dir': sub_dir}
        requests.post(url, files=files, data=data)
```

---

## Secrets Management

**NEVER commit secrets to git.** Use Sage's secret store.

1. **Set a secret:**
   ```bash
   sage secret set OPENAI_API_KEY <provider-token>
   ```

2. **Access in code:**
   Secrets are injected as environment variables at runtime.
   ```python
   api_key = os.environ.get('OPENAI_API_KEY')
   if not api_key:
       raise ValueError("Missing API key!")
   ```

---

## Task Lifecycle

Understanding the exact sequence of events:

1. **SUBMIT**: You run `sage deploy`.
2. **QUEUE**: Task waits in Sage Scheduler for a matching node (Resource check).
3. **SCHEDULE**: Task assigned to Node X.
4. **PULL**: Node X downloads task package (tar.gz) and base image.
5. **ARTIFACTS**: Node X downloads `artifacts` from MANIFEST to host cache.
6. **SETUP**:
   - Container created.
   - `setup.sh` executes.
7. **RUN**: entrypoint (`main.py`) executes.
   - Streaming logs sent to Server.
   - Metrics sent to Server.
8. **TEARDOWN**: `teardown.sh` executes (regardless of success/fail).
9. **COMPLETE**: Final status reported to Server.

---

## Full CLI Reference

| Category | Command | Description |
|----------|---------|-------------|
| **Project**| `sage init` | Initialize a project in the current directory |
| | `sage project create` | Create a project directory |
| | `sage build` | Build package (creates dist/) |
| | `sage deploy` | Submit to network |
| **Monitor**| `sage logs` | View logs (add -f to follow) |
| | `sage status` | View active/completed tasks |
| | `sage list` | Filter tasks by project |
| **Node** | `sage node list` | View cluster capacity |
| | `sage node show` | View node details & active tasks |
| | `sage node ssh` | SSH into host node |
| **Utils** | `sage job cancel` | Kill a running task |
| | `sage secret set` | Store encrypted secret |
| | `sage artifact upload`| Upload file to Sage Store |
| | `sage artifact get`   | Download file from Sage Store |

---

## Troubleshooting

| Symptom | Probable Cause | Fix |
|---------|----------------|-----|
| `Task ID: None` | Deployment failed silently | Check `sage logs` immediately. Usually manifest error. |
| `Stuck in CREATED` | No matching nodes | Check `MANIFEST.json` resources vs `sage node list`. You might be asking for too much RAM/GPU. |
| `ImportError` | Missing dependency | Add package to `requirements.txt`. |
| `OOM Killed (137)` | Memory leak / limits | Increase `resources.ram_gb` in `MANIFEST.json` or optimize code. |
| `Permission denied` | Script not executable | Run `chmod +x *.sh` locally before build. |
| `Connection refused` | Network issues | Check `SAGE_SERVER_URL` is accessible. |

---

## Anti-Patterns to Avoid

1.  **Hardcoding Paths**: Don't use `/Users/me/...`. Use relative paths or `/app/`.
2.  **Writing to Root**: You only have write access to `/app/` and `/tmp/`.
3.  **Infinite Retries**: Don't use `sys.exit(100)` in a loop without a counter.
4.  **Ignoring Sigterm**: Handle graceful shutdown if possible (SIGTERM signal).
5.  **Huge Commits**: Don't commit `venv/` or `.git` to the build (use `.sageignore`).

---

## Production Checklist

Before "going big" with hundreds of tasks:

- [ ] **Error Handling**: Are you catching exceptions and using exit codes?
- [ ] **Retries**: Is `max_retries` > 0 in MANIFEST?
- [ ] **Secrets**: Are all API keys in Sage Secrets (not code)?
- [ ] **Resources**: Did you profile memory usage?
- [ ] **Logging**: Are logs concise and informative?
- [ ] **Cleanup**: Does `teardown.sh` handle partial files?

---

## Examples

### 1. Data Processing (ETL)

```python
import os
import glob

def process_data():
    files = glob.glob("/data/*.xml")
    length = len(files)
    print(f"Indices: {length} files")

    for i, f in enumerate(files):
        print(f"Processing {f}...", flush=True)
        # ... logic ...
        if i % 100 == 0:
            print(f"Progress: {i}/{length}", flush=True)

if __name__ == "__main__":
    process_data()
```

### 2. API Service (Flask)

```python
from flask import Flask
app = Flask(__name__)

@app.route("/health")
def health():
    return "OK"

@app.route("/predict", methods=["POST"])
def predict():
    # ... model inference ...
    return {"result": "class_A"}

if __name__ == "__main__":
    # Must listen on 0.0.0.0
    app.run(host="0.0.0.0", port=8000)
```
""")

    # 3. ML Training Section (Optional)
    if ai_image and ai_image != "none":
        # Safely construct the training section with Python f-string
        guide_content.append(f"""
---

## ML Training Configuration (Framework: {ai_image})

This project uses the `{selected_image}` base image. Sage has first-class support for
distributed GPU training with NCCL optimizations, automatic checkpointing, and metrics reporting.

### Training Task Type
For ML training, change your `type` field in MANIFEST.json:
```json
{{
  "type": "TRAINING",
  "training_config": {{
    "framework": "{ai_image}",
    "checkpoint_interval_minutes": 30,
    "checkpoint_artifact_prefix": "checkpoints/",
    "auto_resume": true,
    "distributed": false,
    "world_size": 1,
    "shm_size_gb": 16,
    "enable_nccl": true
  }}
}}
```

**What changes with TRAINING type:**
- Default timeout extends to 24 hours (vs 8 hours for JOB)
- Priority boost of +10 in scheduler queue
- Automatic NCCL optimizations: `--ipc=host`, `--ulimit memlock=-1`
- Shared memory increased to 16GB (configurable via `shm_size_gb`)
- Environment variables for distributed training injected automatically

### Training Resource Requirements
Set these under `resources` in `MANIFEST.json`:

```json
{{
  "resources": {{
    "cpu_cores": 8,
    "ram_gb": 32.0,
    "gpu_type": "NVIDIA",
    "gpu_vram_gb": 24,
    "cuda_version": "12.1"
  }}
}}
```

For AMD GPUs, use `"gpu_type": "AMD"` and `"rocm_version": "6.2"` or newer.

**Best Practices for Resources:**
1. **Over-provision RAM slightly** - Training can have memory spikes. Add 20% buffer.
2. **Specify VRAM explicitly** - Scheduler matches VRAM, not just GPU type.
3. **Pin CUDA version** - Ensures driver compatibility. Use your training image CUDA version.
4. **CPU cores matter** - Data loading is CPU-bound. 8+ cores for large datasets.

### Report Training Metrics to Sage

Live metrics are stored in the database and available through the server API:
```python
import requests
import os
import time

SAGE_SERVER = os.environ.get('SAGE_SERVER_URL')
TASK_ID = os.environ.get('SAGE_TASK_ID')

def report_metrics(epoch, loss, accuracy=None, learning_rate=None, throughput=None):
    \"\"\"Report training metrics to Sage. Call after each epoch.\"\"\"
    try:
        requests.post(
            f"{{SAGE_SERVER}}/tasks/{{TASK_ID}}/metrics",
            json={{
                "epoch": epoch,
                "loss": loss,
                "accuracy": accuracy,
                "learning_rate": learning_rate,
                "throughput_samples_sec": throughput,
                "timestamp": time.time()
            }},
            timeout=5  # Do not block training on metrics
        )
    except Exception:
        pass  # Non-critical, do not fail training on metrics error
```

**Metrics Best Practices:**
- Report after every epoch, not every batch (reduces overhead)
- Use a short timeout (5s) so network issues do not block training
- Wrap in try/except - metrics are nice-to-have, not critical
- Include `timestamp` for accurate timeline analysis

### Checkpointing Best Practices

Checkpoints go to `/app/artifacts/` and are auto-uploaded to Sage Store:
```python
import os
import torch

CHECKPOINT_DIR = "/app/artifacts/checkpoints"
os.makedirs(CHECKPOINT_DIR, exist_ok=True)

def save_checkpoint(epoch, model, optimizer, loss):
    \"\"\"Save training checkpoint with all necessary state.\"\"\"
    checkpoint = {{
        'epoch': epoch,
        'model_state_dict': model.state_dict(),
        'optimizer_state_dict': optimizer.state_dict(),
        'loss': loss,
    }}
    # Save to numbered file
    path = f"{{CHECKPOINT_DIR}}/checkpoint_epoch_{{epoch:04d}}.pt"
    torch.save(checkpoint, path)

    # Also save as "latest" for easy resume
    torch.save(checkpoint, f"{{CHECKPOINT_DIR}}/latest.pt")
    print(f"Saved checkpoint: {{path}}")

def load_checkpoint(model, optimizer):
    \"\"\"Load latest checkpoint if available. Returns start epoch.\"\"\"
    latest_path = f"{{CHECKPOINT_DIR}}/latest.pt"
    if os.path.exists(latest_path):
        checkpoint = torch.load(latest_path)
        model.load_state_dict(checkpoint['model_state_dict'])
        optimizer.load_state_dict(checkpoint['optimizer_state_dict'])
        print(f"Resumed from epoch {{checkpoint['epoch']}}")
        return checkpoint['epoch'] + 1
    return 0

# Usage in training loop
start_epoch = 0
if os.environ.get('SAGE_RETRY_COUNT', '0') != '0':
    start_epoch = load_checkpoint(model, optimizer)

for epoch in range(start_epoch, total_epochs):
    loss = train_one_epoch(model, dataloader)

    # Save every N epochs
    if epoch % 10 == 0:
        save_checkpoint(epoch, model, optimizer, loss)
```

**Checkpoint Best Practices:**
1. **Save optimizer state** - Required for accurate resume, not just model weights
2. **Use numbered + latest pattern** - Numbered for history, latest for quick resume
3. **Check SAGE_RETRY_COUNT** - Only load checkpoints on retry, not first run
4. **Save frequently for long training** - Every 10-30 minutes for multi-day jobs
5. **Do not overwrite immediately** - Save to temp file, then rename (atomic)

### Distributed Training Setup

For multi-GPU or multi-node training, Sage injects these environment variables:
- `MASTER_ADDR` - IP of rank 0 node
- `MASTER_PORT` - Communication port (default: 29500)
- `WORLD_SIZE` - Total number of processes
- `RANK` - Global rank of this process
- `LOCAL_RANK` - GPU index on this node

**PyTorch DDP Example:**
```python
import os
import torch
import torch.distributed as dist

def setup_distributed():
    if 'WORLD_SIZE' not in os.environ:
        return False, 0, 0

    world_size = int(os.environ['WORLD_SIZE'])
    rank = int(os.environ['RANK'])
    local_rank = int(os.environ.get('LOCAL_RANK', 0))

    dist.init_process_group(
        backend='nccl',
        init_method='env://',
        world_size=world_size,
        rank=rank
    )
    torch.cuda.set_device(local_rank)
    return True, rank, local_rank

is_distributed, rank, local_rank = setup_distributed()

model = MyModel().cuda(local_rank)
if is_distributed:
    model = torch.nn.parallel.DistributedDataParallel(
        model, device_ids=[local_rank]
    )
```

**Distributed Best Practices:**
1. **Only rank 0 saves checkpoints** - Avoid duplicate writes
2. **Only rank 0 reports metrics** - Single source of truth
3. **Use DistributedSampler** - Ensures non-overlapping data across ranks
4. **Sync before checkpoint** - `dist.barrier()` to ensure all ranks are aligned
""")

    # Write content to file
    with open(project_dir / "README.md", "w") as f:
        for section in guide_content:
            f.write(section)

    click.echo(f"[OK] Project {project_name} created successfully.")
    click.echo("")
    click.echo("Next:")
    if not here:
        click.echo(f"  cd {project_name}")
    click.echo("  sage run")
    click.echo("  sage build")
    click.echo("  sage deploy")


@cli.command(name="init")
@click.argument("project_name", required=False)
@click.option(
    "--type",
    "-t",
    "project_type",
    type=click.Choice(["job", "daemon", "cli", "sagescript"], case_sensitive=False),
    help="Project type",
)
@click.option(
    "--template",
    "template",
    help="Template (training/preprocess/inference/sagescript/generic for job)",
)
@click.option(
    "--framework",
    "-f",
    type=click.Choice(
        ["pytorch", "pytorch-lightning", "tensorflow", "none"], case_sensitive=False
    ),
    help="AI Framework for boilerplate",
)
@click.option(
    "--here/--new-dir",
    default=None,
    help="Initialize the current directory or create a new project directory.",
)
@click.pass_context
def init(ctx, project_name, project_type, template, framework, here):
    """Initialize a Sage project.

    With no name, initializes the current directory. With a name, creates a
    project directory unless --here is passed.
    """
    if here is None:
        here = project_name is None
    ctx.invoke(
        create,
        project_name=project_name,
        project_type=project_type,
        template=template,
        framework=framework,
        here=here,
    )


@cli.command(name="build")
@click.argument("name", required=False)
@click.option(
    "--format",
    "-f",
    type=click.Choice(["tar", "pyz"]),
    default="tar",
    help="Output format for project builds (default: tar)",
)
@click.option(
    "--dockerfile", default=None, help="Path to Dockerfile (for image builds)"
)
@click.option("--context", "-c", default=None, help="Build context directory")
@click.option("--tag", "-t", default="latest", help="Image tag (default: latest)")
@click.option("--server", "-s", default=None, help="Sage Server URL")
@click.option("--store", default=None, help="Sage Store URL")
@coro
async def build(name, format, dockerfile, context, tag, server, store):
    """Build a task package or container image.

    \b
    If run in a directory with MANIFEST.json (no name arg):
        Packages the current project as a tar.gz for task submission.

    If a name is provided:
        Builds a container image and pushes to Sage Store.

    \b
    Examples:
        sage build                          # Package current project
        sage build sage-server              # Build sage_server image
        sage build myapp -c ./myapp/        # Build from custom context
    """
    # Image build mode: name argument provided
    if name:
        await _build_image(name, dockerfile, context, tag, store, server)
        return

    # Project build mode: MANIFEST.json in current directory
    start_time = time.time()
    if not Path("MANIFEST.json").exists():
        click.echo("Error: Not in a Sage project directory and no image name provided.")
        click.echo("Usage: sage build <image-name>  OR  cd <project> && sage build")
        return

    fmt_start = time.time()
    click.echo("Formatting code...")
    _run_optional_formatter(["isort", "."], "isort")
    _run_optional_formatter(["black", "--line-length", "160", "."], "black")
    click.echo(f"Code formatting took {time.time() - fmt_start:.2f}s")

    if format == "pyz":
        pyz_start = time.time()
        click.echo("Building as single-file executable (.pyz)...")
        try:
            cmd = [sys.executable, "-m", "sage.sage_packager.main", "build"]
            subprocess.check_call(cmd)
            click.echo(
                f"[OK] Build complete: dist/*.pyz (took {time.time() - pyz_start:.2f}s)"
            )
            click.echo(f"Total build time: {time.time() - start_time:.2f}s")
            return
        except Exception as e:
            click.echo(f"[ERROR] .pyz build failed: {e}")
            return

    # TAR building
    dist_dir = Path("dist")
    dist_dir.mkdir(exist_ok=True)

    with open("MANIFEST.json", "r") as f:
        manifest = json.load(f)
        project_name = manifest["name"]
        version = manifest["version"]

    package_source = Path(".")
    script_entrypoint = _sage_script_entrypoint(manifest.get("entrypoint"))
    if manifest.get("type", "").upper() == "SAGESCRIPT" or script_entrypoint:
        if not script_entrypoint:
            click.echo("Error: SAGESCRIPT manifest must use a .sage entrypoint.")
            return
        click.echo(f"Compiling Sage Script for package: {script_entrypoint}")
        try:
            from sage_script.main import compile_script as run_compiler

            build_dir = Path(".sage") / "build" / Path(script_entrypoint).stem
            shutil.rmtree(build_dir, ignore_errors=True)
            build_dir.parent.mkdir(parents=True, exist_ok=True)
            run_compiler(
                script_entrypoint, str(build_dir), manifest.get("backend", "pytorch")
            )
            package_source = _compiled_sage_task_dir(build_dir)
            _prepare_compiled_sagescript_task(package_source, manifest)
        except Exception as e:
            click.echo(f"[ERROR] Sage Script compilation failed: {e}")
            return

    pkg_name = f"{project_name}-{version}.tar.gz"
    pkg_path = dist_dir / pkg_name

    ignored_patterns = get_ignored_patterns()

    files_to_add = []
    for p in package_source.glob("**/*"):
        relative_path = str(p.relative_to(package_source))
        relative_parts = Path(relative_path).parts
        if (
            "dist" in relative_parts
            or "build_script" in relative_parts
            or ".sage" in relative_parts
        ):
            continue
        if not is_ignored_path(relative_path, ignored_patterns) and p.is_file():
            files_to_add.append((str(p), relative_path))

    await asyncio.to_thread(parallel_tar, pkg_path, files_to_add)

    sha256_hash = hashlib.sha256()
    with open(pkg_path, "rb") as f:
        for byte_block in iter(lambda: f.read(4096), b""):
            sha256_hash.update(byte_block)
    version_hash = sha256_hash.hexdigest()

    state_path = Path(".sage/state")
    if state_path.exists():
        with open(state_path, "r") as f:
            state = json.load(f)
    else:
        state_path.parent.mkdir(exist_ok=True)
        state = {"project_name": project_name, "last_build": None, "last_task_id": None}
    state["last_build"] = pkg_name
    state["last_hash"] = version_hash
    with open(state_path, "w") as f:
        json.dump(state, f)

    click.echo(f"Build complete: dist/{pkg_name}")
    click.echo(f"Version Hash: {version_hash}")
    click.echo(f"Total build time: {time.time() - start_time:.2f}s")


def _build_image_sync(name, dockerfile, context, tag, store, server):
    """Synchronous image build and push to sage store."""
    import os
    import tempfile

    if not store:
        store = discover_store()
    if not store:
        if not server:
            server = discover_server()
        if server:
            store = server.replace("54321", "54322")
    if not store:
        ui.error("Could not discover Sage Store.")
        return

    dir_name = name.replace("-", "_")
    if not dockerfile:
        # Try multiple locations
        candidates = [
            f"{dir_name}/Dockerfile",  # from project root: sage build sage-server
            "Dockerfile",  # from inside the component dir
            f"../{dir_name}/Dockerfile",  # from a sibling dir
        ]
        dockerfile = next((c for c in candidates if Path(c).exists()), candidates[0])
    if not context:
        if dockerfile in ("sage_server/Dockerfile", "sage_store/Dockerfile"):
            context = "."
        else:
            context = str(Path(dockerfile).parent) + "/"

    image_name = f"{dir_name}:{tag}"

    click.echo(f"Building {image_name}...")
    result = subprocess.run(
        ["podman", "build", "-t", image_name, "-f", dockerfile, context],
        capture_output=False,
    )
    if result.returncode != 0:
        ui.error("Image build failed.")
        return

    click.echo("Saving image...")
    with tempfile.NamedTemporaryFile(suffix=".tar", delete=False) as tmp:
        tarball = tmp.name
    result = subprocess.run(
        ["podman", "save", image_name, "-o", tarball], capture_output=True, text=True
    )
    if result.returncode != 0:
        ui.error(f"Image save failed: {result.stderr}")
        return

    size_mb = os.path.getsize(tarball) / (1024 * 1024)
    click.echo(f"Image size: {size_mb:.0f} MB")

    click.echo("Uploading to Sage Store...")
    try:
        file_size = os.path.getsize(tarball)
        upload_name = f"{image_name.replace(':', '-')}.tar"

        # Use requests-toolbelt for true streaming multipart upload
        # Falls back to simple chunked upload if not available
        try:
            from requests_toolbelt import MultipartEncoder, MultipartEncoderMonitor

            with click.progressbar(
                length=file_size,
                label="  Uploading",
                bar_template="  %(label)s [%(bar)s] %(info)s",
                show_eta=True,
                show_percent=True,
            ) as bar:
                encoder = MultipartEncoder(
                    fields={
                        "sub_dir": "images",
                        "file": (
                            upload_name,
                            open(tarball, "rb"),
                            "application/octet-stream",
                        ),
                    }
                )
                monitor = MultipartEncoderMonitor(
                    encoder, lambda m: bar.update(m.bytes_read - bar.pos)
                )
                r = requests.post(
                    f"{store}/artifacts/upload",
                    data=monitor,
                    headers={"Content-Type": monitor.content_type},
                    timeout=600,
                )
        except ImportError:
            # Fallback: simple upload without streaming progress
            click.echo(f"  Uploading {file_size / (1024*1024):.0f} MB...")
            with open(tarball, "rb") as f:
                r = requests.post(
                    f"{store}/artifacts/upload",
                    params={"sub_dir": "images"},
                    files={"file": (upload_name, f)},
                    timeout=600,
                )
        if r.status_code == 200:
            data = r.json()
            click.echo(f"Pushed {click.style(image_name, bold=True)} to store")
            click.echo(f"  Path: {data.get('path', '')}")
            click.echo()
            click.echo(f"Deploy with:")
            click.echo(f"  sage deployment submit {name} --image {image_name}")
        else:
            ui.error(f"Upload failed: {r.status_code} — {r.text[:200]}")
    except Exception as e:
        ui.error(f"Upload failed: {e}")
    finally:
        os.unlink(tarball)


async def _build_image(name, dockerfile, context, tag, store, server):
    """Async wrapper for image build."""
    await asyncio.to_thread(
        _build_image_sync, name, dockerfile, context, tag, store, server
    )


@cli.command(name="publish")
@click.option("--server", help="Sage Server URL")
@click.option("--store", help="Sage Store URL")
def publish(server, store):
    """Publish built package to Sage Store without submitting tasks.

    Use this for multi-step deployments where you want to upload your task
    package first, then submit tasks separately (e.g., with dependencies).
    """
    state_path = Path(".sage/state")
    if not state_path.exists():
        click.echo("Error: Project state not found. Did you run 'sage build'?")
        return

    with open(state_path, "r") as f:
        state = json.load(f)

    if not state.get("last_build") or not state.get("last_hash"):
        click.echo("Error: No build found. Run 'sage build' first.")
        return

    # Discover Server
    if not server:
        click.echo("[1/2] Searching for Sage Server via mDNS...")
        server = discover_server()
        if not server:
            click.echo(
                "Error: Could not find Sage Server. Please provide --server URL."
            )
            return
        click.echo(f"      Found server at {server}")

    # Discover Store
    if not store:
        click.echo("[2/2] Searching for Sage Store via mDNS...")
        store = discover_store()
        if not store:
            click.echo("Error: Could not find Sage Store. Please provide --store URL.")
            return
        click.echo(f"      Found store at {store}")

    project_name = state["project_name"]
    local_hash = state["last_hash"]

    # Check if already published
    try:
        r = requests.get(f"{server}/jobs/{project_name}/metadata")
        if r.status_code == 200:
            server_hash = r.json()["data"]["latest_hash"]
            if local_hash == server_hash:
                click.echo(f"[OK] Package already published with hash {local_hash[:8]}")
                return
    except Exception:
        pass

    # Upload to Store
    click.echo(f"📦 Publishing package to Sage Store ({local_hash[:8]})...")
    pkg_path = Path("dist") / state["last_build"]
    try:
        with open(pkg_path, "rb") as f:
            files = {"file": (state["last_build"], f)}
            data = {"sub_dir": project_name}
            r = requests.post(f"{store}/artifacts/upload", files=files, data=data)
            r.raise_for_status()
            package_url = r.json()["url"]
        click.echo(f"      Upload successful: {package_url}")
    except Exception as e:
        click.echo(f"[ERROR] Upload failed: {e}")
        return

    # Update server metadata
    try:
        requests.post(
            f"{server}/jobs/{project_name}/metadata",
            json={"latest_hash": local_hash, "package_url": package_url},
        )
    except Exception:
        pass  # Non-critical

    # Save package URL to state for later use
    state["package_url"] = package_url
    with open(state_path, "w") as f:
        json.dump(state, f)

    click.echo(f"[OK] Published successfully!")
    click.echo(f"   Package URL: {package_url}")
    click.echo(f"\n   You can now submit tasks using the API or 'sage deploy'.")


@cli.command(name="deploy")
@click.option("--server", help="Sage Server URL")
@click.option("--store", help="Sage Store URL")
@click.option(
    "--priority",
    "-p",
    type=int,
    default=0,
    help="Task priority (higher is more important)",
)
@coro
async def deploy(server, store, priority):
    """Submit the Sage task to server."""
    start_time = time.time()
    state_path = Path(".sage/state")
    if not state_path.exists():
        click.echo("Error: Project state not found. Did you run 'sage build'?")
        return

    with open(state_path, "r") as f:
        state = json.load(f)

    if not state.get("last_build") or not state.get("last_hash"):
        click.echo("Error: No build found. Run 'sage build' first.")
        return

    # Discovery Server
    disc_start = time.time()
    if not server:
        click.echo("[1/3] Searching for Sage Server via mDNS...")
        server = discover_server()
        if not server:
            click.echo(
                "Error: Could not find Sage Server. Please provide --server URL."
            )
            return
        click.echo(f"      Found server at {server}")

    # Discovery Store
    if not store:
        click.echo("[2/3] Searching for Sage Store via mDNS...")
        store = discover_store()
        if not store:
            click.echo("Error: Could not find Sage Store. Please provide --store URL.")
            return
        click.echo(f"      Found store at {store}")
    click.echo(f"Discovery took {time.time() - disc_start:.2f}s")

    click.echo(f"Connected to Server: {server}")
    click.echo(f"Connected to Store: {store}")

    project_name = state["project_name"]
    local_hash = state["last_hash"]

    # 1. Determine package to upload
    pkg_name = state.get("last_build")
    # If no explicit last_build, try to find .pyz then .tar.gz
    if not pkg_name:
        pyz_files = list(Path("dist").glob("*.pyz"))
        tar_files = list(Path("dist").glob("*.tar.gz"))
        if pyz_files:
            pkg_name = pyz_files[0].name
        elif tar_files:
            pkg_name = tar_files[0].name
        else:
            click.echo("Error: No build found. Run 'sage build' first.")
            return

    async with httpx.AsyncClient(**_http.httpx_kwargs()) as client:
        # 1. Check server mission status
        click.echo("Checking server mission status...")
        needs_upload = True
        package_url = None
        try:
            r = await client.get(f"{server}/jobs/{project_name}/metadata", timeout=10.0)
            if r.status_code == 200:
                metadata_data = r.json().get("data", {})
                server_hash = metadata_data.get("latest_hash")
                needs_upload = local_hash != server_hash
                # If server is already up to date, reuse the existing package URL
                if not needs_upload:
                    package_url = metadata_data.get("package_url")
                    if package_url:
                        click.echo(f"[OK] Found existing package URL: {package_url}")
        except Exception:
            needs_upload = True

        # 2. Upload to Store if needed
        upload_start = time.time()
        if needs_upload:
            click.echo(f"[3/3] Uploading new version to Store ({local_hash[:8]})...")
            pkg_path = Path("dist") / pkg_name

            # Use asyncio.gather with a semaphore for concurrent uploads
            semaphore = asyncio.Semaphore(4)
            upload_tasks = []

            # Main package upload
            upload_tasks.append(
                _upload_to_store(client, store, pkg_path, project_name, semaphore)
            )

            # Extra artifacts could be added here in the future
            try:
                results = await asyncio.gather(*upload_tasks)
                if results:
                    package_url = results[0]["url"]
                click.echo(f"      Upload successful. Artifact URL: {package_url}")
                click.echo(f"Upload took {time.time() - upload_start:.2f}s")
            except Exception as e:
                click.echo(f"[ERROR] Upload failed: {e}")
                return
        else:
            click.echo(
                "[3/3] Server is already up to date with this version. Skipping upload."
            )

        # 3. Submit Task to Server
        click.echo("Submitting task to Sage Network...")
        submit_start = time.time()

        # Load manifest for type, count, volumes, artifacts, and ML pipeline config
        manifest_type = "JOB"
        manifest_count = 1
        manifest_volumes = []
        manifest_artifacts = []
        manifest_resources = {}
        manifest_env = {}
        manifest_affinity = {}
        manifest_master = False
        manifest_ports = []
        manifest_health_endpoint = None
        # ML Pipeline fields
        manifest_depends_on = None
        manifest_node_count = 1
        manifest_checkpoint_interval = None
        manifest_input_artifacts = None
        manifest_output_artifacts = None

        if Path("MANIFEST.json").exists():
            try:
                with open("MANIFEST.json", "r") as f:
                    manifest = json.load(f)
                    manifest_type = manifest.get("type", "JOB")
                    manifest_count = manifest.get("count", 1)
                    manifest_volumes = manifest.get("volumes", [])
                    manifest_artifacts = manifest.get("artifacts", [])
                    manifest_resources = manifest.get("resources", {})
                    manifest_env = manifest.get("env", {})
                    manifest_affinity = manifest.get("affinity", {})
                    manifest_master = manifest.get("master", False)
                    manifest_ports = manifest.get("ports", [])
                    manifest_health_endpoint = manifest.get("health_endpoint")
                    # ML Pipeline fields from manifest
                    manifest_depends_on = manifest.get("depends_on")
                    manifest_node_count = manifest.get("node_count", 1)
                    manifest_checkpoint_interval = manifest.get(
                        "checkpoint_interval_minutes"
                    )
                    manifest_input_artifacts = manifest.get("input_artifacts")
                    manifest_output_artifacts = manifest.get("output_artifacts")
            except Exception:
                pass

        # Load resources (Priority: Manifest > RESOURCES file > Default)
        # Default values
        req_cpu = manifest_resources.get("cpu_cores", 1)
        req_ram = manifest_resources.get("ram_gb", 1.0)
        req_gpu = manifest_resources.get("gpu_type", None)
        req_vram = manifest_resources.get("gpu_vram_gb", None)
        req_cuda = manifest_resources.get("cuda_version", None)
        req_rocm = manifest_resources.get("rocm_version", None)

        # Fallback to RESOURCES file if exists and not fully defined in manifest
        if Path("RESOURCES").exists():
            try:
                with open("RESOURCES", "r") as f:
                    for line in f:
                        if "=" in line:
                            k, v = line.strip().split("=")
                            if not manifest_resources:
                                if k == "cpu_cores":
                                    req_cpu = int(v)
                                if k == "ram_gb":
                                    req_ram = float(v)
                                if k == "gpu_type":
                                    req_gpu = v
                                if k == "gpu_vram_gb":
                                    req_vram = int(float(v))
                                if k == "cuda_version":
                                    req_cuda = v
                                if k == "rocm_version":
                                    req_rocm = v
            except Exception:
                pass

        payload = {
            "job_name": project_name,
            "project_name": project_name,
            "version_hash": local_hash,
            "type": manifest_type,
            "count": manifest_count,
            "required_cpu_cores": req_cpu,
            "required_ram_gb": req_ram,
            "required_gpu_type": req_gpu,
            "required_vram_gb": req_vram,
            "required_cuda_version": req_cuda,
            "required_rocm_version": req_rocm,
            "volumes": manifest_volumes,
            "artifacts": manifest_artifacts,
            "ports": manifest_ports if manifest_ports else None,
            "health_endpoint": manifest_health_endpoint,
            "env": manifest_env,
            "master": manifest_master,
        }

        # Merge legacy CONFIG file into env if used
        if Path("CONFIG").exists():
            try:
                with open("CONFIG", "r") as f:
                    for line in f:
                        if "=" in line and not line.strip().startswith("#"):
                            k, v = line.strip().split("=", 1)
                            if k not in payload["env"]:
                                payload["env"][k] = v.strip()
            except Exception:
                pass

        # Add priority
        payload["priority"] = priority

        # 3.5 Sage Script Sidecar Merging
        if manifest_type.upper() == "SAGESCRIPT":
            sidecar_path = Path(".sage") / f"artifacts_{project_name}.json"
            if sidecar_path.exists():
                try:
                    with open(sidecar_path, "r") as f:
                        sidecar = json.load(f)
                        for item in sidecar.get("inputs", []):
                            payload["artifacts"].append(
                                {
                                    "name": f"input-{hashlib.md5(item['path'].encode()).hexdigest()[:6]}",
                                    "store_path": item["source"].replace(
                                        "store://", ""
                                    ),
                                    "mount_path": item["path"],
                                }
                            )
                        if sidecar.get("outputs"):
                            payload["output_artifacts"] = sidecar["outputs"]
                    click.echo(f"[OK] Merged artifact sidecar: {sidecar_path}")
                except Exception as e:
                    click.echo(f"[WARN] Warning: Failed to read artifact sidecar: {e}")

        # Add affinity from manifest
        payload["affinity"] = manifest_affinity

        # ML Pipeline fields from MANIFEST.json
        if manifest_depends_on:
            payload["depends_on"] = manifest_depends_on
        if manifest_node_count > 1:
            payload["node_count"] = manifest_node_count
        if manifest_checkpoint_interval is not None:
            payload["checkpoint_interval_minutes"] = manifest_checkpoint_interval
        if manifest_input_artifacts:
            payload["input_artifacts"] = manifest_input_artifacts
        if manifest_output_artifacts:
            payload["output_artifacts"] = manifest_output_artifacts

        if package_url:
            payload["package_location"] = package_url

        try:
            r = await client.post(f"{server}/submit", json=payload, timeout=30.0)
            r.raise_for_status()
            res = r.json()

            task_id = res.get("task_id")
            task_ids = res.get("task_ids", [])
            if not task_id and task_ids:
                task_id = task_ids[0]

            state["last_task_id"] = task_id
            with open(state_path, "w") as f:
                json.dump(state, f)

            submit_duration = time.time() - submit_start
            total_duration = time.time() - start_time
            if len(task_ids) > 1:
                click.echo(
                    f"[OK] Deployed successfully! Created {len(task_ids)} tasks. Primary Task ID: {task_id}"
                )
            else:
                click.echo(f"[OK] Deployed successfully! Task ID: {task_id}")

            click.echo(f"Submission took {submit_duration:.2f}s")
            click.echo(f"Total deployment time: {total_duration:.2f}s")
        except Exception as e:
            click.echo(f"[ERROR] Deployment failed: {e}")
            if "r" in locals() and r.status_code != 200:
                click.echo(f"      Server response: {r.text}")


@cli.command(name="run")
@click.argument("script", required=False, type=click.Path())
@click.option(
    "--remote", is_flag=True, help="Run on the Sage Network instead of locally"
)
@click.option(
    "--backend",
    default="pytorch",
    type=click.Choice(["pytorch", "onnx"]),
    help="Target framework for Sage Scripts",
)
def run(script, remote, backend):
    """Run a Sage task or Sage Script (.sage)."""
    # 1. Handle Sage Script (.sage)
    if script and script.endswith(".sage"):
        if not _compile_sage_script_for_run(script, backend):
            return

    # 2. Check for project context
    if not Path("MANIFEST.json").exists():
        click.echo(
            "Error: No MANIFEST.json found. Are you in a Sage project directory?"
        )
        return

    # 3. Remote vs Local Execution
    if remote:
        click.echo("Deploying to Sage Network...")
        # Invoke deploy logic
        ctx = click.get_current_context()
        ctx.invoke(deploy)

        # Follow logs if deploy succeeded
        time.sleep(2)
        ctx.invoke(logs, follow=True)
    else:
        # Local execution
        with open("MANIFEST.json", "r") as f:
            manifest = json.load(f)

        entrypoint = manifest.get("entrypoint")
        if not entrypoint:
            click.echo("Error: No entrypoint defined in MANIFEST.json")
            return
        source_project_name = manifest.get("name")
        source_project_version = manifest.get("version")

        script_entrypoint = _sage_script_entrypoint(entrypoint)
        if script_entrypoint:
            if not _compile_sage_script_for_run(script_entrypoint, backend):
                return
            with open("MANIFEST.json", "r") as f:
                manifest = json.load(f)
            if source_project_name and not manifest.get("name"):
                manifest["name"] = source_project_name
            if source_project_version and not manifest.get("version"):
                manifest["version"] = source_project_version
            entrypoint = manifest.get("entrypoint")
            if not entrypoint:
                click.echo("Error: No entrypoint defined in compiled MANIFEST.json")
                return

        click.echo(f"Starting local debug run: {entrypoint}")

        try:
            if isinstance(entrypoint, list):
                cmd_args = entrypoint
            else:
                import shlex

                cmd_args = shlex.split(entrypoint)

            run_env = os.environ.copy()
            run_env.update({str(k): str(v) for k, v in manifest.get("env", {}).items()})
            run_env.setdefault("SAGE_TASK_ID", "local")
            run_env.setdefault(
                "SAGE_PROJECT_NAME", manifest.get("name", Path.cwd().name)
            )
            run_env.setdefault("SAGE_PROJECT_VERSION", manifest.get("version", "0.1.0"))

            subprocess.run(cmd_args, check=True, env=run_env)
            click.echo("Local run completed successfully.")
        except subprocess.CalledProcessError as e:
            click.echo(f"Local run failed with exit code {e.returncode}")
        except Exception as e:
            click.echo(f"An error occurred: {e}")


def _get_status_view(server, project_name, last_id):
    """Generate a rich renderable for project and node status."""
    layout = Layout()
    layout.split_column(Layout(name="tasks", ratio=2), Layout(name="nodes", ratio=1))

    # Pre-fetch hosts for node name resolution
    node_map = {}
    try:
        hr = requests.get(f"{server}/node/hosts")
        if hr.status_code == 200:
            node_map = ui.build_node_map(hr.json().get("data", []))
    except Exception:
        pass

    # 1. Project Tasks
    task_table = Table(title=f"Project: {project_name}", box=box.ROUNDED, expand=True)
    task_table.add_column("Task ID", style="dim", no_wrap=True)
    task_table.add_column("Job Name")
    task_table.add_column("Status")
    task_table.add_column("Created At")
    task_table.add_column("Node", style="cyan")

    try:
        r = requests.get(
            f"{server}/task/tasks", params={"project_name": project_name, "limit": 10}
        )
        if r.status_code == 200:
            tasks = r.json().get("data", [])
            for t in tasks:
                status_style = (
                    "green"
                    if t["status"] == "COMPLETED"
                    else (
                        "yellow"
                        if t["status"] in ("STARTED", "RUNNING")
                        else "red" if t["status"] == "FAILED" else "cyan"
                    )
                )
                task_table.add_row(
                    t["task_id"][:8],
                    t["job_name"][:20],
                    f"[{status_style}]{t['status']}[/]",
                    t["created_at"],
                    ui.resolve_node_name(t.get("assigned_node_id"), node_map),
                )
        else:
            task_table.add_row("-", "-", f"Error: {r.status_code}", "-", "-")
    except Exception as e:
        task_table.add_row("-", "-", f"Error: {str(e)}", "-", "-")

    layout["tasks"].update(Panel(task_table, border_style="blue"))

    # 2. Active Nodes
    node_table = Table(title="Compute Nodes", box=box.ROUNDED, expand=True)
    node_table.add_column("Worker ID", style="dim")
    node_table.add_column("Hostname")
    node_table.add_column("CPU %", justify="right")
    node_table.add_column("RAM %", justify="right")
    node_table.add_column("GPU %", justify="right")
    node_table.add_column("Status")

    try:
        r = requests.get(f"{server}/node/hosts")
        if r.status_code == 200:
            nodes = r.json().get("data", [])
            for n in nodes:
                is_active = n.get("is_active", False)
                status_text = "[green]UP[/]" if is_active else "[red]DOWN[/]"

                # Metrics
                metrics = n.get("metrics", {})
                cpu = (
                    f"{metrics.get('cpu_usage_percent', 0):.1f}%" if is_active else "-"
                )
                ram = (
                    f"{metrics.get('memory_usage_percent', 0):.1f}%"
                    if is_active
                    else "-"
                )

                gpu_usage = "-"
                gpus = metrics.get("gpus", [])
                if is_active and gpus:
                    avg_gpu = sum(g.get("load_percent", 0) for g in gpus) / len(gpus)
                    gpu_usage = f"{avg_gpu:.1f}%"

                node_table.add_row(
                    n["worker_id"][:8],
                    n["hostname"][:15],
                    cpu,
                    ram,
                    gpu_usage,
                    status_text,
                )
        else:
            node_table.add_row("-", f"Error: {r.status_code}", "-", "-", "-", "-")
    except Exception as e:
        node_table.add_row("-", f"Error: {str(e)}", "-", "-", "-", "-")

    layout["nodes"].update(Panel(node_table, border_style="green"))

    return layout


@cli.command(name="status")
@click.option("--server", help="Sage Server URL")
@click.option("--watch", "-w", is_flag=True, help="Live refresh every 2 seconds")
def status(server, watch):
    """Check task status."""
    state_path = Path(".sage/state")
    if not state_path.exists():
        click.echo("Error: Project state not found.")
        return

    with open(state_path, "r") as f:
        state = json.load(f)

    if not server:
        server = discover_server()
        if not server:
            click.echo(
                "Error: Could not find Sage Server. Please provide --server URL."
            )
            return

    project_name = state.get("project_name")
    last_id = state.get("last_task_id")

    if not watch:
        # Traditional non-watch mode (but using rich tables for consistency)
        console = Console()
        console.print(_get_status_view(server, project_name, last_id))
        return

    # Watch mode
    console = Console()
    with Live(
        _get_status_view(server, project_name, last_id),
        console=console,
        refresh_per_second=0.5,
    ) as live:
        try:
            while True:
                time.sleep(2)
                live.update(_get_status_view(server, project_name, last_id))
        except KeyboardInterrupt:
            pass


@cli.command()
@click.argument("shell", type=click.Choice(["bash", "zsh"]), required=False)
def generate_bindings(shell):
    """Generate shell completion bindings and optionally add to your profile."""
    if not shell:
        # Auto-detect shell
        shell_path = os.environ.get("SHELL", "")
        if "zsh" in shell_path:
            shell = "zsh"
        elif "bash" in shell_path:
            shell = "bash"
        else:
            click.echo(
                "Error: Could not auto-detect shell. Please specify 'bash' or 'zsh'."
            )
            return

    completion_line = f'eval "$(_SAGE_COMPLETE={shell}_source sage)"'
    rc_file = Path.home() / (".zshrc" if shell == "zsh" else ".bashrc")

    # In some cases bash might use .bash_profile
    if shell == "bash" and not rc_file.exists():
        rc_file = Path.home() / ".bash_profile"

    if rc_file.exists():
        with open(rc_file, "r") as f:
            content = f.read()
            if completion_line in content:
                click.echo(f"Autocomplete binding already exists in {rc_file}")
                return

    click.echo(f"Shell detected: {shell}")
    if click.confirm(f"Add Sage autocomplete binding to {rc_file}?", default=False):
        try:
            with open(rc_file, "a") as f:
                f.write(f"\n# Sage CLI Autocomplete\n{completion_line}\n")
            click.echo(
                f"Successfully added to {rc_file}. Please restart your shell or run: source {rc_file}"
            )
        except Exception as e:
            click.echo(f"Error updating {rc_file}: {e}")
    else:
        click.echo("Skipped. You can manually add this line to your shell profile:")
        click.echo(f"  {completion_line}")


@cli.command(name="logs")
@click.argument("task_or_project", required=False)
@click.option("--server", help="Sage Server URL")
@click.option("--store", help="Sage Store URL")
@click.option("--follow", "-f", is_flag=True, help="Follow log output")
def logs(task_or_project, server, store, follow):
    """View task logs."""
    state_path = Path(".sage/state")
    project_name = None
    task_id = None

    # Discovery
    if not server:
        server = discover_server()
        if not server:
            click.echo("Error: Could not discover Sage Server.")
            return

    if task_or_project:
        # Check if it looks like a full UUID
        if len(task_or_project) >= 32:
            task_id = task_or_project
        else:
            # Try to resolve as prefix of a task ID
            try:
                r_list = requests.get(f"{server}/tasks", params={"limit": 200})
                if r_list.status_code == 200:
                    tasks = r_list.json().get("data", [])
                    # Match task prefix (but not by project name here, just ID)
                    match = _find_by_prefix(tasks, task_or_project, id_field="task_id")
                    if match:
                        task_id = match["task_id"]
                    else:
                        # Assume it's a project name
                        project_name = task_or_project
            except:
                # Fallback to project name
                project_name = task_or_project

    if not task_id and not project_name and state_path.exists():
        with open(state_path, "r") as f:
            state = json.load(f)
            project_name = state.get("project_name")
            task_id = state.get("last_task_id")

    if not task_id and not project_name:
        click.echo("Error: Please provide a task ID or project name.")
        return

    if not store:
        store = discover_store()
        if not store:
            click.echo("Error: Could not discover Sage Store.")
            return

    # If we ONLY have project_name, get latest task_id from server
    if not task_id and project_name:
        try:
            r = requests.get(f"{server}/tasks/status?project_name={project_name}")
            if r.status_code == 200:
                task_id = r.json()["data"]["task_id"]
                if not task_or_project:  # only print if we auto-picked
                    click.echo(f"Watching latest task for {project_name}: {task_id}")
            else:
                click.echo(f"Error: No tasks found for project {project_name}")
                return
        except Exception as e:
            click.echo(f"Failed to fetch task info: {e}")
            return

    # If following, check if task is already in a terminal state
    task_status = None
    if follow:
        try:
            sr = requests.get(f"{server}/tasks/status?task_id={task_id}", timeout=5)
            if sr.status_code == 200:
                task_status = sr.json().get("data", {}).get("status")
                if task_status in ("COMPLETED", "FAILED", "CANCELLED"):
                    follow = False  # Just fetch logs once, don't follow
        except Exception:
            pass

    # Stream logs from store
    click.echo(f"Streaming logs for {task_id}...")
    offset = 0
    try:
        while True:
            r = requests.get(
                f"{store}/logs/{task_id}", headers={"Range": f"bytes={offset}-"}
            )
            if r.status_code in (200, 206):
                data = r.text
                if data:
                    click.echo(data, nl=False)
                    offset += len(data.encode("utf-8"))
            elif r.status_code == 404:
                # If we are following, wait for it to appear
                if not follow:
                    click.echo("No logs found for this task yet.")
                    return
            else:
                if not follow:
                    click.echo(f"Error fetching logs: {r.status_code}")
                    return

            if not follow:
                break

            # Check task status to see if we should stop following
            try:
                sr = requests.get(f"{server}/tasks/status?task_id={task_id}", timeout=5)
                if sr.status_code == 200:
                    status = sr.json().get("data", {}).get("status")
                    if status in ("COMPLETED", "FAILED", "CANCELLED"):
                        # Do one last check for logs
                        r = requests.get(
                            f"{store}/logs/{task_id}",
                            headers={"Range": f"bytes={offset}-"},
                        )
                        if r.status_code in (200, 206) and r.text:
                            click.echo(r.text, nl=False)
                        click.echo(f"\nTask {status}")
                        break
            except Exception:
                pass

            time.sleep(1)
        # If we exited because task was already terminal, print status
        if task_status in ("COMPLETED", "FAILED", "CANCELLED"):
            click.echo(f"\nTask {task_status}")
    except KeyboardInterrupt:
        click.echo("\nStopped watching logs.")


@cli.command(name="list")
@click.option("--project", help="Filter by project name")
@click.option("--limit", default=10, help="Number of tasks to show")
@click.option(
    "--status",
    "status_filter",
    help="Filter by status (CREATED, STARTED, COMPLETED, FAILED, etc.)",
)
@click.option("--json", "as_json", is_flag=True, help="Output as JSON")
@click.option("--server", help="Sage Server URL")
def task_list(project, limit, status_filter, as_json, server):
    """List recent tasks across the network."""
    if not server:
        server = discover_server()
        if not server:
            click.echo("Error: Could not discover Sage Server.")
            return

    try:
        params = {"limit": limit}
        if project:
            params["project_name"] = project

        r = requests.get(f"{server}/tasks", params=params)
        if r.status_code == 200:
            data = r.json().get("data", [])

            # Apply status filter client-side
            if status_filter:
                data = [
                    t
                    for t in data
                    if t.get("status", "").upper() == status_filter.upper()
                ]

            if as_json:
                click.echo(ui.format_json(data))
                return

            if not data:
                ui.info("No tasks found.")
                return

            # When filtering by a specific status, show a flat list
            if status_filter:
                title = f"Tasks [status={status_filter.upper()}]"
                ui.print_task_table(data[:limit], title=title)
            else:
                ui.print_task_table_split(
                    data, recent_title=f"Recent Tasks (limit: {limit})", limit=limit
                )
        else:
            ui.error(f"Error fetching tasks: {r.status_code}")
    except requests.RequestException as e:
        ui.error(f"Failed to connect to server: {e}")
    except Exception as e:
        ui.error(f"Error rendering tasks: {e}")


@cli.group()
def secret():
    """Manage project secrets."""
    pass


@secret.command(name="set")
@click.argument("key")
@click.argument("value")
def secret_set(key, value):
    """Set a secret for the current project."""
    if not Path("MANIFEST.json").exists():
        click.echo("Error: Not in a Sage project directory.")
        return
    with open("MANIFEST.json", "r") as f:
        manifest = json.load(f)
    project_name = manifest.get("name")

    server = discover_server()
    if not server:
        click.echo("Error: Could not discover Sage Server.")
        return

    try:
        r = requests.post(
            f"{server}/secrets/set",
            json={"project_name": project_name, "key": key, "value": value},
        )
        r.raise_for_status()
        click.echo(f"[OK] Secret '{key}' set for project '{project_name}'")
    except Exception as e:
        click.echo(f"[ERROR] Failed to set secret: {e}")


@secret.command(name="ls")
def secret_ls():
    """List secrets for the current project."""
    if not Path("MANIFEST.json").exists():
        click.echo("Error: Not in a Sage project directory.")
        return
    with open("MANIFEST.json", "r") as f:
        manifest = json.load(f)
    project_name = manifest.get("name")

    server = discover_server()
    if not server:
        click.echo("Error: Could not discover Sage Server.")
        return

    try:
        r = requests.get(f"{server}/secrets/{project_name}")
        r.raise_for_status()
        secrets = r.json().get("secrets", {})
        if not secrets:
            click.echo(f"No secrets found for project '{project_name}'.")
        else:
            click.echo(f"Secrets for project '{project_name}':")
            for k in secrets.keys():
                click.echo(f"  - {k}")
    except Exception as e:
        click.echo(f"[ERROR] Failed to list secrets: {e}")


@secret.command(name="rm")
@click.argument("key")
def secret_rm(key):
    """Remove a secret from the current project."""
    if not Path("MANIFEST.json").exists():
        click.echo("Error: Not in a Sage project directory.")
        return
    with open("MANIFEST.json", "r") as f:
        manifest = json.load(f)
    project_name = manifest.get("name")

    server = discover_server()
    if not server:
        click.echo("Error: Could not discover Sage Server.")
        return

    try:
        r = requests.delete(f"{server}/secrets/{project_name}/{key}")
        r.raise_for_status()
        click.echo(f"[OK] Secret '{key}' removed from project '{project_name}'")
    except Exception as e:
        click.echo(f"[ERROR] Failed to remove secret: {e}")


# ============================================================================
# Sage Doctor - Diagnostics & Health
# ============================================================================


class Doctor:
    """Manages system diagnostics and remediation."""

    def __init__(self):
        self.checks = []
        self.prescriptions = []
        self.context = {}  # Shared state between checks

    def add_check(self, name, func, category="Local"):
        self.checks.append({"name": name, "func": func, "category": category})

    def run_all(self):
        click.echo(ui.cyan("\n" + "╔" + "═" * 78 + "╗"))
        click.echo(ui.cyan("║" + " Sage Doctor - Diagnostics Report ".center(78) + "║"))
        click.echo(ui.cyan("╚" + "═" * 78 + "╝"))

        current_cat = None
        for check in self.checks:
            if check["category"] != current_cat:
                current_cat = check["category"]
                click.echo(f"\n{ui.bold(ui.cyan(current_cat))} Checks:")
                click.echo("-" * 80)

            # Run check with context
            try:
                passed, message, prescription = check["func"](self.context)
            except Exception as e:
                passed, message, prescription = (
                    False,
                    f"Check crashed: {e}",
                    "Report this bug",
                )

            # Store result in context using name as key (slugified)
            ctx_key = (
                check["name"]
                .lower()
                .replace(" ", "_")
                .replace("(", "")
                .replace(")", "")
                .replace("/", "_")
            )
            self.context[ctx_key] = passed

            status_icon = ui.green("✓") if passed else ui.red("✗")
            if not passed and not prescription:  # Warning case
                status_icon = ui.yellow("!")

            status_text = ui.green("PASS") if passed else ui.red("FAIL")
            if not passed and not prescription:
                status_text = ui.yellow("WARN")

            click.echo(
                f"  {status_icon} {check['name']:<25} | {status_text:<5} | {message}"
            )

            if prescription:
                self.prescriptions.append(
                    {"check": check["name"], "info": prescription}
                )

        if self.prescriptions:
            click.echo(ui.yellow("\nPrescriptions & Recommendations:"))
            click.echo("=" * 80)
            for i, p in enumerate(self.prescriptions, 1):
                text = p["info"]["text"] if isinstance(p["info"], dict) else p["info"]
                click.echo(f"  {i}. {ui.bold(p['check'])}: {text}")

            # Interactive Remediation
            self.run_remediation()
        else:
            click.echo(
                ui.green(
                    "\nYour Sage environment is healthy. No prescriptions needed.\n"
                )
            )

    def run_remediation(self):
        to_fix = [
            p
            for p in self.prescriptions
            if isinstance(p["info"], dict) and "fix" in p["info"]
        ]
        if not to_fix:
            return

        click.echo(f"\n{ui.bold('Interactive Fixes Available:')}")
        for p in to_fix:
            if click.confirm(
                f"  Apply fix for {ui.bold(p['check'])}? ({p['info']['text']})",
                default=True,
            ):
                success, msg = p["info"]["fix"]()
                if success:
                    click.echo(ui.green(f"    [OK] Fixed: {msg}"))
                else:
                    click.echo(ui.red(f"    [ERROR] Failed: {msg}"))
        click.echo()


def check_python_version(ctx):
    ver = sys.version_info
    if ver.major >= 3 and ver.minor >= 7:
        return True, f"Python {ver.major}.{ver.minor}.{ver.micro}", None
    return False, f"Python {ver.major}.{ver.minor} is too old", "Upgrade to Python 3.7+"


def fix_container_runtime(runtime):
    def fix():
        try:
            if sys.platform == "darwin":
                cmd = ["open", "-a", "Docker" if runtime == "docker" else "Podman"]
            else:
                cmd = ["systemctl", "start", runtime]

            res = subprocess.run(cmd, capture_output=True)
            if res.returncode == 0:
                return True, f"Started {runtime}"
            return False, f"Could not start {runtime}: {res.stderr.decode()}"
        except Exception as e:
            return False, str(e)

    return fix


def check_container_runtime(ctx):
    # Try podman first, then docker
    for cmd in ["podman", "docker"]:
        try:
            res = subprocess.run([cmd, "--version"], capture_output=True, text=True)
            if res.returncode == 0:
                # Check if it's actually running/accessible
                info = subprocess.run([cmd, "info"], capture_output=True)
                if info.returncode == 0:
                    return True, f"{cmd.capitalize()} is operational", None
                else:
                    return (
                        False,
                        f"{cmd.capitalize()} is installed but not running",
                        {
                            "text": f"Start the {cmd} service",
                            "fix": fix_container_runtime(cmd),
                        },
                    )
        except FileNotFoundError:
            continue
    return False, "No container runtime found", "Install Podman or Docker"


def fix_project_dir():
    try:
        Path(".sage").mkdir(exist_ok=True)
        return True, "Created .sage directory"
    except Exception as e:
        return False, str(e)


def check_project_dir(ctx):
    if not Path("MANIFEST.json").exists():
        return True, "Not a project (Skipped)", None

    if Path(".sage").exists():
        return True, ".sage/ directory exists", None

    return (
        False,
        ".sage/ directory missing",
        {"text": "Create .sage directory", "fix": fix_project_dir},
    )


def check_server_discovery(ctx):
    # Dependency: if podman/docker is down, server likely down too
    if not ctx.get("container_runtime", True):
        return False, "Skipped (Container runtime is down)", None

    try:
        start_time = time.time()
        server_url = discover_server()
        latency = (time.time() - start_time) * 1000

        if server_url:
            try:
                r = requests.get(f"{server_url}/hosts", timeout=2)
                if r.status_code == 200:
                    return True, f"Found at {server_url} ({latency:.1f}ms)", None
            except:
                return (
                    False,
                    f"Found at {server_url} but unreachable",
                    "Check firewall or server status",
                )
        return False, "Not found via mDNS", "Ensure Sage Server is running"
    except Exception as e:
        return False, f"Discovery error: {str(e)}", "Check network configuration"


def check_store_discovery(ctx):
    try:
        start_time = time.time()
        store_url = discover_store()
        latency = (time.time() - start_time) * 1000

        if store_url:
            try:
                # Store health endpoint
                requests.get(f"{store_url}/health", timeout=2)
                return True, f"Found at {store_url} ({latency:.1f}ms)", None
            except:
                return (
                    False,
                    f"Found at {store_url} but unreachable",
                    "Check firewall or store status",
                )
        return False, "Not found via mDNS", "Ensure Sage Store is running"
    except Exception as e:
        return False, f"Discovery error: {str(e)}", "Check network configuration"


def check_pyz_support(ctx):
    try:
        import shiv

        return True, f"Shiv {shiv.__version__} is installed", None
    except ImportError:
        return (
            False,
            "Shiv not found (required for .pyz builds)",
            {
                "text": "Install shiv",
                "fix": lambda: (
                    subprocess.run(
                        [sys.executable, "-m", "pip", "install", "shiv"],
                        capture_output=True,
                    ).returncode
                    == 0,
                    "Installed shiv",
                ),
            },
        )


def check_psutil_support(ctx):
    try:
        import psutil

        return True, f"psutil {psutil.__version__} is installed", None
    except ImportError:
        return (
            False,
            "psutil not found (required for resource monitoring)",
            {
                "text": "Install psutil",
                "fix": lambda: (
                    subprocess.run(
                        [sys.executable, "-m", "pip", "install", "psutil"],
                        capture_output=True,
                    ).returncode
                    == 0,
                    "Installed psutil",
                ),
            },
        )


def check_gputil_support(ctx):
    try:
        import GPUtil

        return True, f"GPUtil {GPUtil.__version__} is installed", None
    except ImportError:
        return (
            False,
            "GPUtil not found (required for NVIDIA GPU monitoring)",
            {
                "text": "Install GPUtil",
                "fix": lambda: (
                    subprocess.run(
                        [sys.executable, "-m", "pip", "install", "gputil"],
                        capture_output=True,
                    ).returncode
                    == 0,
                    "Installed gputil",
                ),
            },
        )


def check_network_latency(ctx):
    server = discover_server()
    store = discover_store()

    results = []
    if server:
        try:
            start = time.time()
            requests.get(server, timeout=2)
            results.append(f"Server: {(time.time()-start)*1000:.1f}ms")
        except:
            results.append("Server: UNREACHABLE")

    if store:
        try:
            start = time.time()
            requests.get(store, timeout=2)
            results.append(f"Store: {(time.time()-start)*1000:.1f}ms")
        except:
            results.append("Store: UNREACHABLE")

    if not results:
        return False, "No components discovered", None

    msg = " | ".join(results)
    return True, msg, None


def check_gpu_drivers(ctx):
    gpu_found = False
    details = []

    # Check NVIDIA
    try:
        res = subprocess.run(["nvidia-smi"], capture_output=True)
        if res.returncode == 0:
            gpu_found = True
            details.append("NVIDIA (OK)")
    except:
        pass

    # Check Intel
    try:
        res = subprocess.run(["xpu-smi", "-v"], capture_output=True)
        if res.returncode == 0:
            gpu_found = True
            details.append("Intel Arc (OK)")
    except:
        pass

    # Check AMD
    try:
        res = subprocess.run(["rocm-smi"], capture_output=True)
        if res.returncode == 0:
            gpu_found = True
            details.append("AMD ROCm (OK)")
    except:
        pass

    if not gpu_found:
        if sys.platform == "darwin":
            # On Mac, Metal is always there
            return True, "Apple Metal (Integrated)", None
        return (
            False,
            "No dedicated GPU drivers detected",
            "Install NVIDIA/AMD/Intel drivers for acceleration",
        )

    return True, f"Found: {', '.join(details)}", None


def check_macos_virtualization(ctx):
    if sys.platform != "darwin":
        return True, "N/A", None

    utm_app = Path("/Applications/UTM.app")
    utm_cli = shutil.which("utmctl")

    if utm_app.exists() or utm_cli:
        return True, "UTM is installed", None

    return (
        False,
        "UTM not found",
        {
            "text": "Download and install UTM (https://getutm.app/)",
            "fix": None,  # Cannot auto-install GUI app easily
        },
    )


def fix_directory_permissions(path):
    def fix():
        try:
            # Try to fix permissions (755)
            os.chmod(path, 0o755)
            return True, f"Permissions for {path} set to 755"
        except Exception as e:
            return False, str(e)

    return fix


def check_directory_permissions(ctx):
    # Check current dir or .sage dir
    paths_to_check = [".", ".sage"]
    for p in paths_to_check:
        path = Path(p)
        if path.exists():
            # Check if writable
            if not os.access(path, os.W_OK):
                return (
                    False,
                    f"Directory {p} is not writable",
                    {
                        "text": f"Fix permissions for {p}",
                        "fix": fix_directory_permissions(path),
                    },
                )
    return True, "Project directories are writable", None


def check_cluster_health(ctx):
    # Dependency: if server discovery failed, skip cluster health
    if not ctx.get("sage_server_mdns", False):
        return False, "Skipped (Server discovery failed)", None

    server_url = discover_server()
    if not server_url:
        return False, "Skipped (Server not found)", None

    try:
        r = requests.get(f"{server_url}/health", timeout=5)
        if r.status_code == 200:
            data = r.json()
            nodes = data.get("active_nodes", 0)
            db = "Connected" if data.get("db_connected") else "Disconnected"
            tasks = data.get("tasks", {})

            msg = f"Nodes: {nodes} active, DB: {db}, Tasks: {tasks.get('running', 0)} running"

            if not data.get("db_connected"):
                return False, msg, "Check Sage Server database configuration"
            return True, msg, None
        else:
            return False, f"Server returned {r.status_code}", "Check Sage Server logs"
    except Exception as e:
        return False, f"Request failed: {str(e)}", "Check Sage Server connectivity"


def check_sidecar_support(ctx):
    """Check if Sage Sidecar is available for task execution."""
    try:
        import sage_sidecar

        return (
            True,
            f"Sage Sidecar {getattr(sage_sidecar, '__version__', '0.1.0')} is available",
            None,
        )
    except ImportError:
        return (
            False,
            "sage_sidecar module not found",
            "Install sage_sidecar package to enable inter-task communication",
        )


def check_p2p_discovery(ctx):
    """Check if P2P peers are discoverable on the local network."""
    # Dependency: if server discovery failed, skip
    if not ctx.get("sage_server_mdns", False):
        return False, "Skipped (Server discovery failed)", None

    try:
        url = discover_p2p(timeout=2)
        if url:
            return True, f"Found P2P peer at {url}", None
        return (
            False,
            "No P2P peers discovered",
            "Ensure other agents are running with P2P enabled for optimized distribution",
        )
    except Exception as e:
        return False, f"Discovery failed: {e}", None


@cli.command(name="doctor")
def doctor_cmd():
    """Run diagnostics on your Sage environment."""
    doc = Doctor()

    # Register Local Checks
    doc.add_check("Python Version", check_python_version, "Environment")
    doc.add_check("Container Runtime", check_container_runtime, "Environment")
    doc.add_check("Project Structure", check_project_dir, "Environment")
    doc.add_check("File Permissions", check_directory_permissions, "Environment")
    doc.add_check("Shiv/Zipapp Support", check_pyz_support, "Environment")
    doc.add_check("Sage Sidecar Support", check_sidecar_support, "Environment")
    doc.add_check("Psutil Support", check_psutil_support, "Environment")
    doc.add_check("GPUtil Support", check_gputil_support, "Environment")

    # Register Network Checks
    doc.add_check("Sage Server (mDNS)", check_server_discovery, "Network")
    doc.add_check("Sage Store (mDNS)", check_store_discovery, "Network")
    doc.add_check("P2P Discovery (mDNS)", check_p2p_discovery, "Network")
    doc.add_check("Network Latency", check_network_latency, "Network")

    # Register Hardware/Platform Checks
    doc.add_check("GPU Drivers", check_gpu_drivers, "Hardware")
    if sys.platform == "darwin":
        doc.add_check("macOS Virtualization", check_macos_virtualization, "Hardware")

    # Register Cluster Checks
    doc.add_check("Cluster Health", check_cluster_health, "Cluster")

    # Run
    doc.run_all()


@cli.command(name="watch")
@click.option("--server", help="Sage Server URL")
@click.option("--interval", default=2, help="Refresh interval in seconds")
def task_watch(server, interval):
    """Watch task status in real-time (live updates)."""
    state_path = Path(".sage/state")
    if not state_path.exists():
        ui.error("No project state found. Run from a Sage project directory.")
        return

    with open(state_path, "r") as f:
        state = json.load(f)

    task_id = state.get("last_task_id")

    if not task_id:
        ui.error("No task ID found in project state.")
        return

    if not server:
        server = discover_server()
        if not server:
            ui.error("Could not discover Sage Server.")
            return

    ui.info(f"Watching task {task_id[:8]}... (Ctrl+C to stop)")
    click.echo()

    last_status = None
    last_progress = None

    try:
        while True:
            try:
                r = requests.get(
                    f"{server}/tasks/status", params={"task_id": task_id}, timeout=5
                )
                if r.status_code == 200:
                    task = r.json().get("data", {})
                    status = task.get("status", "UNKNOWN")
                    progress = task.get("progress")
                    progress_msg = task.get("progress_message", "")

                    # Only print on change
                    if status != last_status or progress != last_progress:
                        timestamp = time.strftime("%H:%M:%S")
                        status_str = ui.style_status(status)

                        if progress is not None:
                            click.echo(
                                f"[{timestamp}] {status_str} - {progress}% {progress_msg}"
                            )
                        else:
                            click.echo(f"[{timestamp}] {status_str}")

                        last_status = status
                        last_progress = progress

                    # Exit on terminal states
                    if status in ("COMPLETED", "FAILED", "CANCELLED"):
                        click.echo()
                        if status == "COMPLETED":
                            ui.success("Task completed successfully!")
                        elif status == "FAILED":
                            ui.error(
                                f"Task failed with exit code: {task.get('exit_code')}"
                            )
                        else:
                            ui.warning("Task was cancelled.")
                        return

            except requests.RequestException:
                pass

            time.sleep(interval)

    except KeyboardInterrupt:
        click.echo("\nStopped watching.")


@cli.command(name="cluster")
@click.option("--server", help="Sage Server URL")
def cluster_status(server):
    """Show comprehensive cluster status overview."""
    if not server:
        server = discover_server()
        if not server:
            ui.error("Could not discover Sage Server.")
            return

    store = discover_store()

    # Fetch all data in parallel-ish
    health = {}
    nodes = []
    tasks = []
    store_health = {}

    try:
        r = requests.get(f"{server}/health", timeout=5)
        if r.status_code == 200:
            health = r.json()
    except Exception:
        ui.error(f"Cannot reach server at {server}")
        return

    try:
        r = requests.get(f"{server}/hosts", timeout=5)
        nodes = r.json().get("data", []) if r.status_code == 200 else []
    except Exception:
        pass

    node_map = ui.build_node_map(nodes)

    try:
        r = requests.get(f"{server}/tasks", params={"limit": 50}, timeout=5)
        tasks = r.json().get("data", []) if r.status_code == 200 else []
    except Exception:
        pass

    if store:
        try:
            r = requests.get(f"{store}/health", timeout=5)
            if r.status_code == 200:
                store_health = r.json()
        except Exception:
            pass

    # ── Header ──
    ui.header("Sage Cluster")

    # ── Services ──
    server_ok = health.get("status") == "ok"
    db_ok = health.get("db_connected", False)
    store_ok = store_health.get("status") == "ok"

    click.echo(
        f"  Server    {click.style('HEALTHY', fg='green', bold=True) if server_ok else click.style('DOWN', fg='red', bold=True)}  {server}"
    )
    click.echo(
        f"  Database  {click.style('CONNECTED', fg='green') if db_ok else click.style('DISCONNECTED', fg='red')}"
    )
    click.echo(
        f"  Store     {click.style('HEALTHY', fg='green') if store_ok else click.style('UNREACHABLE', fg='red')}  {store or 'not discovered'}"
    )
    click.echo()

    # ── Cluster Resources ──
    active_nodes = [n for n in nodes if n.get("is_active")]
    total_cpu = sum(n.get("cpu_cores", 0) for n in active_nodes)
    total_ram = sum(n.get("ram_gb", 0) for n in active_nodes)
    total_vram = sum(n.get("vram_gb", 0) for n in active_nodes if n.get("vram_gb"))
    gpu_nodes = [n for n in active_nodes if n.get("gpu_manufacturer")]

    click.echo(
        f"  Nodes     {click.style(str(len(active_nodes)), bold=True)}/{len(nodes)} active"
    )
    click.echo(f"  CPU       {click.style(str(total_cpu), bold=True)} cores")
    click.echo(f"  RAM       {click.style(f'{total_ram:.0f}G', bold=True)}")
    if total_vram:
        click.echo(
            f"  VRAM      {click.style(f'{total_vram:.0f}G', bold=True)} across {len(gpu_nodes)} GPU node(s)"
        )
    click.echo()

    # ── Task Summary ──
    task_stats = health.get("tasks", {})
    running = task_stats.get("running", 0)
    pending = task_stats.get("pending", 0)
    completed = task_stats.get("completed", 0)
    failed = task_stats.get("failed", 0)

    click.echo(f"  Running   {click.style(str(running), fg='yellow', bold=True)}")
    click.echo(f"  Pending   {click.style(str(pending), fg='cyan', bold=True)}")
    click.echo(f"  Completed {click.style(str(completed), fg='green')}")
    click.echo(f"  Failed    {click.style(str(failed), fg='red')}")
    click.echo()

    # ── Nodes ──
    click.echo(click.style("  Nodes", bold=True))
    click.echo(
        f"  {'Hostname':<16} {'Status':<10} {'Tasks':<6} {'CPU':<8} {'RAM':<8} {'VRAM':<10} {'Version':<10}"
    )
    click.echo(f"  {'-' * 68}")

    for n in nodes:
        hostname = n.get("hostname", "?")[:14]
        is_active = n.get("is_active", False)
        status_str = (
            click.style("UP", fg="green")
            if is_active
            else click.style("DOWN", fg="red")
        )

        # Count tasks on this node
        node_tasks = sum(
            1
            for t in tasks
            if t.get("assigned_node_id") == n.get("worker_id")
            and t.get("status") in ("STARTED", "RUNNING")
        )

        cpu = f"{n.get('cpu_cores', 0)}C"
        ram = f"{n.get('ram_gb', 0):.0f}G"
        vram = f"{n.get('vram_gb', 0):.0f}G" if n.get("vram_gb") else "-"
        ver = n.get("sagent_version", "?")[:8]

        click.echo(
            f"  {hostname:<16} {status_str:<18} {node_tasks:<6} {cpu:<8} {ram:<8} {vram:<10} {ver:<10}"
        )

    click.echo()

    # ── Deployments ──
    deployments = [t for t in tasks if t.get("type") == "DEPLOYMENT"]
    if deployments:
        click.echo(click.style("  Deployments", bold=True))
        click.echo(f"  {'Name':<20} {'Status':<12} {'Node':<14} {'Uptime':<12}")
        click.echo(f"  {'-' * 58}")
        for d in deployments:
            dname = d.get("job_name", "?")[:18]
            dstatus = d.get("status", "?")
            dstatus_styled = (
                click.style(dstatus, fg="green")
                if dstatus in ("STARTED", "RUNNING")
                else click.style(dstatus, fg="red")
            )
            dnode = ui.resolve_node_name(d.get("assigned_node_id"), node_map)
            duptime = (
                ui.format_duration(d.get("started_at")) if d.get("started_at") else "-"
            )
            click.echo(f"  {dname:<20} {dstatus_styled:<21} {dnode:<14} {duptime:<12}")
        click.echo()

    # ── Active Tasks ──
    active = [
        t
        for t in tasks
        if t.get("status") in ("STARTED", "RUNNING") and t.get("type") != "DEPLOYMENT"
    ]
    if active:
        click.echo(click.style("  Active Tasks", bold=True))
        click.echo(
            f"  {'ID':<10} {'Project':<20} {'Job':<20} {'Node':<14} {'Elapsed':<10}"
        )
        click.echo(f"  {'-' * 74}")
        for t in active[:10]:
            tid = t.get("task_id", "")[:8]
            proj = t.get("project_name", "?")[:18]
            job = t.get("job_name", "?")[:18]
            tnode = ui.resolve_node_name(t.get("assigned_node_id"), node_map)
            elapsed = (
                ui.format_duration(t.get("started_at")) if t.get("started_at") else "-"
            )
            click.echo(
                f"  {ui.dim(tid):<18} {proj:<20} {job:<20} {tnode:<14} {elapsed:<10}"
            )
        if len(active) > 10:
            click.echo(f"  ... and {len(active) - 10} more")
        click.echo()

    # ── Recent Failures ──
    failures = [t for t in tasks if t.get("status") == "FAILED"][:5]
    if failures:
        click.echo(click.style("  Recent Failures", bold=True))
        for f in failures:
            fid = f.get("task_id", "")[:8]
            fjob = f.get("job_name", "?")[:20]
            freason = (f.get("failure_reason") or "")[:50]
            click.echo(f"  {ui.dim(fid)}  {fjob:<20}  {click.style(freason, fg='red')}")
        click.echo()


@cli.group()
def schedule():
    """Manage scheduled/recurring tasks."""
    pass


@schedule.command(name="create")
@click.argument("name")
@click.option("--every", "interval", help="Simple interval (e.g. 5m, 1h, 24h, 7d)")
@click.option(
    "--cron", "cron_expr", help="Standard cron expression (e.g. '*/5 * * * *')"
)
@click.option("--project", help="Project name")
@click.option("--job-name", help="Job name for the template")
@click.option("--package", help="Package location URL")
@click.option(
    "--max-runs", type=int, help="Maximum number of runs (default: unlimited)"
)
@click.option("--server", help="Sage Server URL")
def schedule_create(
    name, interval, cron_expr, project, job_name, package, max_runs, server
):
    """Create a new schedule."""
    if not interval and not cron_expr:
        raise click.ClickException("Provide either --every or --cron")

    expression = f"every {interval}" if interval else cron_expr

    if not server:
        server = discover_server()
        if not server:
            ui.error("Could not discover Sage Server.")
            return

    # Build job template
    template = {}
    if job_name:
        template["job_name"] = job_name
    if project:
        template["project_name"] = project
    if package:
        template["package_location"] = package

    # If no job_name provided, try to use the project name or schedule name
    if not template.get("job_name"):
        template["job_name"] = name

    payload = {
        "name": name,
        "cron_expression": expression,
        "job_template": template,
    }
    if project:
        payload["project_name"] = project
    if max_runs is not None:
        payload["max_runs"] = max_runs

    try:
        r = requests.post(f"{server}/schedules", json=payload)
        if r.status_code == 201:
            data = r.json()
            ui.success(f"Schedule created: {data.get('schedule_id', '')[:8]}")
        else:
            ui.error(f"Failed to create schedule: {r.text}")
    except Exception as e:
        ui.error(f"Error: {e}")


@schedule.command(name="list")
@click.option("--project", help="Filter by project name")
@click.option("--active", is_flag=True, help="Show only active schedules")
@click.option("--json", "as_json", is_flag=True, help="Output as JSON")
@click.option("--server", help="Sage Server URL")
def schedule_list(project, active, as_json, server):
    """List all schedules."""
    if not server:
        server = discover_server()
        if not server:
            ui.error("Could not discover Sage Server.")
            return

    try:
        params = {}
        if project:
            params["project_name"] = project
        if active:
            params["active_only"] = "true"

        r = requests.get(f"{server}/schedules", params=params)
        if r.status_code == 200:
            data = r.json().get("data", [])
            if as_json:
                click.echo(ui.format_json(data))
            else:
                ui.print_schedule_table(data)
        else:
            ui.error(f"Error: {r.status_code}")
    except Exception as e:
        ui.error(f"Error: {e}")


@schedule.command(name="show")
@click.argument("schedule_id")
@click.option("--json", "as_json", is_flag=True, help="Output as JSON")
@click.option("--server", help="Sage Server URL")
def schedule_show(schedule_id, as_json, server):
    """Show details of a specific schedule."""
    if not server:
        server = discover_server()
        if not server:
            ui.error("Could not discover Sage Server.")
            return

    try:
        # Try prefix match
        if len(schedule_id) < 32:
            r_list = requests.get(f"{server}/schedules")
            if r_list.status_code == 200:
                schedules = r_list.json().get("data", [])
                match = _find_by_prefix(
                    schedules, schedule_id, id_field="schedule_id", name_field="name"
                )
                if match:
                    schedule_id = match["schedule_id"]

        r = requests.get(f"{server}/schedules/{schedule_id}")
        if r.status_code == 200:
            data = r.json().get("data", {})
            if as_json:
                click.echo(ui.format_json(data))
            else:
                ui.print_schedule_detail(data)
        elif r.status_code == 404:
            ui.error(f"Schedule {schedule_id} not found.")
        else:
            ui.error(f"Error: {r.status_code}")
    except Exception as e:
        ui.error(f"Error: {e}")


@schedule.command(name="pause")
@click.argument("schedule_id")
@click.option("--server", help="Sage Server URL")
def schedule_pause(schedule_id, server):
    """Pause (deactivate) a schedule."""
    if not server:
        server = discover_server()
        if not server:
            ui.error("Could not discover Sage Server.")
            return

    try:
        if len(schedule_id) < 32:
            r_list = requests.get(f"{server}/schedules")
            if r_list.status_code == 200:
                schedules = r_list.json().get("data", [])
                match = _find_by_prefix(
                    schedules, schedule_id, id_field="schedule_id", name_field="name"
                )
                if match:
                    schedule_id = match["schedule_id"]

        r = requests.put(f"{server}/schedules/{schedule_id}", json={"is_active": False})
        if r.status_code == 200:
            ui.success(f"Schedule {schedule_id[:8]} paused.")
        elif r.status_code == 404:
            ui.error(f"Schedule {schedule_id} not found.")
        else:
            ui.error(f"Error: {r.text}")
    except Exception as e:
        ui.error(f"Error: {e}")


@schedule.command(name="resume")
@click.argument("schedule_id")
@click.option("--server", help="Sage Server URL")
def schedule_resume(schedule_id, server):
    """Resume (reactivate) a schedule."""
    if not server:
        server = discover_server()
        if not server:
            ui.error("Could not discover Sage Server.")
            return

    try:
        if len(schedule_id) < 32:
            r_list = requests.get(f"{server}/schedules")
            if r_list.status_code == 200:
                schedules = r_list.json().get("data", [])
                match = _find_by_prefix(
                    schedules, schedule_id, id_field="schedule_id", name_field="name"
                )
                if match:
                    schedule_id = match["schedule_id"]

        r = requests.put(f"{server}/schedules/{schedule_id}", json={"is_active": True})
        if r.status_code == 200:
            ui.success(f"Schedule {schedule_id[:8]} resumed.")
        elif r.status_code == 404:
            ui.error(f"Schedule {schedule_id} not found.")
        else:
            ui.error(f"Error: {r.text}")
    except Exception as e:
        ui.error(f"Error: {e}")


@schedule.command(name="delete")
@click.argument("schedule_id")
@click.option("--server", help="Sage Server URL")
@click.option("--yes", "-y", is_flag=True, help="Skip confirmation")
def schedule_delete(schedule_id, server, yes):
    """Delete a schedule."""
    if not server:
        server = discover_server()
        if not server:
            ui.error("Could not discover Sage Server.")
            return

    try:
        if len(schedule_id) < 32:
            r_list = requests.get(f"{server}/schedules")
            if r_list.status_code == 200:
                schedules = r_list.json().get("data", [])
                match = _find_by_prefix(
                    schedules, schedule_id, id_field="schedule_id", name_field="name"
                )
                if match:
                    schedule_id = match["schedule_id"]

        if not yes:
            if not click.confirm(f"Delete schedule {schedule_id[:8]}?"):
                click.echo("Aborted.")
                return

        r = requests.delete(f"{server}/schedules/{schedule_id}")
        if r.status_code == 200:
            ui.success(f"Schedule {schedule_id[:8]} deleted.")
        elif r.status_code == 404:
            ui.error(f"Schedule {schedule_id} not found.")
        else:
            ui.error(f"Error: {r.text}")
    except Exception as e:
        ui.error(f"Error: {e}")


@schedule.command(name="trigger")
@click.argument("schedule_id")
@click.option("--server", help="Sage Server URL")
def schedule_trigger(schedule_id, server):
    """Manually trigger a schedule to run now."""
    if not server:
        server = discover_server()
        if not server:
            ui.error("Could not discover Sage Server.")
            return

    try:
        if len(schedule_id) < 32:
            r_list = requests.get(f"{server}/schedules")
            if r_list.status_code == 200:
                schedules = r_list.json().get("data", [])
                match = _find_by_prefix(
                    schedules, schedule_id, id_field="schedule_id", name_field="name"
                )
                if match:
                    schedule_id = match["schedule_id"]

        r = requests.post(f"{server}/schedules/{schedule_id}/trigger")
        if r.status_code == 200:
            data = r.json()
            task_ids = data.get("task_ids", [])
            ui.success(f"Schedule triggered. Created {len(task_ids)} task(s).")
            for tid in task_ids:
                click.echo(f"  {ui.dim(tid[:8])}")
        elif r.status_code == 404:
            ui.error(f"Schedule {schedule_id} not found.")
        else:
            ui.error(f"Error: {r.text}")
    except Exception as e:
        ui.error(f"Error: {e}")


# Hidden alias: sage cron -> sage schedule (for backwards compat)
cli.add_command(schedule, name="cron")
cli.commands["cron"].hidden = True


# =========================================================================
# Task alias for Job
# =========================================================================


@cli.group()
def task():
    """Manage tasks (alias for 'job')."""
    pass


from sage_cli.commands.job import job_cancel, job_list, job_show  # noqa: E402

task.add_command(job_cancel, name="cancel")
task.add_command(job_list, name="list")
task.add_command(job_show, name="show")


@task.command("restart")
@click.argument("task_id")
@click.option("--server", "-s", default=None, help="Sage Server URL")
def task_restart(task_id, server):
    """Cancel a task and resubmit it with the exact same configuration.

    \b
    The new task inherits all fields from the original: project, package
    location, resources, ports, env, volumes, affinity, etc. A new task ID
    is assigned. If the original task is still active, it is cancelled first.

    \b
    Examples:
        sage task restart 4ef76ba5
        sage task restart abc123def456
    """
    if not server:
        server = discover_server()
        if not server:
            ui.error("Could not discover Sage Server.")
            return

    # Resolve prefix if needed
    if len(task_id) < 32:
        try:
            r_list = requests.get(f"{server}/tasks", params={"limit": 200})
            if r_list.status_code == 200:
                tasks = r_list.json().get("data", [])
                match = _find_by_prefix(
                    tasks, task_id, id_field="task_id", name_field="job_name"
                )
                if match:
                    task_id = match["task_id"]
        except Exception as e:
            ui.error(f"Failed to resolve task ID: {e}")
            return

    # Fetch the original task
    try:
        r = requests.get(f"{server}/tasks/status", params={"task_id": task_id})
        if r.status_code == 404:
            ui.error(f"Task {task_id} not found.")
            return
        if r.status_code != 200:
            ui.error(f"Error fetching task: {r.status_code}")
            return
        original = r.json().get("data", {})
    except Exception as e:
        ui.error(f"Failed to connect to server: {e}")
        return

    job_name = original.get("job_name", "task")
    project_name = original.get("project_name")
    status = original.get("status", "")

    # Cancel if still active
    active_states = {"CREATED", "WAITING", "STARTED", "RUNNING", "SUSPENDED", "RETRY"}
    if status in active_states:
        click.echo(f"Cancelling {task_id[:12]} ({status})...")
        try:
            cr = requests.post(f"{server}/tasks/{task_id}/cancel")
            if cr.status_code != 200:
                ui.error(f"Failed to cancel original task: {cr.text}")
                return
        except Exception as e:
            ui.error(f"Failed to cancel original task: {e}")
            return

    # Helper to parse JSON-encoded fields that may come back as strings
    def _parse_json_field(value):
        if value is None or value == "":
            return None
        if isinstance(value, str):
            try:
                return json.loads(value)
            except Exception:
                return value
        return value

    # Build resubmission payload from original task
    submission = {
        "job_name": job_name,
        "project_name": project_name,
        "package_location": original.get("package_location"),
        "type": original.get("type", "JOB"),
        "required_cpu_cores": original.get("required_cpu_cores", 1),
        "required_ram_gb": original.get("required_ram_gb", 1.0),
        "required_gpu_type": original.get("required_gpu_type"),
        "required_vram_gb": original.get("required_vram_gb"),
        "required_cuda_version": original.get("required_cuda_version"),
        "required_rocm_version": original.get("required_rocm_version"),
        "priority": original.get("priority", 0),
        "affinity": _parse_json_field(original.get("affinity")),
        "artifacts": _parse_json_field(original.get("artifacts")),
        "volumes": _parse_json_field(original.get("volumes")),
        "ports": _parse_json_field(original.get("ports")),
        "env": _parse_json_field(original.get("env")),
        "max_parallel_tasks": original.get("max_parallel_tasks"),
        "timeout_minutes": original.get("timeout_minutes"),
        "execution_mode": original.get("execution_mode", "container"),
        "image": original.get("image"),
        "restart_policy": original.get("restart_policy"),
        "health_check": _parse_json_field(original.get("health_check")),
    }
    # Drop None values to let server defaults apply
    submission = {k: v for k, v in submission.items() if v is not None}

    click.echo(f"Resubmitting {click.style(job_name, bold=True)}...")
    try:
        sr = requests.post(f"{server}/submit", json=submission)
        if sr.status_code != 200:
            ui.error(f"Failed to resubmit task: {sr.text}")
            return
        data = sr.json()
        new_ids = data.get("task_ids", [])
        if new_ids:
            new_id = new_ids[0]
            ui.success(f"Restarted as {new_id}")
            click.echo(f"  Monitor: sage task show {new_id[:12]}")
        else:
            ui.success("Task resubmitted.")
    except Exception as e:
        ui.error(f"Failed to resubmit task: {e}")


@task.command("resources")
@click.argument("project_name")
@click.option("--server", "-s", default=None, help="Sage Server URL")
@click.option("--json", "as_json", is_flag=True, help="Output raw JSON")
def task_resources(project_name, server, as_json):
    """Show resource usage profile and right-sizing suggestions for a project."""
    if not server:
        server = discover_server()
        if not server:
            ui.error("Could not discover Sage Server.")
            return

    try:
        r = requests.get(f"{server}/task/jobs/{project_name}/resource-profile")
        if r.status_code != 200:
            ui.error(f"Error: {r.status_code}")
            return

        profile = r.json().get("data", {})

        if as_json:
            click.echo(ui.format_json(profile))
            return

        runs = profile.get("runs", 0)
        if runs == 0:
            ui.error(f"No completed runs with metrics data for '{project_name}'.")
            return

        ui.header(f"Resource Profile: {project_name}")
        click.echo(
            f"  Based on {click.style(str(runs), bold=True)} recent completed runs\n"
        )

        fields = []
        fields.append(("CPU Peak (avg)", f"{profile.get('cpu_peak_avg', 0):.1f}%"))
        fields.append(("CPU Peak (max)", f"{profile.get('cpu_peak_max', 0):.1f}%"))
        fields.append(("RAM Peak (avg)", f"{profile.get('mem_peak_avg_mb', 0):.0f} MB"))
        fields.append(("RAM Peak (max)", f"{profile.get('mem_peak_max_mb', 0):.0f} MB"))
        fields.append(("RAM Peak (p95)", f"{profile.get('mem_peak_p95_mb', 0):.0f} MB"))

        if profile.get("gpu_mem_peak_avg_mb"):
            fields.append(
                ("GPU VRAM Peak (avg)", f"{profile['gpu_mem_peak_avg_mb']:.0f} MB")
            )
            fields.append(
                ("GPU VRAM Peak (max)", f"{profile['gpu_mem_peak_max_mb']:.0f} MB")
            )

        max_label = max(len(f[0]) for f in fields)
        for label, value in fields:
            click.echo(
                f"  {click.style(label + ':', dim=True):<{max_label + 14}} {value}"
            )

        # Recommendations
        click.echo()
        click.echo(
            f"  {click.style('Recommendations (p95 + 20% headroom):', bold=True)}"
        )
        rec_ram = profile.get("recommended_ram_gb", 0)
        click.echo(f"    RAM:  {click.style(f'{rec_ram}G', fg='cyan', bold=True)}")
        if profile.get("recommended_vram_gb"):
            rec_vram = profile["recommended_vram_gb"]
            click.echo(f"    VRAM: {click.style(f'{rec_vram}G', fg='cyan', bold=True)}")

        # Recent runs table
        recent = profile.get("recent_runs", [])
        if recent:
            click.echo()
            click.echo(f"  {click.style('Recent Runs:', bold=True)}")
            click.echo(
                f"  {'Task':<12} {'Job':<22} {'CPU Peak':>10} {'RAM Peak':>12} {'Requested':>12}"
            )
            click.echo(f"  {'-' * 68}")
            for run in recent:
                tid = run.get("task_id", "?")[:10]
                job = (run.get("job_name") or "?")[:20]
                cpu = f"{run.get('cpu_peak', 0):.0f}%"
                mem = f"{run.get('mem_peak_mb', 0):.0f}MB"
                req = f"{run.get('requested_ram_gb', 0)}G"
                click.echo(f"  {tid:<12} {job:<22} {cpu:>10} {mem:>12} {req:>12}")

        click.echo()

    except Exception as e:
        ui.error(f"Failed to connect: {e}")


@cli.group()
def deployment():
    """Manage persistent deployments."""
    pass


@deployment.command("submit")
@click.argument("name")
@click.option(
    "--image", "-i", required=True, help="Container image (e.g. postgres:16-alpine)"
)
@click.option("--project", "-p", default=None, help="Project name")
@click.option("--port", multiple=True, help="Port binding (e.g. 5432:5432)")
@click.option(
    "--volume", "-v", multiple=True, help="Volume mount (e.g. /data:/data:rw)"
)
@click.option("--env", "-e", multiple=True, help="Environment variable (KEY=VALUE)")
@click.option("--cpu", type=int, default=1, help="Required CPU cores")
@click.option("--ram", type=float, default=1.0, help="Required RAM in GB")
@click.option(
    "--restart",
    type=click.Choice(["always", "on-failure", "never"]),
    default="always",
)
@click.option(
    "--node", "-n", default=None, help="Target node (hostname or worker ID prefix)"
)
@click.option("--affinity", default=None, help="Node label affinity (JSON)")
@click.option("--server", "-s", default=None, help="Sage Server URL")
def deployment_submit(
    name, image, project, port, volume, env, cpu, ram, restart, node, affinity, server
):
    """Submit a persistent deployment.

    \b
    Examples:
        sage deployment submit postgres --image postgres:16-alpine -p 5432:5432
        sage deployment submit sage-server --image sage_server:latest -n compute-01
    """
    if not server:
        server = discover_server()
        if not server:
            ui.error("Could not discover Sage Server.")
            return

    # Parse env vars
    env_dict = {}
    for e in env:
        if "=" in e:
            k, v = e.split("=", 1)
            env_dict[k] = v

    # Parse volumes
    vol_list = []
    for v in volume:
        parts = v.split(":")
        if len(parts) >= 2:
            vol_list.append(
                {
                    "host": parts[0],
                    "container": parts[1],
                    "mode": parts[2] if len(parts) > 2 else "rw",
                }
            )

    # Parse ports
    port_list = []
    for p in port:
        parts = p.split(":")
        if len(parts) == 2:
            port_list.append({"host": int(parts[0]), "container": int(parts[1])})
        elif len(parts) == 1:
            port_list.append({"host": int(parts[0]), "container": int(parts[0])})

    # Parse affinity
    affinity_dict = None
    if affinity:
        import json as _json

        try:
            affinity_dict = _json.loads(affinity)
        except Exception:
            ui.error("Invalid affinity JSON")
            return

    # Resolve --node to a worker_id
    assigned_node_id = None
    if node:
        try:
            r = requests.get(f"{server}/hosts")
            if r.status_code == 200:
                hosts = r.json().get("data", [])
                for h in hosts:
                    if h.get("hostname") == node or h.get("worker_id", "").startswith(
                        node
                    ):
                        assigned_node_id = h["worker_id"]
                        click.echo(
                            f"Targeting node: {h.get('hostname')} ({assigned_node_id[:12]})"
                        )
                        break
                if not assigned_node_id:
                    ui.error(
                        f"Node '{node}' not found. Use 'sage node list' to see available nodes."
                    )
                    return
        except Exception as e:
            ui.error(f"Failed to resolve node: {e}")
            return

    submission = {
        "job_name": name,
        "project_name": project or name,
        "type": "DEPLOYMENT",
        "image": image,
        "required_cpu_cores": cpu,
        "required_ram_gb": ram,
        "restart_policy": restart,
        "execution_mode": "container",
        "package_location": f"image://{image}",
        "env": env_dict if env_dict else None,
        "volumes": vol_list if vol_list else None,
        "ports": port_list if port_list else None,
    }
    if assigned_node_id:
        submission["assigned_node_id"] = assigned_node_id
    if affinity_dict:
        submission["affinity"] = affinity_dict

    try:
        r = requests.post(f"{server}/submit", json=submission)
        if r.status_code == 200:
            data = r.json()
            task_ids = data.get("task_ids", [])
            click.echo(
                f"Deployment '{name}' submitted: {task_ids[0][:12] if task_ids else 'unknown'}"
            )
        else:
            ui.error(f"Failed: {r.status_code} — {r.text[:200]}")
    except Exception as e:
        ui.error(f"Failed to connect: {e}")


@deployment.command("list")
@click.option("--server", "-s", default=None, help="Sage Server URL")
def deploy_list(server):
    """List active deployments."""
    if not server:
        server = discover_server()
        if not server:
            ui.error("Could not discover Sage Server.")
            return

    try:
        r = requests.get(f"{server}/tasks", params={"limit": 100})
        if r.status_code != 200:
            ui.error(f"Error: {r.status_code}")
            return

        tasks = r.json().get("data", [])
        deployments = [t for t in tasks if t.get("type") == "DEPLOYMENT"]

        if not deployments:
            click.echo("No active deployments.")
            return

        # Build node lookup for hostname resolution
        node_map = {}
        try:
            hr = requests.get(f"{server}/hosts")
            if hr.status_code == 200:
                node_map = ui.build_node_map(hr.json().get("data", []))
        except Exception:
            pass

        ui.header("Active Deployments")
        click.echo(
            f"  {'Name':<20} {'Status':<12} {'Image':<30} {'Node':<14} {'Uptime':<12}"
        )
        click.echo(f"  {'-' * 88}")

        for d in deployments:
            name = d.get("job_name", "?")[:18]
            status = ui.style_status(d.get("status", "?"))
            image = (d.get("image") or "?")[:28]
            node = ui.resolve_node_name(d.get("assigned_node_id"), node_map)
            uptime = (
                ui.format_duration(d.get("started_at")) if d.get("started_at") else "-"
            )
            click.echo(f"  {name:<20} {status:<22} {image:<30} {node:<14} {uptime:<12}")

    except Exception as e:
        ui.error(f"Failed to connect: {e}")


@deployment.command("stop")
@click.argument("name_or_id")
@click.option("--server", "-s", default=None, help="Sage Server URL")
def deploy_stop(name_or_id, server):
    """Stop a deployment by name or task ID prefix."""
    if not server:
        server = discover_server()
        if not server:
            ui.error("Could not discover Sage Server.")
            return

    try:
        # Find the deployment
        r = requests.get(f"{server}/tasks", params={"limit": 100})
        tasks = r.json().get("data", [])
        deployments = [t for t in tasks if t.get("type") == "DEPLOYMENT"]

        match = None
        for d in deployments:
            if d.get("job_name") == name_or_id or d.get("task_id", "").startswith(
                name_or_id
            ):
                match = d
                break

        if not match:
            ui.error(f"Deployment '{name_or_id}' not found.")
            return

        task_id = match["task_id"]
        r = requests.post(f"{server}/tasks/{task_id}/cancel")
        if r.status_code == 200:
            click.echo(f"Deployment '{match['job_name']}' stopped ({task_id[:12]})")
        else:
            ui.error(f"Failed to stop: {r.status_code}")

    except Exception as e:
        ui.error(f"Failed to connect: {e}")


@deployment.command("upgrade")
@click.argument("name")
@click.option(
    "--image",
    "-i",
    default=None,
    help="Image to upgrade to (default: <name>:latest)",
)
@click.option(
    "--node",
    "-n",
    default=None,
    help="Target node (default: node where it's running)",
)
@click.option("--server", "-s", default=None, help="Sage Server URL")
@click.option("--store", default=None, help="Sage Store URL")
def deployment_upgrade(name, image, node, server, store):
    """Upgrade a running deployment to a new image version.

    \b
    Submits an upgrade task to the target node. Sagent pulls the
    new image from Sage Store, gracefully stops the old container,
    and the deployment manager restarts it with the new image.

    \b
    Examples:
        sage build sage-server && sage deployment upgrade sage-server
        sage deployment upgrade sage-store --image sage_store:v2
    """
    if not server:
        server = discover_server()
        if not server:
            ui.error("Could not discover Sage Server.")
            return
    if not store:
        store = discover_store()
        if not store and server:
            store = server.replace("54321", "54322")

    # 1. Resolve image
    if not image:
        image = f"{name.replace('-', '_')}:latest"

    # 2. Resolve target node
    target_node = None
    target_hostname = None

    try:
        r = requests.get(f"{server}/hosts")
        hosts = r.json().get("data", [])
    except Exception:
        hosts = []

    if node:
        for h in hosts:
            if h.get("hostname") == node or h.get("worker_id", "").startswith(node):
                target_node = h["worker_id"]
                target_hostname = h.get("hostname")
                break
    else:
        # Find node running this deployment (task or deployment manager)
        try:
            r = requests.get(f"{server}/tasks", params={"limit": 100})
            for t in r.json().get("data", []):
                if (
                    t.get("type") == "DEPLOYMENT"
                    and t.get("job_name") == name
                    and t.get("status") in ("STARTED", "RUNNING")
                ):
                    target_node = t.get("assigned_node_id")
                    break
        except Exception:
            pass

    if not target_node:
        ui.error("Could not determine target node. Use --node to specify.")
        return

    if not target_hostname:
        for h in hosts:
            if h.get("worker_id") == target_node:
                target_hostname = h.get("hostname")
                break

    # 3. Verify image is in store
    image_tarball = f"{image.replace(':', '-')}.tar"
    store_path = f"images/{image_tarball}"

    try:
        r = requests.head(f"{store}/artifacts/download/{store_path}", timeout=5)
        if r.status_code != 200:
            ui.error(f"Image not in store. Run 'sage build {name}' first.")
            return
    except Exception:
        pass

    # 4. Submit upgrade task — sagent runs this natively on the target node
    container_name = f"sage-deploy-{name}"
    store_url = f"{store}/artifacts/download/{store_path}"

    click.echo(
        f"Upgrading {click.style(name, bold=True)} on "
        f"{target_hostname or target_node[:12]}"
    )
    click.echo(f"  Image: {image}")
    click.echo(f"  Store: {store_path}")

    submission = {
        "job_name": f"upgrade-{name}",
        "project_name": "sage-infra",
        "type": "JOB",
        "required_cpu_cores": 1,
        "required_ram_gb": 0.5,
        "execution_mode": "native",
        "package_location": "inline://upgrade-deployment",
        "assigned_node_id": target_node,
        "env": {
            "UPGRADE_IMAGE_URL": store_url,
            "UPGRADE_IMAGE_TARBALL": image_tarball,
            "UPGRADE_CONTAINER": container_name,
        },
        "timeout_minutes": 10,
    }

    try:
        r = requests.post(f"{server}/submit", json=submission)
        if r.status_code == 200:
            data = r.json()
            task_id = data.get("task_ids", ["?"])[0][:12]
            click.echo(f"  Upgrade task: {task_id}")
            click.echo()
            click.echo(
                "  Sagent will pull the image, stop the old container, and "
                "the deployment manager restarts with the new image."
            )
            click.echo(f"  Monitor: sage task show {task_id}")
        else:
            ui.error(f"Failed: {r.status_code} — {r.text[:200]}")
    except Exception as e:
        ui.error(f"Failed to connect: {e}")


if __name__ == "__main__":
    cli()
