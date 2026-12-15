"""Локальный замер API на синтетических данных."""
import os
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


def main():
    password = secrets.token_urlsafe()
    os.environ["OPERATOR_PASSWORD"] = password
    demo = (ROOT / "data/demo_chat.txt").read_text(encoding="utf8")
    with tempfile.TemporaryDirectory() as folder, TestClient(app) as client:
        os.environ["CHAT_DB"] = str(Path(folder) / "test.sqlite")
        client.post("/api/login", json={"password": password}).raise_for_status()
        samples = []
        stop = Event()
        worker = Thread(target=sample, args=(stop, samples))
        worker.start()
        durations = []
        try:
            for text in [demo, demo, demo, demo * 15]:
                start = time.perf_counter()
                data = client.post("/api/summary", json={"text": text}).raise_for_status().json()
                seconds = time.perf_counter() - start
                durations.append(seconds)
                print(len(text), data.get("parts", 1), round(seconds, 2), data["summary"])
        finally:
            stop.set()
            worker.join()
        print("short_requests_per_min", 180 / sum(durations[:3]))
        for key, values in zip(["cpu_pct", "ram_mib", "gpu_pct", "vram_mib"], zip(*samples)):
            print(key, max((v for v in values if v is not None), default=None))


if __name__ == "__main__":
    main()
