#!/usr/bin/env python3
"""
Verification script to ensure Sage Server and Sage Store implementation align with sage_api specs.
"""

import sys
import os
from pathlib import Path
from unittest.mock import MagicMock

# Add project root to path
project_root = Path(__file__).parent.parent.resolve()
sys.path.insert(0, str(project_root))

# Add component roots for sub-package imports
sys.path.insert(0, str(project_root / "sage_server"))
sys.path.insert(0, str(project_root / "sage_store"))

try:
    from sage_api.generator import render_all_clients
    from sage_api.loader import load_specs
    from sage_server.http_server import HTTPServer
    from sage_store.http_server import StoreHTTPServer
    from sage_store.storage import StorageManager
except ImportError as e:
    print(f"Error: Could not import necessary modules: {e}")
    sys.exit(1)


def get_registered_routes(server_app):
    routes = {}
    for route in server_app.router.routes():
        method = route.method
        info = route.get_info()
        path = info.get("path") or info.get("formatter")
        if path:
            routes[(method, path)] = route.handler.__name__
    return routes


def verify_alignment():
    print("=== Sage API Alignment Verification ===")

    # 1. Load Specs
    specs = load_specs()
    if not specs:
        print("Error: No API specs found.")
        return False

    print(f"Loaded {len(specs)} resource specs.")

    # 2. Instantiate Servers
    mock_db = MagicMock()
    server = HTTPServer(mock_db, port=0)

    mock_storage = MagicMock(spec=StorageManager)
    mock_storage.base_path = Path("/tmp")
    store = StoreHTTPServer(mock_storage, port=0)

    # 3. Extract Registered Routes
    registered_routes = get_registered_routes(server.app)
    registered_routes.update(get_registered_routes(store.app))

    print(f"Total registered routes across all servers: {len(registered_routes)}.")

    # 4. Compare
    mismatches = []
    found_count = 0
    total_specs = 0

    for res_name, spec in specs.items():
        for meth_name, config in spec.methods.items():
            total_specs += 1
            method = config["http_method"].upper()
            path = f"{spec.base_path}{config['path']}"
            path = path.replace("//", "/")

            # Handle regex paths in aiohttp (e.g., {path:.*})
            # We match against the raw path string from route info
            matched = False
            for (reg_method, reg_path), handler in registered_routes.items():
                if reg_method == method:
                    # Simple equality check for static paths
                    if reg_path == path:
                        matched = True
                        break
                    # Special case for variable paths like {path:.*} vs {path}
                    if "{" in reg_path and "{" in path:
                        # Strip variable parts and compare roots
                        reg_root = reg_path.split("{")[0]
                        spec_root = path.split("{")[0]
                        if reg_root == spec_root and reg_root != "/":
                            matched = True
                            break

            if matched:
                found_count += 1
            else:
                mismatches.append(
                    f"MISSING: {method:<6} {path:<30} (Spec: {res_name}.{meth_name})"
                )

    # 5. Verify generated clients are current
    generated_clients_path = project_root / "sage_api" / "generated_clients.py"
    generated_clients_expected = render_all_clients()
    generated_clients_current = (
        generated_clients_path.read_text() if generated_clients_path.exists() else None
    )
    generated_clients_match = generated_clients_current == generated_clients_expected

    # 6. Report
    if mismatches:
        print(f"\n[FAIL] Found {len(mismatches)} missing or misaligned routes:")
        for m in mismatches:
            print(f"  - {m}")
    else:
        print(
            f"\n[PASS] All {total_specs} spec-defined routes are implemented in the servers."
        )

    if generated_clients_match:
        print("[PASS] sage_api/generated_clients.py is up to date with the specs.")
    else:
        print("[FAIL] sage_api/generated_clients.py is out of date with the specs.")
        print("  - Run 'python -m sage_api.generator' to regenerate clients.")

    print(f"\nSummary: {found_count}/{total_specs} spec routes verified.")

    return len(mismatches) == 0 and generated_clients_match


if __name__ == "__main__":
    success = verify_alignment()
    sys.exit(0 if success else 1)
