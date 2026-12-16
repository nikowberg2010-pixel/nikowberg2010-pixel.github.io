"""Pitch Replay Stats: local Python soccer video analysis app.

Run:  python app.py
Then open http://127.0.0.1:5000

Upload a game clip, click the four pitch corners, and analyze. Player
detection uses OpenCV background subtraction, team grouping uses jersey
colour clustering, and a homography maps players onto a 105m x 68m pitch.
Distance, speed, space control and possession are estimates. Shots, passes,
tackles and similar events are counted only when you tag them, because a
normal game clip cannot prove those automatically.
"""
from __future__ import annotations

import csv, io, json, math, os, threading, time, uuid
from pathlib import Path

import cv2
import numpy as np
from flask import Flask, jsonify, request, send_file, send_from_directory
from werkzeug.utils import secure_filename

BASE = Path(__file__).resolve().parent
UPLOADS, DATA = BASE / "uploads", BASE / "data"
UPLOADS.mkdir(exist_ok=True); DATA.mkdir(exist_ok=True)
PITCH_W, PITCH_H = 105.0, 68.0
app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024 * 1024


def video_info(path: Path) -> dict:
    cap = cv2.VideoCapture(str(path))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    info = {"fps": round(float(fps), 2), "frames": frames,
            "duration": round(frames / fps, 2) if fps else 0,
            "width": int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)),
            "height": int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))}
    cap.release(); return info


