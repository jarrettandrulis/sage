import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Optional

import click
import tomli

# Try to import sage_script, adding parent to path if needed
compile_script: Any = None
try:
    from sage_script.main import compile_script as _compile

    compile_script = _compile
except ImportError:
    # Add project root to path (assuming sage/sage_packager structure)
    project_root = Path(__file__).parent.parent.parent
    if str(project_root) not in sys.path:
        sys.path.insert(0, str(project_root))
    try:
        from sage_script.main import compile_script as _compile

        compile_script = _compile
    except ImportError:
        pass


def load_config(config_path):
    if not config_path.exists():
        return {}
    try:
        if config_path.suffix == ".toml":
            with open(config_path, "rb") as f:
                data = tomli.load(f)
            return data.get("tool", {}).get("sage_packager", {})
        elif config_path.name == "MANIFEST.json":
            import json

            with open(config_path, "r") as f:
                data = json.load(f)

            # Map Sage Manifest to Packager config
            # entrypoint in Sage can be ["python3", "main.py"]
            ep = data.get("entrypoint", [])
            entry_str = None
            if isinstance(ep, list) and len(ep) >= 2:
                # Heuristic: convert 'main.py' to 'main:main'
                module = ep[1].replace(".py", "")
                entry_str = f"{module}:main"

            return {"source": ".", "entry_point": entry_str, "name": data.get("name")}
    except Exception as e:
        click.echo(f"Warning: Failed to load config from {config_path}: {e}", err=True)
        return {}


def get_git_version(source_path):
    try:
        # Try git describe first
        version = (
            subprocess.check_output(
                ["git", "describe", "--tags", "--always", "--dirty"],
                cwd=source_path,
                stderr=subprocess.DEVNULL,
            )
            .decode()
            .strip()
        )
        return version
    except Exception:
        pass

    try:
        # Fallback to short hash
        sha = (
            subprocess.check_output(
                ["git", "rev-parse", "--short", "HEAD"],
                cwd=source_path,
                stderr=subprocess.DEVNULL,
            )
            .decode()
            .strip()
        )
        return sha
    except Exception:
        return "0.0.0-dev"


def _build_artifact(
    source_path: Path,
    output_path: Path,
    entry_point: str,
    version: Optional[str] = None,
):
    """Internal build logic."""
    click.echo(f"Building {output_path.name} from {source_path}...")

    if not version:
        version = get_git_version(source_path)

    click.echo(f"  - Version: {version}")

    # Handle template
    if "{version}" in str(output_path):
        new_name = str(output_path).replace("{version}", version)
        output_path = Path(new_name)

    # Create a temporary directory for staging
    with tempfile.TemporaryDirectory() as build_dir:
        build_path = Path(build_dir)
        click.echo(f"  - Staging in {build_path}")

        # 1. Install dependencies
        req_file = source_path / "requirements.txt"
        setup_file = source_path / "setup.py"

        if req_file.exists():
            click.echo("  - Installing dependencies from requirements.txt...")
            try:
                subprocess.check_call(
                    [
                        sys.executable,
                        "-m",
                        "pip",
                        "install",
                        "-r",
                        str(req_file),
                        "--target",
                        str(build_path),
                        "--quiet",
                    ]
                )
            except subprocess.CalledProcessError as e:
                click.echo(f"Error installing dependencies: {e}", err=True)
                sys.exit(1)
        elif setup_file.exists():
            click.echo("  - Installing dependencies from setup.py...")
            try:
                subprocess.check_call(
                    [
                        sys.executable,
                        "-m",
                        "pip",
                        "install",
                        ".",
                        "--target",
                        str(build_path),
                        "--quiet",
                    ],
                    cwd=str(source_path),
                )
            except subprocess.CalledProcessError as e:
                click.echo(f"Error installing from setup.py: {e}", err=True)
                sys.exit(1)
        else:
            click.echo(
                "  - No requirements.txt or setup.py found, skipping dependency install."
            )

        # 2. Copy source code
        click.echo("  - Copying source code...")
        try:
            # If the source has a setup.py, we should install it properly
            if setup_file.exists():
                click.echo("  - Installing source as package...")
                subprocess.check_call(
                    [
                        sys.executable,
                        "-m",
                        "pip",
                        "install",
                        str(source_path),
                        "--target",
                        str(build_path),
                        "--no-deps",
                        "--quiet",
                    ]
                )
            else:
                # Fallback: copy the directory itself if it's a package,
                # or its contents if we're building a simple script collection.
                # For Sage, we prefer the package structure.
                dest_path = build_path / source_path.name
                shutil.copytree(
                    source_path,
                    dest_path,
                    dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns(
                        "__pycache__", "*.pyc", ".git", ".venv", "venv", "dist"
                    ),
                )
        except Exception as e:
            click.echo(f"Error copying source: {e}", err=True)
            sys.exit(1)

        # 3. Inject version info
        (build_path / "sage_version.txt").write_text(version)

        # 4. Create .pyz using shiv
        click.echo("  - Creating executable with shiv...")

        # Ensure output directory exists
        output_path.parent.mkdir(parents=True, exist_ok=True)

        # Construct shiv command
        cmd = [
            sys.executable,
            "-m",
            "shiv",
            "--site-packages",
            str(build_path),
            "-o",
            str(output_path),
            "-e",
            entry_point,
            "--compressed",
            "-p",
            "/usr/bin/env python3",
        ]

        try:
            subprocess.check_call(cmd)
        except subprocess.CalledProcessError as e:
            click.echo(f"Error running shiv: {e}", err=True)
            sys.exit(1)

    click.echo(f"Successfully built {output_path}")


