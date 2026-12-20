"""Athlete Operating System. Serves the browser app on port 5011.

All data stays in the browser (localStorage). This server only serves
the page and a health check. Nothing is uploaded anywhere.
"""
import os

from flask import Flask, send_from_directory

app = Flask(__name__, static_folder="static")
BASE = os.path.dirname(os.path.abspath(__file__))


@app.route("/")
def home():
    return send_from_directory(BASE, "index.html")


@app.route("/health")
def health():
    return {"ok": True, "app": "athlete-os"}


if __name__ == "__main__":
    print("Athlete Operating System at http://127.0.0.1:5011")
    app.run(host="127.0.0.1", port=5011)