def poster(path: Path, out: Path) -> None:
    cap = cv2.VideoCapture(str(path))
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    cap.set(cv2.CAP_PROP_POS_FRAMES, total // 2)
    ok, frame = cap.read()
    if ok:
        cv2.imwrite(str(out), frame)
    cap.release()


def jersey_colour(frame, x, y, w, h):
    crop = frame[max(0, y + h // 4):y + max(h // 4 + 1, 3 * h // 4),
                 max(0, x + w // 4):x + max(w // 4 + 1, 3 * w // 4)]
    if crop.size == 0:
        return np.array([128, 128, 128], dtype=float)
    pixels = crop.reshape(-1, 3).astype(float)
    # Drop grass-like pixels before taking the median jersey colour.
    green = (pixels[:, 1] > pixels[:, 0] + 18) & (pixels[:, 1] > pixels[:, 2] + 18)
    if (~green).sum() >= 8:
        pixels = pixels[~green]
    return np.median(pixels, axis=0)


def detect_ball(frame):
    hsv = cv2.cvtColor(frame, cv2.COLOR_HSV2BGR) if False else cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(hsv, np.array([0, 0, 190]), np.array([180, 70, 255]))
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    best = None
    for c in contours:
        area = cv2.contourArea(c)
        x, y, w, h = cv2.boundingRect(c)
        if 8 <= area <= 500 and 0.6 <= w / max(h, 1) <= 1.7:
            if best is None or area > best[0]:
                best = (area, [x + w / 2, y + h / 2])
    return best[1] if best else None


def analyse_video(path: Path, corners_norm: list[list[float]], progress=None, cancelled=None, calibration_time: float = 0, max_duration: float = 0) -> dict:
    """Analyse short clips and full matches.

    Long videos use a fast path: frames are sampled at 2 fps, resized to at
    most 960 px wide, skipped frames are grabbed without colour decoding, and
    players are found against a median background built from frames across
    the match. A 40 minute match becomes about 4,800 sampled frames instead
    of 72,000 full resolution frames.
    """
    info = video_info(path)
    fps = info["fps"] or 30
    duration = info["duration"] or 0
    sample_fps = 5 if duration <= 600 else 2 if duration <= 3600 else 1
    step = max(1, int(round(fps / sample_fps)))
    scale = min(1.0, 960 / max(info["width"], 1))
    width, height = int(info["width"] * scale), int(info["height"] * scale)
    image_points, pitch_points = [], []
    default_pitch = [[0, 0], [PITCH_W, 0], [PITCH_W, PITCH_H], [0, PITCH_H]]
    for i, c in enumerate(corners_norm):
        if isinstance(c, dict):
            image_points.append(c["image"]); pitch_points.append(c["pitch"])
        else:
            image_points.append(c); pitch_points.append(default_pitch[i])
    src = np.array([[c[0] * width, c[1] * height] for c in image_points], dtype=np.float32)
    dst = np.array(pitch_points, dtype=np.float32)
    homography, _ = cv2.findHomography(src, dst)
    if homography is None:
        raise ValueError("Those calibration points could not make a pitch map. Choose at least four spread out landmarks.")

    def resized(frame):
        return cv2.resize(frame, (width, height), interpolation=cv2.INTER_AREA) if scale < 1 else frame

    # Median background: players move, so the median across the match is
    # mostly empty pitch. This is far faster than MOG2 on every frame.
    cap = cv2.VideoCapture(str(path)); total = max(info["frames"], 1); samples = []
    for i in range(41):
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(total * i / 40))
        ok, frame = cap.read()
        if ok:
            samples.append(cv2.cvtColor(resized(frame), cv2.COLOR_BGR2GRAY))
    cap.release()
    if not samples:
        raise ValueError("Could not read frames from that video.")
    background = np.median(np.stack(samples), axis=0).astype(np.uint8)
    background = cv2.GaussianBlur(background, (5, 5), 0)

    # Camera tracking: match each sampled frame back to the calibration
    # frame with ORB features from pitch lines and markings, so the
    # landmark calibration follows pans and zooms.
    cap = cv2.VideoCapture(str(path))
    cap.set(cv2.CAP_PROP_POS_FRAMES, int(calibration_time * fps))
    ok_ref, ref_raw = cap.read(); cap.release()
    orb = cv2.ORB_create(1500)
    ref_gray = cv2.cvtColor(resized(ref_raw), cv2.COLOR_BGR2GRAY) if ok_ref else background
    ref_kp, ref_desc = orb.detectAndCompute(ref_gray, None)
    matcher = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True)
    current_homography = homography.copy(); camera_tracked = 0

    cap = cv2.VideoCapture(str(path))
    tracks, active, frames_out, next_id = [], [], [], 1
    prev_gray = None; prev_cam_h = None; current_cam_h = None
    frame_no = sampled = 0
    expected = max(1, total // step)
    started = time.time()
    while True:
        if max_duration and frame_no / fps > max_duration:
            break
        if cancelled and cancelled():
            cap.release(); raise InterruptedError("Analysis cancelled.")
        if frame_no % step:
            if not cap.grab():
                break
            frame_no += 1; continue
        ok, raw = cap.read()
        if not ok:
            break
        frame = resized(raw); sampled += 1
        gray = cv2.GaussianBlur(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), (5, 5), 0)
        # Update calibration for camera pan and zoom.
        if ref_desc is not None and sampled % 2 == 1:
            kp, desc = orb.detectAndCompute(gray, None)
            if desc is not None and len(kp) >= 20:
                matches = sorted(matcher.match(desc, ref_desc), key=lambda m: m.distance)[:160]
                if len(matches) >= 18:
                    src_pts = np.float32([kp[m.queryIdx].pt for m in matches]).reshape(-1, 1, 2)
                    dst_pts = np.float32([ref_kp[m.trainIdx].pt for m in matches]).reshape(-1, 1, 2)
                    cam_h, inliers = cv2.findHomography(src_pts, dst_pts, cv2.RANSAC, 4.0)
                    if cam_h is not None and inliers is not None and int(inliers.sum()) >= 14:
                        candidate = homography @ cam_h
                        if np.all(np.isfinite(candidate)):
                            current_homography = candidate; current_cam_h = cam_h; camera_tracked += 1
        # Detection ensemble: moving/non-green objects on the grass.
        hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
        green = cv2.inRange(hsv, np.array([32, 35, 25]), np.array([95, 255, 255]))
        field = cv2.morphologyEx(green, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8))
        non_green = cv2.bitwise_not(green)
        bg_diff = cv2.threshold(cv2.absdiff(gray, background), 16, 255, cv2.THRESH_BINARY)[1]
        if prev_gray is None:
            frame_diff = bg_diff
        else:
            aligned_prev = prev_gray
            if prev_cam_h is not None and current_cam_h is not None:
                try:
                    warp = np.linalg.inv(current_cam_h) @ prev_cam_h
                    aligned_prev = cv2.warpPerspective(prev_gray, warp, (width, height))
                except np.linalg.LinAlgError:
                    pass
            frame_diff = cv2.threshold(cv2.absdiff(gray, aligned_prev), 14, 255, cv2.THRESH_BINARY)[1]
        prev_gray = gray; prev_cam_h = current_cam_h
        # Players move relative to the pitch; pitch lines mostly cancel out
        # after camera alignment. Keep non-green moving blobs only.
        mask = cv2.bitwise_and(non_green, frame_diff)
        mask = cv2.bitwise_and(mask, cv2.dilate(field, np.ones((9, 9), np.uint8)))
        # Remove long thin pitch lines: players are compact vertical blobs.
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (5, 9)))
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        detections = []
        min_area = max(45, width * height * 0.00008); max_area = width * height * 0.06
        for c in contours:
            x, y, w, h = cv2.boundingRect(c); area = cv2.contourArea(c)
            if min_area <= area <= max_area and h > w * 0.75 and h > height * 0.022:
                feet = np.array([[[x + w / 2, y + h]]], dtype=np.float32)
                mapped = cv2.perspectiveTransform(feet, current_homography)[0][0]
                if -18 <= mapped[0] <= PITCH_W + 18 and -12 <= mapped[1] <= PITCH_H + 12:
                    detections.append({"pos": [round(float(np.clip(mapped[0], 0, PITCH_W)), 2),
                                               round(float(np.clip(mapped[1], 0, PITCH_H)), 2)],
                                       "box": [int(x), int(y), int(w), int(h)],
                                       "colour": jersey_colour(frame, x, y, w, h).tolist()})
        detections = sorted(detections, key=lambda d: -d["box"][2] * d["box"][3])[:30]
        t = round(frame_no / fps, 2)
        active = [tr for tr in active if t - tr["points"][-1]["t"] <= 4.0]
        used, frame_players = set(), []
        for det in detections:
            best, best_dist = None, 11.0
            for track in active:
                if track["id"] in used:
                    continue
                last = track["points"][-1]
                predicted = last["pos"]
                if len(track["points"]) >= 2:
                    prev = track["points"][-2]; dt = max(0.1, last["t"] - prev["t"])
                    gap = min(2.0, t - last["t"])
                    predicted = [last["pos"][0] + (last["pos"][0] - prev["pos"][0]) / dt * gap,
                                 last["pos"][1] + (last["pos"][1] - prev["pos"][1]) / dt * gap]
                dist = math.dist(predicted, det["pos"])
                if dist < best_dist:
                    best, best_dist = track, dist
            if best is None:
                best = {"id": next_id, "points": [], "colours": []}; next_id += 1
                tracks.append(best); active.append(best)
            used.add(best["id"]); best["points"].append({"t": t, "pos": det["pos"]})
            if len(best["colours"]) < 40 and len(best["points"]) % 10 == 1:
                best["colours"].append(det["colour"])
            frame_players.append({"track": best["id"], "pos": det["pos"]})
        ball_px = detect_ball(frame); ball = None
        if ball_px:
            mapped = cv2.perspectiveTransform(np.array([[ball_px]], dtype=np.float32), current_homography)[0][0]
            if 0 <= mapped[0] <= PITCH_W and 0 <= mapped[1] <= PITCH_H:
                ball = [round(float(mapped[0]), 2), round(float(mapped[1]), 2)]
        frames_out.append({"t": t, "players": frame_players, "ball": ball})
        if progress and sampled % 50 == 0:
            elapsed = time.time() - started
            progress(min(99, round(sampled / expected * 100)), sampled, expected,
                     round(elapsed / max(sampled, 1) * max(expected - sampled, 0)))
        frame_no += 1
    cap.release()
    if progress:
        progress(100, sampled, expected, 0)
    tracks = [t for t in tracks if len(t["points"]) >= 8]
    assign_teams(tracks)
    result = build_result(info, tracks, frames_out, source=path.name)
    result["diagnostics"] = {
        "frames_with_players": sum(1 for f in frames_out if f["players"]),
        "average_players_per_frame": round(float(np.mean([len(f["players"]) for f in frames_out])) if frames_out else 0, 1),
        "calibration_points": len(corners_norm), "camera_tracked_frames": camera_tracked}
    result["analysis"] = {"sample_fps": sample_fps, "sampled_frames": sampled,
                          "processing_width": width, "mode": "full match fast mode" if duration > 600 else "clip mode"}
    return result


