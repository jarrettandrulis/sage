import os
from pathlib import Path


def test_sage_api_structure_exists():
    """Verify that the sage_api directory and base schema file exist."""
    base_dir = Path("sage_api")
    schema_file = base_dir / "base_schema.yaml"

    assert base_dir.is_dir(), "sage_api directory should exist"
    assert schema_file.exists(), "base_schema.yaml should exist in sage_api directory"


def test_resource_specs_exist():
    """Verify that the resource-based API spec files exist."""
    specs_dir = Path("sage_api/specs")
    resources = ["node.yaml", "task.yaml", "artifact.yaml", "log.yaml"]

    for resource in resources:
        spec_file = specs_dir / resource
        assert (
            spec_file.exists()
        ), f"{resource} should exist in sage_api/specs directory"
