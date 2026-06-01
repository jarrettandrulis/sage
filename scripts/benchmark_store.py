#!/usr/bin/env python3
import argparse
import json
import os
import subprocess
import time
from pathlib import Path
import tempfile
import requests
import threading
import concurrent.futures


def discover_store(sage_bin):
    result = subprocess.run([sage_bin, "status"], capture_output=True, text=True)
    for line in result.stdout.splitlines():
        if "Found store at" in line:
            return line.split("Found store at")[-1].strip()
    return None


def monitor_health(store_url, stop_event, interval=0.1):
    latencies = []
    while not stop_event.is_set():
        start = time.perf_counter()
        try:
            r = requests.get(f"{store_url}/health", timeout=2)
            latency = time.perf_counter() - start
            if r.status_code == 200:
                latencies.append(latency)
        except Exception:
            pass
        time.sleep(interval)
    return latencies


def upload_large_file(store_url, file_path):
    start = time.perf_counter()
    try:
        with open(file_path, "rb") as f:
            files = {"file": (os.path.basename(file_path), f)}
            data = {"sub_dir": "benchmarks"}
            r = requests.post(
                f"{store_url}/artifact/upload", files=files, data=data, timeout=300
            )
            duration = time.perf_counter() - start
            if r.status_code == 200:
                return True, duration
            else:
                return False, duration
    except Exception as e:
        return False, time.perf_counter() - start


def benchmark_store(store_url, size_mb=500, concurrency=3):
    print(f"Benchmarking Sage Store at {store_url}")
    print(f"Simulating {concurrency} concurrent uploads of {size_mb}MB each...")

    with tempfile.TemporaryDirectory() as tmpdir:
        file_path = Path(tmpdir) / "large_artifact.dat"
        print(f"Generating {size_mb}MB test file...")
        with open(file_path, "wb") as f:
            # Write in chunks to avoid memory issues
            chunk_size = 1024 * 1024
            for _ in range(size_mb):
                f.write(os.urandom(chunk_size))

        stop_event = threading.Event()
        health_latencies = []

        # Start health monitor
        monitor_thread = threading.Thread(
            target=lambda: health_latencies.extend(
                monitor_health(store_url, stop_event)
            )
        )
        monitor_thread.start()

        # Start concurrent uploads
        start_time = time.time()
        with concurrent.futures.ThreadPoolExecutor(max_workers=concurrency) as executor:
            futures = [
                executor.submit(upload_large_file, store_url, file_path)
                for _ in range(concurrency)
            ]
            results = [f.result() for f in futures]

        end_time = time.time()
        stop_event.set()
        monitor_thread.join()

        total_duration = end_time - start_time
        success_count = sum(1 for r, _ in results if r)
        avg_upload_time = sum(d for _, d in results) / len(results)

        avg_health_latency = (
            sum(health_latencies) / len(health_latencies) if health_latencies else 0
        )
        max_health_latency = max(health_latencies) if health_latencies else 0

        total_mb = size_mb * concurrency
        throughput = total_mb / total_duration

        print(f"Results:")
        print(f"  Success: {success_count}/{concurrency}")
        print(f"  Total Duration: {total_duration:.2f}s")
        print(f"  Aggregate Throughput: {throughput:.2f} MB/s")
        print(f"  Avg Heartbeat Latency: {avg_health_latency*1000:.2f}ms")
        print(f"  Max Heartbeat Latency: {max_health_latency*1000:.2f}ms")

        return {
            "size_mb": size_mb,
            "concurrency": concurrency,
            "total_duration_sec": total_duration,
            "throughput_mbs": throughput,
            "avg_heartbeat_latency_ms": avg_health_latency * 1000,
            "max_heartbeat_latency_ms": max_health_latency * 1000,
            "success_rate": success_count / concurrency,
        }


def main():
    parser = argparse.ArgumentParser(description="Benchmark Sage Store performance")
    parser.add_argument("--sage-bin", default="./bin/sage", help="Path to sage binary")
    parser.add_argument(
        "--store-url", help="Sage Store URL (auto-discovered if omitted)"
    )
    parser.add_argument(
        "--size-mb", type=int, default=500, help="Size of each artifact in MB"
    )
    parser.add_argument(
        "--concurrency", type=int, default=3, help="Number of concurrent uploads"
    )
    parser.add_argument(
        "--output", default="data/benchmarks/baseline.json", help="Output JSON file"
    )
    args = parser.parse_args()

    store_url = args.store_url
    if not store_url:
        store_url = discover_store(args.sage_bin)

    if not store_url:
        print("Error: Could not find Sage Store URL. Ensure Sage Hub is running.")
        return

    results = benchmark_store(store_url, args.size_mb, args.concurrency)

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

    data["store_benchmarks"] = results
    # IOPS is not exactly what we measure, but we can store throughput and latency
    data["store_throughput_mbs"] = results["throughput_mbs"]
    data["store_avg_heartbeat_ms"] = results["avg_heartbeat_latency_ms"]

    with open(output_path, "w") as f:
        json.dump(data, f, indent=4)

    print(f"Results saved to {args.output}")


if __name__ == "__main__":
    main()
