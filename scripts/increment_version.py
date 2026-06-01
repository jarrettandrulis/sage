#!/usr/bin/env python3
"""
Script to increment the version across all Sage components.
Updates VERSION files, setup.py files, and MANIFEST.json files.
"""

import sys
import re
import json
from pathlib import Path


def increment_patch(version_str):
    parts = version_str.split(".")
    if len(parts) != 3:
        return version_str
    try:
        parts[2] = str(int(parts[2]) + 1)
    except ValueError:
        return version_str
    return ".".join(parts)


def update_file(path, old_version, new_version):
    content = path.read_text()

    if path.name == "VERSION":
        # Plain text
        new_content = new_version
    elif path.name == "setup.py":
        # version="1.0.0" or version='1.0.0'
        # Using double quotes for the regex string to safely include single quotes
        pattern = r'version\s*=\s*["\']' + re.escape(old_version) + r'["\']'
        new_content = re.sub(pattern, f'version="{new_version}"', content)
    elif path.name == "MANIFEST.json":
        # JSON field
        try:
            data = json.loads(content)
            if data.get("version") == old_version:
                data["version"] = new_version
                new_content = json.dumps(data, indent=4) + "\n"
            else:
                return False
        except Exception:
            return False
    else:
        return False

    if content != new_content:
        path.write_text(new_content)
        return True
    return False


def main():
    if len(sys.argv) > 1:
        new_version = sys.argv[1]
    else:
        # Detect current version from sagent/VERSION
        sagent_version_file = Path("sagent/VERSION")
        if not sagent_version_file.exists():
            print("Error: sagent/VERSION not found. Cannot auto-detect version.")
            sys.exit(1)
        current_version = sagent_version_file.read_text().strip()
        new_version = increment_patch(current_version)
        print(f"Auto-incrementing version: {current_version} -> {new_version}")

    # Files to update
    files_to_check = [
        Path("sagent/VERSION"),
        Path("sage_server/setup.py"),
        Path("sage_server/MANIFEST.json"),
        Path("sage_store/setup.py"),
        Path("sage_store/MANIFEST.json"),
        Path("sage_cli/setup.py"),
        Path("sage_cli/MANIFEST.json"),
        Path("sage_script/setup.py"),
        Path("sage_packager/setup.py"),
        Path("sage_packager/MANIFEST.json"),
    ]

    updated_count = 0
    for p in files_to_check:
        if not p.exists():
            continue

        # Detect version in this specific file
        content = p.read_text()
        found_version = None
        if p.name == "VERSION":
            found_version = content.strip()
        elif p.name == "setup.py":
            match = re.search(r'version\s*=\s*["\']([^"\']+)["\']', content)
            if match:
                found_version = match.group(1)
        elif p.name == "MANIFEST.json":
            try:
                data = json.loads(content)
                found_version = data.get("version")
            except Exception:
                pass

        if found_version:
            if update_file(p, found_version, new_version):
                print(f"Updated {p}: {found_version} -> {new_version}")
                updated_count += 1
            elif found_version == new_version:
                print(f"Skipping {p} (already at {new_version})")
            else:
                # If version is different but update_file returned false,
                # it means it didn't find the exact match to replace
                print(f"Mismatch in {p}: found {found_version}, expected {new_version}")

    print(f"Total files updated: {updated_count}")


if __name__ == "__main__":
    main()
