"""Push-Up and Squat Form Analyzer. Serves browser app on port 5010.

Pose tracking runs in the browser with MediaPipe Pose, so video never
leaves the device. This server only serves the page and a health check.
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
    return {"ok": True, "project": "form-analyzer", "version": 3,
            "exercises": ["pushup", "squat"], "port": 5010}


if __name__ == "__main__":
    print("Open http://127.0.0.1:5010")
    app.run(host="127.0.0.1", port=5010, debug=False)
