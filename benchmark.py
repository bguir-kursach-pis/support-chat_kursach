"""Локальный замер API на синтетических данных."""
import json
import sys
import os
import statistics
import secrets
import subprocess
import tempfile
import time
from pathlib import Path
from threading import Event, Thread

import psutil
from fastapi.testclient import TestClient

from server import ROOT, app


def sample(stop, samples):
    psutil.cpu_percent()
    while not stop.is_set():
        try:
            gpu = subprocess.check_output([
                "nvidia-smi", "--query-gpu=utilization.gpu,memory.used",
                "--format=csv,noheader,nounits", "-i", "0"
            ], text=True, timeout=3)
            usage, memory = map(int, gpu.split(","))
        except (OSError, subprocess.SubprocessError, ValueError):
            usage = memory = None
        samples.append((psutil.cpu_percent(), psutil.virtual_memory().used // 2**20,
                        usage, memory))
        stop.wait(0.5)


def compare(short, long):
    metrics = [
        ("short_mean_s", statistics.mean(short), "<=", 5),
        ("long_mean_s", statistics.mean(long), "<=", 20),
        ("short_per_min", 60 / statistics.mean(short), ">=", 12),
    ]
    return {key: {"value": round(value, 4), "target": limit, "operator": op,
                  "passed": value <= limit if op == "<=" else value >= limit}
            for key, value, op, limit in metrics}


def main():
    password = secrets.token_urlsafe()
    os.environ["OPERATOR_PASSWORD"] = password
    demo = (ROOT / "data/demo_chat.txt").read_text(encoding="utf8")
    with tempfile.TemporaryDirectory() as folder, TestClient(app) as client:
        os.environ["CHAT_DB"] = str(Path(folder) / "test.sqlite")
        client.post("/api/login", json={"name": "Тест", "password": password}).raise_for_status()
        def request_summary(text):
            response = client.post("/api/summary", json={"text": text, "example_count": 5})
            return response.raise_for_status().json()

        warm = request_summary(demo)
        web = "--web" in sys.argv
        if web:
            print("STEP 0", flush=True)
        samples = []
        stop = Event()
        worker = Thread(target=sample, args=(stop, samples))
        worker.start()
        durations = []
        try:
            for text in [demo] * 6 + [demo * 15] * 3:
                start = time.perf_counter()
                data = request_summary(text)
                seconds = time.perf_counter() - start
                durations.append(seconds)
                if web:
                    print("STEP", len(durations), flush=True)
                else:
                    print(len(text), data.get("parts", 1), round(seconds, 3), flush=True)
        finally:
            stop.set()
            worker.join()
        peaks = {}
        for key, values in zip(["cpu_pct", "ram_mib", "gpu_pct", "vram_mib"], zip(*samples)):
            peaks[key] = max((v for v in values if v is not None), default=None)
        result = {
            "method": "FastAPI TestClient, sequential, one warmup excluded, demo_chat.txt x1 and x15",
            "model": warm["model"], "shots": 5, "chars": [len(demo), len(demo)*15],
            "short_seconds": durations[:6], "long_seconds": durations[6:],
            "comparison": compare(durations[:6], durations[6:]),
            "system_peaks": peaks, "samples": len(samples),
            "ram_total_mib": psutil.virtual_memory().total // 2**20,
        }
        if web:
            print("REPORT", json.dumps(result), flush=True)
            return
        output = json.dumps(result, indent=2)
        folder = ROOT / "results"
        folder.mkdir(exist_ok=True)
        (folder / "performance.json").write_text(output, encoding="utf8")
        print(output)


if __name__ == "__main__":
    main()
