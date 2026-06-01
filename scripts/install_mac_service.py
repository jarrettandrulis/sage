#!/usr/bin/env python3
"""
Installs Sage Hub (Server + Store) as a macOS LaunchAgent.
This ensures the services restart automatically and persist across reboots.

Requires PostgreSQL to be installed and running.
"""

import os
import plistlib
import subprocess
import sys
from pathlib import Path

LABEL = "com.sage.hub"
PLIST_PATH = Path.home() / "Library/LaunchAgents" / f"{LABEL}.plist"


def check_postgres_ready():
    """Check if PostgreSQL is installed and running."""
    try:
        result = subprocess.run(["pg_isready", "-q"], capture_output=True, timeout=5)
        return result.returncode == 0
    except Exception:
        return False


def run_postgres_setup(sage_repo: Path):
    """Run the PostgreSQL setup script if needed."""
    setup_script = sage_repo / "scripts" / "setup_postgres.sh"

    if not check_postgres_ready():
        print("PostgreSQL not ready. Running setup...")
        if setup_script.exists():
            subprocess.run(["bash", str(setup_script)], check=True)
        else:
            print(
                f"Error: {setup_script} not found. Please install PostgreSQL manually."
            )
            sys.exit(1)
    else:
        print("✓ PostgreSQL is ready")

    return True


def main():
    # Detect paths
    sage_repo = Path(__file__).parent.parent.resolve()
    python_exe = sys.executable

    server_dir = sage_repo / "sage_server"
    store_dir = sage_repo / "sage_store"

    # Persistent Data Paths
    data_home = Path.home() / "Library/Application Support/Sage"
    artifacts_dir = data_home / "artifacts"
    logs_dir = data_home / "logs"

    # Ensure dirs exist
    os.makedirs(artifacts_dir, exist_ok=True)
    os.makedirs(logs_dir, exist_ok=True)

    print(f"Installing {LABEL}...")
    print(f"Repository: {sage_repo}")
    print(f"Data Dir:   {data_home}")

    # Ensure PostgreSQL is set up (required)
    run_postgres_setup(sage_repo)
    print("Database:   PostgreSQL")

    # Database connection string. SAGE_DB_PASS must be set by the caller
    # (setup_postgres.sh generates and exports one when run interactively).
    db_user = os.environ.get("SAGE_DB_USER", "sage")
    db_pass = os.environ.get("SAGE_DB_PASS")
    if not db_pass:
        sys.stderr.write(
            "Error: SAGE_DB_PASS not set. Run scripts/setup_postgres.sh first "
            "or export SAGE_DB_PASS manually.\n"
        )
        sys.exit(2)
    db_name = os.environ.get("SAGE_DB_NAME", "sage")
    db_port = os.environ.get("SAGE_DB_PORT", "5432")
    db_arg = (
        f"--database-url postgresql://{db_user}:{db_pass}@localhost:{db_port}/{db_name}"
    )

    # Generate Plist content
    script = f"""
    # Start Store
    cd "{store_dir}"
    "{python_exe}" -m sage_store.main \\
        --port 54322 \\
        --storage "{artifacts_dir}" \\
        --log-file "{logs_dir}/store.log" \\
        --retention-days 30 \\
        > "{logs_dir}/store.out" 2>&1 &
        
    pid_store=$!
    
    # Start Server
    cd "{server_dir}"
    "{python_exe}" -m sage_server.main \\
        {db_arg} \\
        --log-file "{logs_dir}/server.log" \\
        > "{logs_dir}/server.out" 2>&1 &
        
    pid_server=$!

    # Wait
    wait $pid_server
    wait $pid_store
    wait $pid_ui
    """

    plist_content = {
        "Label": LABEL,
        "RunAtLoad": True,
        "KeepAlive": True,
        "StandardOutPath": str(logs_dir / "launchd.stdout.log"),
        "StandardErrorPath": str(logs_dir / "launchd.stderr.log"),
        "EnvironmentVariables": {
            "PYTHONPATH": f"{server_dir}:{store_dir}:{sage_repo}"
        },
        "ProgramArguments": ["/bin/bash", "-c", script],
    }

    # Write Plist
    with open(PLIST_PATH, "wb") as f:
        plistlib.dump(plist_content, f)

    print(f"✅ Created {PLIST_PATH}")
    print("\nTo load the service now:")
    print(f"  launchctl unload {PLIST_PATH} 2>/dev/null || true")
    print(f"  launchctl load {PLIST_PATH}")


if __name__ == "__main__":
    main()
