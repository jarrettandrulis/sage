# Auto-generated Sage API Clients
from typing import Any, Dict
import requests


class ArtifactClient:
    def __init__(self, base_url: str, session: Any = None):
        self.base_url = base_url.rstrip("/")
        self.base_path = "/artifact"
        self.session = session or requests.Session()

    def upload(self, sub_dir: Any = None, **kwargs):
        """Upload an artifact with optional sub-directory support."""
        path = f"{self.base_url}{self.base_path}/upload"

        # Body data
        data: Dict[str, Any] = {"sub_dir": sub_dir}
        # Merge unknown kwargs into data for POST/PUT
        if "POST" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "POST" in ["GET", "DELETE"]:
            response = self.session.request(
                "POST", path, params=data if data else None, **req_kwargs
            )
        elif "files" in req_kwargs:
            response = self.session.request(
                "POST", path, data=data if data else None, **req_kwargs
            )
        else:
            response = self.session.request(
                "POST", path, json=data if data else None, **req_kwargs
            )

        response.raise_for_status()
        return response.json()

    def download(self, path: Any, **kwargs):
        """Download a specific artifact."""
        path = f"{self.base_url}{self.base_path}/download/{path}"
        for param in ["path"]:
            val = locals().get(param)
            if val is not None:
                path = path.replace(f"{{{param}}}", str(val))

        # Body data
        data: Dict[str, Any] = {}
        # Merge unknown kwargs into data for POST/PUT
        if "GET" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "GET" in ["GET", "DELETE"]:
            response = self.session.request(
                "GET", path, params=data if data else None, **req_kwargs
            )
        elif "files" in req_kwargs:
            response = self.session.request(
                "GET", path, data=data if data else None, **req_kwargs
            )
        else:
            response = self.session.request(
                "GET", path, json=data if data else None, **req_kwargs
            )

        response.raise_for_status()
        return response.json()

    def list(self, **kwargs):
        """List all artifacts."""
        path = f"{self.base_url}{self.base_path}/list"

        # Body data
        data: Dict[str, Any] = {}
        # Merge unknown kwargs into data for POST/PUT
        if "GET" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "GET" in ["GET", "DELETE"]:
            response = self.session.request(
                "GET", path, params=data if data else None, **req_kwargs
            )
        elif "files" in req_kwargs:
            response = self.session.request(
                "GET", path, data=data if data else None, **req_kwargs
            )
        else:
            response = self.session.request(
                "GET", path, json=data if data else None, **req_kwargs
            )

        response.raise_for_status()
        return response.json()


class JobClient:
    def __init__(self, base_url: str, session: Any = None):
        self.base_url = base_url.rstrip("/")
        self.base_path = "/jobs"
        self.session = session or requests.Session()

    def metadata(self, project_name: Any, **kwargs):
        """Get metadata for a specific project."""
        path = f"{self.base_url}{self.base_path}/{project_name}/metadata"
        for param in ["project_name"]:
            val = locals().get(param)
            if val is not None:
                path = path.replace(f"{{{param}}}", str(val))

        # Body data
        data: Dict[str, Any] = {}
        # Merge unknown kwargs into data for POST/PUT
        if "GET" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "GET" in ["GET", "DELETE"]:
            response = self.session.request(
                "GET", path, params=data if data else None, **req_kwargs
            )
        elif "files" in req_kwargs:
            response = self.session.request(
                "GET", path, data=data if data else None, **req_kwargs
            )
        else:
            response = self.session.request(
                "GET", path, json=data if data else None, **req_kwargs
            )

        response.raise_for_status()
        return response.json()

    def update_metadata(
        self,
        project_name: Any,
        latest_hash: Any = None,
        version_hash: Any = None,
        package_url: Any = None,
        package_location: Any = None,
        **kwargs,
    ):
        """Update the latest package metadata for a project."""
        path = f"{self.base_url}{self.base_path}/{project_name}/metadata"
        for param in ["project_name"]:
            val = locals().get(param)
            if val is not None:
                path = path.replace(f"{{{param}}}", str(val))

        # Body data
        data: Dict[str, Any] = {
            "latest_hash": latest_hash,
            "version_hash": version_hash,
            "package_url": package_url,
            "package_location": package_location,
        }
        # Merge unknown kwargs into data for POST/PUT
        if "POST" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "POST" in ["GET", "DELETE"]:
            response = self.session.request(
                "POST", path, params=data if data else None, **req_kwargs
            )
        elif "files" in req_kwargs:
            response = self.session.request(
                "POST", path, data=data if data else None, **req_kwargs
            )
        else:
            response = self.session.request(
                "POST", path, json=data if data else None, **req_kwargs
            )

        response.raise_for_status()
        return response.json()

    def upload(
        self,
        project_name: Any = None,
        version_hash: Any = None,
        package: Any = None,
        **kwargs,
    ):
        """Upload a package directly to the server-hosted job store."""
        path = f"{self.base_url}{self.base_path}/upload"

        # Body data
        data: Dict[str, Any] = {
            "project_name": project_name,
            "version_hash": version_hash,
            "package": package,
        }
        # Merge unknown kwargs into data for POST/PUT
        if "POST" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "POST" in ["GET", "DELETE"]:
            response = self.session.request(
                "POST", path, params=data if data else None, **req_kwargs
            )
        elif "files" in req_kwargs:
            response = self.session.request(
                "POST", path, data=data if data else None, **req_kwargs
            )
        else:
            response = self.session.request(
                "POST", path, json=data if data else None, **req_kwargs
            )

        response.raise_for_status()
        return response.json()


class LogClient:
    def __init__(self, base_url: str, session: Any = None):
        self.base_url = base_url.rstrip("/")
        self.base_path = "/log"
        self.session = session or requests.Session()

    def append(self, task_id: Any, log_line: Any = None, **kwargs):
        """Append logs to a specific task."""
        path = f"{self.base_url}{self.base_path}/{task_id}/append"
        for param in ["task_id"]:
            val = locals().get(param)
            if val is not None:
                path = path.replace(f"{{{param}}}", str(val))

        # Body data
        data: Dict[str, Any] = {"log_line": log_line}
        # Merge unknown kwargs into data for POST/PUT
        if "POST" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "POST" in ["GET", "DELETE"]:
            response = self.session.request(
                "POST", path, params=data if data else None, **req_kwargs
            )
        elif "files" in req_kwargs:
            response = self.session.request(
                "POST", path, data=data if data else None, **req_kwargs
            )
        else:
            response = self.session.request(
                "POST", path, json=data if data else None, **req_kwargs
            )

        response.raise_for_status()
        return response.json()

    def get(self, task_id: Any, **kwargs):
        """Retrieve full logs for a task."""
        path = f"{self.base_url}{self.base_path}/{task_id}"
        for param in ["task_id"]:
            val = locals().get(param)
            if val is not None:
                path = path.replace(f"{{{param}}}", str(val))

        # Body data
        data: Dict[str, Any] = {}
        # Merge unknown kwargs into data for POST/PUT
        if "GET" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "GET" in ["GET", "DELETE"]:
            response = self.session.request(
                "GET", path, params=data if data else None, **req_kwargs
            )
        elif "files" in req_kwargs:
            response = self.session.request(
                "GET", path, data=data if data else None, **req_kwargs
            )
        else:
            response = self.session.request(
                "GET", path, json=data if data else None, **req_kwargs
            )

        response.raise_for_status()
        return response.json()


class MessageClient:
    def __init__(self, base_url: str, session: Any = None):
        self.base_url = base_url.rstrip("/")
        self.base_path = "/message"
        self.session = session or requests.Session()

    def publish(self, project_name: Any, channel: Any, payload: Any = None, **kwargs):
        """Publish a message to a project channel."""
        path = f"{self.base_url}{self.base_path}/{project_name}/{channel}"
        for param in ["project_name", "channel"]:
            val = locals().get(param)
            if val is not None:
                path = path.replace(f"{{{param}}}", str(val))

        # Body data
        data: Dict[str, Any] = {"payload": payload}
        # Merge unknown kwargs into data for POST/PUT
        if "POST" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "POST" in ["GET", "DELETE"]:
            response = self.session.request(
                "POST", path, params=data if data else None, **req_kwargs
            )
        elif "files" in req_kwargs:
            response = self.session.request(
                "POST", path, data=data if data else None, **req_kwargs
            )
        else:
            response = self.session.request(
                "POST", path, json=data if data else None, **req_kwargs
            )

        response.raise_for_status()
        return response.json()

    def subscribe(self, project_name: Any, channel: Any, last_id: Any = None, **kwargs):
        """Receive messages from a project channel (long-polling)."""
        path = f"{self.base_url}{self.base_path}/{project_name}/{channel}"
        for param in ["project_name", "channel"]:
            val = locals().get(param)
            if val is not None:
                path = path.replace(f"{{{param}}}", str(val))

        # Body data
        data: Dict[str, Any] = {"last_id": last_id}
        # Merge unknown kwargs into data for POST/PUT
        if "GET" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "GET" in ["GET", "DELETE"]:
            response = self.session.request(
                "GET", path, params=data if data else None, **req_kwargs
            )
        elif "files" in req_kwargs:
            response = self.session.request(
                "GET", path, data=data if data else None, **req_kwargs
            )
        else:
            response = self.session.request(
                "GET", path, json=data if data else None, **req_kwargs
            )

        response.raise_for_status()
        return response.json()