def assign_teams(tracks) -> None:
    if not tracks:
        return
    colours = np.array([np.median(t["colours"], axis=0) if t["colours"] else [128,128,128] for t in tracks], dtype=np.float32)
    if len(tracks) == 1:
        tracks[0]["team"] = 0; return
    criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 30, 0.5)
    _, labels, _ = cv2.kmeans(colours, 2, None, criteria, 5, cv2.KMEANS_PP_CENTERS)
    for track, label in zip(tracks, labels.ravel()):
        track["team"] = int(label)


def space_control(positions, teams):
    if not positions:
        return [50.0, 50.0]
    xs, ys = np.meshgrid(np.linspace(0, PITCH_W, 53), np.linspace(0, PITCH_H, 35))
    grid = np.stack([xs.ravel(), ys.ravel()], axis=1)
    nearest, dist_best = np.zeros(len(grid), dtype=int), np.full(len(grid), np.inf)
    for pos, team in zip(positions, teams):
        dist = np.sum((grid - np.array(pos)) ** 2, axis=1)
        closer = dist < dist_best
        dist_best[closer], nearest[closer] = dist[closer], team
    blue = float(np.mean(nearest == 0) * 100)
    return [round(blue, 1), round(100 - blue, 1)]


def build_result(info, tracks, frames_out, source="demo") -> dict:
    team_of = {t["id"]: t.get("team", 0) for t in tracks}
    for frame in frames_out:
        for p in frame["players"]:
            p["team"] = team_of.get(p["track"], 0)
    players = []
    for track in tracks:
        pts = track["points"]; distance, speeds = 0.0, []
        for a, b in zip(pts, pts[1:]):
            dt = b["t"] - a["t"]
            if 0 < dt <= 1.0:
                d = math.dist(a["pos"], b["pos"])
                if d / dt <= 11:  # ignore tracking jumps over about 40 km/h
                    distance += d; speeds.append(d / dt * 3.6)
        pos = np.array([p["pos"] for p in pts])
        heat = np.zeros((17, 26), dtype=int)
        for x, y in pos:
            heat[min(16, int(y / PITCH_H * 17)), min(25, int(x / PITCH_W * 26))] += 1
        players.append({
            "id": track["id"], "name": f"Player {track['id']}", "team": track.get("team", 0),
            "distance_m": round(distance, 1), "top_speed_kmh": round(max(speeds, default=0), 1),
            "avg_pos": [round(float(pos[:, 0].mean()), 1), round(float(pos[:, 1].mean()), 1)],
            "thirds_pct": [round(float(np.mean(pos[:, 0] < 35) * 100)), round(float(np.mean((pos[:, 0] >= 35) & (pos[:, 0] < 70)) * 100)), round(float(np.mean(pos[:, 0] >= 70) * 100))],
            "tracked_s": round(pts[-1]["t"] - pts[0]["t"], 1), "heatmap": heat.tolist()})
    team_frames = {0: [], 1: []}; controls, possession = [], [0, 0]
    control_stride = 1 if len(frames_out) <= 2000 else 4
    for frame_index, frame in enumerate(frames_out):
        pos = [p["pos"] for p in frame["players"]]; teams = [p["team"] for p in frame["players"]]
        if len(pos) >= 4 and frame_index % control_stride == 0:
            controls.append(space_control(pos, teams))
        for team in (0, 1):
            tp = [p["pos"] for p in frame["players"] if p["team"] == team]
            if len(tp) >= 3:
                arr = np.array(tp)
                team_frames[team].append({
                    "avg_x": float(arr[:, 0].mean()), "avg_y": float(arr[:, 1].mean()),
                    "width": float(arr[:, 1].max() - arr[:, 1].min()),
                    "length": float(arr[:, 0].max() - arr[:, 0].min()),
                    "line": float(np.percentile(arr[:, 0], 20 if team == 0 else 80))})
        if frame.get("ball") and pos:
            nearest = min(frame["players"], key=lambda p: math.dist(p["pos"], frame["ball"]))
            if math.dist(nearest["pos"], frame["ball"]) < 4:
                possession[nearest["team"]] += 1
    teams_out = []
    for team in (0, 1):
        rows = team_frames[team]
        def avg(key): return round(float(np.mean([r[key] for r in rows])), 1) if rows else 0
        teams_out.append({"team": team, "name": "Blue" if team == 0 else "White",
                          "space_control_pct": round(float(np.mean([c[team] for c in controls])), 1) if controls else 50,
                          "avg_pos": [avg("avg_x"), avg("avg_y")], "width_m": avg("width"),
                          "length_m": avg("length"), "line_height_m": avg("line"),
                          "possession_est_pct": round(possession[team] / max(1, sum(possession)) * 100, 1)})
    return {"id": uuid.uuid4().hex[:10], "created": int(time.time()), "source": source,
            "video": info, "players": sorted(players, key=lambda p: -p["distance_m"]),
            "teams": teams_out, "frames": frames_out, "events": []}


