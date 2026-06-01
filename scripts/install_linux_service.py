#!/usr/bin/env python3
"""
Installs Sage Hub (Server + Store) as a systemd user service on Linux/WSL2.

Requires PostgreSQL to be installed and running.
"""

import os
import subprocess
import sys
from pathlib import Path

LABEL = "sage-hub"
SERVICE_FILE = Path.home() / ".config/systemd/user" / f"{LABEL}.service"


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

    # Persistent Data Paths (XDG style)
    data_home = Path.home() / ".local/share/Sage"
    artifacts_dir = data_home / "artifacts"
    logs_dir = data_home / "logs"

    # Ensure dirs exist
    os.makedirs(artifacts_dir, exist_ok=True)
    os.makedirs(logs_dir, exist_ok=True)
    os.makedirs(SERVICE_FILE.parent, exist_ok=True)

    print(f"Installing {LABEL} systemd service...")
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
    database_url = f"postgresql://{db_user}:{db_pass}@localhost:{db_port}/{db_name}"

    # Generate systemd unit content
    service_content = f"""[Unit]
Description=Sage Hub - Server and Store
After=network.target postgresql.service

[Service]
Type=simple
WorkingDirectory={sage_repo}
Environment="PYTHONPATH={server_dir}:{store_dir}:{sage_repo}"
Environment="PYTHONUNBUFFERED=1"
Environment="DATABASE_URL={database_url}"
ExecStart={python_exe} -m scripts.run_hub_linux
Restart=always
RestartSec=10

[Install]
WantedBy=default.target
"""

    # Create the run script helper
    run_hub_script = sage_repo / "scripts" / "run_hub_linux.py"
    run_hub_content = f"""#!/usr/bin/env python3
import subprocess
import sys
import os
from pathlib import Path

def main():
    repo = Path("{sage_repo}")
    data_home = Path("{data_home}")
    python = "{python_exe}"
    database_url = os.environ.get("DATABASE_URL", "{database_url}")
    
    # Start Store
    store_proc = subprocess.Popen([
        python, "-m", "sage_store.main",
        "--port", "54322",
        "--storage", str(data_home / "artifacts"),
        "--log-file", str(data_home / "logs" / "store.log"),
        "--retention-days", "30"
    ], cwd=str(repo / "sage_store"))
    
    # Start Server
    server_proc = subprocess.Popen([
        python, "-m", "sage_server.main",
        "--database-url", database_url,
        "--log-file", str(data_home / "logs" / "server.log")
    ], cwd=str(repo / "sage_server"))

    try:
        store_proc.wait()
        server_proc.wait()
    except KeyboardInterrupt:
        store_proc.terminate()
        server_proc.terminate()

if __name__ == "__main__":
    main()
"""

    with open(run_hub_script, "w") as f:
        f.write(run_hub_content)
    os.chmod(run_hub_script, 0o755)

    with open(SERVICE_FILE, "w") as f:
        f.write(service_content)

    print(f"✅ Created {SERVICE_FILE}")
    print(f"✅ Created helper {run_hub_script}")

    print("\nTo enable and start the service:")
    print("  systemctl --user daemon-reload")
    print(f"  systemctl --user enable {LABEL}")
    print(f"  systemctl --user start {LABEL}")
    print(f"\nTo check status: systemctl --user status {LABEL}")


if __name__ == "__main__":
    main()
