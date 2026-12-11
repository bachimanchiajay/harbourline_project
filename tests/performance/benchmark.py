"""Latency/throughput benchmark against real processes (not part of the pytest suite).

Starts the simulator and the service on free ports with a temporary store, ingests
round1, then measures /search and /answer sequentially and with concurrent clients.

Run from the repository root:
    PYTHONPATH=src:. python tests/performance/benchmark.py [--requests 200] [--concurrency 8]
"""

import argparse
import json
import os
import platform
import socket
import statistics
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
QUERIES = [q for q in json.loads((ROOT / "questions.json").read_text()) if q["kind"] != "access"]


def free_port() -> int:
    with socket.socket() as connection:
        connection.bind(("127.0.0.1", 0))
        return connection.getsockname()[1]


def wait_ready(url: str, timeout: float = 30) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            if httpx.get(url, timeout=0.5, trust_env=False).status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.05)
    raise RuntimeError("not ready")


def percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, round(fraction * len(ordered) + 0.5) - 1))
    return ordered[index]


def rss_mb(pid: int) -> float | None:
    try:
        output = subprocess.run(
            ["ps", "-o", "rss=", "-p", str(pid)], capture_output=True, text=True
        )
        return round(int(output.stdout.strip()) / 1024, 1)
    except OSError, ValueError:
        return None


def run(port: int, path: str, total: int, concurrency: int) -> dict:
    def one(index: int) -> tuple[float, int]:
        question = QUERIES[index % len(QUERIES)]
        started = time.perf_counter()
        response = client.post(
            f"http://127.0.0.1:{port}{path}",
            json={"query": question["query"], "top_k": 5},
            headers={"Authorization": f"Bearer {question['token']}"},
        )
        return (time.perf_counter() - started) * 1000, response.status_code

    with httpx.Client(trust_env=False, timeout=10) as client:
        started = time.perf_counter()
        with ThreadPoolExecutor(concurrency) as pool:
            samples = list(pool.map(one, range(total)))
        elapsed = time.perf_counter() - started
    latencies = [latency for latency, _ in samples]
    statuses: dict[str, int] = {}
    for _, status in samples:
        statuses[str(status)] = statuses.get(str(status), 0) + 1
    return {
        "endpoint": path,
        "requests": total,
        "concurrency": concurrency,
        "statuses": statuses,
        "mean_ms": round(statistics.fmean(latencies), 2),
        "p50_ms": round(percentile(latencies, 0.50), 2),
        "p95_ms": round(percentile(latencies, 0.95), 2),
        "p99_ms": round(percentile(latencies, 0.99), 2),
        "max_ms": round(max(latencies), 2),
        "throughput_rps": round(total / elapsed, 1),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--requests", type=int, default=200)
    parser.add_argument("--concurrency", type=int, default=8)
    args = parser.parse_args()
    port, sim_port = free_port(), free_port()
    processes: list[subprocess.Popen[bytes]] = []
    with tempfile.TemporaryDirectory() as store:
        env = {
            **os.environ,
            "PYTHONPATH": os.pathsep.join((str(ROOT / "src"), str(ROOT))),
            "PORT": str(port),
            "SIM_PORT": str(sim_port),
            "DATA_DIR": store,
        }
        try:
            sim = [sys.executable, "-c", "from sim.__main__ import main; raise SystemExit(main())"]
            processes.append(subprocess.Popen(sim, cwd=ROOT, env=env, stderr=subprocess.DEVNULL))
            wait_ready(f"http://127.0.0.1:{sim_port}/")
            ingest_code = "from harbourline_search.cli import ingest; raise SystemExit(ingest())"
            started = time.perf_counter()
            ingest = subprocess.run(
                [sys.executable, "-c", ingest_code, "round1"],
                cwd=ROOT,
                env=env,
                capture_output=True,
                check=True,
            )
            ingest_seconds = round(time.perf_counter() - started, 3)
            ingest_report = json.loads(ingest.stdout.decode().strip().splitlines()[-1])
            serve_code = "from harbourline_search.cli import serve; raise SystemExit(serve())"
            started = time.perf_counter()
            server = subprocess.Popen(
                [sys.executable, "-c", serve_code], cwd=ROOT, env=env, stderr=subprocess.DEVNULL
            )
            processes.append(server)
            wait_ready(f"http://127.0.0.1:{port}/health")
            startup_seconds = round(time.perf_counter() - started, 3)
            rss_idle = rss_mb(server.pid)
            runs = [run(port, path, 20, 1) for path in ("/search", "/answer")]  # warm-up
            runs = []
            for path in ("/search", "/answer"):
                runs.append(run(port, path, args.requests, 1))
                runs.append(run(port, path, args.requests, args.concurrency))
            result = {
                "measured": True,
                "environment": {
                    "python": platform.python_version(),
                    "platform": f"{platform.system()} {platform.machine()}",
                    "cpu_count": os.cpu_count(),
                    "note": "Client, service and simulator on the same machine over loopback.",
                },
                "ingest": {
                    "seconds_wall_incl_interpreter_start": ingest_seconds,
                    "documents": ingest_report["documents"],
                    "chunks": ingest_report["chunks"],
                },
                "startup_seconds_to_health_200": startup_seconds,
                "service_rss_mb": {"after_startup": rss_idle, "after_load": rss_mb(server.pid)},
                "runs": runs,
            }
            print(json.dumps(result, indent=2))
        finally:
            for process in reversed(processes):
                process.terminate()
                process.wait(timeout=5)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