def demo_result() -> dict:
    rng = np.random.default_rng(7); tracks, frames = [], []
    shape = [(5,34),(18,10),(16,26),(16,42),(18,58),(32,20),(29,34),(32,48),(45,12),(48,34),(45,56)]
    homes = []
    for team in (0, 1):
        for x, y in shape:
            homes.append((team, np.array([105 - x if team else x, y], dtype=float)))
    for i, (team, home) in enumerate(homes, 1):
        tracks.append({"id": i, "team": team, "points": [], "colours": [[200, 120, 40] if team == 0 else [240, 240, 240]]})
    for step in range(151):
        t = step / 5; ball = np.array([52 + 22 * math.sin(t / 4), 34 + 13 * math.sin(t / 2.7)])
        players = []
        for i, (team, home) in enumerate(homes, 1):
            pos = np.clip(home + (ball - [52, 34]) * 0.15 + rng.normal(0, 0.35, 2), [2, 2], [103, 66])
            tracks[i - 1]["points"].append({"t": round(t, 2), "pos": pos.tolist()})
            players.append({"track": i, "team": team, "pos": pos.tolist()})
        frames.append({"t": round(t, 2), "players": players, "ball": ball.tolist()})
    return build_result({"fps": 30, "frames": 900, "duration": 30, "width": 1280, "height": 720},
                        tracks, frames, source="Demo simulation")


@app.get("/")
def index():
    return INDEX_HTML


@app.post("/api/upload")
def upload():
    file = request.files.get("video")
    if not file or not file.filename:
        return jsonify(error="Choose a video first."), 400
    name = f"{uuid.uuid4().hex[:8]}_{secure_filename(file.filename)}"
    path = UPLOADS / name; file.save(path)
    poster(path, UPLOADS / (path.stem + ".jpg"))
    return jsonify(file=name, poster=f"/uploads/{path.stem}.jpg", video_url=f"/uploads/{name}", info=video_info(path))


@app.get("/api/poster")
def poster_at():
    path = UPLOADS / Path(request.args.get("file", "")).name
    if not path.exists():
        return jsonify(error="Upload the video again."), 404
    cap = cv2.VideoCapture(str(path)); fps = cap.get(cv2.CAP_PROP_FPS) or 30
    seconds = float(request.args.get("t", 0)); cap.set(cv2.CAP_PROP_POS_FRAMES, int(seconds * fps))
    ok, frame = cap.read(); cap.release()
    if not ok:
        return jsonify(error="Could not load that frame."), 400
    out = UPLOADS / (path.stem + "_poster.jpg"); cv2.imwrite(str(out), frame)
    return jsonify(poster=f"/uploads/{out.name}?t={int(time.time())}")


