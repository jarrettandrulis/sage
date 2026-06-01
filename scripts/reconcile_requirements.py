#!/usr/bin/env python3
import os
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Set, Tuple

# Packages to always include for development/testing
DEV_PACKAGES = {
    "pytest": ">=8.0.0",
    "pytest-asyncio": ">=0.23.0",
    "pytest-aiohttp": ">=1.0.0",
    "pytest-cov": ">=4.1.0",
    "requests-mock": ">=1.12.0",
    "aiofiles": ">=23.2.0",
}


def parse_requirements(file_path: Path) -> Dict[str, str]:
    if not file_path.exists():
        return {}

    reqs = {}
    with open(file_path, "r") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            # Simple regex to split package name and specifier
            match = re.match(r"^([a-zA-Z0-9\-_.]+)\s*(.*)$", line)
            if match:
                package, spec = match.groups()
                reqs[package.lower()] = spec.strip()
    return reqs


def parse_setup_py(file_path: Path) -> Dict[str, str]:
    if not file_path.exists():
        return {}

    reqs = {}
    try:
        content = file_path.read_text()
        # Find install_requires list
        match = re.search(r"install_requires=\[(.*?)\]", content, re.DOTALL)
        if match:
            items = match.group(1).split(",")
            for item in items:
                item = item.strip().strip('"').strip("'")
                if not item:
                    continue
                # Split name and spec
                match_req = re.match(r"^([a-zA-Z0-9\-_.]+)\s*(.*)$", item)
                if match_req:
                    package, spec = match_req.groups()
                    reqs[package.lower()] = spec.strip()
    except Exception as e:
        print(f"Warning: Failed to parse {file_path}: {e}")
    return reqs


def reconcile_versions(package: str, sources: List[Tuple[str, str]]) -> str:
    """
    Reconcile version specifiers for a package.
    sources is a list of (specifier, source_name)
    """
    exact_versions = defaultdict(list)
    relative_constraints = []

    for spec, source in sources:
        if not spec:
            continue
        if spec.startswith("=="):
            version = spec[2:].strip()
            exact_versions[version].append(source)
        else:
            relative_constraints.append((spec, source))

    if len(exact_versions) > 1:
        error_msg = f"Conflicting exact versions for '{package}':\n"
        for version, src_list in sorted(exact_versions.items()):
            error_msg += f"  - {version} requested by: {', '.join(src_list)}\n"
        raise ValueError(error_msg.strip())

    if exact_versions:
        version = next(iter(exact_versions))
        # In a real tool we'd check if 'version' satisfies relative_constraints
        return f"=={version}"

    if not relative_constraints:
        return ""

    # Simple strategy: just pick the most specific/highest etc.
    unique_rel = sorted(list(set(spec for spec, _ in relative_constraints)))
    return "".join(unique_rel)


def main():
    root_dir = Path(__file__).parent.parent
    submodules = ["sagent", "sage_server", "sage_store", "sage_task"]

    # all_requirements[package] = [(specifier, source), ...]
    all_requirements = defaultdict(list)
    file_map = {}

    # 1. Collect
    for sub in submodules:
        req_file = root_dir / sub / "requirements.txt"
        reqs = parse_requirements(req_file)
        file_map[sub] = req_file
        for pkg, spec in reqs.items():
            all_requirements[pkg].append((spec, sub))

    # CLI setup.py
    cli_setup = root_dir / "sage_cli" / "setup.py"
    cli_reqs = parse_setup_py(cli_setup)
    for pkg, spec in cli_reqs.items():
        all_requirements[pkg].append((spec, "sage_cli (setup.py)"))

    # Add DEV dependencies to the pool
    for pkg, spec in DEV_PACKAGES.items():
        all_requirements[pkg].append((spec, "development (fixed)"))

    # 2. Reconcile
    reconciled = {}
    errors = []
    for pkg, sources in all_requirements.items():
        try:
            reconciled[pkg] = reconcile_versions(pkg, sources)
        except ValueError as e:
            errors.append(str(e))

    if errors:
        print("Error: Impossible to reconcile requirements:")
        for err in errors:
            print(f"{err}")
        sys.exit(1)

    # 3. Write Root requirements.txt
    root_req_path = root_dir / "requirements.txt"
    with open(root_req_path, "w") as f:
        f.write("# Unified Sage Network requirements (auto-generated)\n")
        for pkg in sorted(reconciled.keys()):
            f.write(f"{pkg}{reconciled[pkg]}\n")

    print(f"Reconciled {len(reconciled)} packages into root requirements.txt")

    # 4. Sync back to submodules (Two-way sync)
    for sub, req_file in file_map.items():
        if not req_file.exists() and sub != "sage_task":
            continue

        # Only include packages that were originally in the module
        original_reqs = parse_requirements(req_file)
        if not original_reqs and sub != "sage_task":
            continue

        with open(req_file, "w") as f:
            f.write(f"# {sub.capitalize()} requirements (synced from root)\n")
            for pkg in sorted(original_reqs.keys()):
                # If package is in reconciled, use the reconciled version
                if pkg in reconciled:
                    f.write(f"{pkg}{reconciled[pkg]}\n")
                else:
                    # Should not happen given current logic, but for safety:
                    f.write(f"{pkg}{original_reqs[pkg]}\n")
        print(f"Synced {sub}/requirements.txt")


if __name__ == "__main__":
    main()
