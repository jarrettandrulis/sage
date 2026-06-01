"""
HTTP client for communicating with Sage Server.

Features:
- Connection pooling via requests.Session
- Exponential backoff on transient failures
- Configurable retry policies
- Opt-in bearer-token auth ($SAGE_AUTH_TOKEN or ~/.sage/auth.token)
- Opt-in TLS verification against the cluster CA (~/.sage/ca.pem)
"""

import functools
import logging
import os
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Union

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

logger = logging.getLogger(__name__)

SAGE_CONFIG_DIR = Path.home() / ".sage"
CA_BUNDLE_PATH = SAGE_CONFIG_DIR / "ca.pem"
AUTH_TOKEN_PATH = SAGE_CONFIG_DIR / "auth.token"
SIGNING_PUBKEY_PATH = SAGE_CONFIG_DIR / "signing.pub"


def load_auth_token() -> Optional[str]:
    """Resolve the bearer token: env var > ~/.sage/auth.token > None."""
    env = os.environ.get("SAGE_AUTH_TOKEN")
    if env:
        return env.strip() or None
    if AUTH_TOKEN_PATH.is_file():
        try:
            return AUTH_TOKEN_PATH.read_text().strip() or None
        except OSError:
            return None
    return None


def resolve_ca_bundle() -> Union[str, bool]:
    """Return the path to the cluster CA bundle, or True for system trust.

    requests accepts either a path (verify against this CA only) or a
    bool (True = use the OS trust store).
    """
    env = os.environ.get("SAGE_CA_BUNDLE")
    if env:
        return env
    if CA_BUNDLE_PATH.is_file():
        return str(CA_BUNDLE_PATH)
    return True


def bootstrap_tls(server_url: str, expected_fp: Optional[str] = None) -> bool:
    """Fetch the cluster CA over plain HTTP and pin it on first contact.

    Returns True when a bundle was written (or already existed). When
    `expected_fp` is supplied (e.g. read from the mDNS TXT record), the
    downloaded cert is verified against it and rejected on mismatch.
    """
    if CA_BUNDLE_PATH.is_file():
        return True
    try:
        # Verification is intentionally OFF here — we're acquiring the
        # trust root we're about to pin. The verification step is the
        # fingerprint check below.
        resp = requests.get(f"{server_url}/ca.pem", timeout=5, verify=False)
        if resp.status_code != 200 or not resp.content:
            return False
        if expected_fp:
            from sage_api.auth import (  # local import to keep module light
                ca_fingerprint_sha256,
            )

            SAGE_CONFIG_DIR.mkdir(parents=True, exist_ok=True)
            tmp = CA_BUNDLE_PATH.with_suffix(".pem.tmp")
            tmp.write_bytes(resp.content)
            os.environ["SAGE_TLS_CA_PATH"] = str(tmp)
            try:
                actual = ca_fingerprint_sha256()
            finally:
                os.environ.pop("SAGE_TLS_CA_PATH", None)
            if actual != expected_fp:
                tmp.unlink(missing_ok=True)
                logger.error(
                    "CA fingerprint mismatch: expected %s, got %s",
                    expected_fp,
                    actual,
                )
                return False
            tmp.rename(CA_BUNDLE_PATH)
        else:
            SAGE_CONFIG_DIR.mkdir(parents=True, exist_ok=True)
            CA_BUNDLE_PATH.write_bytes(resp.content)
        logger.info("Pinned cluster CA at %s", CA_BUNDLE_PATH)
        return True
    except Exception as e:
        logger.warning("TLS bootstrap from %s failed: %s", server_url, e)
        return False


def bootstrap_signing_pubkey(
    server_url: str, expected_fp: Optional[str] = None
) -> bool:
    """Fetch and TOFU-pin the server's package-signing public key.

    Mirrors bootstrap_tls(). Returns True if a key was pinned (or already
    pinned). When `expected_fp` is supplied (from the mDNS TXT record), the
    downloaded key's sha256 must match before it lands on disk.
    """
    import hashlib

    if SIGNING_PUBKEY_PATH.is_file():
        return True
    try:
        resp = requests.get(
            f"{server_url}/signing-pubkey", timeout=5, verify=resolve_ca_bundle()
        )
        if resp.status_code != 200 or not resp.content:
            return False
        if expected_fp:
            actual = "sha256:" + hashlib.sha256(resp.content).hexdigest()
            if actual != expected_fp:
                logger.error(
                    "Signing key fingerprint mismatch: expected %s, got %s",
                    expected_fp,
                    actual,
                )
                return False
        SAGE_CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        SIGNING_PUBKEY_PATH.write_bytes(resp.content)
        logger.info("Pinned package-signing key at %s", SIGNING_PUBKEY_PATH)
        return True
    except Exception as e:
        logger.warning("Signing-key bootstrap from %s failed: %s", server_url, e)
        return False


