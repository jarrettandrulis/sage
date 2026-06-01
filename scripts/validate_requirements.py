#!/usr/bin/env python3
import os
import subprocess
import sys
from pathlib import Path


def main():
    root_dir = Path(__file__).parent.parent

    # 1. Capture current state of requirements files
    req_files = [
        root_dir / "requirements.txt",
        root_dir / "sagent" / "requirements.txt",
        root_dir / "sage_server" / "requirements.txt",
        root_dir / "sage_store" / "requirements.txt",
        root_dir / "sage_script" / "requirements.txt",
    ]

    original_contents = {}
    for rf in req_files:
        if rf.exists():
            original_contents[rf] = rf.read_text()
        else:
            original_contents[rf] = None

    # 2. Run reconciliation
    print("Running reconcile_requirements.py...")
    try:
        subprocess.run(
            [sys.executable, str(root_dir / "scripts" / "reconcile_requirements.py")],
            check=True,
        )
    except subprocess.CalledProcessError as e:
        print(f"Error: reconciliation script failed: {e}")
        sys.exit(1)

    # 3. Check for diffs
    drift_detected = False
    for rf in req_files:
        if not rf.exists():
            if original_contents[rf] is not None:
                print(f"Drift: {rf} was deleted!")
                drift_detected = True
            continue

        new_content = rf.read_text()
        if original_contents[rf] != new_content:
            print(f"Drift: {rf} has changed!")
            drift_detected = True

    if drift_detected:
        print("FAIL: Requirements are NOT synchronized.")
        # Revert changes to leave repo in original "dirty" state for the Red phase
        for rf, content in original_contents.items():
            if content is None:
                if rf.exists():
                    rf.unlink()
            else:
                rf.write_text(content)
        sys.exit(1)
    else:
        print("SUCCESS: Requirements are synchronized.")
        sys.exit(0)


if __name__ == "__main__":
    main()
