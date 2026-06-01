#!/usr/bin/env python3
import argparse
import json
import os
import shutil
import subprocess
import time
from pathlib import Path
import tempfile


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


def benchmark_build(sage_bin, artifact_counts):
    results = []

    with tempfile.TemporaryDirectory() as tmpdir:
        project_name = "benchmark_project"
        project_dir = Path(tmpdir) / project_name

        # 1. Create project
        print(f"Creating project {project_name}...")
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

        for count in artifact_counts:
            print(f"Benchmarking build with {count} artifacts...")

            # Add artifacts
            for i in range(count):
                artifact_file = project_dir / f"artifact_{i}.dat"
                with open(artifact_file, "wb") as f:
                    f.write(os.urandom(1024 * 1024))  # 1MB artifact

            # Run build
            stdout, duration = run_command([sage_bin, "build"], cwd=project_dir)

            if stdout:
                results.append(
                    {
                        "artifact_count": count,
                        "duration_sec": duration,
                        "status": "success",
                    }
                )
            else:
                results.append(
                    {
                        "artifact_count": count,
                        "duration_sec": duration,
                        "status": "failed",
                    }
                )

            # Cleanup artifacts for next run
            for i in range(count):
                (project_dir / f"artifact_{i}.dat").unlink()

    return results


def main():
    parser = argparse.ArgumentParser(description="Benchmark Sage build performance")
    parser.add_argument("--sage-bin", default="./bin/sage", help="Path to sage binary")
    parser.add_argument(
        "--output", default="data/benchmarks/baseline.json", help="Output JSON file"
    )
    args = parser.parse_args()

    sage_bin = os.path.abspath(args.sage_bin)
    artifact_counts = [1, 10, 50]

    build_results = benchmark_build(sage_bin, artifact_counts)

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

    data["build_benchmarks"] = build_results

    # Calculate BL (Build Latency) - average of 50 artifacts for example, or all
    if build_results:
        data["BL"] = sum(r["duration_sec"] for r in build_results) / len(build_results)

    with open(output_path, "w") as f:
        json.dump(data, f, indent=4)

    print(f"Results saved to {args.output}")


if __name__ == "__main__":
    main()
