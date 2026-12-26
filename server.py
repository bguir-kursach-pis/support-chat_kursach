import hashlib
import subprocess
import sys
from threading import Lock, Thread
from datetime import datetime, timezone
import logging
import re
import json
import os
import secrets
import sqlite3
from time import monotonic
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel, ConfigDict, Field

from summarizer import summarize_thread as summarize

ROOT = Path(__file__).resolve().parent
app = FastAPI(title="Поддержка и сводки обращений")


class Message(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    text: str = Field(min_length=1, max_length=1500)


class NewChat(Message):
    name: str = Field(min_length=1, max_length=50)
    phone: str = Field(default="", max_length=30)
    category: Literal["Карты", "Переводы", "Приложение", "Другое"]


class SummaryRequest(BaseModel):
    text: str = Field(min_length=1, max_length=60000, pattern=r"\S")
    example_count: Literal[0, 1, 2, 5] = 0


@app.middleware("http")
async def api_headers(request: Request, call_next):
    path = request.url.path
    if not path.startswith("/api/"):
        return await call_next(request)
    limit = 720000 if path == "/api/summary" else 16384
    if int(request.headers.get("content-length", 0)) > limit:
        return JSONResponse({"detail": "Слишком большой запрос"}, status_code=413)
    started = monotonic()
    response = await call_next(request)
    route = request.scope.get("route")
    logging.getLogger("uvicorn.error").info(
        "%s %s status=%s elapsed_ms=%.1f",
        request.method, getattr(route, "path", "unknown"), response.status_code,
        (monotonic() - started) * 1000,
    )
    response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(RequestValidationError)
async def invalid_input(request: Request, exc: RequestValidationError):
    return JSONResponse({"detail": "Проверьте поля запроса"}, status_code=400)


@app.get("/", include_in_schema=False)
def index():
    return RedirectResponse("/chat", status_code=302)


@app.get("/chat", include_in_schema=False)
def chat():
    return FileResponse(ROOT / "chat.html")


SESSION_SECONDS = 8 * 3600
sessions: dict[str, tuple[float, str]] = {}


class Login(BaseModel):
    name: str = Field(min_length=1, max_length=50, pattern=r"\S")
    password: str = Field(min_length=1, max_length=256)


def is_operator(request: Request):
    token = request.cookies.get("operator", "")
    expiry, name = sessions.get(token, (0, ""))
    if expiry <= monotonic():
        return False
    request.state.operator_name = name
    return True


def require_operator(request: Request):
    if not is_operator(request):
        raise HTTPException(401, "Войдите в кабинет оператора")


@app.get("/login", include_in_schema=False)
def login_page():
    return FileResponse(ROOT / "templates" / "login.html")


@app.post("/api/login")
async def login(data: Login, request: Request, response: Response):
    password = os.getenv("OPERATOR_PASSWORD")
    if not password:
        raise HTTPException(503, "Задайте OPERATOR_PASSWORD перед запуском сервера")
    if not secrets.compare_digest(data.password.encode(), password.encode()):
        raise HTTPException(401, "Неверный пароль")
    now = monotonic()
    for key, (expiry, _) in list(sessions.items()):
        if expiry <= now:
            del sessions[key]
    sessions.pop(request.cookies.get("operator", ""), None)
    token = secrets.token_urlsafe(32)
    sessions[token] = (now + SESSION_SECONDS, " ".join(data.name.split()))
    response.set_cookie("operator", token, httponly=True, samesite="strict",
                        secure=request.url.scheme == "https", max_age=SESSION_SECONDS)
    return {"role": "operator"}


@app.post("/api/logout", include_in_schema=False)
async def logout(request: Request):
    sessions.pop(request.cookies.get("operator", ""), None)
    response = RedirectResponse("/login", status_code=303)
    response.delete_cookie("operator")
    return response


@app.get("/support", include_in_schema=False)
def support(request: Request):
    if not is_operator(request):
        return RedirectResponse("/login", status_code=303)
    return FileResponse(ROOT / "templates" / "support.html", headers={"Cache-Control": "no-store"})


@app.get("/health")
def health():
    return {"status": "ok"}


CODE = re.compile(r"\b[A-Z]{1,6}[-:]?\d+(?::\d+)?\b")


def evidence(text, fields):
    """Для каждого поля находим реплику с максимальным числом совпавших слов."""
    def words(value):
        return set(re.findall(r"\w{4,}", value.casefold())) - {"клиент", "поддержка", "указано"}

    lines = [(line, words(line)) for line in text.splitlines() if line.strip()]
    found = []
    for label, value in fields.items():
        tokens = words(value)
        count, line = max(((len(tokens & bag), line) for line, bag in lines), default=(0, ""))
        if count >= 2:
            from summarizer import FIELDS
            found.append(FIELDS.get(label, label) + " · " + line)
    return found


@app.post("/api/summary", dependencies=[Depends(require_operator)])
def summary(data: SummaryRequest):
    try:
        started = monotonic()
        result = summarize(data.text, example_count=data.example_count)
        result["elapsed_seconds"] = round(monotonic() - started, 3)
        source = list(dict.fromkeys(CODE.findall(data.text)))
        output = CODE.findall(" ".join(result["summary"].values()))
        # Совпадение слов помогает оператору найти источник, но не доказывает факт.
        result["evidence"] = evidence(data.text, result["summary"])
        result["source_codes"] = source
        result["last_messages"] = data.text.strip().splitlines()[-4:]
        result["missing_codes"] = [code for code in source if code not in output]
        result["unconfirmed_codes"] = sorted(set(output) - set(source))
        if os.getenv("LOG_SYNTHETIC_DATA") == "1":
            logging.getLogger("uvicorn.error").info("%s", json.dumps(
                {"request": data.model_dump(), "response": result}, ensure_ascii=False))
        return result
    except RuntimeError as exc:
        raise HTTPException(503, "Проверьте Ollama и установленную модель") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


performance_lock = Lock()
performance = {"state": "idle", "done": 0, "total": 9}


def measure_performance():
    # Separate process keeps the benchmark login and temporary database isolated.
    try:
        command = [sys.executable, "-X", "utf8", str(ROOT / "benchmark.py"), "--web"]
        with subprocess.Popen(command, stdout=subprocess.PIPE, encoding="utf8",
                              cwd=ROOT, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) as process:
            report = None
            for line in process.stdout:
                if line.startswith("STEP "):
                    with performance_lock:
                        performance.update(state="running", done=int(line.split()[1]))
                elif line.startswith("REPORT "):
                    report = json.loads(line[7:])
            if process.wait() or not report:
                raise RuntimeError("Benchmark failed")
        report["finished"] = datetime.now(timezone.utc).isoformat()
        with performance_lock:
            performance.update(state="ready", result=report)
    except Exception:
        logging.getLogger("uvicorn.error").exception("Benchmark failed")
        with performance_lock:
            performance.update(state="error")


@app.get("/api/performance", dependencies=[Depends(require_operator)])
def performance_status():
    with performance_lock:
        return performance.copy()


@app.post("/api/performance", dependencies=[Depends(require_operator)], status_code=202)
def start_performance():
    with performance_lock:
        if performance["state"] in ("warming", "running"):
            raise HTTPException(409, "Тест уже запущен")
        performance.update(state="warming", done=0)
        Thread(target=measure_performance, daemon=True).start()
        return performance.copy()


@contextmanager
def database():
    path = Path(os.environ.get("CHAT_DB", ROOT / "instance" / "chat.sqlite"))
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as db:
        db.row_factory = sqlite3.Row
        db.executescript("""
            PRAGMA foreign_keys=ON;
            CREATE TABLE IF NOT EXISTS chats (
                id TEXT PRIMARY KEY, name TEXT NOT NULL, phone TEXT, category TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY, chat_id TEXT NOT NULL REFERENCES chats(id),
                body TEXT NOT NULL, created TEXT DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
            );
            CREATE INDEX IF NOT EXISTS by_chat ON messages(chat_id, id);
        """)
        with db:
            db.execute("BEGIN IMMEDIATE")
            columns = {row["name"] for row in db.execute("PRAGMA table_info(messages)")}
            if "operator_name" not in columns:
                db.execute("ALTER TABLE messages ADD COLUMN operator_name TEXT")
            if "sender" not in columns:
                db.execute("ALTER TABLE messages ADD COLUMN sender TEXT DEFAULT 'client'")
            if not any(row["name"] == "closed" for row in db.execute("PRAGMA table_info(chats)")):
                db.execute("ALTER TABLE chats ADD COLUMN closed INTEGER NOT NULL DEFAULT 0")
            yield db


def chat_id(request: Request):
    return hashlib.sha256(request.cookies.get("chat", "").encode()).hexdigest()


def require_open(db, key):
    row = db.execute("SELECT closed FROM chats WHERE id=?", (key,)).fetchone()
    if not row:
        raise HTTPException(404, "Обращение не найдено")
    if row["closed"]:
        raise HTTPException(409, "Вопрос закрыт")


def history(db, key):
    chat = db.execute("SELECT category, closed FROM chats WHERE id=?", (key,)).fetchone()
    if not chat:
        return None
    rows = db.execute("SELECT body, created, sender, operator_name FROM messages WHERE chat_id=? ORDER BY id", (key,))
    return {"closed": bool(chat["closed"]), "category": chat["category"], "messages": [dict(row) for row in rows]}


@app.get("/api/chat")
def current_chat(request: Request):
    with database() as db:
        return history(db, chat_id(request))


@app.post("/api/chat", status_code=201)
def start_chat(data: NewChat, request: Request, response: Response):
    token = secrets.token_urlsafe(32)
    key = hashlib.sha256(token.encode()).hexdigest()
    with database() as db:
        db.execute("INSERT INTO chats(id,name,phone,category) VALUES (?,?,?,?)", (key, data.name, data.phone, data.category))
        db.execute("INSERT INTO messages(chat_id,body) VALUES (?,?)", (key, data.text))
        response.set_cookie("chat", token, httponly=True, samesite="strict", max_age=2592000,
                            secure=request.url.scheme == "https", path="/api")
        return history(db, key)


@app.post("/api/messages", status_code=201)
def send_message(data: Message, request: Request):
    key = chat_id(request)
    with database() as db:
        require_open(db, key)
        db.execute("INSERT INTO messages(chat_id,body) VALUES (?,?)", (key, data.text))
        return history(db, key)


@app.get("/api/tickets", dependencies=[Depends(require_operator)])
def tickets():
    with database() as db:
        rows = db.execute("""
            SELECT chats.id, chats.name, chats.category, chats.closed, messages.body,
                   messages.created, messages.sender, messages.operator_name
            FROM chats JOIN messages ON chats.id = messages.chat_id
            ORDER BY messages.id
        """)
        result = {}
        for row in rows:
            key = row["id"]
            ticket = result.setdefault(key, {
                "id": key, "closed": bool(row["closed"]), "name": row["name"], "category": row["category"], "messages": []
            })
            ticket["messages"].append([row["body"], row["created"], row["sender"] == "operator", row["operator_name"]])
        return sorted(result.values(), key=lambda item: item["messages"][-1][1], reverse=True)


@app.post("/api/tickets/{key}/reply", dependencies=[Depends(require_operator)], status_code=201)
def reply(key: str, data: Message, request: Request):
    with database() as db:
        require_open(db, key)
        db.execute("INSERT INTO messages(chat_id,body,sender,operator_name) VALUES (?,?,'operator',?)",
                   (key, data.text, request.state.operator_name))
        return {"sent": True}


def close_chat(key):
    with database() as db:
        if not db.execute("UPDATE chats SET closed=1 WHERE id=?", (key,)).rowcount:
            raise HTTPException(404, "Обращение не найдено")
        return {"closed": True}


@app.post("/api/chat/close")
def close_current(request: Request):
    return close_chat(chat_id(request))


@app.post("/api/tickets/{key}/close", dependencies=[Depends(require_operator)])
def close_ticket(key: str):
    return close_chat(key)


@app.delete("/api/tickets/{key}", dependencies=[Depends(require_operator)])
def delete_ticket(key: str):
    with database() as db:
        db.execute("DELETE FROM messages WHERE chat_id=?", (key,))
        if not db.execute("DELETE FROM chats WHERE id=?", (key,)).rowcount:
            raise HTTPException(404, "Обращение не найдено")
        return {"deleted": True}


@app.get("/api/analytics", dependencies=[Depends(require_operator)])
def analytics():
    """Сохранённые результаты эксперимента и синтетические диалоги."""
    report = json.loads((ROOT / "evaluation/dashboard.json").read_bytes())
    groups = {}
    for filename in ("development", "demo_examples", "evaluation", "holdout", "control20", "final20"):
        cases = json.loads((ROOT / "data" / (filename + ".json")).read_bytes())
        groups[filename] = [
            {"text": row.get("text") or row["transcript"],
             "reference": row.get("reference") or " ".join(row["summary"].values()),
             "category": row.get("category", "Без категории")}
            for row in cases
        ]
    run = json.loads((ROOT / "evaluation/control20_v5.json").read_bytes())
    modes = (0, 2, 5)
    answers = {(r["case"], r["shots"]): r for r in run["rows"]}
    for i, case in enumerate(groups["control20"], 1):
        case["answers"] = [answers[i, n] for n in modes]
    columns = ("rouge_l", "bert", "token_f1", "exact_facts")
    metrics = [[n, *(run["means"][str(n)][k] for k in columns)] for n in modes]
    def artifact(name):
        return json.loads((ROOT / "evaluation" / (name + "_v5.json")).read_bytes())

    # В итоговые средние не включаем повторные варианты с шумом и длинным входом.
    rows = artifact("final")["rows"]
    base = {(r["case"], r["shots"]): r for r in rows if r["variant"] == "original"}
    for i, case in enumerate(groups["final20"], 1):
        case["answers"] = [base[i, n] for n in modes]
    from statistics import mean
    final = [[n, *(mean(base[i, n][k] for i in range(1, 21)) for k in columns)] for n in modes]
    return {"groups": groups, "metrics": metrics, "ratings": report["ratings"],
            "finalMetrics": final, "stress": [r for r in rows if r["variant"] != "original"],
            "issues": artifact("issues"), "performanceRun": artifact("performance"),
            "validation": artifact("validation")["means"]}