class NodeClient:
    def __init__(self, base_url: str, session: Any = None):
        self.base_url = base_url.rstrip("/")
        self.base_path = "/node"
        self.session = session or requests.Session()

    def register(
        self,
        worker_id: Any = None,
        hostname: Any = None,
        ip_address: Any = None,
        ram_gb: Any = None,
        storage_gb: Any = None,
        cpu_cores: Any = None,
        gpu_manufacturer: Any = None,
        gpu_class: Any = None,
        vram_gb: Any = None,
        available_vram_gb: Any = None,
        cuda_version: Any = None,
        rocm_version: Any = None,
        sagent_version: Any = None,
        labels: Any = None,
        capabilities: Any = None,
        macos_vms: Any = None,
        cpu_speed_ghz: Any = None,
        gpu_speed_mhz: Any = None,
        memory_bandwidth_gbps: Any = None,
        additional_info: Any = None,
        **kwargs,
    ):
        """Initial registration of the Sagent node with the Server."""
        path = f"{self.base_url}{self.base_path}/register"

        # Body data
        data: Dict[str, Any] = {
            "worker_id": worker_id,
            "hostname": hostname,
            "ip_address": ip_address,
            "ram_gb": ram_gb,
            "storage_gb": storage_gb,
            "cpu_cores": cpu_cores,
            "gpu_manufacturer": gpu_manufacturer,
            "gpu_class": gpu_class,
            "vram_gb": vram_gb,
            "available_vram_gb": available_vram_gb,
            "cuda_version": cuda_version,
            "rocm_version": rocm_version,
            "sagent_version": sagent_version,
            "labels": labels,
            "capabilities": capabilities,
            "macos_vms": macos_vms,
            "cpu_speed_ghz": cpu_speed_ghz,
            "gpu_speed_mhz": gpu_speed_mhz,
            "memory_bandwidth_gbps": memory_bandwidth_gbps,
            "additional_info": additional_info,
        }
        # Merge unknown kwargs into data for POST/PUT
        if "POST" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "POST" in ["GET", "DELETE"]:
            response = self.session.request(
                "POST", path, params=data if data else None, **req_kwargs
            )
        elif "files" in req_kwargs:
            response = self.session.request(
                "POST", path, data=data if data else None, **req_kwargs
            )
        else:
            response = self.session.request(
                "POST", path, json=data if data else None, **req_kwargs
            )

        response.raise_for_status()
        return response.json()

    def metrics(self, **kwargs):
        """Prometheus-formatted metrics for the node."""
        path = f"{self.base_url}{self.base_path}/metrics"

        # Body data
        data: Dict[str, Any] = {}
        # Merge unknown kwargs into data for POST/PUT
        if "GET" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "GET" in ["GET", "DELETE"]:
            response = self.session.request(
                "GET", path, params=data if data else None, **req_kwargs
            )
        elif "files" in req_kwargs:
            response = self.session.request(
                "GET", path, data=data if data else None, **req_kwargs
            )
        else:
            response = self.session.request(
                "GET", path, json=data if data else None, **req_kwargs
            )

        response.raise_for_status()
        return response.json()

    def list(self, **kwargs):
        """List all registered nodes."""
        path = f"{self.base_url}{self.base_path}/hosts"

        # Body data
        data: Dict[str, Any] = {}
        # Merge unknown kwargs into data for POST/PUT
        if "GET" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "GET" in ["GET", "DELETE"]:
            response = self.session.request(
                "GET", path, params=data if data else None, **req_kwargs
            )
        elif "files" in req_kwargs:
            response = self.session.request(
                "GET", path, data=data if data else None, **req_kwargs
            )
        else:
            response = self.session.request(
                "GET", path, json=data if data else None, **req_kwargs
            )

        response.raise_for_status()
        return response.json()

    def topology(self, **kwargs):
        """Return network connectivity map of all active nodes."""
        path = f"{self.base_url}{self.base_path}/topology"

        # Body data
        data: Dict[str, Any] = {}
        # Merge unknown kwargs into data for POST/PUT
        if "GET" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "GET" in ["GET", "DELETE"]:
            response = self.session.request(
                "GET", path, params=data if data else None, **req_kwargs
            )
        elif "files" in req_kwargs:
            response = self.session.request(
                "GET", path, data=data if data else None, **req_kwargs
            )
        else:
            response = self.session.request(
                "GET", path, json=data if data else None, **req_kwargs
            )

        response.raise_for_status()
        return response.json()

    def metrics_history(self, worker_id: Any, minutes: Any = None, **kwargs):
        """Return historical performance metrics for a specific node."""
        path = f"{self.base_url}{self.base_path}/{worker_id}/metrics/history"
        for param in ["worker_id"]:
            val = locals().get(param)
            if val is not None:
                path = path.replace(f"{{{param}}}", str(val))

        # Body data
        data: Dict[str, Any] = {"minutes": minutes}
        # Merge unknown kwargs into data for POST/PUT
        if "GET" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "GET" in ["GET", "DELETE"]:
            response = self.session.request(
                "GET", path, params=data if data else None, **req_kwargs
            )
        elif "files" in req_kwargs:
            response = self.session.request(
                "GET", path, data=data if data else None, **req_kwargs
            )
        else:
            response = self.session.request(
                "GET", path, json=data if data else None, **req_kwargs
            )

        response.raise_for_status()
        return response.json()

    def deactivate(self, worker_id: Any, **kwargs):
        """Permanently delete a node from the database."""
        path = f"{self.base_url}{self.base_path}/{worker_id}"
        for param in ["worker_id"]:
            val = locals().get(param)
            if val is not None:
                path = path.replace(f"{{{param}}}", str(val))

        # Body data
        data: Dict[str, Any] = {}
        # Merge unknown kwargs into data for POST/PUT
        if "DELETE" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "DELETE" in ["GET", "DELETE"]:
            response = self.session.request(
                "DELETE", path, params=data if data else None, **req_kwargs
            )
        elif "files" in req_kwargs:
            response = self.session.request(
                "DELETE", path, data=data if data else None, **req_kwargs
            )
        else:
            response = self.session.request(
                "DELETE", path, json=data if data else None, **req_kwargs
            )

        response.raise_for_status()
        return response.json()


class ScheduleClient:
    def __init__(self, base_url: str, session: Any = None):
        self.base_url = base_url.rstrip("/")
        self.base_path = "/schedules"
        self.session = session or requests.Session()

    def create(
        self,
        name: Any = None,
        project_name: Any = None,
        cron_expression: Any = None,
        job_template: Any = None,
        max_runs: Any = None,
        **kwargs,
    ):
        """Create a new scheduled task."""
        path = f"{self.base_url}{self.base_path}"

        # Body data
        data: Dict[str, Any] = {
            "name": name,
            "project_name": project_name,
            "cron_expression": cron_expression,
            "job_template": job_template,
            "max_runs": max_runs,
        }
        # Merge unknown kwargs into data for POST/PUT
        if "POST" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "POST" in ["GET", "DELETE"]:
            response = self.session.request(
                "POST", path, params=data if data else None, **req_kwargs
            )
        elif "files" in req_kwargs:
            response = self.session.request(
                "POST", path, data=data if data else None, **req_kwargs
            )
        else:
            response = self.session.request(
                "POST", path, json=data if data else None, **req_kwargs
            )

        response.raise_for_status()
        return response.json()

    def list(self, project_name: Any = None, active_only: Any = None, **kwargs):
        """List all schedules."""
        path = f"{self.base_url}{self.base_path}"

        # Body data
        data: Dict[str, Any] = {
            "project_name": project_name,
            "active_only": active_only,
        }
        # Merge unknown kwargs into data for POST/PUT
        if "GET" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "GET" in ["GET", "DELETE"]:
            response = self.session.request(
                "GET", path, params=data if data else None, **req_kwargs
            )
        elif "files" in req_kwargs:
            response = self.session.request(
                "GET", path, data=data if data else None, **req_kwargs
            )
        else:
            response = self.session.request(
                "GET", path, json=data if data else None, **req_kwargs
            )

        response.raise_for_status()
        return response.json()

    def get(self, schedule_id: Any, **kwargs):
        """Get a specific schedule."""
        path = f"{self.base_url}{self.base_path}/{schedule_id}"
        for param in ["schedule_id"]:
            val = locals().get(param)
            if val is not None:
                path = path.replace(f"{{{param}}}", str(val))

        # Body data
        data: Dict[str, Any] = {}
        # Merge unknown kwargs into data for POST/PUT
        if "GET" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "GET" in ["GET", "DELETE"]:
            response = self.session.request(
                "GET", path, params=data if data else None, **req_kwargs
            )
        elif "files" in req_kwargs:
            response = self.session.request(
                "GET", path, data=data if data else None, **req_kwargs
            )
        else:
            response = self.session.request(
                "GET", path, json=data if data else None, **req_kwargs
            )

        response.raise_for_status()
        return response.json()

    def update(
        self,
        schedule_id: Any,
        cron_expression: Any = None,
        is_active: Any = None,
        job_template: Any = None,
        max_runs: Any = None,
        **kwargs,
    ):
        """Update a schedule."""
        path = f"{self.base_url}{self.base_path}/{schedule_id}"
        for param in ["schedule_id"]:
            val = locals().get(param)
            if val is not None:
                path = path.replace(f"{{{param}}}", str(val))

        # Body data
        data: Dict[str, Any] = {
            "cron_expression": cron_expression,
            "is_active": is_active,
            "job_template": job_template,
            "max_runs": max_runs,
        }
        # Merge unknown kwargs into data for POST/PUT
        if "PUT" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "PUT" in ["GET", "DELETE"]:
            response = self.session.request(
                "PUT", path, params=data if data else None, **req_kwargs
            )
        elif "files" in req_kwargs:
            response = self.session.request(
                "PUT", path, data=data if data else None, **req_kwargs
            )
        else:
            response = self.session.request(
                "PUT", path, json=data if data else None, **req_kwargs
            )

        response.raise_for_status()
        return response.json()

    def delete(self, schedule_id: Any, **kwargs):
        """Delete a schedule."""
        path = f"{self.base_url}{self.base_path}/{schedule_id}"
        for param in ["schedule_id"]:
            val = locals().get(param)
            if val is not None:
                path = path.replace(f"{{{param}}}", str(val))

        # Body data
        data: Dict[str, Any] = {}
        # Merge unknown kwargs into data for POST/PUT
        if "DELETE" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "DELETE" in ["GET", "DELETE"]:
            response = self.session.request(
                "DELETE", path, params=data if data else None, **req_kwargs
            )
        elif "files" in req_kwargs:
            response = self.session.request(
                "DELETE", path, data=data if data else None, **req_kwargs
            )
        else:
            response = self.session.request(
                "DELETE", path, json=data if data else None, **req_kwargs
            )

        response.raise_for_status()
        return response.json()

    def trigger(self, schedule_id: Any, **kwargs):
        """Manually trigger a schedule immediately."""
        path = f"{self.base_url}{self.base_path}/{schedule_id}/trigger"
        for param in ["schedule_id"]:
            val = locals().get(param)
            if val is not None:
                path = path.replace(f"{{{param}}}", str(val))

        # Body data
        data: Dict[str, Any] = {}
        # Merge unknown kwargs into data for POST/PUT
        if "POST" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "POST" in ["GET", "DELETE"]:
            response = self.session.request(
                "POST", path, params=data if data else None, **req_kwargs
            )
        elif "files" in req_kwargs:
            response = self.session.request(
                "POST", path, data=data if data else None, **req_kwargs
            )
        else:
            response = self.session.request(
                "POST", path, json=data if data else None, **req_kwargs
            )

        response.raise_for_status()
        return response.json()