@click.group()
def main():
    """Sage Packager - Build single-file Python executables."""
    pass


@main.command()
@click.option(
    "--source",
    "-s",
    type=click.Path(exists=True, file_okay=False),
    help="Source directory to package",
)
@click.option(
    "--output", "-o", help="Output .pyz file path (supports {version} placeholder)"
)
@click.option("--entry-point", "-e", help="Entry point (module:function)")
@click.option(
    "--config", "-c", help="Config file path (pyproject.toml or MANIFEST.json)"
)
@click.option(
    "--version", "-v", help="Explicit version string (overrides git detection)"
)
def build(source, output, entry_point, config, version):
    """Build a .pyz artifact from a source directory."""

    # Auto-discover config if not provided
    if not config:
        if os.path.exists("pyproject.toml"):
            config = "pyproject.toml"
        elif os.path.exists("MANIFEST.json"):
            config = "MANIFEST.json"

    # Load config defaults
    file_config = {}
    if config:
        config_path = Path(config)
        file_config = load_config(config_path)

    # Merge: CLI args > Config file
    source = source or file_config.get("source")
    output = output or file_config.get("output")
    entry_point = entry_point or file_config.get("entry_point")
    version = version or file_config.get("version")

    # Validation
    if not source:
        raise click.UsageError(
            "Source directory must be provided via --source or config."
        )
    if not output:
        raise click.UsageError("Output path must be provided via --output or config.")
    if not entry_point:
        raise click.UsageError(
            "Entry point must be provided via --entry-point or config."
        )

    source_path = Path(source).resolve()
    output_path = Path(output)  # Don't resolve yet, might be relative

    _build_artifact(source_path, output_path, entry_point, version)


@main.command()
@click.argument("script_file", type=click.Path(exists=True))
@click.option("--output", "-o", help="Output .pyz file path")
@click.option(
    "--backend", default="pytorch", help="Compiler backend (default: pytorch)"
)
def build_script(script_file, output, backend):
    """Compile and package a Sage Script (.sage) file."""
    if compile_script is None:
        click.echo("Error: sage_script module not found. Is it installed?", err=True)
        sys.exit(1)

    script_path = Path(script_file)
    if not output:
        output = script_path.with_suffix(".pyz").name
    output_path = Path(output)

    click.echo(f"Compiling {script_path}...")

    with tempfile.TemporaryDirectory() as temp_dir:
        # Compile
        compile_output = Path(temp_dir) / "compiled"
        try:
            compile_script(str(script_path), str(compile_output), backend_name=backend)
        except Exception as e:
            click.echo(f"Compilation failed: {e}", err=True)
            sys.exit(1)

        # Sage Script generates subdirs for tasks.
        task_dirs = [d for d in compile_output.iterdir() if d.is_dir()]
        if not task_dirs:
            click.echo("Error: No task generated by compiler.", err=True)
            sys.exit(1)

        task_dir = task_dirs[0]  # Take first task
        click.echo(f"Packaging task: {task_dir.name}")

        # Generate requirements.txt if missing
        reqs = task_dir / "requirements.txt"
        if not reqs.exists():
            # Minimal deps for torch backend
            reqs.write_text("torch\ntorchvision\n")

        # Entry point for sage_script generated code is usually 'main.py'
        # We need to check the MANIFEST.json to be sure, or assume 'main:main' if we structure it that way.
        # sage_script.compiler writes 'python3 main.py' as entrypoint.
        # This means main.py is a script, not necessarily a module with a function.
        # Shiv requires 'module:function'.

        # We need to inspect `main.py` or wrap it.
        # Most sage_script generated main.py has: if __name__ == "__main__": main()
        # So we can use 'main:main'

        _build_artifact(task_dir, output_path, "main:main", version="0.1.0-script")


@main.command()
@click.option(
    "--output-dir", "-o", default="dist/hub", help="Output directory for Hub components"
)
def build_hub(output_dir):
    """Package all Hub components (Server, Store, UI) into .pyz files."""
    out_path = Path(output_dir).resolve()
    out_path.mkdir(parents=True, exist_ok=True)

    # Get project root (sage/)
    # Current file is sage/sage_packager/sage_packager/main.py
    project_root = Path(__file__).parent.parent.parent

    components = [
        {
            "name": "sage-server",
            "src": "sage_server",
            "entry": "sage_server.main:run_main",
        },
        {
            "name": "sage-store",
            "src": "sage_store",
            "entry": "sage_store.main:run_main",
        },
    ]

    click.echo(f"Building Sage Hub components in {out_path}...")

    for comp in components:
        comp_src = project_root / comp["src"]
        comp_out = out_path / f"{comp['name']}.pyz"

        if comp_src.exists():
            _build_artifact(comp_src, comp_out, comp["entry"])
        else:
            click.echo(
                f"Warning: Component source {comp_src} not found. Skipping.", err=True
            )

    click.echo("\n✅ Sage Hub packaging complete.")


if __name__ == "__main__":
    main()