def verify_package_signature(package_bytes: bytes, signature: bytes) -> bool:
    """Verify a tarball signature against the pinned Ed25519 public key.

    Returns True if signed correctly, False otherwise (including the
    no-key-pinned case — the upgrade flow decides whether that's fatal).
    """
    if not SIGNING_PUBKEY_PATH.is_file():
        return False
    try:
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives.asymmetric.ed25519 import (
            Ed25519PublicKey,
        )
        from cryptography.hazmat.primitives.serialization import (
            load_pem_public_key,
        )

        pub = load_pem_public_key(SIGNING_PUBKEY_PATH.read_bytes())
        if not isinstance(pub, Ed25519PublicKey):
            logger.error(
                "Pinned signing key is not Ed25519 (%s); refusing.",
                type(pub).__name__,
            )
            return False
        try:
            pub.verify(signature, package_bytes)
            return True
        except InvalidSignature:
            return False
    except Exception as e:
        logger.error("verify_package_signature failed: %s", e)
        return False


class NeedRegistrationError(Exception):
    """Raised when the server indicates the agent needs to re-register (HTTP 412)."""

    pass


def with_retry(
    max_retries: int = 3,
    backoff_factor: float = 2.0,
    retryable_exceptions: tuple = (requests.RequestException,),
):
    """
    Decorator for adding exponential backoff retry logic to methods.

    Args:
        max_retries: Maximum number of retry attempts
        backoff_factor: Multiplier for exponential backoff (delay = backoff_factor ** attempt)
        retryable_exceptions: Tuple of exception types that trigger retries
    """

    def decorator(func: Callable):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            for attempt in range(1, max_retries + 1):
                try:
                    return func(*args, **kwargs)
                except retryable_exceptions as e:
                    pass  # last_exception = e
                    if attempt < max_retries:
                        delay = backoff_factor**attempt
                        logger.warning(
                            f"{func.__name__} attempt {attempt}/{max_retries} failed: {e}. Retrying in {delay:.1f}s..."
                        )
                        time.sleep(delay)
                    else:
                        logger.error(
                            f"{func.__name__} failed after {max_retries} attempts: {e}"
                        )
            return None

        return wrapper

    return decorator