@app.get("/uploads/<path:name>")
def uploaded(name):
    return send_from_directory(UPLOADS, name)


@app.post("/api/analyse")
def analyse():
    body = request.get_json(force=True)
    path = UPLOADS / Path(body.get("file", "")).name
    corners = body.get("corners") or []
    if not path.exists():
        return jsonify(error="Upload the video again."), 400
    if len(corners) < 4:
        return jsonify(error="Click at least four calibration points first."), 400
    try:
        result = analyse_video(path, corners, calibration_time=float(body.get("calibration_time", 0)), max_duration=float(body.get("max_duration", 0)))
    except Exception as exc:
        return jsonify(error=str(exc)), 400
    save_result(result)
    return jsonify(result)


JOBS = {}

@app.post("/api/analyse/start")
def analyse_start():
    body = request.get_json(force=True)
    path = UPLOADS / Path(body.get("file", "")).name
    corners = body.get("corners") or []
    if not path.exists():
        return jsonify(error="Upload the video again."), 400
    if len(corners) < 4:
        return jsonify(error="Click at least four calibration points first."), 400
    job_id = uuid.uuid4().hex[:10]
    job = {"status": "running", "percent": 0, "sampled": 0, "expected": 0,
           "eta_s": None, "cancel": False, "result": None, "error": None}
    JOBS[job_id] = job
    def run():
        try:
            result = analyse_video(
                path, corners,
                progress=lambda pct, done, total, eta: job.update(
                    percent=pct, sampled=done, expected=total, eta_s=eta),
                cancelled=lambda: job["cancel"], calibration_time=float(body.get("calibration_time", 0)), max_duration=float(body.get("max_duration", 0)))
            save_result(result); job.update(status="done", percent=100, result=result)
        except InterruptedError:
            job.update(status="cancelled")
        except Exception as exc:
            job.update(status="error", error=str(exc))
    threading.Thread(target=run, daemon=True).start()
    return jsonify(job_id=job_id)

@app.get("/api/analyse/status/<job_id>")
def analyse_status(job_id):
    job = JOBS.get(job_id)
    if not job:
        return jsonify(error="That analysis job was not found. Start it again."), 404
    return jsonify({k: job[k] for k in ("status", "percent", "sampled", "expected", "eta_s", "result", "error")})

@app.post("/api/analyse/cancel/<job_id>")
def analyse_cancel(job_id):
    if job_id in JOBS:
        JOBS[job_id]["cancel"] = True
    return jsonify(ok=True)


@app.post("/api/demo")
def demo():
    result = demo_result(); save_result(result); return jsonify(result)


def save_result(result):
    (DATA / f"{result['id']}.json").write_text(json.dumps(result))


@app.get("/api/history")
def history():
    rows = []
    for path in sorted(DATA.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:30]:
        try:
            r = json.loads(path.read_text())
            rows.append({"id": r["id"], "source": r["source"], "created": r["created"], "players": len(r["players"])})
        except Exception:
            pass
    return jsonify(rows)


@app.get("/api/history/<result_id>")
def load_history(result_id):
    path = DATA / f"{Path(result_id).name}.json"
    if not path.exists():
        return jsonify(error="Not found"), 404
    return jsonify(json.loads(path.read_text()))


@app.post("/api/export")
def export():
    result = request.get_json(force=True)
    out = io.StringIO(); writer = csv.writer(out)
    writer.writerow(["section", "name", "team", "distance_m_est", "top_speed_kmh_est", "avg_x_m", "avg_y_m", "tracked_s"])
    for p in result.get("players", []):
        writer.writerow(["player", p["name"], p["team"], p["distance_m"], p["top_speed_kmh"], *p["avg_pos"], p["tracked_s"]])
    for t in result.get("teams", []):
        writer.writerow(["team", t["name"], t["team"], "", "", *t["avg_pos"], ""])
    writer.writerow([]); writer.writerow(["event", "team", "player", "time_s"])
    for e in result.get("events", []):
        writer.writerow([e["type"], e["team"], e.get("player", ""), e["t"]])
    return send_file(io.BytesIO(out.getvalue().encode()), mimetype="text/csv",
                     as_attachment=True, download_name="pitch-replay-stats.csv")


