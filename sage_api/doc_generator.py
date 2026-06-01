import json

from .loader import load_specs


def generate_markdown_docs(output_file: str = "API_DOCUMENTATION.md"):
    """Generate Markdown documentation from Sage API specs."""
    specs = load_specs()

    lines = [
        "# Sage Distributed Compute Network - API Documentation",
        "",
        "This document is auto-generated from the resource specifications in `sage_api/specs/`.",
        "",
        "## Table of Contents",
    ]

    # TOC
    for resource_name in sorted(specs.keys()):
        lines.append(f"- [{resource_name.capitalize()}](#{resource_name.lower()})")

    lines.append("")

    # Content
    for resource_name in sorted(specs.keys()):
        spec = specs[resource_name]
        lines.append(f"## {resource_name.capitalize()}")
        lines.append(f"**Base Path:** `{spec.base_path}`")
        lines.append("")

        for method_name, config in spec.methods.items():
            lines.append(f"### {method_name.capitalize()}")
            lines.append(f"{config.get('description', 'No description provided.')}")
            lines.append("")
            lines.append(f"- **Method:** `{config['http_method']}`")
            lines.append(f"- **Path:** `{spec.base_path}{config['path']}`")
            lines.append("")

            # Inputs
            lines.append("#### Inputs")
            inputs = config.get("inputs", {})
            if isinstance(inputs, dict) and inputs.get("type") == "object":
                props = inputs.get("properties", {})
                if props:
                    lines.append("| Property | Type | Description |")
                    lines.append("|----------|------|-------------|")
                    for p_name, p_config in props.items():
                        p_type = p_config.get("type", "any")
                        p_desc = p_config.get("description", "-")
                        lines.append(f"| `{p_name}` | `{p_type}` | {p_desc} |")
                else:
                    lines.append("No specific properties defined.")
            elif inputs and isinstance(inputs, str):
                lines.append(inputs)
            else:
                lines.append("No input required.")
            lines.append("")

            # Outputs
            lines.append("#### Outputs")
            outputs = config.get("outputs", {})
            if isinstance(outputs, dict) and outputs.get("type") == "object":
                props = outputs.get("properties", {})
                if props:
                    lines.append("| Property | Type | Description |")
                    lines.append("|----------|------|-------------|")
                    for p_name, p_config in props.items():
                        p_type = p_config.get("type", "any")
                        p_desc = p_config.get("description", "-")
                        lines.append(f"| `{p_name}` | `{p_type}` | {p_desc} |")
                else:
                    lines.append("Empty object.")
            elif isinstance(outputs, dict) and outputs.get("type") == "array":
                lines.append(f"Array of items: `{outputs.get('items', {})}`")
            elif isinstance(outputs, str):
                lines.append(outputs)
            else:
                lines.append("`" + json.dumps(outputs) + "`")
            lines.append("")
            lines.append("---")
            lines.append("")

    with open(output_file, "w") as f:
        f.write("\n".join(lines))
    print(f"Documentation generated to {output_file}")


if __name__ == "__main__":
    generate_markdown_docs()
