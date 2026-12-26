"""Запуск локального сайта из start-site.bat."""
import os
import shutil
import socket
import subprocess
import threading
import time
from pathlib import Path

import httpx
import uvicorn

HOST = "127.0.0.1"
PORT = 8000
BASE = f"http://{HOST}:{PORT}"


def ready():
    try:
        with httpx.Client(timeout=1, trust_env=False) as client:
            if client.get(BASE + "/health").json().get("status") != "ok":
                return False
            routes = client.get(BASE + "/openapi.json").json()["paths"]
            return {"/api/chat", "/api/tickets", "/api/summary"} <= routes.keys()
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
        return False


def open_tabs():
    for route in ("/chat", "/support"):
        try:
            os.startfile(BASE + route)
        except OSError:
            print("Откройте в браузере:", BASE + route)


def wait_and_open():
    for _ in range(60):
        if ready():
            open_tabs()
            return
        time.sleep(0.25)
    print("Сервер не ответил. Проверьте запуск:", BASE + "/health")


def start_ollama():
    if os.getenv("OLLAMA_URL"):
        return None
    try:
        with socket.create_connection((HOST, 11434), timeout=0.3):
            return None
    except OSError:
        pass
    exe = shutil.which("ollama") or Path.home() / "AppData/Local/Programs/Ollama/ollama.exe"
    try:
        return subprocess.Popen([exe, "serve"], env={**os.environ, "OLLAMA_HOST": "127.0.0.1:11434"},
                                creationflags=subprocess.CREATE_NO_WINDOW,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        print("Не удалось запустить Ollama. Для новых сводок запустите её вручную.")
        return None


def main():
    with socket.socket() as listener:
        try:
            listener.bind((HOST, PORT))
        except OSError:
            if ready():
                open_tabs()
                return 0
            print("Порт 8000 занят или недоступен. Проверьте, какой сервер уже запущен.")
            return 1
        if not os.getenv("OPERATOR_PASSWORD"):
            os.environ["OPERATOR_PASSWORD"] = "12345"
            print("Пароль оператора для локальной демонстрации: 12345")
        print("Для остановки сайта нажмите Ctrl+C в этом окне.")
        server = uvicorn.Server(uvicorn.Config("server:app", host=HOST, port=PORT))
        model = start_ollama()
        try:
            threading.Thread(target=wait_and_open, daemon=True).start()
            server.run(sockets=[listener])
            return 0 if server.started else 1
        except KeyboardInterrupt:
            return 0
        finally:
            if model is not None and model.poll() is None:
                model.terminate()
                model.wait()


if __name__ == "__main__":
    raise SystemExit(main())
