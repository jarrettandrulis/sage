#!/usr/bin/env python3
import os
import subprocess
import sys
from pathlib import Path


def main():
    repo = Path(__file__).parent.parent.resolve()

    # OS Detection for paths
    import platform

    if platform.system() == "Darwin":
        data_home = Path.home() / "Library/Application Support/Sage"
    else:
        data_home = Path.home() / ".local/share/Sage"

    python = sys.executable

    # Ensure dirs exist
    os.makedirs(data_home / "artifacts", exist_ok=True)
    os.makedirs(data_home / "logs", exist_ok=True)

    print(f"Starting Sage Hub with Data Dir: {data_home}")

    # Start Store
    store_proc = subprocess.Popen(
        [
            python,
            "-m",
            "sage_store.main",
            "--port",
            "54322",
            "--storage",
            str(data_home / "artifacts"),
            "--log-file",
            str(data_home / "logs" / "store.log"),
            "--retention-days",
            "30",
        ],
        cwd=str(repo / "sage_store"),
    )

    # Start Server
    server_proc = subprocess.Popen(
        [
            python,
            "-m",
            "sage_server.main",
            "--db-path",
            str(data_home / "sage_server.db"),
            "--log-file",
            str(data_home / "logs" / "server.log"),
        ],
        cwd=str(repo / "sage_server"),
    )

    try:
        # Wait for both processes
        print("Sage Hub services are running. Press Ctrl+C to stop.")
        store_proc.wait()
        server_proc.wait()
    except KeyboardInterrupt:
        print("\nShutting down Sage Hub...")
        store_proc.terminate()
        server_proc.terminate()
        store_proc.wait()
        server_proc.wait()
        print("Shutdown complete.")


if __name__ == "__main__":
    main()