class SageClient:
    """
    HTTP client for Sage Server communication.

    Uses connection pooling via requests.Session for improved performance,
    with automatic retry logic for transient failures.
    """

    def __init__(
        self,
        server_url: str,
        store_url: Optional[str] = None,
        timeout: int = 10,
        outbox_manager: Any = None,
    ):
        """
        Initialize Sage client with connection pooling.

        Args:
            server_url: Base URL of the Sage Server
            store_url: Base URL of the Sage Store (optional)
            timeout: Request timeout in seconds
            outbox_manager: Manager for persistent status updates (optional)
        """
        self.server_url = server_url.rstrip("/")
        self.store_url = store_url.rstrip("/") if store_url else None
        self.timeout = timeout
        self.outbox_manager = outbox_manager

        # Initialize sage_api clients to None
        self.node_client = None
        self.task_client = None
        self.artifact_client = None

        # Create session with connection pooling
        self.session = self._create_session()

        # Core URLs
        self.register_url = f"{self.server_url}/register"
        self.health_url = f"{self.server_url}/health"

        # Task-related URLs
        self.next_task_url = f"{self.server_url}/tasks/next"
        self.task_status_url_template = f"{self.server_url}/tasks/{{task_id}}/status"
        self.task_progress_url_template = (
            f"{self.server_url}/tasks/{{task_id}}/progress"
        )
        self.job_download_url_template = f"{self.server_url}/jobs/download/{{job_id}}"
        self.secrets_url_template = f"{self.server_url}/secrets/{{project_name}}"

        # Initialize sage_api clients
        # 1. Try to find sage_api in sys.path or possible roots
        import sys
        from pathlib import Path

        possible_roots = [
            Path(__file__).parent.parent.parent,  # project root in dev
            Path(__file__).parent.parent,  # bundled in /opt/sagent/
            Path.cwd(),  # current working directory
        ]

        for root in possible_roots:
            if (root / "sage_api").is_dir() and str(root) not in sys.path:
                logger.debug(f"Adding {root} to sys.path for sage_api search")
                sys.path.insert(0, str(root))

        # 2. Try to import
        try:
            from sage_api.generated_clients import (
                ArtifactClient,
                NodeClient,
                TaskClient,
            )

            self.node_client = NodeClient(self.server_url, session=self.session)
            self.task_client = TaskClient(self.server_url, session=self.session)
            self.artifact_client = ArtifactClient(
                self.store_url if self.store_url else self.server_url,
                session=self.session,
            )
            logger.info("Successfully loaded integrated API clients")
        except ImportError as e:
            logger.warning(
                f"Could not load integrated API clients: {e}. Falling back to legacy requests. Tried paths: {[str(r) for r in possible_roots]}"
            )

    def _create_session(self) -> requests.Session:
        """Create a requests Session with pooling, retries, auth and TLS."""
        session = requests.Session()

        # Configure retry strategy for transport-level issues
        retry_strategy = Retry(
            total=3,
            backoff_factor=1,
            status_forcelist=[429, 500, 502, 503, 504],
            allowed_methods=["HEAD", "GET", "POST", "PUT", "DELETE", "OPTIONS"],
        )

        adapter = HTTPAdapter(
            max_retries=retry_strategy,
            pool_connections=10,
            pool_maxsize=20,
        )

        session.mount("http://", adapter)
        session.mount("https://", adapter)

        # Opt-in bearer token. Servers running without SAGE_AUTH_TOKEN
        # ignore the header, so this is safe in mixed deployments.
        token = load_auth_token()
        if token:
            session.headers["Authorization"] = f"Bearer {token}"

        # Opt-in CA pinning. When ~/.sage/ca.pem exists, verify against it
        # exclusively; otherwise use system trust. The session-level setting
        # is overridable per-request if a caller passes verify=.
        session.verify = resolve_ca_bundle()

        return session

    def close(self):
        """Close the session and release connections."""
        if self.session:
            self.session.close()

    def check_server_health(self) -> bool:
        """
        Check if Sage Server is reachable and healthy.

        Returns:
            True if server is healthy, False otherwise
        """
        try:
            response = self.session.get(self.health_url, timeout=self.timeout)

            if response.status_code == 200:
                data = response.json()
                if data.get("status") == "ok":
                    logger.debug("Server health check passed")
                    return True

            logger.warning(f"Server health check failed: {response.status_code}")
            return False

        except Exception as e:
            logger.error(f"Failed to connect to Sage Server: {e}")
            return False

    @with_retry(max_retries=3, backoff_factor=2.0)
    def register(self, system_info: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """
        Register or update this node with Sage Server.

        Args:
            system_info: Dictionary of system information

        Returns:
            Response data dictionary if successful, None otherwise
        """
        if self.node_client:
            logger.info("Registering with Sage Server via integrated API")
            try:
                return self.node_client.register(**system_info)
            except Exception as e:
                logger.warning(
                    f"Integrated API registration failed ({e}), "
                    f"falling back to legacy URL"
                )

        logger.info(f"Registering with Sage Server: {self.register_url}")

        response = self.session.post(
            self.register_url,
            json=system_info,
            headers={"Content-Type": "application/json"},
            timeout=self.timeout,
        )

        if response.status_code == 200:
            data = response.json()
            if data.get("status") == "ok":
                logger.info(f"Registration successful: {data.get('message')}")
                return data
            else:
                logger.error(f"Registration failed: {data.get('message')}")
                return None
        else:
            logger.error(
                f"Registration failed with status {response.status_code}: {response.text}"
            )
            return None

    def checkin(self, system_info: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """
        Check in with Sage Server (same as register).

        Args:
            system_info: Dictionary of system information

        Returns:
            Response data dictionary if successful, None otherwise
        """
        logger.debug("Checking in with Sage Server")
        return self.register(system_info)

    def get_next_task(self, worker_id: str) -> Optional[Dict[str, Any]]:
        """
        Poll the server for the next available task assigned to this worker.
        Falls back to legacy URL if the integrated API client fails.
        """
        if self.task_client:
            try:
                return self.task_client.next(worker_id=worker_id)
            except Exception as e:
                logger.warning(
                    f"Integrated API poll failed, falling back to legacy URL: {e}"
                )

        try:
            params = {"worker_id": worker_id}
            response = self.session.get(
                self.next_task_url, params=params, timeout=self.timeout
            )

            if response.status_code == 200:
                data = response.json()
                if data.get("status") == "ok":
                    return data
            elif response.status_code == 412:
                raise NeedRegistrationError("Server requested re-registration")

            return None
        except NeedRegistrationError:
            raise
        except Exception as e:
            logger.error(f"Failed to poll for tasks: {e}")
            return None

    def get_task_status(self, task_id: str) -> Optional[Dict[str, Any]]:
        """
        Get the current status of a specific task.
        """
        try:
            url = self.task_status_url_template.format(task_id=task_id)
            response = self.session.get(url, timeout=self.timeout)
            if response.status_code == 200:
                data = response.json()
                if data.get("status") == "ok":
                    return data.get("data")
            return None
        except Exception as e:
            logger.error(f"Failed to get task status: {e}")
            return None

    def update_task_status(
        self,
        task_id: str,
        status: str,
        exit_code: Optional[int] = None,
        heartbeat: bool = False,
        failure_reason: Optional[str] = None,
    ) -> bool:
        """
        Report the status of a task. Enqueues in outbox if manager is present.
        """
        # Heartbeat-only updates bypass the outbox — they are ephemeral and
        # only the latest matters.  Queueing them risks head-of-line blocking
        # behind failed updates, which causes the server reaper to time out
        # the task.
        is_heartbeat_only = heartbeat and exit_code is None and failure_reason is None
        if is_heartbeat_only:
            return self._send_task_status(
                task_id, status, exit_code, heartbeat, failure_reason
            )

        # Terminal status updates (FAILED, COMPLETED, CANCELLED) are critical
        # and must reach the server ASAP.  Try sending directly first; only
        # fall back to the outbox if the direct send fails.  This avoids
        # head-of-line blocking behind stale outbox entries.
        is_terminal = status in ("FAILED", "COMPLETED", "CANCELLED")
        if is_terminal:
            if self._send_task_status(
                task_id, status, exit_code, heartbeat, failure_reason
            ):
                return True
            logger.warning(
                f"Direct send of {status} for task {task_id} failed, falling back to outbox"
            )

        if self.outbox_manager:
            payload = {
                "exit_code": exit_code,
                "heartbeat": heartbeat,
                "failure_reason": failure_reason,
            }
            self.outbox_manager.enqueue_status_update(task_id, status, payload)
            return True

        return self._send_task_status(
            task_id, status, exit_code, heartbeat, failure_reason
        )

    def _send_task_status(
        self,
        task_id: str,
        status: str,
        exit_code: Optional[int] = None,
        heartbeat: bool = False,
        failure_reason: Optional[str] = None,
    ) -> bool:
        """
        Directly send the status of a task back to the server.
        """
        if self.task_client:
            try:
                self.task_client.status(
                    task_id=task_id,
                    status=status,
                    exit_code=exit_code,
                    heartbeat=heartbeat,
                    failure_reason=failure_reason,
                )
                return True
            except Exception as e:
                if heartbeat:
                    logger.debug(
                        f"Heartbeat update failed for task {task_id} (task may be finished): {e}"
                    )
                else:
                    logger.warning(
                        f"Integrated API status update failed, falling back to legacy URL: {e}"
                    )

        try:
            url = self.task_status_url_template.format(task_id=task_id)
            payload = {"status": status, "exit_code": exit_code, "heartbeat": heartbeat}
            if failure_reason:
                payload["failure_reason"] = failure_reason
            response = self.session.post(url, json=payload, timeout=self.timeout)
            return response.status_code == 200
        except Exception as e:
            if heartbeat:
                logger.debug(f"Heartbeat update failed for task {task_id}: {e}")
            else:
                logger.error(f"Failed to update task status: {e}")
            return False

    def update_task_progress(
        self, task_id: str, progress: float, message: Optional[str] = None
    ) -> bool:
        """
        Report task progress (0.0-1.0). Enqueues in outbox if manager is present.
        """
        if self.outbox_manager:
            payload = {"progress": progress, "message": message}
            self.outbox_manager.enqueue_status_update(task_id, "PROGRESS", payload)
            return True

        return self._send_task_progress(task_id, progress, message)

    def _send_task_progress(
        self, task_id: str, progress: float, message: Optional[str] = None
    ) -> bool:
        """
        Directly report task progress (0.0-1.0) to the server.
        """
        if self.task_client:
            try:
                # API spec uses progress_pct (0-100)
                self.task_client.progress(
                    task_id=task_id,
                    progress_pct=progress * 100.0,
                    progress_message=message,
                )
                return True
            except Exception as e:
                logger.warning(
                    f"Integrated API progress update failed, falling back to legacy URL: {e}"
                )

        try:
            url = self.task_progress_url_template.format(task_id=task_id)
            payload: Dict[str, Any] = {"progress": min(1.0, max(0.0, progress))}
            if message:
                payload["message"] = message[:200]  # Limit message length

            response = self.session.post(url, json=payload, timeout=self.timeout)
            return response.status_code == 200
        except Exception as e:
            logger.debug(f"Failed to update task progress: {e}")
            return False

    def update_task_ready(self, task_id: str, ready: bool) -> bool:
        """Report task readiness (liveness probe result) to the server.

        This is a transient signal driven by the health probe loop — ephemeral
        and always overwritten by the next probe, so no outbox / retry.
        """
        try:
            url = f"{self.server_url}/tasks/{task_id}/status"
            response = self.session.post(
                url, json={"ready": ready}, timeout=self.timeout
            )
            return response.status_code == 200
        except Exception as e:
            logger.debug(f"Failed to update task readiness for {task_id}: {e}")
            return False

    def post_task_metrics(self, task_id: str, samples: List[Dict[str, Any]]) -> bool:
        """
        Ship container resource usage samples to the server.
        """
        if not samples:
            return True
        try:
            url = f"{self.server_url}/task/{task_id}/metrics"
            response = self.session.post(
                url, json={"samples": samples}, timeout=self.timeout
            )
            return response.status_code == 200
        except Exception as e:
            logger.debug(f"Failed to post task metrics for {task_id}: {e}")
            return False

    def get_secrets(self, project_name: str) -> Dict[str, str]:
        """
        Retrieve all secrets for a project from the server.
        """
        try:
            url = self.secrets_url_template.format(project_name=project_name)
            response = self.session.get(url, timeout=self.timeout)
            if response.status_code == 200:
                data = response.json()
                if data.get("status") == "ok":
                    return data.get("secrets", {})
            return {}
        except Exception as e:
            logger.error(f"Failed to get secrets for project {project_name}: {e}")
            return {}

    @staticmethod
    def _normalize_store_reference(reference: str) -> str:
        normalized = reference.strip()
        if normalized.startswith("store://"):
            normalized = normalized.replace("store://", "", 1)
        for prefix in (
            "/artifacts/download/",
            "artifacts/download/",
            "/artifact/download/",
            "artifact/download/",
        ):
            if normalized.startswith(prefix):
                normalized = normalized[len(prefix) :]
                break
        return normalized.lstrip("/")

    def _candidate_download_urls(self, reference: str, *, artifact: bool) -> List[str]:
        if reference.startswith(("http://", "https://")):
            return [reference]

        raw_path = reference.lstrip("/")
        normalized = self._normalize_store_reference(reference)
        urls: List[str] = []

        if raw_path.startswith("jobs/"):
            urls.append(f"{self.server_url}/{raw_path}")
            return urls

        if raw_path.startswith(("artifacts/download/", "artifact/download/")):
            if self.store_url:
                urls.append(f"{self.store_url}/artifacts/download/{normalized}")
            urls.append(f"{self.server_url}/{raw_path}")
            return urls

        if artifact:
            if self.store_url:
                urls.append(f"{self.store_url}/artifacts/download/{normalized}")
            return urls

        urls.append(f"{self.server_url}/{raw_path}")
        if self.store_url:
            urls.append(f"{self.store_url}/artifacts/download/{normalized}")
        return urls

    def download_job_package(self, package_url: str, output_path: str) -> bool:
        """
        Download a job package from the given URL or relative path with retries.
        """
        if not package_url:
            logger.error("No package URL provided for task download")
            return False

        urls_to_try = self._candidate_download_urls(package_url, artifact=False)

        for url in urls_to_try:
            logger.info(f"Downloading job package from {url}...")

            max_retries = 3
            for attempt in range(1, max_retries + 1):
                try:
                    response = self.session.get(url, stream=True, timeout=60)
                    if response.status_code == 200:
                        with open(output_path, "wb") as f:
                            for chunk in response.iter_content(chunk_size=8192):
                                f.write(chunk)
                        logger.info(
                            f"Successfully downloaded job package to {output_path}"
                        )
                        return True
                    else:
                        logger.warning(
                            f"Attempt {attempt}/{max_retries}: Failed to download from {url}: {response.status_code}"
                        )
                except Exception as e:
                    logger.warning(
                        f"Attempt {attempt}/{max_retries}: Error downloading from {url}: {e}"
                    )

                if attempt < max_retries:
                    delay = 2**attempt
                    logger.info(f"Retrying in {delay} seconds...")
                    time.sleep(delay)

        logger.error(
            f"Failed to download job package {package_url} after trying all available locations"
        )
        return False

    def download_artifact(self, artifact_url: str, output_path: str) -> bool:
        """
        Download an artifact from the Sage Store.
        """
        if not artifact_url:
            logger.error("No artifact URL provided for download")
            return False

        # Try using ArtifactClient if it's a relative path and client is available
        if self.artifact_client and not artifact_url.startswith(
            ("http://", "https://")
        ):
            try:
                path = (
                    artifact_url.replace("/artifacts/download/", "")
                    .replace("/artifact/download/", "")
                    .lstrip("/")
                )
                logger.info(f"Downloading artifact via integrated API: {path}")

                pass
            except Exception as e:
                logger.error(f"Failed to download via integrated API: {e}")

        urls_to_try = self._candidate_download_urls(artifact_url, artifact=True)
        if not urls_to_try:
            logger.error(
                "Relative artifact download requires Sage Store access or an explicit URL"
            )
            return False

        max_retries = 3

        target_path = Path(output_path)
        target_path.parent.mkdir(parents=True, exist_ok=True)

        for url in urls_to_try:
            for attempt in range(1, max_retries + 1):
                try:
                    logger.info(f"Downloading artifact from {url} to {output_path}...")
                    response = self.session.get(url, stream=True, timeout=60)

                    if response.status_code == 200:
                        with open(output_path, "wb") as f:
                            for chunk in response.iter_content(chunk_size=8192):
                                f.write(chunk)
                        logger.info(
                            f"Successfully downloaded artifact to {output_path}"
                        )
                        return True
                    else:
                        logger.warning(
                            f"Attempt {attempt}/{max_retries}: Failed artifact download from {url}: {response.status_code}"
                        )
                except Exception as e:
                    logger.warning(
                        f"Attempt {attempt}/{max_retries}: Error downloading artifact from {url}: {e}"
                    )

                if attempt < max_retries:
                    time.sleep(2**attempt)

        logger.error(f"Failed to download artifact {artifact_url}")
        return False

    def upload_logs(self, task_id: str, logs: str) -> bool:
        """
        Upload logs to the Sage Store.

        Args:
            task_id: The task ID
            logs: Log content to upload

        Returns:
            True if upload succeeded
        """
        if not self.store_url:
            return False

        try:
            url = f"{self.store_url}/logs/{task_id}"
            response = self.session.post(
                url,
                data=logs.encode("utf-8"),
                headers={"Content-Type": "text/plain"},
                timeout=30,
            )
            return response.status_code in (200, 201)
        except Exception as e:
            logger.debug(f"Failed to upload logs: {e}")
            return False
