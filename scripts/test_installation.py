#!/usr/bin/env python3
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def main():
    root_dir = Path(__file__).parent.parent

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path = Path(tmpdir)
        print(f"Isolated test directory: {tmp_path}")

        # 1. Create venv
        venv_dir = tmp_path / "venv"
        print("Creating virtual environment...")
        subprocess.run([sys.executable, "-m", "venv", str(venv_dir)], check=True)

        pip_exe = venv_dir / "bin" / "pip"
        python_exe = venv_dir / "bin" / "python"

        if not pip_exe.exists():
            pip_exe = venv_dir / "Scripts" / "pip.exe"  # Windows
            python_exe = venv_dir / "Scripts" / "python.exe"

        # 2. Upgrade pip
        print("Upgrading pip...")
        subprocess.run([str(pip_exe), "install", "--upgrade", "pip"], check=True)

        # 3. Install sage_script (it's a dependency of cli in practice)
        print("Installing sage_script...")
        subprocess.run(
            [str(pip_exe), "install", "-e", str(root_dir / "sage_script")], check=True
        )

        # 4. Install sage_cli
        print("Installing sage_cli...")
        subprocess.run(
            [str(pip_exe), "install", "-e", str(root_dir / "sage_cli")], check=True
        )

        # 5. Verify 'sage' command works
        print("Verifying 'sage' command...")
        sage_exe = venv_dir / "bin" / "sage"
        if not sage_exe.exists():
            sage_exe = venv_dir / "Scripts" / "sage.exe"

        result = subprocess.run(
            [str(sage_exe), "version"], capture_output=True, text=True
        )
        if result.returncode == 0:
            print(f"SUCCESS: {result.stdout.strip()}")
        else:
            print(f"FAIL: {result.stderr}")
            sys.exit(1)


if __name__ == "__main__":
    main()