class SecretsClient:
    def __init__(self, base_url: str, session: Any = None):
        self.base_url = base_url.rstrip("/")
        self.base_path = "/secrets"
        self.session = session or requests.Session()

    def set(
        self, project_name: Any = None, key: Any = None, value: Any = None, **kwargs
    ):
        """Store a project-scoped secret."""
        path = f"{self.base_url}{self.base_path}/set"

        # Body data
        data: Dict[str, Any] = {
            "project_name": project_name,
            "key": key,
            "value": value,
        }
        # Merge unknown kwargs into data for POST/PUT
        if "POST" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "POST" in ["GET", "DELETE"]:
            response = self.session.request(
                "POST", path, params=data if data else None, **req_kwargs
            )
        elif "files" in req_kwargs:
            response = self.session.request(
                "POST", path, data=data if data else None, **req_kwargs
            )
        else:
            response = self.session.request(
                "POST", path, json=data if data else None, **req_kwargs
            )

        response.raise_for_status()
        return response.json()

    def get(self, project_name: Any, **kwargs):
        """Get all secrets for a project."""
        path = f"{self.base_url}{self.base_path}/{project_name}"
        for param in ["project_name"]:
            val = locals().get(param)
            if val is not None:
                path = path.replace(f"{{{param}}}", str(val))

        # Body data
        data: Dict[str, Any] = {}
        # Merge unknown kwargs into data for POST/PUT
        if "GET" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "GET" in ["GET", "DELETE"]:
            response = self.session.request(
                "GET", path, params=data if data else None, **req_kwargs
            )
        elif "files" in req_kwargs:
            response = self.session.request(
                "GET", path, data=data if data else None, **req_kwargs
            )
        else:
            response = self.session.request(
                "GET", path, json=data if data else None, **req_kwargs
            )

        response.raise_for_status()
        return response.json()

    def delete(self, project_name: Any, key: Any, **kwargs):
        """Delete a specific project secret."""
        path = f"{self.base_url}{self.base_path}/{project_name}/{key}"
        for param in ["project_name", "key"]:
            val = locals().get(param)
            if val is not None:
                path = path.replace(f"{{{param}}}", str(val))

        # Body data
        data: Dict[str, Any] = {}
        # Merge unknown kwargs into data for POST/PUT
        if "DELETE" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "DELETE" in ["GET", "DELETE"]:
            response = self.session.request(
                "DELETE", path, params=data if data else None, **req_kwargs
            )
        elif "files" in req_kwargs:
            response = self.session.request(
                "DELETE", path, data=data if data else None, **req_kwargs
            )
        else:
            response = self.session.request(
                "DELETE", path, json=data if data else None, **req_kwargs
            )

        response.raise_for_status()
        return response.json()


class StateClient:
    def __init__(self, base_url: str, session: Any = None):
        self.base_url = base_url.rstrip("/")
        self.base_path = "/state"
        self.session = session or requests.Session()

    def set(self, project_name: Any, key: Any, value: Any = None, **kwargs):
        """Set a project-scoped key-value pair."""
        path = f"{self.base_url}{self.base_path}/{project_name}/{key}"
        for param in ["project_name", "key"]:
            val = locals().get(param)
            if val is not None:
                path = path.replace(f"{{{param}}}", str(val))

        # Body data
        data: Dict[str, Any] = {"value": value}
        # Merge unknown kwargs into data for POST/PUT
        if "POST" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "POST" in ["GET", "DELETE"]:
            response = self.session.request(
                "POST", path, params=data if data else None, **req_kwargs
            )
        elif "files" in req_kwargs:
            response = self.session.request(
                "POST", path, data=data if data else None, **req_kwargs
            )
        else:
            response = self.session.request(
                "POST", path, json=data if data else None, **req_kwargs
            )

        response.raise_for_status()
        return response.json()

    def get(self, project_name: Any, key: Any, **kwargs):
        """Get a project-scoped value."""
        path = f"{self.base_url}{self.base_path}/{project_name}/{key}"
        for param in ["project_name", "key"]:
            val = locals().get(param)
            if val is not None:
                path = path.replace(f"{{{param}}}", str(val))

        # Body data
        data: Dict[str, Any] = {}
        # Merge unknown kwargs into data for POST/PUT
        if "GET" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "GET" in ["GET", "DELETE"]:
            response = self.session.request(
                "GET", path, params=data if data else None, **req_kwargs
            )
        elif "files" in req_kwargs:
            response = self.session.request(
                "GET", path, data=data if data else None, **req_kwargs
            )
        else:
            response = self.session.request(
                "GET", path, json=data if data else None, **req_kwargs
            )

        response.raise_for_status()
        return response.json()

    def list(self, project_name: Any, **kwargs):
        """List all keys for a project."""
        path = f"{self.base_url}{self.base_path}/{project_name}"
        for param in ["project_name"]:
            val = locals().get(param)
            if val is not None:
                path = path.replace(f"{{{param}}}", str(val))

        # Body data
        data: Dict[str, Any] = {}
        # Merge unknown kwargs into data for POST/PUT
        if "GET" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "GET" in ["GET", "DELETE"]:
            response = self.session.request(
                "GET", path, params=data if data else None, **req_kwargs
            )
        elif "files" in req_kwargs:
            response = self.session.request(
                "GET", path, data=data if data else None, **req_kwargs
            )
        else:
            response = self.session.request(
                "GET", path, json=data if data else None, **req_kwargs
            )

        response.raise_for_status()
        return response.json()


