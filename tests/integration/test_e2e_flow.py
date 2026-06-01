import time
import requests
import pytest
import os
import tarfile
from pathlib import Path

SERVER_URL = os.environ.get("SAGE_SERVER_URL", "http://localhost:54321")
STORE_URL = os.environ.get("SAGE_STORE_URL", "http://localhost:54322")


def wait_for_service(url, timeout=30):
    start_time = time.time()
    while time.time() - start_time < timeout:
        try:
            response = requests.get(f"{url}/health", timeout=2)
            if response.status_code == 200:
                return True
        except requests.exceptions.RequestException:
            pass
        time.sleep(1)
    return False


@pytest.fixture(scope="module", autouse=True)
def setup_integration():
    if not wait_for_service(SERVER_URL):
        pytest.fail(f"Sage Server not reachable at {SERVER_URL}")
    if not wait_for_service(STORE_URL):
        pytest.fail(f"Sage Store not reachable at {STORE_URL}")


def test_sagent_registration():
    """Verify that sagent has registered with the server."""
    max_retries = 15
    for _ in range(max_retries):
        response = requests.get(f"{SERVER_URL}/hosts")
        assert response.status_code == 200
        hosts = response.json().get("data", [])
        if hosts:
            return
        time.sleep(2)

    pytest.fail("No sagent nodes registered after 30 seconds")


def test_task_lifecycle(tmp_path):
    """Verify full task lifecycle: submission -> pickup -> completion."""
    # 1. Create and upload a dummy job package
    pkg_name = "test-job.tar.gz"
    pkg_path = tmp_path / pkg_name

    # Create a simple job directory
    job_dir = tmp_path / "job"
    job_dir.mkdir()
    (job_dir / "main.py").write_text("print('Hello from integration test')\n")
    (job_dir / "MANIFEST.json").write_text(
        '{"entrypoint": "python3 main.py", "name": "integration-test"}'
    )

    with tarfile.open(pkg_path, "w:gz") as tar:
        tar.add(job_dir, arcname=".")

    # Upload to store
    with open(pkg_path, "rb") as f:
        r = requests.post(
            f"{STORE_URL}/artifact/upload?sub_dir=integration",
            files={"file": (pkg_name, f)},
        )
    assert r.status_code == 200
    package_url = r.json()["url"]

    # 2. Submit task
    payload = {
        "job_name": "integration-test-job",
        "project_name": "integration",
        "package_location": package_url,
        "type": "JOB",
        "count": 1,
        "required_cpu_cores": 1,  # Must be INT
        "required_ram_gb": 0.1,
    }

    response = requests.post(f"{SERVER_URL}/submit", json=payload)
    assert response.status_code == 200
    data = response.json()
    task_id = data.get("task_ids", [None])[0]
    assert task_id is not None

    # 3. Wait for task to be picked up (STARTED)
    pickup_timeout = 30
    start_time = time.time()
    while time.time() - start_time < pickup_timeout:
        r = requests.get(f"{SERVER_URL}/tasks")
        tasks = r.json().get("data", [])
        task = next((t for t in tasks if t["task_id"] == task_id), None)
        if task and task["status"] in ["STARTED", "COMPLETED", "FAILED"]:
            break
        time.sleep(2)
    else:
        pytest.fail(
            f"Task {task_id} was not picked up by any agent within {pickup_timeout}s"
        )

    # 4. Wait for task to reach terminal state
    # Sagent might fail if it doesn't have podman/docker, but reaching FAILED is also proof the loop works.
    completion_timeout = 60
    start_time = time.time()
    while time.time() - start_time < completion_timeout:
        r = requests.get(f"{SERVER_URL}/tasks")
        tasks = r.json().get("data", [])
        task = next((t for t in tasks if t["task_id"] == task_id), None)
        if task and task["status"] in ["COMPLETED", "FAILED", "CANCELLED"]:
            print(f"Task finished with status: {task['status']}")
            return
        time.sleep(2)

    pytest.fail(
        f"Task {task_id} did not reach terminal state within {completion_timeout}s"
    )
