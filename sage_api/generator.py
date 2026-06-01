import textwrap
from typing import Any, Dict

from .loader import ResourceSpec, load_specs

# Valid keyword arguments for requests.Session.request
REQUESTS_KWARGS = {
    "params",
    "data",
    "headers",
    "cookies",
    "files",
    "auth",
    "timeout",
    "allow_redirects",
    "proxies",
    "hooks",
    "stream",
    "verify",
    "cert",
    "json",
}
REQUESTS_KWARGS_LITERAL = tuple(sorted(REQUESTS_KWARGS))


def generate_client_method(
    method_name: str, config: Dict[str, Any], base_path: str, async_mode: bool = False
) -> str:
    path = config.get("path", "")
    http_method = config.get("http_method")

    # Handle path parameters
    path_params = [
        p.strip("{}") for p in path.split("/") if p.startswith("{") and p.endswith("}")
    ]

    # Determine arguments
    inputs = config.get("inputs", {})
    properties = inputs.get("properties", {}) if inputs.get("type") == "object" else {}

    args = ["self"]
    for param in path_params:
        args.append(f"{param}: Any")
    for prop_name in properties:
        if prop_name not in path_params:
            args.append(f"{prop_name}: Any = None")
    args.append("**kwargs")
    args_str = ", ".join(args)

    path_loop = ""
    if path_params:
        path_loop = f"""
    for param in {path_params}:
        val = locals().get(param)
        if val is not None:
            path = path.replace(f"{{{{{{param}}}}}}", str(val))"""

    if async_mode:
        method_body = f"""
async def {method_name}({args_str}):
    \"\"\"{config.get('description', '')}\"\"\"
    path = f"{{self.base_url}}{{self.base_path}}{path}"{path_loop}

    # Body data
    data: Dict[str, Any] = {{
        {", ".join([f"'{p}': {p}" for p in properties if p not in path_params])}
    }}
    # Merge unknown kwargs into data for POST/PUT
    if '{http_method}' in ['POST', 'PUT']:
        for k, v in kwargs.items():
            if k not in {REQUESTS_KWARGS_LITERAL} and k not in data:
                data[k] = v
    data = {{k: v for k, v in data.items() if v is not None}}

    # Separate requests-specific kwargs from arbitrary ones
    req_kwargs = {{k: v for k, v in kwargs.items() if k in {REQUESTS_KWARGS_LITERAL}}}

    if '{http_method}' in ['GET', 'DELETE']:
        async with self.session.request('{http_method}', path, params=data if data else None, **req_kwargs) as resp:
            resp.raise_for_status()
            return await resp.json()
    elif 'files' in req_kwargs:
        async with self.session.request('{http_method}', path, data=req_kwargs.get('files'), **{{k:v for k,v in req_kwargs.items() if k!='files'}}) as resp:
            resp.raise_for_status()
            return await resp.json()
    else:
        async with self.session.request('{http_method}', path, json=data if data else None, **req_kwargs) as resp:
            resp.raise_for_status()
            return await resp.json()
"""
    else:
        method_body = f"""
def {method_name}({args_str}):
    \"\"\"{config.get('description', '')}\"\"\"
    path = f"{{self.base_url}}{{self.base_path}}{path}"{path_loop}

    # Body data
    data: Dict[str, Any] = {{
        {", ".join([f"'{p}': {p}" for p in properties if p not in path_params])}
    }}
    # Merge unknown kwargs into data for POST/PUT
    if '{http_method}' in ['POST', 'PUT']:
        for k, v in kwargs.items():
            if k not in {REQUESTS_KWARGS_LITERAL} and k not in data:
                data[k] = v
    data = {{k: v for k, v in data.items() if v is not None}}

    # Separate requests-specific kwargs from arbitrary ones
    req_kwargs = {{k: v for k, v in kwargs.items() if k in {REQUESTS_KWARGS_LITERAL}}}

    if '{http_method}' in ['GET', 'DELETE']:
        response = self.session.request('{http_method}', path, params=data if data else None, **req_kwargs)
    elif 'files' in req_kwargs:
        response = self.session.request('{http_method}', path, data=data if data else None, **req_kwargs)
    else:
        response = self.session.request('{http_method}', path, json=data if data else None, **req_kwargs)

    response.raise_for_status()
    return response.json()
"""
    return textwrap.indent(method_body, "    ")


def generate_client_class(resource_spec: ResourceSpec, async_mode: bool = False) -> str:
    """Generate a Python client class for a specific resource."""
    resource_name = resource_spec.resource_name.capitalize()
    class_name = f"{resource_name}Client"
    if async_mode:
        class_name = f"Async{class_name}"

    methods_code = []
    for method_name, config in resource_spec.methods.items():
        methods_code.append(
            generate_client_method(
                method_name, config, resource_spec.base_path, async_mode
            )
        )

    if async_mode:
        init_body = f"""
    def __init__(self, base_url: str, session: Any):
        self.base_url = base_url.rstrip('/')
        self.base_path = '{resource_spec.base_path}'
        self.session = session
"""
    else:
        init_body = f"""
    def __init__(self, base_url: str, session: Any = None):
        self.base_url = base_url.rstrip('/')
        self.base_path = '{resource_spec.base_path}'
        self.session = session or requests.Session()
"""

    return f"class {class_name}:{init_body}\n{chr(10).join(methods_code)}"


def render_all_clients() -> str:
    specs = load_specs()
    code = [
        "# Auto-generated Sage API Clients",
        "from typing import Any, Dict",
        "import requests",
        "",
    ]

    # Sync clients
    for resource, spec in specs.items():
        code.append(generate_client_class(spec, async_mode=False))

    code.append("\n# Async Clients (aiohttp)")
    # Async clients
    for resource, spec in specs.items():
        code.append(generate_client_class(spec, async_mode=True))

    raw = "\n".join(code)

    # Run output through black so the checked-in file matches what the
    # repo's formatting check expects — keeps generator output and
    # `black sage_api` agreeing on a single canonical form.
    try:
        import black

        return black.format_str(raw, mode=black.Mode())
    except ImportError:
        return raw


def generate_all_clients(output_file: str = "sage_api/generated_clients.py"):
    with open(output_file, "w") as f:
        f.write(render_all_clients())


if __name__ == "__main__":
    generate_all_clients()