class SwarmClient:
    def __init__(self, base_url: str, session: Any = None):
        self.base_url = base_url.rstrip("/")
        self.base_path = "/swarm"
        self.session = session or requests.Session()

    def announce(
        self,
        artifact_id: Any = None,
        worker_id: Any = None,
        piece_index: Any = None,
        ip_address: Any = None,
        port: Any = None,
        **kwargs,
    ):
        """Announce that an agent has a specific chunk of an artifact."""
        path = f"{self.base_url}{self.base_path}/announce"

        # Body data
        data: Dict[str, Any] = {
            "artifact_id": artifact_id,
            "worker_id": worker_id,
            "piece_index": piece_index,
            "ip_address": ip_address,
            "port": port,
        }
        # Merge unknown kwargs into data for POST/PUT
        if "POST" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "POST" in ["GET", "DELETE"]:
            response = self.session.request(
                "POST", path, params=data if data else None, **req_kwargs
            )
        elif "files" in req_kwargs:
            response = self.session.request(
                "POST", path, data=data if data else None, **req_kwargs
            )
        else:
            response = self.session.request(
                "POST", path, json=data if data else None, **req_kwargs
            )

        response.raise_for_status()
        return response.json()

    def bitfield(
        self,
        artifact_id: Any = None,
        worker_id: Any = None,
        pieces: Any = None,
        ip_address: Any = None,
        port: Any = None,
        **kwargs,
    ):
        """Announce multiple pieces owned by an agent."""
        path = f"{self.base_url}{self.base_path}/bitfield"

        # Body data
        data: Dict[str, Any] = {
            "artifact_id": artifact_id,
            "worker_id": worker_id,
            "pieces": pieces,
            "ip_address": ip_address,
            "port": port,
        }
        # Merge unknown kwargs into data for POST/PUT
        if "POST" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "POST" in ["GET", "DELETE"]:
            response = self.session.request(
                "POST", path, params=data if data else None, **req_kwargs
            )
        elif "files" in req_kwargs:
            response = self.session.request(
                "POST", path, data=data if data else None, **req_kwargs
            )
        else:
            response = self.session.request(
                "POST", path, json=data if data else None, **req_kwargs
            )

        response.raise_for_status()
        return response.json()

    def peers(self, artifact_id: Any, **kwargs):
        """Get a list of peers that have pieces of an artifact."""
        path = f"{self.base_url}{self.base_path}/{artifact_id}/peers"
        for param in ["artifact_id"]:
            val = locals().get(param)
            if val is not None:
                path = path.replace(f"{{{param}}}", str(val))

        # Body data
        data: Dict[str, Any] = {}
        # Merge unknown kwargs into data for POST/PUT
        if "GET" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "GET" in ["GET", "DELETE"]:
            response = self.session.request(
                "GET", path, params=data if data else None, **req_kwargs
            )
        elif "files" in req_kwargs:
            response = self.session.request(
                "GET", path, data=data if data else None, **req_kwargs
            )
        else:
            response = self.session.request(
                "GET", path, json=data if data else None, **req_kwargs
            )

        response.raise_for_status()
        return response.json()


class TaskClient:
    def __init__(self, base_url: str, session: Any = None):
        self.base_url = base_url.rstrip("/")
        self.base_path = "/task"
        self.session = session or requests.Session()

    def next(self, worker_id: Any = None, **kwargs):
        """Request the next available task for a specific worker."""
        path = f"{self.base_url}{self.base_path}/next"

        # Body data
        data: Dict[str, Any] = {"worker_id": worker_id}
        # Merge unknown kwargs into data for POST/PUT
        if "GET" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "GET" in ["GET", "DELETE"]:
            response = self.session.request(
                "GET", path, params=data if data else None, **req_kwargs
            )
        elif "files" in req_kwargs:
            response = self.session.request(
                "GET", path, data=data if data else None, **req_kwargs
            )
        else:
            response = self.session.request(
                "GET", path, json=data if data else None, **req_kwargs
            )

        response.raise_for_status()
        return response.json()

    def status(
        self,
        task_id: Any,
        status: Any = None,
        heartbeat: Any = None,
        exit_code: Any = None,
        progress: Any = None,
        progress_message: Any = None,
        failure_reason: Any = None,
        completion_status: Any = None,
        ready: Any = None,
        **kwargs,
    ):
        """Update the status of a specific task."""
        path = f"{self.base_url}{self.base_path}/{task_id}/status"
        for param in ["task_id"]:
            val = locals().get(param)
            if val is not None:
                path = path.replace(f"{{{param}}}", str(val))

        # Body data
        data: Dict[str, Any] = {
            "status": status,
            "heartbeat": heartbeat,
            "exit_code": exit_code,
            "progress": progress,
            "progress_message": progress_message,
            "failure_reason": failure_reason,
            "completion_status": completion_status,
            "ready": ready,
        }
        # Merge unknown kwargs into data for POST/PUT
        if "POST" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "POST" in ["GET", "DELETE"]:
            response = self.session.request(
                "POST", path, params=data if data else None, **req_kwargs
            )
        elif "files" in req_kwargs:
            response = self.session.request(
                "POST", path, data=data if data else None, **req_kwargs
            )
        else:
            response = self.session.request(
                "POST", path, json=data if data else None, **req_kwargs
            )

        response.raise_for_status()
        return response.json()

    def progress(self, task_id: Any, progress_pct: Any = None, **kwargs):
        """Report real-time progress for a task."""
        path = f"{self.base_url}{self.base_path}/{task_id}/progress"
        for param in ["task_id"]:
            val = locals().get(param)
            if val is not None:
                path = path.replace(f"{{{param}}}", str(val))

        # Body data
        data: Dict[str, Any] = {"progress_pct": progress_pct}
        # Merge unknown kwargs into data for POST/PUT
        if "POST" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "POST" in ["GET", "DELETE"]:
            response = self.session.request(
                "POST", path, params=data if data else None, **req_kwargs
            )
        elif "files" in req_kwargs:
            response = self.session.request(
                "POST", path, data=data if data else None, **req_kwargs
            )
        else:
            response = self.session.request(
                "POST", path, json=data if data else None, **req_kwargs
            )

        response.raise_for_status()
        return response.json()

    def submit(
        self,
        job_name: Any = None,
        project_name: Any = None,
        package_location: Any = None,
        version_hash: Any = None,
        assigned_node_id: Any = None,
        required_cpu_cores: Any = None,
        required_ram_gb: Any = None,
        required_gpu_type: Any = None,
        required_cuda_version: Any = None,
        required_rocm_version: Any = None,
        required_vram_gb: Any = None,
        affinity: Any = None,
        volumes: Any = None,
        artifacts: Any = None,
        ports: Any = None,
        env: Any = None,
        timeout_minutes: Any = None,
        execution_mode: Any = None,
        image: Any = None,
        restart_policy: Any = None,
        health_check: Any = None,
        health_endpoint: Any = None,
        master: Any = None,
        count: Any = None,
        depends_on: Any = None,
        max_parallel_tasks: Any = None,
        tasks: Any = None,
        **kwargs,
    ):
        """Submit a new job consisting of one or more tasks."""
        path = f"{self.base_url}{self.base_path}/submit"

        # Body data
        data: Dict[str, Any] = {
            "job_name": job_name,
            "project_name": project_name,
            "package_location": package_location,
            "version_hash": version_hash,
            "assigned_node_id": assigned_node_id,
            "required_cpu_cores": required_cpu_cores,
            "required_ram_gb": required_ram_gb,
            "required_gpu_type": required_gpu_type,
            "required_cuda_version": required_cuda_version,
            "required_rocm_version": required_rocm_version,
            "required_vram_gb": required_vram_gb,
            "affinity": affinity,
            "volumes": volumes,
            "artifacts": artifacts,
            "ports": ports,
            "env": env,
            "timeout_minutes": timeout_minutes,
            "execution_mode": execution_mode,
            "image": image,
            "restart_policy": restart_policy,
            "health_check": health_check,
            "health_endpoint": health_endpoint,
            "master": master,
            "count": count,
            "depends_on": depends_on,
            "max_parallel_tasks": max_parallel_tasks,
            "tasks": tasks,
        }
        # Merge unknown kwargs into data for POST/PUT
        if "POST" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "POST" in ["GET", "DELETE"]:
            response = self.session.request(
                "POST", path, params=data if data else None, **req_kwargs
            )
        elif "files" in req_kwargs:
            response = self.session.request(
                "POST", path, data=data if data else None, **req_kwargs
            )
        else:
            response = self.session.request(
                "POST", path, json=data if data else None, **req_kwargs
            )

        response.raise_for_status()
        return response.json()

    def metadata(self, project_name: Any, **kwargs):
        """Get metadata for a specific project via the /task alias."""
        path = f"{self.base_url}{self.base_path}/jobs/{project_name}/metadata"
        for param in ["project_name"]:
            val = locals().get(param)
            if val is not None:
                path = path.replace(f"{{{param}}}", str(val))

        # Body data
        data: Dict[str, Any] = {}
        # Merge unknown kwargs into data for POST/PUT
        if "GET" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "GET" in ["GET", "DELETE"]:
            response = self.session.request(
                "GET", path, params=data if data else None, **req_kwargs
            )
        elif "files" in req_kwargs:
            response = self.session.request(
                "GET", path, data=data if data else None, **req_kwargs
            )
        else:
            response = self.session.request(
                "GET", path, json=data if data else None, **req_kwargs
            )

        response.raise_for_status()
        return response.json()

    def list(
        self, limit: Any = None, project_name: Any = None, status: Any = None, **kwargs
    ):
        """List tasks with optional filters."""
        path = f"{self.base_url}{self.base_path}/tasks"

        # Body data
        data: Dict[str, Any] = {
            "limit": limit,
            "project_name": project_name,
            "status": status,
        }
        # Merge unknown kwargs into data for POST/PUT
        if "GET" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "GET" in ["GET", "DELETE"]:
            response = self.session.request(
                "GET", path, params=data if data else None, **req_kwargs
            )
        elif "files" in req_kwargs:
            response = self.session.request(
                "GET", path, data=data if data else None, **req_kwargs
            )
        else:
            response = self.session.request(
                "GET", path, json=data if data else None, **req_kwargs
            )

        response.raise_for_status()
        return response.json()

    def topology(self, **kwargs):
        """Get task dependency graph and worker assignments."""
        path = f"{self.base_url}{self.base_path}/topology"

        # Body data
        data: Dict[str, Any] = {}
        # Merge unknown kwargs into data for POST/PUT
        if "GET" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "GET" in ["GET", "DELETE"]:
            response = self.session.request(
                "GET", path, params=data if data else None, **req_kwargs
            )
        elif "files" in req_kwargs:
            response = self.session.request(
                "GET", path, data=data if data else None, **req_kwargs
            )
        else:
            response = self.session.request(
                "GET", path, json=data if data else None, **req_kwargs
            )

        response.raise_for_status()
        return response.json()


