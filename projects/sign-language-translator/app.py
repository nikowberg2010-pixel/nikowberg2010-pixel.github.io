"""Sign Language Translator. Serves browser app on port 5008.

Hand tracking runs in browser with MediaPipe Hands. If model.pkl exists
(trained with train_model.py), /api/predict_landmarks uses it so training
improves the live local app. Without model.pkl it returns a clear no_model
response and frontend falls back to rule classifier.
"""
from flask import Flask, jsonify, request, send_from_directory
import math
import os
import pickle
import threading

app = Flask(__name__, static_folder="static")
BASE = os.path.dirname(os.path.abspath(__file__))
MODEL_PATH = os.path.join(BASE, "model.pkl")
_cache = {"mtime": None, "bundle": None, "error": None}
_lock = threading.Lock()


def load_model():
    """Load model.pkl, reloading automatically when file changes."""
    if not os.path.exists(MODEL_PATH):
        return None, "no_model"
    mtime = os.path.getmtime(MODEL_PATH)
    with _lock:
        if _cache["mtime"] == mtime:
            return _cache["bundle"], _cache["error"]
        try:
            with open(MODEL_PATH, "rb") as f:
                bundle = pickle.load(f)
            if isinstance(bundle, dict) and "model" in bundle:
                model, labels = bundle["model"], bundle.get("labels")
            else:
                model, labels = bundle, None
            if labels is None:
                labels = list(getattr(model, "classes_", []))
            bundle = {"model": model, "labels": [str(x) for x in labels],
                      "kind": bundle.get("kind", "unknown") if isinstance(bundle, dict) else "unknown"}
            _cache.update(mtime=mtime, bundle=bundle, error=None)
        except Exception as exc:  # corrupt or incompatible pickle, missing sklearn
            _cache.update(mtime=mtime, bundle=None, error=f"model_load_error: {exc}")
        return _cache["bundle"], _cache["error"]


@app.route("/")
def home():
    return send_from_directory(BASE, "index.html")


@app.route("/health")
def health():
    bundle, error = load_model()
    return {"ok": True, "project": "sign-language-translator", "version": 2,
            "trained_model": bool(bundle),
            "labels": bundle["labels"] if bundle else [],
            "model_error": error}


@app.route("/api/model_status")
def model_status():
    bundle, error = load_model()
    if not bundle:
        return jsonify(ok=False, error=error or "no_model",
                       message="No trained model yet. Run train_windows.bat, or collect samples and run train_model.py, then model.pkl will be used automatically.")
    return jsonify(ok=True, labels=bundle["labels"], kind=bundle["kind"])


@app.route("/api/predict_landmarks", methods=["POST"])
def predict_landmarks():
    data = request.get_json(silent=True) or {}
    feats = data.get("features")
    if feats is None and isinstance(data.get("landmarks"), list):
        feats = [v for p in data["landmarks"] for v in (p if isinstance(p, (list, tuple)) else [p.get("x"), p.get("y"), p.get("z", 0)])]
    if not isinstance(feats, list) or len(feats) != 63:
        return jsonify(ok=False, error="bad_features",
                       message="Send JSON {features: [63 numbers]} normalized like collect_samples.py."), 400
    try:
        feats = [float(v) for v in feats]
    except (TypeError, ValueError):
        return jsonify(ok=False, error="bad_features", message="Features must be numbers."), 400
    if not all(math.isfinite(v) for v in feats):
        return jsonify(ok=False, error="bad_features", message="Features must be finite."), 400
    bundle, error = load_model()
    if not bundle:
        return jsonify(ok=False, error=error or "no_model",
                       message="No trained model yet. Run train_windows.bat first. Rule classifier fallback stays on.")
    model, labels = bundle["model"], bundle["labels"]
    try:
        if hasattr(model, "predict_proba"):
            probs = [float(p) for p in model.predict_proba([feats])[0]]
            classes = [str(c) for c in getattr(model, "classes_", labels)]
        else:
            pred = str(model.predict([feats])[0])
            classes, probs = [pred], [1.0]
    except Exception as exc:
        return jsonify(ok=False, error="predict_error", message=str(exc)), 500
    ranked = sorted(zip(classes, probs), key=lambda t: t[1], reverse=True)
    top3 = [{"label": label, "confidence": round(conf, 4)} for label, conf in ranked[:3]]
    return jsonify(ok=True, label=top3[0]["label"], confidence=top3[0]["confidence"],
                   top3=top3, source="trained_model", kind=bundle["kind"])


if __name__ == "__main__":
    print("Open http://127.0.0.1:5008")
    bundle, _ = load_model()
    print("Trained model:", "loaded, labels " + ", ".join(bundle["labels"]) if bundle else "none yet, rule classifier only")
    app.run(host="127.0.0.1", port=5008, debug=False)
