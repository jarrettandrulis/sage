#!/usr/bin/env python3
import asyncio
import argparse
import json
import uuid
import time
import logging
import sys
from pathlib import Path
from typing import List, Dict

# Add sage_api to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
try:
    from sage_api.generated_clients import AsyncTaskClient, AsyncNodeClient
except ImportError:
    # Fallback if generated_clients not available or different structure
    print(
        "Error: Could not import sage_api.generated_clients. Ensure the project is set up correctly."
    )
    sys.exit(1)

import aiohttp

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s"
)
logger = logging.getLogger(__name__)


async def worker(worker_id: str, server_url: str, results: List[Dict]):
    async with aiohttp.ClientSession() as session:
        task_client = AsyncTaskClient(server_url, session)
        node_client = AsyncNodeClient(server_url, session)

        # Register worker
        try:
            await node_client.register(
                worker_id=worker_id,
                hostname=f"worker-{worker_id}",
                ip_address="127.0.0.1",
                cpu_cores=4,
                ram_gb=8.0,
                storage_gb=100.0,
            )
        except Exception as e:
            logger.debug(f"Worker {worker_id} registration error (might retry): {e}")

        while True:
            try:
                # Poll for task
                resp = await task_client.next(worker_id=worker_id)
                if resp.get("status") == "ok" and resp.get("data"):
                    task = resp["data"]
                    task_id = task["task_id"]
                    logger.info(f"Worker {worker_id} assigned task {task_id}")

                    results.append(
                        {
                            "worker_id": worker_id,
                            "task_id": task_id,
                            "timestamp": time.time(),
                        }
                    )

                    # Simulate work
                    await asyncio.sleep(0.1)

                    # Update status
                    try:
                        await task_client.status(task_id=task_id, status="COMPLETED")
                    except Exception as e:
                        logger.warning(
                            f"Worker {worker_id} failed to update status for {task_id}: {e}"
                        )
                else:
                    # No tasks available
                    await asyncio.sleep(0.5)
            except Exception as e:
                # Fault injection will cause 503/502/etc.
                logger.debug(f"Worker {worker_id} poll error: {e}")
                await asyncio.sleep(0.2)


async def run_test(args):
    server_url = args.server_url
    num_agents = args.agents
    num_tasks = args.tasks

    results = []

    async with aiohttp.ClientSession() as session:
        task_client = AsyncTaskClient(server_url, session)

        # Submit tasks
        logger.info(f"Submitting {num_tasks} tasks to {server_url}...")
        project_name = f"concurrency-test-{uuid.uuid4().hex[:8]}"
        tasks_to_submit = []
        for i in range(num_tasks):
            tasks_to_submit.append(
                {
                    "job_name": f"task-{i}",
                    "required_cpu_cores": 1,
                    "required_ram_gb": 1.0,
                }
            )

        submitted_task_ids = []
        max_retries = 10
        for attempt in range(max_retries):
            try:
                submit_resp = await task_client.submit(
                    project_name=project_name, tasks=tasks_to_submit
                )
                submitted_task_ids = submit_resp.get("task_ids", [])
                logger.info(f"Submitted {len(submitted_task_ids)} tasks.")
                break
            except Exception as e:
                if attempt == max_retries - 1:
                    logger.error(
                        f"Failed to submit tasks after {max_retries} attempts: {e}"
                    )
                    return
                logger.warning(f"Submit attempt {attempt+1} failed, retrying: {e}")
                await asyncio.sleep(1)

    # Start workers
    worker_tasks = []
    for i in range(num_agents):
        worker_id = f"agent-{i}-{uuid.uuid4().hex[:4]}"
        worker_tasks.append(asyncio.create_task(worker(worker_id, server_url, results)))

    # Wait for all tasks to be processed or timeout
    start_time = time.time()
    timeout = args.timeout

    last_report_time = 0
    while len(results) < num_tasks and (time.time() - start_time) < timeout:
        if time.time() - last_report_time > 5:
            logger.info(f"Progress: {len(results)}/{num_tasks} tasks assigned...")
            last_report_time = time.time()
        await asyncio.sleep(1)

    # Stop workers
    for t in worker_tasks:
        t.cancel()

    # Analyze results
    assignment_counts = {}
    for r in results:
        tid = r["task_id"]
        assignment_counts[tid] = assignment_counts.get(tid, 0) + 1

    double_assignments = [tid for tid, count in assignment_counts.items() if count > 1]
    missing_tasks = [tid for tid in submitted_task_ids if tid not in assignment_counts]

    success = len(double_assignments) == 0 and len(missing_tasks) == 0

    report = {
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "config": {
            "agents": num_agents,
            "tasks": num_tasks,
            "server_url": server_url,
            "timeout": timeout,
        },
        "summary": {
            "total_submitted": len(submitted_task_ids),
            "total_assigned": len(results),
            "unique_tasks_assigned": len(assignment_counts),
            "double_assignments": len(double_assignments),
            "missing_tasks": len(missing_tasks),
            "success": success,
        },
        "details": {
            "double_assignment_ids": double_assignments,
            "missing_task_ids": missing_tasks,
        },
    }

    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w") as f:
        json.dump(report, f, indent=4)

    logger.info(f"Test completed. Success: {success}")
    logger.info(f"Report saved to {args.output}")

    if not success and args.verify_exclusive_assignment:
        logger.error(
            f"Verification failed: {len(double_assignments)} double assignments, {len(missing_tasks)} missing tasks."
        )
        sys.exit(1)


def main():
    parser = argparse.ArgumentParser(description="Sage Concurrency and Resilience Test")
    parser.add_argument(
        "--server-url",
        default="http://localhost:8888",
        help="Sage Server URL (default to fault injector port)",
    )
    parser.add_argument(
        "--agents", type=int, default=10, help="Number of concurrent agents"
    )
    parser.add_argument(
        "--tasks", type=int, default=50, help="Number of tasks to submit"
    )
    parser.add_argument("--timeout", type=int, default=60, help="Timeout in seconds")
    parser.add_argument(
        "--output",
        default="data/benchmarks/reliability_report.json",
        help="Output report path",
    )
    parser.add_argument(
        "--verify-exclusive-assignment",
        action="store_true",
        help="Verification flag for plan",
    )

    args = parser.parse_args()

    try:
        asyncio.run(run_test(args))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