INDEX_HTML = r"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Pitch Replay Stats</title><style>
body{margin:0;font-family:Arial,sans-serif;background:#0d1512;color:#eef5ef}header{padding:18px 22px;background:#12241a}h1{margin:0}main{max-width:1180px;margin:auto;padding:18px}
.card{background:#16241c;border:1px solid #2b4636;border-radius:14px;padding:16px;margin:14px 0}button{background:#f5c518;border:0;border-radius:9px;padding:11px 15px;font-weight:700;cursor:pointer;margin:4px}
button.secondary{background:#284434;color:white}input,select{padding:10px;border-radius:8px;border:1px solid #466653;background:#0d1512;color:white}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:14px}@media(max-width:800px){.grid{grid-template-columns:1fr}}
video,canvas{width:100%;border-radius:10px;background:#000}.wrap{position:relative}.dot{position:absolute;width:16px;height:16px;border:3px solid #f5c518;border-radius:50%;transform:translate(-50%,-50%);pointer-events:none}
table{width:100%;border-collapse:collapse}td,th{padding:8px;border-bottom:1px solid #2b4636;text-align:left}.muted{color:#b7c9bb}.stat{font-size:30px;font-weight:800}.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:10px}
.pill{display:inline-block;background:#284434;border-radius:99px;padding:5px 10px;margin:3px}.event{background:#284434;color:white}.event:hover{background:#f5c518;color:#111}
</style></head><body><header><h1>Pitch Replay Stats</h1><div class="muted">Upload a game clip. Calibrate the pitch. Get player and team stats.</div></header><main>
<section class="card"><h2>1. Upload or try the demo</h2><input type="file" id="file" accept="video/*"><button onclick="upload()">Upload video</button>
<button class="secondary" onclick="demo()">Run demo</button> <span id="status"></span>
<p class="muted">Works with short clips and full matches up to about an hour. Long videos switch to fast mode automatically. Best results come from a fixed wide camera. Distance, speed, space control and possession are estimates.</p><div id="history"></div></section>
<section class="card" id="calCard" style="display:none"><h2>2. Calibrate using landmarks you can actually see</h2>
<p>You do <b>not</b> need the four field corners. Pick a landmark from the list, then click where it is in the frame. Add at least four spread out landmarks. Good choices are the center spot, penalty spots, box corners, halfway line where it meets the touchline, and goal centers.</p>
<div><label>Landmark <select id="landmark"></select></label>
<label>Frame time seconds <input id="posterTime" type="number" min="0" step="1" value="0" style="width:90px"></label>
<button class="secondary" onclick="loadPosterFrame()">Load this frame</button>
<b id="cornerCount">0 landmarks clicked, need at least 4</b></div>
<div class="wrap" id="posterWrap"><img id="poster" style="width:100%;border-radius:10px"></div>
<div id="calibrationList" class="muted"></div>
<label>Analyse <select id="maxDuration"><option value="120">First 2 minutes (test)</option><option value="300">First 5 minutes</option><option value="0">Full video</option></select></label><button class="secondary" onclick="undoCorner()">Undo last point</button><button class="secondary" onclick="resetCorners()">Reset calibration</button><button onclick="analyse()">Analyse video</button><button class="secondary" id="cancelBtn" onclick="cancelAnalyse()" style="display:none">Cancel analysis</button><div id="progressWrap" style="display:none;margin-top:12px"><div style="background:#284434;border-radius:99px;height:18px;overflow:hidden"><div id="progressBar" style="background:#f5c518;height:100%;width:0%"></div></div><p id="progressText" class="muted"></p></div></section>
<section id="results" style="display:none">
<div class="grid"><div class="card"><h2>Game video</h2><video id="video" controls></video>
<h3>Tag events while you watch</h3><label>Team <select id="eventTeam"><option value="0">Blue</option><option value="1">White</option></select></label>
<label>Player <input id="eventPlayer" placeholder="Optional name"></label><div id="eventButtons"></div><div id="eventCounts"></div></div>
<div class="card"><h2>2D pitch replay</h2><canvas id="pitch" width="1050" height="680"></canvas>
<input type="range" id="scrub" min="0" max="0" value="0" style="width:100%"><button onclick="playReplay()">Play replay</button>
<label><input type="checkbox" id="heat" checked> Heatmap for selected player</label> <span id="clock"></span></div></div>
<section class="card"><h2>Team stats</h2><div class="cards" id="teamCards"></div></section>
<section class="card"><h2>Player stats</h2><p class="muted">Rename a track and tick Me for your own stats. Tracks can split when players cross or leave the frame.</p>
<div style="overflow:auto"><table><thead><tr><th>Me</th><th>Player</th><th>Team</th><th>Distance est.</th><th>Top speed est.</th><th>Average position</th><th>Thirds L/M/R</th><th>Tracked</th></tr></thead><tbody id="players"></tbody></table></div>
<button onclick="exportCsv()">Export CSV</button></section></section></main>
<script>
let uploaded=null,corners=[],result=null,selected=null,playing=false;
const $=id=>document.getElementById(id);
async function upload(){const f=$('file').files[0];if(!f)return alert('Choose a video first');$('status').textContent='Uploading...';
 const fd=new FormData();fd.append('video',f);const r=await fetch('/api/upload',{method:'POST',body:fd});uploaded=await r.json();
 if(uploaded.error)return alert(uploaded.error);$('poster').src=uploaded.poster;$('video').src=uploaded.video_url;$('calCard').style.display='block';
 $('posterTime').value=Math.round(uploaded.info.duration/2);$('status').textContent=`${uploaded.info.width}x${uploaded.info.height}, ${uploaded.info.duration}s`;resetCorners();}
const landmarks=[
 ['Center spot',[52.5,34]],['Halfway line, far touchline',[52.5,0]],['Halfway line, near touchline',[52.5,68]],
 ['Left penalty spot',[11,34]],['Right penalty spot',[94,34]],
 ['Left box corner, far side',[16.5,13.84]],['Left box corner, near side',[16.5,54.16]],
 ['Right box corner, far side',[88.5,13.84]],['Right box corner, near side',[88.5,54.16]],
 ['Left six yard corner, far side',[5.5,24.84]],['Left six yard corner, near side',[5.5,43.16]],
 ['Right six yard corner, far side',[99.5,24.84]],['Right six yard corner, near side',[99.5,43.16]],
 ['Left goal center',[0,34]],['Right goal center',[105,34]],
 ['Top left corner flag',[0,0]],['Top right corner flag',[105,0]],
 ['Bottom right corner flag',[105,68]],['Bottom left corner flag',[0,68]]];
$('landmark').innerHTML=landmarks.map((l,i)=>`<option value="${i}">${l[0]}</option>`).join('');
async function loadPosterFrame(){if(!uploaded)return;const t=+$('posterTime').value||0;
 const r=await fetch(`/api/poster?file=${encodeURIComponent(uploaded.file)}&t=${t}`);const data=await r.json();
 if(data.error)return alert(data.error);$('poster').src=data.poster;resetCorners();}
function renderCalibration(){document.querySelectorAll('.dot').forEach(d=>d.remove());
 corners.forEach((c,i)=>{const d=document.createElement('div');d.className='dot';d.title=c.name;
  d.style.left=(c.image[0]*100)+'%';d.style.top=(c.image[1]*100)+'%';$('posterWrap').appendChild(d);});
 $('cornerCount').textContent=`${corners.length} landmarks clicked`+(corners.length>=4?', ready to analyse':`, need ${4-corners.length} more`);
 $('calibrationList').innerHTML=corners.map((c,i)=>`<span class="pill">${i+1}. ${c.name}</span>`).join('');}
function resetCorners(){corners=[];renderCalibration();}
function undoCorner(){corners.pop();renderCalibration();}
$('posterWrap').onclick=e=>{const r=$('poster').getBoundingClientRect();
 const x=(e.clientX-r.left)/r.width,y=(e.clientY-r.top)/r.height;
 if(x<0||x>1||y<0||y>1)return;
 const landmark=landmarks[+$('landmark').value];
 if(corners.some(c=>c.name===landmark[0]))return alert('That landmark is already clicked. Pick a different one.');
 corners.push({name:landmark[0],image:[x,y],pitch:landmark[1]});renderCalibration();
 const next=landmarks.findIndex(l=>!corners.some(c=>c.name===l[0]));if(next>=0)$('landmark').value=next;};
let currentJob=null;
async function analyse(){if(!uploaded||corners.length<4)return alert('Upload and click at least four visible landmarks first');
 $('status').textContent='Analysing...';$('progressWrap').style.display='block';$('cancelBtn').style.display='inline-block';
 const r=await fetch('/api/analyse/start',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({file:uploaded.file,corners,calibration_time:+$('posterTime').value||0,max_duration:+$('maxDuration').value})});
 const started=await r.json();if(started.error)return alert(started.error);currentJob=started.job_id;
 while(true){await new Promise(resolve=>setTimeout(resolve,1000));
  const job=await(await fetch('/api/analyse/status/'+currentJob)).json();
  $('progressBar').style.width=(job.percent||0)+'%';
  $('progressText').textContent=`${job.percent||0}% analysed (${job.sampled||0} of about ${job.expected||0} sampled frames)`+(job.eta_s?`, about ${Math.ceil(job.eta_s/60)} min left`:'');
  if(job.status==='done'){result=job.result;$('cancelBtn').style.display='none';showResult();return;}
  if(job.status==='cancelled'){$('status').textContent='Analysis cancelled.';$('cancelBtn').style.display='none';return;}
  if(job.status==='error'||job.error){alert(job.error||'Analysis failed');$('cancelBtn').style.display='none';return;}}}
async function cancelAnalyse(){if(currentJob)await fetch('/api/analyse/cancel/'+currentJob,{method:'POST'});}
async function demo(){result=await(await fetch('/api/demo',{method:'POST'})).json();$('video').removeAttribute('src');showResult();}
function showResult(){$('results').style.display='block';selected=result.players.length?result.players[0].id:null;
 $('status').textContent=`${result.players.length} player tracks found`+(result.diagnostics?`, average ${result.diagnostics.average_players_per_frame} players per sampled frame`:'');
 if(!result.players.length)$('status').textContent='No player tracks found. Try a frame where more of the pitch is visible, add more landmarks, or use a wider camera clip.';
 $('scrub').max=Math.max(0,result.frames.length-1);renderTeams();renderPlayers();renderEvents();drawFrame(0);loadHistory();}
function renderTeams(){$('teamCards').innerHTML=result.teams.map(t=>`<div class="card"><h3>${t.name}</h3>
 <div class="stat">${t.space_control_pct}%</div><div>space control</div><p>Possession est. ${t.possession_est_pct}%<br>Width ${t.width_m} m<br>Length ${t.length_m} m<br>Line height ${t.line_height_m} m<br>Average position ${t.avg_pos.join(', ')}</p></div>`).join('');}
function renderPlayers(){if(!result.players.length){$('players').innerHTML='<tr><td colspan="8">No tracks passed detection. The 2D pitch and team cards still show, but player stats need visible players and a good calibration.</td></tr>';return;}
 $('players').innerHTML=result.players.map((p,i)=>`<tr>
 <td><input type="checkbox" ${selected===p.id?'checked':''} onchange="selectPlayer(${p.id})"></td>
 <td><input value="${p.name}" onchange="result.players[${i}].name=this.value"></td><td>${p.team?'White':'Blue'}</td>
 <td>${p.distance_m} m</td><td>${p.top_speed_kmh} km/h</td><td>${p.avg_pos.join(', ')}</td><td>${p.thirds_pct.join('% / ')}%</td><td>${p.tracked_s}s</td></tr>`).join('');}
function selectPlayer(id){selected=id;renderPlayers();drawFrame(+$('scrub').value);}
const eventTypes=['Shot','Goal','Assist','Pass','Tackle','Interception','Foul','Corner'];
$('eventButtons').innerHTML=eventTypes.map(e=>`<button class="event" onclick="tagEvent('${e}')">${e}</button>`).join('');
function tagEvent(type){result.events.push({type,team:+$('eventTeam').value,player:$('eventPlayer').value,t:Math.round(($('video').currentTime||0)*10)/10});renderEvents();}
function renderEvents(){const counts={};(result.events||[]).forEach(e=>{const k=`${e.team?'White':'Blue'} ${e.type}`;counts[k]=(counts[k]||0)+1});
 $('eventCounts').innerHTML=Object.entries(counts).map(([k,v])=>`<span class="pill">${k}: ${v}</span>`).join('')||'<span class="muted">No events tagged yet.</span>';}
function drawPitch(ctx){ctx.fillStyle='#256b3a';ctx.fillRect(0,0,1050,680);ctx.strokeStyle='white';ctx.lineWidth=3;
 ctx.strokeRect(10,10,1030,660);ctx.beginPath();ctx.moveTo(525,10);ctx.lineTo(525,670);ctx.stroke();
 ctx.beginPath();ctx.arc(525,340,92,0,7);ctx.stroke();ctx.strokeRect(10,135,165,410);ctx.strokeRect(875,135,165,410);}
function drawFrame(i){if(!result||!result.frames.length)return;const f=result.frames[i];$('scrub').value=i;$('clock').textContent=f.t+'s';
 const c=$('pitch'),ctx=c.getContext('2d');drawPitch(ctx);
 if($('heat').checked){const p=result.players.find(p=>p.id===selected)||result.players[0];
  if(p){const max=Math.max(...p.heatmap.flat(),1);p.heatmap.forEach((row,y)=>row.forEach((v,x)=>{if(v){ctx.fillStyle=`rgba(255,60,0,${0.15+0.65*v/max})`;ctx.fillRect(x*1050/26,y*680/17,1050/26,680/17)}}));}}
 f.players.forEach(p=>{const x=p.pos[0]/105*1050,y=p.pos[1]/68*680;ctx.beginPath();ctx.arc(x,y,p.track===selected?15:10,0,7);
  ctx.fillStyle=p.team?'white':'#4db2ff';ctx.fill();ctx.strokeStyle=p.track===selected?'#f5c518':'#111';ctx.lineWidth=p.track===selected?5:2;ctx.stroke();});
 if(f.ball){ctx.beginPath();ctx.arc(f.ball[0]/105*1050,f.ball[1]/68*680,8,0,7);ctx.fillStyle='#f5c518';ctx.fill();}}
$('scrub').oninput=e=>drawFrame(+e.target.value);$('heat').onchange=()=>drawFrame(+$('scrub').value);
function playReplay(){playing=!playing;let i=+$('scrub').value;const tick=()=>{if(!playing)return;drawFrame(i);i=(i+1)%result.frames.length;setTimeout(tick,120)};tick();}
async function exportCsv(){const r=await fetch('/api/export',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(result)});
 const a=document.createElement('a');a.href=URL.createObjectURL(await r.blob());a.download='pitch-replay-stats.csv';a.click();}
async function loadHistory(){const rows=await(await fetch('/api/history')).json();
 $('history').innerHTML=rows.length?'<h3>Saved analyses</h3>'+rows.map(r=>`<button class="secondary" onclick="loadOne('${r.id}')">${r.source} (${r.players} tracks)</button>`).join(''):'';}
async function loadOne(id){result=await(await fetch('/api/history/'+id)).json();showResult();}
drawPitch($('pitch').getContext('2d'));loadHistory();
</script></body></html>"""

if __name__ == "__main__":
    print("Pitch Replay Stats is running at http://127.0.0.1:5000")
    app.run(host="127.0.0.1", port=5000, debug=False)
