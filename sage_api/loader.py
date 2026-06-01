from pathlib import Path
from typing import Any, Dict, Optional

import yaml


class ResourceSpec:
    def __init__(self, resource_name: str, base_path: str, methods: Dict[str, Any]):
        self.resource_name = resource_name
        self.base_path = base_path
        self.methods = methods


def load_specs(specs_dir: Optional[str] = None) -> Dict[str, ResourceSpec]:
    if specs_dir is None:
        # Default to the 'specs' directory next to this file
        specs_path = Path(__file__).parent / "specs"
    else:
        specs_path = Path(specs_dir)

    specs: Dict[str, ResourceSpec] = {}

    if not specs_path.exists():
        return specs

    for yaml_file in sorted(specs_path.glob("*.yaml")):
        with open(yaml_file, "r") as f:
            data = yaml.safe_load(f)
            resource = data.get("resource")
            base_path = data.get("base_path")
            methods = data.get("methods", {})

            if resource and base_path:
                specs[resource] = ResourceSpec(resource, base_path, methods)

    return specs
