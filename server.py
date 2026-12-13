import hashlib
import os
import secrets
import sqlite3
from pathlib import Path


from flask import (Flask, abort, g, jsonify, redirect, render_template, request,
                   send_from_directory, url_for)

app = Flask(__name__, static_folder=None)


@app.get("/")
def index():
    return redirect(url_for("chat"))


@app.get("/chat")
def chat():
    return send_from_directory(app.root_path, "chat.html")


@app.get("/support")
def support():
    return render_template("support.html")


app.config.update(
    DATABASE=os.environ.get("CHAT_DB", str(Path(app.instance_path) / "chat.sqlite")),
    MAX_CONTENT_LENGTH=16384,
)
CATEGORIES = ("Карты", "Переводы", "Приложение", "Другое")


def database():
    if "db" not in g:
        path = Path(app.config["DATABASE"])
        path.parent.mkdir(parents=True, exist_ok=True)
        g.db = sqlite3.connect(path)
        g.db.row_factory = sqlite3.Row
        g.db.executescript("""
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
    return g.db


@app.teardown_appcontext
def close_database(error):
    if "db" in g:
        g.db.close()


@app.after_request
def no_cache(response):
    if request.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


def chat_id():
    return hashlib.sha256(request.cookies.get("chat", "").encode()).hexdigest()


def field(key, limit, required=True):
    data = request.get_json()
    value = data.get(key, "") if isinstance(data, dict) else None
    if not isinstance(value, str) or len(value) > limit or (required and not value.strip()):
        abort(400)
    return value.strip()


def history(key):
    db = database()
    chat = db.execute("SELECT category FROM chats WHERE id=?", (key,)).fetchone()
    if not chat:
        return jsonify(None)
    rows = db.execute("SELECT body, created FROM messages WHERE chat_id=? ORDER BY id", (key,))
    return jsonify(category=chat["category"], messages=[dict(row) for row in rows])


@app.get("/api/chat")
def current_chat():
    return history(chat_id())


@app.post("/api/chat")
def start_chat():
    name = field("name", 50)
    phone = field("phone", 30, False)
    category = field("category", 30)
    text = field("text", 1500)
    if category not in CATEGORIES:
        abort(400)
    token = secrets.token_urlsafe(32)
    key = hashlib.sha256(token.encode()).hexdigest()
    with database() as db:
        db.execute("INSERT INTO chats VALUES (?,?,?,?)", (key, name, phone, category))
        db.execute("INSERT INTO messages(chat_id,body) VALUES (?,?)", (key, text))
    response = history(key)
    response.set_cookie("chat", token, httponly=True, samesite="Strict", max_age=2592000,
                        secure=request.is_secure, path="/api")
    return response, 201


@app.post("/api/messages")
def send_message():
    text = field("text", 1500)
    key = chat_id()
    with database() as db:
        if not db.execute("SELECT 1 FROM chats WHERE id=?", (key,)).fetchone():
            abort(404)
        db.execute("INSERT INTO messages(chat_id,body) VALUES (?,?)", (key, text))
    return history(key), 201
