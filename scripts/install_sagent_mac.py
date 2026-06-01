#!/usr/bin/env python3
"""
Installs Sagent as a macOS LaunchAgent.
"""

import argparse
import os
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path

LABEL = "com.sage.sagent"
PLIST_PATH = Path.home() / "Library/LaunchAgents" / f"{LABEL}.plist"


def install_mac_service(server_url, store_url, install_dir):
    """
    Install Sagent as a macOS LaunchAgent.
    Callable from Sagent PYZ or standalone script.
    """
    install_dir = Path(install_dir).resolve()

    # Determine execution method
    # 1. PYZ?
    is_pyz = sys.argv[0].endswith(".pyz")

    if is_pyz:
        executable = str(Path(sys.argv[0]).resolve())
        args = [executable]
        env_vars = {
            "SAGE_SERVER_URL": server_url,
            "SAGE_STORE_URL": store_url,
            "PYTHONUNBUFFERED": "1",
        }
    else:
        # Legacy venv
        venv_dir = install_dir / "venv"
        python_exe = venv_dir / "bin" / "python3"
        args = [str(python_exe), "-m", "sagent.main"]
        env_vars = {
            "PYTHONPATH": str(install_dir),
            "SAGE_SERVER_URL": server_url,
            "SAGE_STORE_URL": store_url,
            "PYTHONUNBUFFERED": "1",
        }

    # Persistent Data Paths
    data_home = Path.home() / "Library/Application Support/Sage"
    logs_dir = data_home / "logs"
    os.makedirs(logs_dir, exist_ok=True)

    print(f"Installing {LABEL}...")
    print(f"Install Dir: {install_dir}")
    print(f"Execution: {' '.join(args)}")

    # Generate Plist content
    plist_content = {
        "Label": LABEL,
        "RunAtLoad": True,
        "KeepAlive": True,
        "StandardOutPath": str(logs_dir / "sagent.launchd.stdout.log"),
        "StandardErrorPath": str(logs_dir / "sagent.launchd.stderr.log"),
        "WorkingDirectory": str(install_dir),
        "EnvironmentVariables": env_vars,
        "ProgramArguments": args,
    }

    # Write Plist
    os.makedirs(PLIST_PATH.parent, exist_ok=True)
    with open(PLIST_PATH, "wb") as f:
        plistlib.dump(plist_content, f)

    print(f"✅ Created {PLIST_PATH}")

    # Load the service
    print("Reloading service...")
    subprocess.run(["launchctl", "unload", str(PLIST_PATH)], capture_output=True)
    subprocess.run(["launchctl", "load", str(PLIST_PATH)], check=True)

    print(f"\n✅ Sagent installed and started as a macOS LaunchAgent.")
    print(f"Logs: tail -f {logs_dir}/sagent.launchd.stdout.log")


def main():
    parser = argparse.ArgumentParser(description="Install Sagent as macOS LaunchAgent")
    parser.add_argument("--server-url", required=True, help="Sage Server URL")
    parser.add_argument("--store-url", required=True, help="Sage Store URL")
    parser.add_argument("--install-dir", required=True, help="Installation directory")
    args = parser.parse_args()

    install_mac_service(args.server_url, args.store_url, args.install_dir)


if __name__ == "__main__":
    main()
