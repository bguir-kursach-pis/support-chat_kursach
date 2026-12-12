from flask import Flask, redirect, render_template, send_from_directory, url_for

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
