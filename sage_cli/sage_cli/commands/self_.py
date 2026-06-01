"""`sage cli` command group — manage the sage-cli installation itself."""

import subprocess
from importlib.metadata import version as pkg_version
from pathlib import Path

import click
import requests

from sage_cli import ui
from sage_cli.discovery import discover_server


def register(cli) -> None:
    @cli.group("cli")
    def cli_group():
        """Manage the Sage CLI installation."""

    @cli_group.command("update")
    @click.option(
        "--local",
        is_flag=True,
        help="Use local dev copy instead of pulling from server",
    )
    @click.option("--server", "-s", default=None, help="Sage Server URL")
    def cli_update(local, server):
        """Update sage-cli to the latest version.

        \b
        Examples:
            sage cli update           # Pull latest from server
            sage cli update --local   # Use local dev copy
        """
        if local:
            candidates = [
                Path.cwd(),
                Path.cwd().parent,
                Path(__file__).parent.parent.parent.parent,
            ]
            project_root = None
            for c in candidates:
                if (c / "sage_cli" / "setup.py").exists():
                    project_root = c / "sage_cli"
                    break

            if not project_root:
                ui.error("Could not find sage_cli source. Run from the project root.")
                return

            click.echo(f"Linking to local dev copy: {project_root}")
            sage_bin = subprocess.run(["which", "sage"], capture_output=True, text=True)
            if sage_bin.returncode == 0:
                current = Path(sage_bin.stdout.strip()).resolve()
                venv = current.parent.parent
                if (venv / "bin" / "pip").exists():
                    click.echo(f"  Installing in dev mode to {venv}...")
                    result = subprocess.run(
                        [
                            str(venv / "bin" / "pip"),
                            "install",
                            "-e",
                            str(project_root),
                        ],
                        capture_output=True,
                        text=True,
                    )
                    if result.returncode == 0:
                        click.echo(
                            click.style(
                                "Updated to local dev copy!", fg="green", bold=True
                            )
                        )
                        click.echo(
                            f"  Changes to {project_root}/sage_cli/ take effect "
                            "immediately."
                        )
                        return
                    ui.error(f"pip install failed: {result.stderr[:200]}")
                    return

            click.echo("  Installing in dev mode...")
            result = subprocess.run(
                ["pip", "install", "-e", str(project_root)],
                capture_output=True,
                text=True,
            )
            if result.returncode == 0:
                click.echo(
                    click.style("Updated to local dev copy!", fg="green", bold=True)
                )
            else:
                ui.error(f"Failed: {result.stderr[:200]}")
            return

        # Remote update: pull from server
        if not server:
            server = discover_server()
        if not server:
            ui.error("Could not discover Sage Server. Use --server to specify.")
            return

        click.echo(f"Updating sage-cli from {server}...")
        try:
            r = requests.get(f"{server}/install-cli", timeout=10)
            if r.status_code != 200:
                ui.error(
                    f"Server returned {r.status_code}. The server may need updating."
                )
                return

            result = subprocess.run(
                ["bash"], input=r.text, capture_output=True, text=True
            )
            if result.returncode == 0:
                click.echo(result.stdout)
                click.echo(click.style("Sage CLI updated!", fg="green", bold=True))
            else:
                click.echo(result.stdout)
                ui.error(f"Install failed: {result.stderr[:200]}")
        except Exception as e:
            ui.error(f"Failed: {e}")

    @cli_group.command("version")
    def cli_version():
        """Show the installed sage-cli version."""
        try:
            ver = pkg_version("sage-cli")
            click.echo(f"sage-cli {ver}")
        except Exception:
            click.echo("sage-cli (version unknown)")

        result = subprocess.run(["which", "sage"], capture_output=True, text=True)
        if result.returncode == 0:
            sage_path = Path(result.stdout.strip()).resolve()
            click.echo(f"  Binary: {sage_path}")

            venv = sage_path.parent.parent
            if (venv / "bin" / "pip").exists():
                result = subprocess.run(
                    [str(venv / "bin" / "pip"), "show", "sage-cli"],
                    capture_output=True,
                    text=True,
                )
                if "Editable project location" in result.stdout:
                    location = [
                        ln.split(": ", 1)[1]
                        for ln in result.stdout.splitlines()
                        if ln.startswith("Editable project location")
                    ]
                    if location:
                        click.echo("  Mode: dev (editable)")
                        click.echo(f"  Source: {location[0]}")
                        return
            click.echo("  Mode: installed")
