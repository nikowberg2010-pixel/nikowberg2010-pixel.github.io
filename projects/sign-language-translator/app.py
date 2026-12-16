"""Sign Language Translator v1. Serves the browser app on port 5008.
Hand tracking runs in the browser with MediaPipe Hands. Video never leaves the device.
"""
from flask import Flask, send_from_directory
import os

app = Flask(__name__, static_folder="static")
BASE = os.path.dirname(os.path.abspath(__file__))


@app.route("/")
def home():
    return send_from_directory(BASE, "index.html")


@app.route("/health")
def health():
    return {"ok": True, "project": "sign-language-translator", "version": 1}


if __name__ == "__main__":
    print("Open http://127.0.0.1:5008")
    app.run(host="127.0.0.1", port=5008, debug=False)