# Async Clients (aiohttp)
class AsyncArtifactClient:
    def __init__(self, base_url: str, session: Any):
        self.base_url = base_url.rstrip("/")
        self.base_path = "/artifact"
        self.session = session

    async def upload(self, sub_dir: Any = None, **kwargs):
        """Upload an artifact with optional sub-directory support."""
        path = f"{self.base_url}{self.base_path}/upload"

        # Body data
        data: Dict[str, Any] = {"sub_dir": sub_dir}
        # Merge unknown kwargs into data for POST/PUT
        if "POST" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "POST" in ["GET", "DELETE"]:
            async with self.session.request(
                "POST", path, params=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        elif "files" in req_kwargs:
            async with self.session.request(
                "POST",
                path,
                data=req_kwargs.get("files"),
                **{k: v for k, v in req_kwargs.items() if k != "files"},
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        else:
            async with self.session.request(
                "POST", path, json=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()

    async def download(self, path: Any, **kwargs):
        """Download a specific artifact."""
        path = f"{self.base_url}{self.base_path}/download/{path}"
        for param in ["path"]:
            val = locals().get(param)
            if val is not None:
                path = path.replace(f"{{{param}}}", str(val))

        # Body data
        data: Dict[str, Any] = {}
        # Merge unknown kwargs into data for POST/PUT
        if "GET" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "GET" in ["GET", "DELETE"]:
            async with self.session.request(
                "GET", path, params=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        elif "files" in req_kwargs:
            async with self.session.request(
                "GET",
                path,
                data=req_kwargs.get("files"),
                **{k: v for k, v in req_kwargs.items() if k != "files"},
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        else:
            async with self.session.request(
                "GET", path, json=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()

    async def list(self, **kwargs):
        """List all artifacts."""
        path = f"{self.base_url}{self.base_path}/list"

        # Body data
        data: Dict[str, Any] = {}
        # Merge unknown kwargs into data for POST/PUT
        if "GET" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "GET" in ["GET", "DELETE"]:
            async with self.session.request(
                "GET", path, params=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        elif "files" in req_kwargs:
            async with self.session.request(
                "GET",
                path,
                data=req_kwargs.get("files"),
                **{k: v for k, v in req_kwargs.items() if k != "files"},
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        else:
            async with self.session.request(
                "GET", path, json=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()


class AsyncJobClient:
    def __init__(self, base_url: str, session: Any):
        self.base_url = base_url.rstrip("/")
        self.base_path = "/jobs"
        self.session = session

    async def metadata(self, project_name: Any, **kwargs):
        """Get metadata for a specific project."""
        path = f"{self.base_url}{self.base_path}/{project_name}/metadata"
        for param in ["project_name"]:
            val = locals().get(param)
            if val is not None:
                path = path.replace(f"{{{param}}}", str(val))

        # Body data
        data: Dict[str, Any] = {}
        # Merge unknown kwargs into data for POST/PUT
        if "GET" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "GET" in ["GET", "DELETE"]:
            async with self.session.request(
                "GET", path, params=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        elif "files" in req_kwargs:
            async with self.session.request(
                "GET",
                path,
                data=req_kwargs.get("files"),
                **{k: v for k, v in req_kwargs.items() if k != "files"},
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        else:
            async with self.session.request(
                "GET", path, json=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()

    async def update_metadata(
        self,
        project_name: Any,
        latest_hash: Any = None,
        version_hash: Any = None,
        package_url: Any = None,
        package_location: Any = None,
        **kwargs,
    ):
        """Update the latest package metadata for a project."""
        path = f"{self.base_url}{self.base_path}/{project_name}/metadata"
        for param in ["project_name"]:
            val = locals().get(param)
            if val is not None:
                path = path.replace(f"{{{param}}}", str(val))

        # Body data
        data: Dict[str, Any] = {
            "latest_hash": latest_hash,
            "version_hash": version_hash,
            "package_url": package_url,
            "package_location": package_location,
        }
        # Merge unknown kwargs into data for POST/PUT
        if "POST" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "POST" in ["GET", "DELETE"]:
            async with self.session.request(
                "POST", path, params=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        elif "files" in req_kwargs:
            async with self.session.request(
                "POST",
                path,
                data=req_kwargs.get("files"),
                **{k: v for k, v in req_kwargs.items() if k != "files"},
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        else:
            async with self.session.request(
                "POST", path, json=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()

    async def upload(
        self,
        project_name: Any = None,
        version_hash: Any = None,
        package: Any = None,
        **kwargs,
    ):
        """Upload a package directly to the server-hosted job store."""
        path = f"{self.base_url}{self.base_path}/upload"

        # Body data
        data: Dict[str, Any] = {
            "project_name": project_name,
            "version_hash": version_hash,
            "package": package,
        }
        # Merge unknown kwargs into data for POST/PUT
        if "POST" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "POST" in ["GET", "DELETE"]:
            async with self.session.request(
                "POST", path, params=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        elif "files" in req_kwargs:
            async with self.session.request(
                "POST",
                path,
                data=req_kwargs.get("files"),
                **{k: v for k, v in req_kwargs.items() if k != "files"},
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        else:
            async with self.session.request(
                "POST", path, json=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()


class AsyncLogClient:
    def __init__(self, base_url: str, session: Any):
        self.base_url = base_url.rstrip("/")
        self.base_path = "/log"
        self.session = session

    async def append(self, task_id: Any, log_line: Any = None, **kwargs):
        """Append logs to a specific task."""
        path = f"{self.base_url}{self.base_path}/{task_id}/append"
        for param in ["task_id"]:
            val = locals().get(param)
            if val is not None:
                path = path.replace(f"{{{param}}}", str(val))

        # Body data
        data: Dict[str, Any] = {"log_line": log_line}
        # Merge unknown kwargs into data for POST/PUT
        if "POST" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "POST" in ["GET", "DELETE"]:
            async with self.session.request(
                "POST", path, params=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        elif "files" in req_kwargs:
            async with self.session.request(
                "POST",
                path,
                data=req_kwargs.get("files"),
                **{k: v for k, v in req_kwargs.items() if k != "files"},
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        else:
            async with self.session.request(
                "POST", path, json=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()

    async def get(self, task_id: Any, **kwargs):
        """Retrieve full logs for a task."""
        path = f"{self.base_url}{self.base_path}/{task_id}"
        for param in ["task_id"]:
            val = locals().get(param)
            if val is not None:
                path = path.replace(f"{{{param}}}", str(val))

        # Body data
        data: Dict[str, Any] = {}
        # Merge unknown kwargs into data for POST/PUT
        if "GET" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "GET" in ["GET", "DELETE"]:
            async with self.session.request(
                "GET", path, params=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        elif "files" in req_kwargs:
            async with self.session.request(
                "GET",
                path,
                data=req_kwargs.get("files"),
                **{k: v for k, v in req_kwargs.items() if k != "files"},
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        else:
            async with self.session.request(
                "GET", path, json=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()


class AsyncMessageClient:
    def __init__(self, base_url: str, session: Any):
        self.base_url = base_url.rstrip("/")
        self.base_path = "/message"
        self.session = session

    async def publish(
        self, project_name: Any, channel: Any, payload: Any = None, **kwargs
    ):
        """Publish a message to a project channel."""
        path = f"{self.base_url}{self.base_path}/{project_name}/{channel}"
        for param in ["project_name", "channel"]:
            val = locals().get(param)
            if val is not None:
                path = path.replace(f"{{{param}}}", str(val))

        # Body data
        data: Dict[str, Any] = {"payload": payload}
        # Merge unknown kwargs into data for POST/PUT
        if "POST" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "POST" in ["GET", "DELETE"]:
            async with self.session.request(
                "POST", path, params=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        elif "files" in req_kwargs:
            async with self.session.request(
                "POST",
                path,
                data=req_kwargs.get("files"),
                **{k: v for k, v in req_kwargs.items() if k != "files"},
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        else:
            async with self.session.request(
                "POST", path, json=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()

    async def subscribe(
        self, project_name: Any, channel: Any, last_id: Any = None, **kwargs
    ):
        """Receive messages from a project channel (long-polling)."""
        path = f"{self.base_url}{self.base_path}/{project_name}/{channel}"
        for param in ["project_name", "channel"]:
            val = locals().get(param)
            if val is not None:
                path = path.replace(f"{{{param}}}", str(val))

        # Body data
        data: Dict[str, Any] = {"last_id": last_id}
        # Merge unknown kwargs into data for POST/PUT
        if "GET" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "GET" in ["GET", "DELETE"]:
            async with self.session.request(
                "GET", path, params=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        elif "files" in req_kwargs:
            async with self.session.request(
                "GET",
                path,
                data=req_kwargs.get("files"),
                **{k: v for k, v in req_kwargs.items() if k != "files"},
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        else:
            async with self.session.request(
                "GET", path, json=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()


class AsyncNodeClient:
    def __init__(self, base_url: str, session: Any):
        self.base_url = base_url.rstrip("/")
        self.base_path = "/node"
        self.session = session

    async def register(
        self,
        worker_id: Any = None,
        hostname: Any = None,
        ip_address: Any = None,
        ram_gb: Any = None,
        storage_gb: Any = None,
        cpu_cores: Any = None,
        gpu_manufacturer: Any = None,
        gpu_class: Any = None,
        vram_gb: Any = None,
        available_vram_gb: Any = None,
        cuda_version: Any = None,
        rocm_version: Any = None,
        sagent_version: Any = None,
        labels: Any = None,
        capabilities: Any = None,
        macos_vms: Any = None,
        cpu_speed_ghz: Any = None,
        gpu_speed_mhz: Any = None,
        memory_bandwidth_gbps: Any = None,
        additional_info: Any = None,
        **kwargs,
    ):
        """Initial registration of the Sagent node with the Server."""
        path = f"{self.base_url}{self.base_path}/register"

        # Body data
        data: Dict[str, Any] = {
            "worker_id": worker_id,
            "hostname": hostname,
            "ip_address": ip_address,
            "ram_gb": ram_gb,
            "storage_gb": storage_gb,
            "cpu_cores": cpu_cores,
            "gpu_manufacturer": gpu_manufacturer,
            "gpu_class": gpu_class,
            "vram_gb": vram_gb,
            "available_vram_gb": available_vram_gb,
            "cuda_version": cuda_version,
            "rocm_version": rocm_version,
            "sagent_version": sagent_version,
            "labels": labels,
            "capabilities": capabilities,
            "macos_vms": macos_vms,
            "cpu_speed_ghz": cpu_speed_ghz,
            "gpu_speed_mhz": gpu_speed_mhz,
            "memory_bandwidth_gbps": memory_bandwidth_gbps,
            "additional_info": additional_info,
        }
        # Merge unknown kwargs into data for POST/PUT
        if "POST" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "POST" in ["GET", "DELETE"]:
            async with self.session.request(
                "POST", path, params=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        elif "files" in req_kwargs:
            async with self.session.request(
                "POST",
                path,
                data=req_kwargs.get("files"),
                **{k: v for k, v in req_kwargs.items() if k != "files"},
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        else:
            async with self.session.request(
                "POST", path, json=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()

    async def metrics(self, **kwargs):
        """Prometheus-formatted metrics for the node."""
        path = f"{self.base_url}{self.base_path}/metrics"

        # Body data
        data: Dict[str, Any] = {}
        # Merge unknown kwargs into data for POST/PUT
        if "GET" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "GET" in ["GET", "DELETE"]:
            async with self.session.request(
                "GET", path, params=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        elif "files" in req_kwargs:
            async with self.session.request(
                "GET",
                path,
                data=req_kwargs.get("files"),
                **{k: v for k, v in req_kwargs.items() if k != "files"},
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        else:
            async with self.session.request(
                "GET", path, json=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()

    async def list(self, **kwargs):
        """List all registered nodes."""
        path = f"{self.base_url}{self.base_path}/hosts"

        # Body data
        data: Dict[str, Any] = {}
        # Merge unknown kwargs into data for POST/PUT
        if "GET" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "GET" in ["GET", "DELETE"]:
            async with self.session.request(
                "GET", path, params=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        elif "files" in req_kwargs:
            async with self.session.request(
                "GET",
                path,
                data=req_kwargs.get("files"),
                **{k: v for k, v in req_kwargs.items() if k != "files"},
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        else:
            async with self.session.request(
                "GET", path, json=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()

    async def topology(self, **kwargs):
        """Return network connectivity map of all active nodes."""
        path = f"{self.base_url}{self.base_path}/topology"

        # Body data
        data: Dict[str, Any] = {}
        # Merge unknown kwargs into data for POST/PUT
        if "GET" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "GET" in ["GET", "DELETE"]:
            async with self.session.request(
                "GET", path, params=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        elif "files" in req_kwargs:
            async with self.session.request(
                "GET",
                path,
                data=req_kwargs.get("files"),
                **{k: v for k, v in req_kwargs.items() if k != "files"},
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        else:
            async with self.session.request(
                "GET", path, json=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()

    async def metrics_history(self, worker_id: Any, minutes: Any = None, **kwargs):
        """Return historical performance metrics for a specific node."""
        path = f"{self.base_url}{self.base_path}/{worker_id}/metrics/history"
        for param in ["worker_id"]:
            val = locals().get(param)
            if val is not None:
                path = path.replace(f"{{{param}}}", str(val))

        # Body data
        data: Dict[str, Any] = {"minutes": minutes}
        # Merge unknown kwargs into data for POST/PUT
        if "GET" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "GET" in ["GET", "DELETE"]:
            async with self.session.request(
                "GET", path, params=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        elif "files" in req_kwargs:
            async with self.session.request(
                "GET",
                path,
                data=req_kwargs.get("files"),
                **{k: v for k, v in req_kwargs.items() if k != "files"},
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        else:
            async with self.session.request(
                "GET", path, json=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()

    async def deactivate(self, worker_id: Any, **kwargs):
        """Permanently delete a node from the database."""
        path = f"{self.base_url}{self.base_path}/{worker_id}"
        for param in ["worker_id"]:
            val = locals().get(param)
            if val is not None:
                path = path.replace(f"{{{param}}}", str(val))

        # Body data
        data: Dict[str, Any] = {}
        # Merge unknown kwargs into data for POST/PUT
        if "DELETE" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "DELETE" in ["GET", "DELETE"]:
            async with self.session.request(
                "DELETE", path, params=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        elif "files" in req_kwargs:
            async with self.session.request(
                "DELETE",
                path,
                data=req_kwargs.get("files"),
                **{k: v for k, v in req_kwargs.items() if k != "files"},
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        else:
            async with self.session.request(
                "DELETE", path, json=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()


class AsyncScheduleClient:
    def __init__(self, base_url: str, session: Any):
        self.base_url = base_url.rstrip("/")
        self.base_path = "/schedules"
        self.session = session

    async def create(
        self,
        name: Any = None,
        project_name: Any = None,
        cron_expression: Any = None,
        job_template: Any = None,
        max_runs: Any = None,
        **kwargs,
    ):
        """Create a new scheduled task."""
        path = f"{self.base_url}{self.base_path}"

        # Body data
        data: Dict[str, Any] = {
            "name": name,
            "project_name": project_name,
            "cron_expression": cron_expression,
            "job_template": job_template,
            "max_runs": max_runs,
        }
        # Merge unknown kwargs into data for POST/PUT
        if "POST" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "POST" in ["GET", "DELETE"]:
            async with self.session.request(
                "POST", path, params=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        elif "files" in req_kwargs:
            async with self.session.request(
                "POST",
                path,
                data=req_kwargs.get("files"),
                **{k: v for k, v in req_kwargs.items() if k != "files"},
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        else:
            async with self.session.request(
                "POST", path, json=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()

    async def list(self, project_name: Any = None, active_only: Any = None, **kwargs):
        """List all schedules."""
        path = f"{self.base_url}{self.base_path}"

        # Body data
        data: Dict[str, Any] = {
            "project_name": project_name,
            "active_only": active_only,
        }
        # Merge unknown kwargs into data for POST/PUT
        if "GET" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "GET" in ["GET", "DELETE"]:
            async with self.session.request(
                "GET", path, params=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        elif "files" in req_kwargs:
            async with self.session.request(
                "GET",
                path,
                data=req_kwargs.get("files"),
                **{k: v for k, v in req_kwargs.items() if k != "files"},
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        else:
            async with self.session.request(
                "GET", path, json=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()

    async def get(self, schedule_id: Any, **kwargs):
        """Get a specific schedule."""
        path = f"{self.base_url}{self.base_path}/{schedule_id}"
        for param in ["schedule_id"]:
            val = locals().get(param)
            if val is not None:
                path = path.replace(f"{{{param}}}", str(val))

        # Body data
        data: Dict[str, Any] = {}
        # Merge unknown kwargs into data for POST/PUT
        if "GET" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "GET" in ["GET", "DELETE"]:
            async with self.session.request(
                "GET", path, params=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        elif "files" in req_kwargs:
            async with self.session.request(
                "GET",
                path,
                data=req_kwargs.get("files"),
                **{k: v for k, v in req_kwargs.items() if k != "files"},
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        else:
            async with self.session.request(
                "GET", path, json=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()

    async def update(
        self,
        schedule_id: Any,
        cron_expression: Any = None,
        is_active: Any = None,
        job_template: Any = None,
        max_runs: Any = None,
        **kwargs,
    ):
        """Update a schedule."""
        path = f"{self.base_url}{self.base_path}/{schedule_id}"
        for param in ["schedule_id"]:
            val = locals().get(param)
            if val is not None:
                path = path.replace(f"{{{param}}}", str(val))

        # Body data
        data: Dict[str, Any] = {
            "cron_expression": cron_expression,
            "is_active": is_active,
            "job_template": job_template,
            "max_runs": max_runs,
        }
        # Merge unknown kwargs into data for POST/PUT
        if "PUT" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "PUT" in ["GET", "DELETE"]:
            async with self.session.request(
                "PUT", path, params=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        elif "files" in req_kwargs:
            async with self.session.request(
                "PUT",
                path,
                data=req_kwargs.get("files"),
                **{k: v for k, v in req_kwargs.items() if k != "files"},
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        else:
            async with self.session.request(
                "PUT", path, json=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()

    async def delete(self, schedule_id: Any, **kwargs):
        """Delete a schedule."""
        path = f"{self.base_url}{self.base_path}/{schedule_id}"
        for param in ["schedule_id"]:
            val = locals().get(param)
            if val is not None:
                path = path.replace(f"{{{param}}}", str(val))

        # Body data
        data: Dict[str, Any] = {}
        # Merge unknown kwargs into data for POST/PUT
        if "DELETE" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "DELETE" in ["GET", "DELETE"]:
            async with self.session.request(
                "DELETE", path, params=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        elif "files" in req_kwargs:
            async with self.session.request(
                "DELETE",
                path,
                data=req_kwargs.get("files"),
                **{k: v for k, v in req_kwargs.items() if k != "files"},
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        else:
            async with self.session.request(
                "DELETE", path, json=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()

    async def trigger(self, schedule_id: Any, **kwargs):
        """Manually trigger a schedule immediately."""
        path = f"{self.base_url}{self.base_path}/{schedule_id}/trigger"
        for param in ["schedule_id"]:
            val = locals().get(param)
            if val is not None:
                path = path.replace(f"{{{param}}}", str(val))

        # Body data
        data: Dict[str, Any] = {}
        # Merge unknown kwargs into data for POST/PUT
        if "POST" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "POST" in ["GET", "DELETE"]:
            async with self.session.request(
                "POST", path, params=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        elif "files" in req_kwargs:
            async with self.session.request(
                "POST",
                path,
                data=req_kwargs.get("files"),
                **{k: v for k, v in req_kwargs.items() if k != "files"},
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        else:
            async with self.session.request(
                "POST", path, json=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()


class AsyncSecretsClient:
    def __init__(self, base_url: str, session: Any):
        self.base_url = base_url.rstrip("/")
        self.base_path = "/secrets"
        self.session = session

    async def set(
        self, project_name: Any = None, key: Any = None, value: Any = None, **kwargs
    ):
        """Store a project-scoped secret."""
        path = f"{self.base_url}{self.base_path}/set"

        # Body data
        data: Dict[str, Any] = {
            "project_name": project_name,
            "key": key,
            "value": value,
        }
        # Merge unknown kwargs into data for POST/PUT
        if "POST" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "POST" in ["GET", "DELETE"]:
            async with self.session.request(
                "POST", path, params=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        elif "files" in req_kwargs:
            async with self.session.request(
                "POST",
                path,
                data=req_kwargs.get("files"),
                **{k: v for k, v in req_kwargs.items() if k != "files"},
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        else:
            async with self.session.request(
                "POST", path, json=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()

    async def get(self, project_name: Any, **kwargs):
        """Get all secrets for a project."""
        path = f"{self.base_url}{self.base_path}/{project_name}"
        for param in ["project_name"]:
            val = locals().get(param)
            if val is not None:
                path = path.replace(f"{{{param}}}", str(val))

        # Body data
        data: Dict[str, Any] = {}
        # Merge unknown kwargs into data for POST/PUT
        if "GET" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "GET" in ["GET", "DELETE"]:
            async with self.session.request(
                "GET", path, params=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        elif "files" in req_kwargs:
            async with self.session.request(
                "GET",
                path,
                data=req_kwargs.get("files"),
                **{k: v for k, v in req_kwargs.items() if k != "files"},
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        else:
            async with self.session.request(
                "GET", path, json=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()

    async def delete(self, project_name: Any, key: Any, **kwargs):
        """Delete a specific project secret."""
        path = f"{self.base_url}{self.base_path}/{project_name}/{key}"
        for param in ["project_name", "key"]:
            val = locals().get(param)
            if val is not None:
                path = path.replace(f"{{{param}}}", str(val))

        # Body data
        data: Dict[str, Any] = {}
        # Merge unknown kwargs into data for POST/PUT
        if "DELETE" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "DELETE" in ["GET", "DELETE"]:
            async with self.session.request(
                "DELETE", path, params=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        elif "files" in req_kwargs:
            async with self.session.request(
                "DELETE",
                path,
                data=req_kwargs.get("files"),
                **{k: v for k, v in req_kwargs.items() if k != "files"},
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        else:
            async with self.session.request(
                "DELETE", path, json=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()


class AsyncStateClient:
    def __init__(self, base_url: str, session: Any):
        self.base_url = base_url.rstrip("/")
        self.base_path = "/state"
        self.session = session

    async def set(self, project_name: Any, key: Any, value: Any = None, **kwargs):
        """Set a project-scoped key-value pair."""
        path = f"{self.base_url}{self.base_path}/{project_name}/{key}"
        for param in ["project_name", "key"]:
            val = locals().get(param)
            if val is not None:
                path = path.replace(f"{{{param}}}", str(val))

        # Body data
        data: Dict[str, Any] = {"value": value}
        # Merge unknown kwargs into data for POST/PUT
        if "POST" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "POST" in ["GET", "DELETE"]:
            async with self.session.request(
                "POST", path, params=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        elif "files" in req_kwargs:
            async with self.session.request(
                "POST",
                path,
                data=req_kwargs.get("files"),
                **{k: v for k, v in req_kwargs.items() if k != "files"},
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        else:
            async with self.session.request(
                "POST", path, json=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()

    async def get(self, project_name: Any, key: Any, **kwargs):
        """Get a project-scoped value."""
        path = f"{self.base_url}{self.base_path}/{project_name}/{key}"
        for param in ["project_name", "key"]:
            val = locals().get(param)
            if val is not None:
                path = path.replace(f"{{{param}}}", str(val))

        # Body data
        data: Dict[str, Any] = {}
        # Merge unknown kwargs into data for POST/PUT
        if "GET" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "GET" in ["GET", "DELETE"]:
            async with self.session.request(
                "GET", path, params=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        elif "files" in req_kwargs:
            async with self.session.request(
                "GET",
                path,
                data=req_kwargs.get("files"),
                **{k: v for k, v in req_kwargs.items() if k != "files"},
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        else:
            async with self.session.request(
                "GET", path, json=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()

    async def list(self, project_name: Any, **kwargs):
        """List all keys for a project."""
        path = f"{self.base_url}{self.base_path}/{project_name}"
        for param in ["project_name"]:
            val = locals().get(param)
            if val is not None:
                path = path.replace(f"{{{param}}}", str(val))

        # Body data
        data: Dict[str, Any] = {}
        # Merge unknown kwargs into data for POST/PUT
        if "GET" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "GET" in ["GET", "DELETE"]:
            async with self.session.request(
                "GET", path, params=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        elif "files" in req_kwargs:
            async with self.session.request(
                "GET",
                path,
                data=req_kwargs.get("files"),
                **{k: v for k, v in req_kwargs.items() if k != "files"},
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        else:
            async with self.session.request(
                "GET", path, json=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()


class AsyncSwarmClient:
    def __init__(self, base_url: str, session: Any):
        self.base_url = base_url.rstrip("/")
        self.base_path = "/swarm"
        self.session = session

    async def announce(
        self,
        artifact_id: Any = None,
        worker_id: Any = None,
        piece_index: Any = None,
        ip_address: Any = None,
        port: Any = None,
        **kwargs,
    ):
        """Announce that an agent has a specific chunk of an artifact."""
        path = f"{self.base_url}{self.base_path}/announce"

        # Body data
        data: Dict[str, Any] = {
            "artifact_id": artifact_id,
            "worker_id": worker_id,
            "piece_index": piece_index,
            "ip_address": ip_address,
            "port": port,
        }
        # Merge unknown kwargs into data for POST/PUT
        if "POST" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "POST" in ["GET", "DELETE"]:
            async with self.session.request(
                "POST", path, params=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        elif "files" in req_kwargs:
            async with self.session.request(
                "POST",
                path,
                data=req_kwargs.get("files"),
                **{k: v for k, v in req_kwargs.items() if k != "files"},
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        else:
            async with self.session.request(
                "POST", path, json=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()

    async def bitfield(
        self,
        artifact_id: Any = None,
        worker_id: Any = None,
        pieces: Any = None,
        ip_address: Any = None,
        port: Any = None,
        **kwargs,
    ):
        """Announce multiple pieces owned by an agent."""
        path = f"{self.base_url}{self.base_path}/bitfield"

        # Body data
        data: Dict[str, Any] = {
            "artifact_id": artifact_id,
            "worker_id": worker_id,
            "pieces": pieces,
            "ip_address": ip_address,
            "port": port,
        }
        # Merge unknown kwargs into data for POST/PUT
        if "POST" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "POST" in ["GET", "DELETE"]:
            async with self.session.request(
                "POST", path, params=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        elif "files" in req_kwargs:
            async with self.session.request(
                "POST",
                path,
                data=req_kwargs.get("files"),
                **{k: v for k, v in req_kwargs.items() if k != "files"},
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        else:
            async with self.session.request(
                "POST", path, json=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()

    async def peers(self, artifact_id: Any, **kwargs):
        """Get a list of peers that have pieces of an artifact."""
        path = f"{self.base_url}{self.base_path}/{artifact_id}/peers"
        for param in ["artifact_id"]:
            val = locals().get(param)
            if val is not None:
                path = path.replace(f"{{{param}}}", str(val))

        # Body data
        data: Dict[str, Any] = {}
        # Merge unknown kwargs into data for POST/PUT
        if "GET" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "GET" in ["GET", "DELETE"]:
            async with self.session.request(
                "GET", path, params=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        elif "files" in req_kwargs:
            async with self.session.request(
                "GET",
                path,
                data=req_kwargs.get("files"),
                **{k: v for k, v in req_kwargs.items() if k != "files"},
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        else:
            async with self.session.request(
                "GET", path, json=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()


class AsyncTaskClient:
    def __init__(self, base_url: str, session: Any):
        self.base_url = base_url.rstrip("/")
        self.base_path = "/task"
        self.session = session

    async def next(self, worker_id: Any = None, **kwargs):
        """Request the next available task for a specific worker."""
        path = f"{self.base_url}{self.base_path}/next"

        # Body data
        data: Dict[str, Any] = {"worker_id": worker_id}
        # Merge unknown kwargs into data for POST/PUT
        if "GET" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "GET" in ["GET", "DELETE"]:
            async with self.session.request(
                "GET", path, params=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        elif "files" in req_kwargs:
            async with self.session.request(
                "GET",
                path,
                data=req_kwargs.get("files"),
                **{k: v for k, v in req_kwargs.items() if k != "files"},
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        else:
            async with self.session.request(
                "GET", path, json=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()

    async def status(
        self,
        task_id: Any,
        status: Any = None,
        heartbeat: Any = None,
        exit_code: Any = None,
        progress: Any = None,
        progress_message: Any = None,
        failure_reason: Any = None,
        completion_status: Any = None,
        ready: Any = None,
        **kwargs,
    ):
        """Update the status of a specific task."""
        path = f"{self.base_url}{self.base_path}/{task_id}/status"
        for param in ["task_id"]:
            val = locals().get(param)
            if val is not None:
                path = path.replace(f"{{{param}}}", str(val))

        # Body data
        data: Dict[str, Any] = {
            "status": status,
            "heartbeat": heartbeat,
            "exit_code": exit_code,
            "progress": progress,
            "progress_message": progress_message,
            "failure_reason": failure_reason,
            "completion_status": completion_status,
            "ready": ready,
        }
        # Merge unknown kwargs into data for POST/PUT
        if "POST" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "POST" in ["GET", "DELETE"]:
            async with self.session.request(
                "POST", path, params=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        elif "files" in req_kwargs:
            async with self.session.request(
                "POST",
                path,
                data=req_kwargs.get("files"),
                **{k: v for k, v in req_kwargs.items() if k != "files"},
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        else:
            async with self.session.request(
                "POST", path, json=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()

    async def progress(self, task_id: Any, progress_pct: Any = None, **kwargs):
        """Report real-time progress for a task."""
        path = f"{self.base_url}{self.base_path}/{task_id}/progress"
        for param in ["task_id"]:
            val = locals().get(param)
            if val is not None:
                path = path.replace(f"{{{param}}}", str(val))

        # Body data
        data: Dict[str, Any] = {"progress_pct": progress_pct}
        # Merge unknown kwargs into data for POST/PUT
        if "POST" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "POST" in ["GET", "DELETE"]:
            async with self.session.request(
                "POST", path, params=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        elif "files" in req_kwargs:
            async with self.session.request(
                "POST",
                path,
                data=req_kwargs.get("files"),
                **{k: v for k, v in req_kwargs.items() if k != "files"},
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        else:
            async with self.session.request(
                "POST", path, json=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()

    async def submit(
        self,
        job_name: Any = None,
        project_name: Any = None,
        package_location: Any = None,
        version_hash: Any = None,
        assigned_node_id: Any = None,
        required_cpu_cores: Any = None,
        required_ram_gb: Any = None,
        required_gpu_type: Any = None,
        required_cuda_version: Any = None,
        required_rocm_version: Any = None,
        required_vram_gb: Any = None,
        affinity: Any = None,
        volumes: Any = None,
        artifacts: Any = None,
        ports: Any = None,
        env: Any = None,
        timeout_minutes: Any = None,
        execution_mode: Any = None,
        image: Any = None,
        restart_policy: Any = None,
        health_check: Any = None,
        health_endpoint: Any = None,
        master: Any = None,
        count: Any = None,
        depends_on: Any = None,
        max_parallel_tasks: Any = None,
        tasks: Any = None,
        **kwargs,
    ):
        """Submit a new job consisting of one or more tasks."""
        path = f"{self.base_url}{self.base_path}/submit"

        # Body data
        data: Dict[str, Any] = {
            "job_name": job_name,
            "project_name": project_name,
            "package_location": package_location,
            "version_hash": version_hash,
            "assigned_node_id": assigned_node_id,
            "required_cpu_cores": required_cpu_cores,
            "required_ram_gb": required_ram_gb,
            "required_gpu_type": required_gpu_type,
            "required_cuda_version": required_cuda_version,
            "required_rocm_version": required_rocm_version,
            "required_vram_gb": required_vram_gb,
            "affinity": affinity,
            "volumes": volumes,
            "artifacts": artifacts,
            "ports": ports,
            "env": env,
            "timeout_minutes": timeout_minutes,
            "execution_mode": execution_mode,
            "image": image,
            "restart_policy": restart_policy,
            "health_check": health_check,
            "health_endpoint": health_endpoint,
            "master": master,
            "count": count,
            "depends_on": depends_on,
            "max_parallel_tasks": max_parallel_tasks,
            "tasks": tasks,
        }
        # Merge unknown kwargs into data for POST/PUT
        if "POST" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "POST" in ["GET", "DELETE"]:
            async with self.session.request(
                "POST", path, params=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        elif "files" in req_kwargs:
            async with self.session.request(
                "POST",
                path,
                data=req_kwargs.get("files"),
                **{k: v for k, v in req_kwargs.items() if k != "files"},
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        else:
            async with self.session.request(
                "POST", path, json=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()

    async def metadata(self, project_name: Any, **kwargs):
        """Get metadata for a specific project via the /task alias."""
        path = f"{self.base_url}{self.base_path}/jobs/{project_name}/metadata"
        for param in ["project_name"]:
            val = locals().get(param)
            if val is not None:
                path = path.replace(f"{{{param}}}", str(val))

        # Body data
        data: Dict[str, Any] = {}
        # Merge unknown kwargs into data for POST/PUT
        if "GET" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "GET" in ["GET", "DELETE"]:
            async with self.session.request(
                "GET", path, params=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        elif "files" in req_kwargs:
            async with self.session.request(
                "GET",
                path,
                data=req_kwargs.get("files"),
                **{k: v for k, v in req_kwargs.items() if k != "files"},
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        else:
            async with self.session.request(
                "GET", path, json=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()

    async def list(
        self, limit: Any = None, project_name: Any = None, status: Any = None, **kwargs
    ):
        """List tasks with optional filters."""
        path = f"{self.base_url}{self.base_path}/tasks"

        # Body data
        data: Dict[str, Any] = {
            "limit": limit,
            "project_name": project_name,
            "status": status,
        }
        # Merge unknown kwargs into data for POST/PUT
        if "GET" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "GET" in ["GET", "DELETE"]:
            async with self.session.request(
                "GET", path, params=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        elif "files" in req_kwargs:
            async with self.session.request(
                "GET",
                path,
                data=req_kwargs.get("files"),
                **{k: v for k, v in req_kwargs.items() if k != "files"},
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        else:
            async with self.session.request(
                "GET", path, json=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()

    async def topology(self, **kwargs):
        """Get task dependency graph and worker assignments."""
        path = f"{self.base_url}{self.base_path}/topology"

        # Body data
        data: Dict[str, Any] = {}
        # Merge unknown kwargs into data for POST/PUT
        if "GET" in ["POST", "PUT"]:
            for k, v in kwargs.items():
                if (
                    k
                    not in (
                        "allow_redirects",
                        "auth",
                        "cert",
                        "cookies",
                        "data",
                        "files",
                        "headers",
                        "hooks",
                        "json",
                        "params",
                        "proxies",
                        "stream",
                        "timeout",
                        "verify",
                    )
                    and k not in data
                ):
                    data[k] = v
        data = {k: v for k, v in data.items() if v is not None}

        # Separate requests-specific kwargs from arbitrary ones
        req_kwargs = {
            k: v
            for k, v in kwargs.items()
            if k
            in (
                "allow_redirects",
                "auth",
                "cert",
                "cookies",
                "data",
                "files",
                "headers",
                "hooks",
                "json",
                "params",
                "proxies",
                "stream",
                "timeout",
                "verify",
            )
        }

        if "GET" in ["GET", "DELETE"]:
            async with self.session.request(
                "GET", path, params=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        elif "files" in req_kwargs:
            async with self.session.request(
                "GET",
                path,
                data=req_kwargs.get("files"),
                **{k: v for k, v in req_kwargs.items() if k != "files"},
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
        else:
            async with self.session.request(
                "GET", path, json=data if data else None, **req_kwargs
            ) as resp:
                resp.raise_for_status()
                return await resp.json()
