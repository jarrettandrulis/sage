"""`sage hub` command group — install/start/stop the full Sage Hub on one box."""

import os
import secrets
import subprocess
import sys
from pathlib import Path

import click

from sage_cli import ui


def register(cli) -> None:
    @cli.group()
    def hub():
        """Manage the Sage Hub (Server and Store)."""

    @hub.command(name="install")
    @click.option("--path", "-p", default="/opt/sage-hub", help="Installation path")
    @click.option(
        "--interactive", is_flag=True, default=True, help="Enable interactive setup"
    )
    def hub_install(path, interactive):
        """Install the Sage Hub components (Server, Store)."""
        ui.header("Sage Hub Installer")

        install_path = Path(path).resolve()
        click.echo(f"Installing Sage Hub to: {ui.bold(str(install_path))}")

        if os.name != "posix":
            ui.error("Hub installation is currently only supported on Linux and macOS.")
            return

        # Generate a random DB password — no shipped default.
        generated_pass = secrets.token_urlsafe(24)
        db_url = f"postgresql://sage:{generated_pass}@localhost:5432/sage"
        server_port = 54321
        store_port = 54322

        if interactive:
            if click.confirm("Configure PostgreSQL database URL?", default=False):
                db_url = click.prompt("Database URL", default=db_url)
            server_port = click.prompt("Server API Port", type=int, default=server_port)
            store_port = click.prompt(
                "Store Artifact Port", type=int, default=store_port
            )

        try:
            if not install_path.exists():
                if str(install_path).startswith("/opt") and os.getuid() != 0:
                    subprocess.run(
                        ["sudo", "mkdir", "-p", str(install_path)], check=True
                    )
                    subprocess.run(
                        [
                            "sudo",
                            "chown",
                            os.environ.get("USER", "root"),
                            str(install_path),
                        ],
                        check=True,
                    )
                else:
                    install_path.mkdir(parents=True, exist_ok=True)

            (install_path / "bin").mkdir(exist_ok=True)
            (install_path / "logs").mkdir(exist_ok=True)
            (install_path / "data" / "artifacts").mkdir(parents=True, exist_ok=True)
            (install_path / "data" / "postgres").mkdir(parents=True, exist_ok=True)
        except Exception as e:
            ui.error(f"Failed to create directories: {e}")
            return

        ui.info("Preparing Hub components...")
        try:
            cmd = [
                sys.executable,
                "-m",
                "sage_packager.main",
                "build-hub",
                "-o",
                str(install_path / "bin"),
            ]
            env_cp = os.environ.copy()
            cwd = os.getcwd()
            if os.path.exists(os.path.join(cwd, "sage_packager")):
                env_cp["PYTHONPATH"] = cwd
            subprocess.check_call(cmd, env=env_cp)
        except Exception as e:
            ui.error(f"Failed to package hub components: {e}")
            return

        env_content = (
            "# Sage Hub Configuration\n"
            f"DATABASE_URL={db_url}\n"
            f"SAGE_SERVER_PORT={server_port}\n"
            f"SAGE_STORE_PORT={store_port}\n"
            f"SAGE_DATA_ROOT={install_path}/data\n"
        )
        (install_path / ".env").write_text(env_content)

        if sys.platform == "darwin":
            ui.info("Detected macOS. Preparing LaunchAgents...")
            launch_script = f"""#!/bin/bash
# Load configuration
export $(grep -v '^#' {install_path}/.env | xargs)

# Start components
{install_path}/bin/sage-store.pyz --port $SAGE_STORE_PORT --storage $SAGE_DATA_ROOT/artifacts --log-file {install_path}/logs/store.log &
{install_path}/bin/sage-server.pyz --database-url $DATABASE_URL --http-port $SAGE_SERVER_PORT --log-file {install_path}/logs/server.log &

wait
"""
            script_path = install_path / "bin" / "hub-launch.sh"
            script_path.write_text(launch_script)
            script_path.chmod(0o755)

            plist_content = {
                "Label": "com.sage.hub",
                "RunAtLoad": True,
                "KeepAlive": True,
                "StandardOutPath": str(
                    install_path / "logs" / "hub.launchd.stdout.log"
                ),
                "StandardErrorPath": str(
                    install_path / "logs" / "hub.launchd.stderr.log"
                ),
                "WorkingDirectory": str(install_path),
                "ProgramArguments": [str(script_path)],
            }
            plist_path = Path.home() / "Library/LaunchAgents" / "com.sage.hub.plist"
            import plistlib

            with open(plist_path, "wb") as f:
                plistlib.dump(plist_content, f)
            ui.success(f"Created {plist_path}")
        else:
            ui.info("Detected Linux. Preparing systemd units...")

        ui.success(f"\n[OK] Sage Hub installed successfully at {install_path}")
        ui.info("To start the hub, run: sage hub start")

    @hub.command(name="start")
    @click.option("--path", "-p", default="/opt/sage-hub", help="Hub path")
    def hub_start(path):
        """Start all Sage Hub components."""
        hub_path = Path(path).resolve()
        if not hub_path.exists():
            ui.error(f"Hub not found at {hub_path}")
            return

        if sys.platform == "darwin":
            plist = Path.home() / "Library/LaunchAgents/com.sage.hub.plist"
            if plist.exists():
                subprocess.run(["launchctl", "load", str(plist)])
                ui.success("Sage Hub started via launchd")
            else:
                ui.error("Hub plist not found. Did you run 'sage hub install'?")
        else:
            subprocess.run(["sudo", "systemctl", "start", "sage-hub"])
            ui.success("Sage Hub started via systemd")

    @hub.command(name="stop")
    @click.option("--path", "-p", default="/opt/sage-hub", help="Hub path")
    def hub_stop(path):
        """Stop all Sage Hub components."""
        if sys.platform == "darwin":
            plist = Path.home() / "Library/LaunchAgents/com.sage.hub.plist"
            subprocess.run(["launchctl", "unload", str(plist)])
            ui.success("Sage Hub stopped")
        else:
            subprocess.run(["sudo", "systemctl", "stop", "sage-hub"])
            ui.success("Sage Hub stopped")
