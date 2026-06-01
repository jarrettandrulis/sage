import pytest
from pydantic import ValidationError

from sage_server.models import HostInfo, JobSubmission, Task


def test_host_info_valid():
    """Test valid HostInfo model."""
    data = {
        "worker_id": "test-worker",
        "ip_address": "127.0.0.1",
        "ram_gb": 8.0,
        "storage_gb": 10.0,
        "cpu_cores": 4,
        "is_active": True,
    }
    host = HostInfo(**data)
    assert host.worker_id == "test-worker"
    assert host.cpu_cores == 4


def test_host_info_invalid():
    """Test HostInfo model with invalid data."""
    with pytest.raises(ValidationError):
        HostInfo(worker_id="test", cpu_cores="many")


def test_job_submission_valid():
    """Test valid JobSubmission model."""
    data = {
        "job_name": "test-job",
        "project_name": "test-project",
        "version_hash": "version-one",
        "required_cpu_cores": 1,
        "required_ram_gb": 1.0,
        "package_location": "http://store/pkg.tar.gz",
    }
    task = JobSubmission(**data)
    assert task.job_name == "test-job"
    assert task.required_cpu_cores == 1


def test_task_model_valid():
    """Test valid Task model."""
    data = {
        "task_id": "uuid-123",
        "job_name": "test-job",
        "package_location": "/tmp/pkg.tar.gz",
        "status": "CREATED",
    }
    task = Task(**data)
    assert task.task_id == "uuid-123"
    assert task.status == "CREATED"
