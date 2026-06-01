#!/usr/bin/env python3
import argparse
import json
import os
import shutil
import subprocess
import time
from pathlib import Path
import tempfile
import requests


def run_command(cmd, cwd=None):
    start_time = time.perf_counter()
    result = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    end_time = time.perf_counter()
    if result.returncode != 0:
        print(f"Command failed: {' '.join(cmd)}")
        print(f"Stdout: {result.stdout}")
        print(f"Stderr: {result.stderr}")
        return None, end_time - start_time
    return result.stdout, end_time - start_time


def discover_server(sage_bin):
    # Get server from sage status if possible
    # We can try to grep it from any command output
    result = subprocess.run([sage_bin, "status"], capture_output=True, text=True)
    for line in result.stdout.splitlines():
        if "Found server at" in line:
            return line.split("Found server at")[-1].strip()
    return None


def benchmark_deploy(sage_bin, project_name, server_url, size_mb=10):
    results = {}

    with tempfile.TemporaryDirectory() as tmpdir:
        project_dir = Path(tmpdir) / project_name

        # 1. Create project
        print(f"Creating project {project_name} for deployment benchmark...")
        run_command(
            [
                sage_bin,
                "project",
                "create",
                project_name,
                "--type",
                "job",
                "--template",
                "generic",
            ],
            cwd=tmpdir,
        )

        # Add a large file to the project
        large_file = project_dir / "payload.dat"
        with open(large_file, "wb") as f:
            f.write(os.urandom(size_mb * 1024 * 1024))

        # 2. Build
        print("Building project...")
        stdout, _ = run_command([sage_bin, "build"], cwd=project_dir)

        # Get package size
        pkg_name = ""
        for line in stdout.splitlines():
            if "Build complete: dist/" in line:
                pkg_name = line.split("dist/")[-1].strip()

        if not pkg_name:
            # Try to find it in dist
            dist_dir = project_dir / "dist"
            pkg_files = list(dist_dir.glob("*.tar.gz"))
            if pkg_files:
                pkg_name = pkg_files[0].name
            else:
                print("Could not find build package.")
                return None

        pkg_path = project_dir / "dist" / pkg_name
        pkg_size_mb = pkg_path.stat().st_size / (1024 * 1024)

        # 3. Deploy and measure E2E Latency
        print(f"Deploying {pkg_name} ({pkg_size_mb:.2f} MB)...")
        start_time = time.time()
        stdout, deploy_duration = run_command([sage_bin, "deploy"], cwd=project_dir)

        if stdout is None:
            print("Deployment failed.")
            return None

        # Extract task ID
        task_id = ""
        for line in stdout.splitlines():
            if "Task ID:" in line:
                task_id = line.split("Task ID:")[-1].strip()

        if not task_id:
            print("Could not find task ID in output.")
            return None

        print(f"Task ID: {task_id}. Polling for status...")

        # Poll for STARTED/RUNNING status
        # DL = Deployment Latency (from 'deploy' start to task RUNNING)
        status = "CREATED"
        poll_count = 0
        while (
            status not in ("RUNNING", "STARTED", "COMPLETED", "FAILED")
            and poll_count < 60
        ):
            try:
                r = requests.get(
                    f"{server_url}/task/tasks?task_id={task_id}", timeout=5
                )
                if r.status_code == 200:
                    tasks = r.json()["data"]
                    if tasks:
                        status = tasks[0]["status"]
                    else:
                        print(f"Task {task_id} not found on server")
                else:
                    print(f"Server status error: {r.status_code}")
            except Exception as e:
                print(f"Error polling: {e}")

            if status in ("RUNNING", "STARTED", "COMPLETED", "FAILED"):
                break

            time.sleep(1)
            poll_count += 1

        end_time = time.time()
        dl_duration = end_time - start_time

        # UT = Upload Throughput
        # This is rough because deploy_duration includes server checks, but it's the most straightforward from CLI
        # Alternatively, we can measure just 'sage artifact upload'

        print(f"Benchmarking artifact upload...")
        _, upload_duration = run_command(
            [sage_bin, "artifact", "upload", str(pkg_path), "--sub-dir", "benchmarks"],
            cwd=project_dir,
        )

        ut_mbs = pkg_size_mb / upload_duration

        results = {
            "pkg_size_mb": pkg_size_mb,
            "deploy_cmd_duration_sec": deploy_duration,
            "DL": dl_duration,
            "UT": ut_mbs,
            "status": status,
        }

    return results


def main():
    parser = argparse.ArgumentParser(description="Benchmark Sage deploy performance")
    parser.add_argument("--sage-bin", default="./bin/sage", help="Path to sage binary")
    parser.add_argument(
        "--output", default="data/benchmarks/baseline.json", help="Output JSON file"
    )
    parser.add_argument("--server-url", help="Sage Server URL")
    parser.add_argument("--store-url", help="Sage Store URL")
    args = parser.parse_args()

    sage_bin = os.path.abspath(args.sage_bin)

    server_url = args.server_url
    if not server_url:
        server_url = discover_server(sage_bin)

    if not server_url:
        print("Could not discover server URL.")
        return

    results = benchmark_deploy(sage_bin, "deploy_bench_proj", server_url, size_mb=10)

    if results:
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        # Load existing results if any
        data = {}
        if output_path.exists():
            try:
                with open(output_path, "r") as f:
                    data = json.load(f)
            except json.JSONDecodeError:
                pass

        data["deploy_benchmarks"] = results
        data["DL"] = results["DL"]
        data["UT"] = results["UT"]

        with open(output_path, "w") as f:
            json.dump(data, f, indent=4)

        print(f"Results saved to {args.output}")


if __name__ == "__main__":
    main()
