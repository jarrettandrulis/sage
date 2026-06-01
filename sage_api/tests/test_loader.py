from pathlib import Path

import pytest

from sage_api.loader import ResourceSpec, load_specs


def test_load_specs():
    """Verify that the specs are loaded correctly."""
    specs = load_specs()

    assert "node" in specs, "node resource should be loaded"
    assert "job" in specs, "job resource should be loaded"
    assert "task" in specs, "task resource should be loaded"
    assert "artifact" in specs, "artifact resource should be loaded"
    assert "log" in specs, "log resource should be loaded"

    node_spec = specs["node"]
    assert node_spec.base_path == "/node"
    assert "register" in node_spec.methods
    assert node_spec.methods["register"]["http_method"] == "POST"


def test_generate_clients(tmp_path):
    """Verify that the client generation works."""
    # Temporarily import to avoid path issues
    import os
    import sys

    sys.path.append(os.getcwd())

    from sage_api.generator import generate_all_clients

    output_file = tmp_path / "generated_clients.py"
    generate_all_clients(output_file=str(output_file))

    assert output_file.exists(), "generated_clients.py should exist"

    content = output_file.read_text()
    assert "class JobClient:" in content
    assert "class NodeClient:" in content
    assert "class TaskClient:" in content
    assert "def register(" in content
    assert "def submit(" in content


def test_generated_clients_checked_in_copy_is_current():
    from sage_api.generator import render_all_clients

    checked_in = Path("sage_api/generated_clients.py").read_text()
    assert checked_in == render_all_clients()
