import asyncio
import os
import pytest
import pytest_asyncio
import json
from datetime import datetime
from sage_server.db.postgres_backend import PostgresBackend

# Default test database URL
TEST_DB_URL = os.getenv(
    "TEST_DATABASE_URL", "postgresql://sage@localhost:5432/sage_test"
)


@pytest_asyncio.fixture
async def db_backend():
    backend = PostgresBackend(TEST_DB_URL)
    try:
        await backend.connect()
    except Exception as e:
        pytest.skip(f"PostgreSQL not available at {TEST_DB_URL}: {e}")

    # Clean up before test
    async with backend.pool.acquire() as conn:
        await conn.execute("TRUNCATE tasks, hosts CASCADE")

    yield backend
    await backend.close()


@pytest.mark.asyncio
async def test_get_next_task_concurrency(db_backend):
    # 1. Setup: Register 10 workers and create 10 tasks
    num_workers = 10
    num_tasks = 10

    for i in range(num_workers):
        worker_id = f"worker-{i}"
        await db_backend.upsert_host(
            {
                "worker_id": worker_id,
                "hostname": f"host-{i}",
                "cpu_cores": 4,
                "ram_gb": 8.0,
                "ip_address": f"127.0.0.{i}",
            }
        )

    for i in range(num_tasks):
        await db_backend.create_task(
            {
                "task_id": f"task-{i}",
                "job_name": f"job-{i}",
                "project_name": "test-project",
                "package_location": "http://pkg",
                "required_cpu_cores": 1,
                "required_ram_gb": 1.0,
                "priority": 0,
            }
        )

    # 2. Execution: Call get_next_task concurrently
    async def get_task_safe(worker_id):
        try:
            return await db_backend.get_next_task(worker_id)
        except Exception as e:
            # print(f"Error for {worker_id}: {e}")
            return None

    tasks = [get_task_safe(f"worker-{i}") for i in range(num_workers)]
    results = await asyncio.gather(*tasks)

    # 3. Verification:
    assigned_tasks = [r["task_id"] for r in results if r]

    # Check if we got all tasks
    # With the OLD implementation, this will likely fail (some workers will get the same task,
    # or some tasks will be assigned twice, but since get_next_task updates the task,
    # the second worker might fail to update it or update it again)

    # Actually, the current implementation in postgres_backend.py doesn't use transactions
    # for get_next_task, so it's very likely to have races.

    assert (
        len(assigned_tasks) == num_tasks
    ), f"Expected {num_tasks} assignments, got {len(assigned_tasks)}"
    assert len(set(assigned_tasks)) == len(
        assigned_tasks
    ), f"Duplicate assignments found: {assigned_tasks}"


@pytest.mark.asyncio
async def test_update_task_status_idempotency(db_backend):
    task_id = "task-idempotent"
    await db_backend.create_task(
        {
            "task_id": task_id,
            "job_name": "job-1",
            "project_name": "test-project",
            "package_location": "http://pkg",
            "required_cpu_cores": 1,
            "required_ram_gb": 1.0,
        }
    )

    # Move to STARTED
    success = await db_backend.update_task_status(task_id, "STARTED")
    assert success is True

    task = await db_backend.get_task(task_id)
    assert task["status"] == "STARTED"

    # Update to STARTED again (idempotent)
    success = await db_backend.update_task_status(task_id, "STARTED")
    assert success is True

    # Move to COMPLETED
    success = await db_backend.update_task_status(task_id, "COMPLETED")
    assert success is True

    task = await db_backend.get_task(task_id)
    assert task["status"] == "COMPLETED"

    # Try to move back to STARTED (should be prevented)
    success = await db_backend.update_task_status(task_id, "STARTED")

    task = await db_backend.get_task(task_id)
    assert (
        task["status"] == "COMPLETED"
    ), "Status should not regress from COMPLETED to STARTED"


@pytest.mark.asyncio
async def test_get_next_task_constraints(db_backend):
    worker_id = "worker-1"
    # Host with 4 cores, 8GB RAM, and label {"os": "linux"}
    await db_backend.upsert_host(
        {
            "worker_id": worker_id,
            "hostname": "host-1",
            "cpu_cores": 4,
            "ram_gb": 8.0,
            "labels": {"os": "linux"},
            "ip_address": "127.0.0.1",
        }
    )

    # Task 1: Matches OS label
    await db_backend.create_task(
        {
            "task_id": "task-match",
            "job_name": "job-1",
            "project_name": "proj-1",
            "package_location": "http://pkg",
            "required_cpu_cores": 1,
            "affinity": {"os": "linux"},
        }
    )

    # Task 2: Does NOT match OS label
    await db_backend.create_task(
        {
            "task_id": "task-no-match",
            "job_name": "job-2",
            "project_name": "proj-1",
            "package_location": "http://pkg",
            "required_cpu_cores": 1,
            "affinity": {"os": "windows"},
        }
    )

    # Task 3: Exceeds RAM
    await db_backend.create_task(
        {
            "task_id": "task-too-big",
            "job_name": "job-3",
            "project_name": "proj-1",
            "package_location": "http://pkg",
            "required_ram_gb": 16.0,
        }
    )

    # 1. Get next task: should pick task-match
    task = await db_backend.get_next_task(worker_id)
    assert task is not None
    assert task["task_id"] == "task-match"

    # 2. Get next task: should be None (task-no-match doesn't match labels, task-too-big doesn't fit)
    task = await db_backend.get_next_task(worker_id)
    assert task is None

    # 3. Test project concurrency
    await db_backend.create_task(
        {
            "task_id": "task-concurrency",
            "job_name": "job-4",
            "project_name": "proj-1",
            "package_location": "http://pkg",
            "max_parallel_tasks": 1,
        }
    )
    # Proj-1 already has one task STARTED (task-match)
    # So task-concurrency should NOT be picked
    task = await db_backend.get_next_task(worker_id)
    assert task is None
