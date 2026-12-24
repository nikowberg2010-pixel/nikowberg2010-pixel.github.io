"""Pitch Replay Stats: local Python soccer video analysis app.

Run:  python app.py
Then open http://127.0.0.1:5000

Upload a game clip, click visible pitch landmarks such as the center spot,
penalty spots, and line intersections, then analyze. Player
detection uses OpenCV background subtraction, team grouping uses jersey
colour clustering, and a homography maps players onto a 105m x 68m pitch.
Distance, speed, space control and possession are estimates. Shots, passes,
tackles and similar events are counted only when you tag them, because a
normal game clip cannot prove those automatically.
"""
from __future__ import annotations

import csv, io, json, math, os, shutil, subprocess, threading, time, uuid
from pathlib import Path

import cv2
import numpy as np
from flask import Flask, jsonify, request, send_file, send_from_directory
from werkzeug.utils import secure_filename

BASE = Path(__file__).resolve().parent
UPLOADS, DATA, OUTPUT = BASE / "uploads", BASE / "data", BASE / "output"
UPLOADS.mkdir(exist_ok=True); DATA.mkdir(exist_ok=True); OUTPUT.mkdir(exist_ok=True)
PITCH_W, PITCH_H = 105.0, 68.0
VERSION = 57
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


def detect_ball(frame, prev_gray=None, predicted=None, debug=False):
    """Find the ball: small, white, round, on grass, and moving.

    White line paint is the main false positive, so candidates are
    scored on roundness, size, green surround, frame motion, and
    distance from the predicted position. Returns [x, y] or None.
    """
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(hsv, np.array([0, 0, 175]), np.array([180, 85, 255]))
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
    # Cut thin line paint out of the white mask first. A ball sitting
    # on a line otherwise merges into the whole line contour and
    # disappears. Only thin line components are removed.
    def thin(opened, horizontal):
        keep = np.zeros_like(opened)
        contours, _ = cv2.findContours(opened, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for c in contours:
            x, y, w, h = cv2.boundingRect(c)
            if (horizontal and h <= 7 and w >= 31) or (not horizontal and w <= 7 and h >= 31):
                cv2.drawContours(keep, [c], -1, 255, -1)
        return keep
    lines = cv2.bitwise_or(
        thin(cv2.morphologyEx(mask, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (31, 1))), True),
        thin(cv2.morphologyEx(mask, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, 31))), False))
    mask = cv2.bitwise_and(mask, cv2.bitwise_not(lines))
    green = cv2.inRange(hsv, np.array([32, 35, 25]), np.array([95, 255, 255]))
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    motion = cv2.absdiff(gray, prev_gray) if prev_gray is not None else None
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    best = None
    for c in contours:
        area = cv2.contourArea(c)
        x, y, w, h = cv2.boundingRect(c)
        if not (5 <= area <= 300 and 3 <= w <= 28 and 3 <= h <= 28):
            continue
        aspect = w / max(h, 1)
        if not (0.55 <= aspect <= 1.8):
            continue
        extent = area / max(1, w * h)
        if extent < 0.52:  # line fragments are thin, a ball is filled
            continue
        cx, cy = x + w / 2, y + h / 2
        pad = max(6, w)
        surround = green[max(0, y - pad):y + h + pad, max(0, x - pad):x + w + pad]
        green_frac = float((surround > 0).mean()) if surround.size else 0
        if green_frac < 0.25:
            continue
        below = green[y + h:y + h + 24, max(0, int(cx) - 4):int(cx) + 5]
        if below.size and float((below > 0).mean()) < 0.25:
            continue  # jersey directly underneath: this is a head
        ring = mask[max(0, y - pad):y + h + pad, max(0, x - pad):x + w + pad]
        if ring.size and float((ring > 0).mean()) > 0.42:
            continue  # white continues around it: line paint, not a ball
        score = extent * 2 + green_frac * 2 - abs(1 - aspect)
        score += 1.0 if 35 <= area <= 150 else (-1.2 if area > 170 else 0.0)
        if w > 15 or h > 15:
            score -= 0.7
        if motion is not None:
            patch = motion[max(0, y):y + h, max(0, x):x + w]
            if patch.size and float(patch.mean()) > 14:
                score += 1.2
        if predicted is not None:
            dist = math.dist([cx, cy], predicted)
            if dist > 150:
                continue
            score += max(0.0, 2.2 - dist / 90.0)
        if debug:
            print('ball cand', round(score,2), round(cx), round(cy), w, h, round(area), round(extent,2), round(green_frac,2))
        if best is None or score > best[0]:
            best = (score, [cx, cy])
    threshold = 1.1 if predicted is not None else 3.6
    return best[1] if best and best[0] > threshold else None


def transform_point(point, homography):
    """Apply a 3x3 homography to one [x, y] point, or return it as is."""
    if homography is None:
        return [float(point[0]), float(point[1])]
    pt = np.array([[[float(point[0]), float(point[1])]]], dtype=np.float32)
    out = cv2.perspectiveTransform(pt, np.asarray(homography, dtype=np.float64))[0][0]
    return [float(out[0]), float(out[1])]


def sane_camera_step(homography, width, height, max_shift_frac=0.42):
    """Reject garbage camera homographies from repetitive line matches.

    A real pan or zoom between sampled frames moves corners a limited
    amount, keeps scale near 1, and never flips the frame. Repetitive
    pitch lines can otherwise produce a wild homography that throws
    every player off the pitch map.
    """
    if homography is None or not np.all(np.isfinite(homography)):
        return False
    corners = np.array([[[0, 0], [width, 0], [width, height], [0, height]]], dtype=np.float32)
    try:
        mapped = cv2.perspectiveTransform(corners, np.asarray(homography, dtype=np.float64))[0]
    except cv2.error:
        return False
    if not np.all(np.isfinite(mapped)):
        return False
    shifts = np.linalg.norm(mapped - corners[0], axis=1)
    if float(shifts.max()) > max(width, height) * max_shift_frac:
        return False
    def area(pts):
        return 0.5 * abs(float(np.dot(pts[:, 0], np.roll(pts[:, 1], 1))
                               - np.dot(pts[:, 1], np.roll(pts[:, 0], 1))))
    ratio = area(mapped) / max(area(corners[0]), 1.0)
    return 0.5 <= ratio <= 2.0


def detect_pass_events(frames):
    """Real passes only: owned, released, travelled, received.

    A pass needs one player close to the ball for at least three sampled
    frames, the ball then travelling at least 4 m, and a different
    player close to it for at least three sampled frames within 3.5 s.
    If the ball is lost for over 0.8 s mid pass, the event is dropped
    instead of drawing a fake line.
    """
    owners = []
    for fr in frames:
        owner, best = None, 2.2
        if fr.get("ball"):
            for pl in fr.get("players", []):
                dist = math.dist(pl["pos"], fr["ball"])
                if dist < best:
                    best, owner = dist, pl["track"]
        owners.append(owner)
    events, i = [], 0
    while i < len(frames):
        owner = owners[i]
        if owner is None or i + 2 >= len(frames) or owners[i + 1] != owner or owners[i + 2] != owner:
            i += 1; continue
        start = i
        while i < len(frames) and owners[i] == owner:
            i += 1
        release = i - 1
        start_ball = frames[release].get("ball")
        if not start_ball:
            continue
        # Ball in flight: find the next stable owner.
        j, lost_since, received = i, None, None
        while j < len(frames) and frames[j]["t"] - frames[release]["t"] <= 3.5:
            if not frames[j].get("ball"):
                lost_since = frames[j]["t"] if lost_since is None else lost_since
                if frames[j]["t"] - lost_since > 0.8:
                    break
            else:
                lost_since = None
                cand = owners[j]
                if cand is not None and cand != owner and j + 2 < len(frames) and owners[j + 1] == cand and owners[j + 2] == cand:
                    received = j; break
            j += 1
        if received is None:
            continue
        end_ball = frames[received].get("ball")
        if not end_ball or math.dist(start_ball, end_ball) < 4.0:
            continue
        path = [{"t": fr["t"], "ball": fr["ball"], "ball_px": fr.get("ball_px")}
                for fr in frames[release:received + 1] if fr.get("ball")]
        events.append({"t_start": frames[release]["t"], "t_end": frames[received]["t"],
                       "from": owner, "to": owners[received], "path": path})
        i = received
    return events


def pass_metrics(events, team_of=None):
    """Classify detected ball transfers and aggregate pass metrics (v13).

    detect_pass_events finds owned, released, travelled, received
    transfers. A transfer is only a completed pass when sender and
    receiver are on the same team. A receiver on the other team is an
    interception, not a completed pass. When team is unknown for either
    player the outcome stays unknown instead of being guessed.
    Length uses the first and last ball positions in the event path.
    Forward progress is the signed x change on the 105 m pitch. Team
    attacking direction is not known, so it is not labelled attacking.
    """
    team_of = team_of or {}
    enriched, players, teams = [], {}, {0: {"attempted": 0, "completed": 0, "intercepted": 0, "received": 0}, 1: {"attempted": 0, "completed": 0, "intercepted": 0, "received": 0}}
    lengths = []
    for ev in events or []:
        sender, receiver = ev.get("from"), ev.get("to")
        st, rt = team_of.get(sender), team_of.get(receiver)
        outcome = "unknown" if st not in (0, 1) or rt not in (0, 1) else ("completed" if st == rt else "intercepted")
        balls = [q["ball"] for q in ev.get("path", []) if q.get("ball")]
        length = math.dist(balls[0], balls[-1]) if len(balls) >= 2 else None
        forward = (balls[-1][0] - balls[0][0]) if len(balls) >= 2 else None
        if length is not None:
            lengths.append(length)
        row = dict(ev)
        row.update({"outcome": outcome, "from_team": st, "to_team": rt,
                    "length_m": round(length, 1) if length is not None else None,
                    "forward_m": round(forward, 1) if forward is not None else None,
                    "duration_s": round(ev["t_end"] - ev["t_start"], 2) if ev.get("t_end") is not None and ev.get("t_start") is not None else None})
        enriched.append(row)
        for track, key in ((sender, "attempted"), (receiver, "received")):
            if track is not None:
                players.setdefault(track, {"track": track, "attempted": 0, "completed": 0, "intercepted": 0, "received": 0})[key] += 1
        if sender is not None and outcome in ("completed", "intercepted"):
            players[sender][outcome] += 1
        if st in teams:
            teams[st]["attempted"] += 1
            if outcome in ("completed", "intercepted"):
                teams[st][outcome] += 1
        if rt in teams:
            teams[rt]["received"] += 1
    known = sum(1 for e in enriched if e["outcome"] != "unknown")
    completed = sum(1 for e in enriched if e["outcome"] == "completed")
    for row in list(players.values()) + list(teams.values()):
        denom = row["completed"] + row["intercepted"]
        row["completion_pct"] = round(row["completed"] / denom * 100, 1) if denom else None
    return {"events": enriched, "attempted": len(enriched), "completed": completed,
            "intercepted": sum(1 for e in enriched if e["outcome"] == "intercepted"),
            "unknown_outcome": len(enriched) - known,
            "completion_pct": round(completed / known * 100, 1) if known else None,
            "avg_length_m": round(sum(lengths) / len(lengths), 1) if lengths else None,
            "players": sorted(players.values(), key=lambda r: (-r["attempted"], r["track"])),
            "teams": [dict(team=t, **teams[t]) for t in (0, 1)]}


def possession_sequences(events, max_gap_s=12.0):
    """Chain completed passes into possession sequences (v14).

    A sequence continues only when the next completed pass is made by
    the player who received the previous one, on the same team, within
    max_gap_s of the previous reception. An interception, an unknown
    outcome, a different sender, or a long gap ends the sequence, so a
    chain is never stitched together across a turnover or a stoppage.
    Net x change is signed pitch x only. Attacking direction is not
    known, so it is not labelled progression toward either goal.
    """
    sequences, current = [], None
    def close():
        if current:
            current["duration_s"] = round(current["t_end"] - current["t_start"], 2)
            current["net_x_change_m"] = (round(current["end_x_m"] - current["start_x_m"], 1)
                                         if current["start_x_m"] is not None and current["end_x_m"] is not None else None)
            sequences.append(current)
    for ev in sorted(events or [], key=lambda e: (e.get("t_start") is None, e.get("t_start") or 0)):
        balls = [q["ball"] for q in ev.get("path", []) if q.get("ball")]
        start_x = round(balls[0][0], 1) if balls else None
        end_x = round(balls[-1][0], 1) if balls else None
        continues = (current is not None and ev.get("outcome") == "completed"
                     and ev.get("from") == current["last_receiver"]
                     and ev.get("from_team") == current["team"]
                     and ev.get("t_start") is not None
                     and 0 <= ev["t_start"] - current["t_end"] <= max_gap_s)
        if ev.get("outcome") != "completed":
            close(); current = None; continue
        if not continues:
            close()
            current = {"team": ev.get("from_team"), "passes": 0,
                       "t_start": ev.get("t_start"), "t_end": ev.get("t_end"),
                       "start_x_m": start_x, "end_x_m": end_x,
                       "players": [], "last_receiver": None}
        current["passes"] += 1
        current["t_end"] = ev.get("t_end")
        current["end_x_m"] = end_x
        current["last_receiver"] = ev.get("to")
        for track in (ev.get("from"), ev.get("to")):
            if track is not None and track not in current["players"]:
                current["players"].append(track)
    close()
    counts = [q["passes"] for q in sequences]
    return {"sequence_count": len(sequences),
            "longest_passes": max(counts, default=0),
            "avg_passes_per_sequence": round(sum(counts) / len(counts), 2) if counts else None,
            "single_pass_sequences": sum(1 for c in counts if c == 1),
            "sequences": sequences}


def pass_thirds(events):
    """Where completed passes start, by pitch third (v15).

    The pitch is split into three 35 m bands along x. A completed pass
    counts for the third it starts in, and a pass that ends in the
    high x third counts as reaching that third. Attacking direction is
    not known from a clip, so the bands are named by pitch x, never
    defensive or final third. Only completed passes count, so an
    interception does not inflate a team's build up numbers.
    """
    starts = [0, 0, 0]
    reached_high = 0
    completed = 0
    for ev in events or []:
        if ev.get("outcome") != "completed":
            continue
        balls = [q["ball"] for q in ev.get("path", []) if q.get("ball")]
        if len(balls) < 2:
            continue
        completed += 1
        starts[min(2, max(0, int(balls[0][0] // 35)))] += 1
        if balls[-1][0] >= 70:
            reached_high += 1
    return {"completed_with_positions": completed,
            "starts_by_third": starts,
            "starts_pct_by_third": [round(100 * s / completed, 1) if completed else None
                                    for s in starts],
            "reached_high_x_third": reached_high,
            "note": "Thirds are pitch x bands. Attacking direction is not "
                    "known, so no band is labelled defensive or final."}


def progressive_passes(events, min_x_gain_m=15.0, attacking_sign_by_team=None):
    """Completed passes that move the ball a long way along pitch x (v16).

    A pass counts when the ball gains at least min_x_gain_m metres of
    pitch x. When the caller knows which way each team attacks, pass
    attacking_sign_by_team like {0: 1, 1: -1} and only gains toward
    that team's attacking end count, which is the usual progressive
    pass idea. Attacking direction is not known from a clip by
    default, so without signs the gain is absolute x movement and a
    long backward pass counts too. The note field says which mode
    was used, so the number is never dressed up as attacking
    progression when direction was guessed. Only completed passes
    count. Share is progressive passes over completed passes with
    positions, overall and per team.
    """
    signs = attacking_sign_by_team or {}
    direction_known = all(signs.get(t) in (1, -1) for t in (0, 1))
    teams = {t: {"team": t, "completed": 0, "progressive": 0, "gains": []}
             for t in (0, 1)}
    completed = 0
    progressive = 0
    gains = []
    for ev in events or []:
        if ev.get("outcome") != "completed":
            continue
        balls = [q["ball"] for q in ev.get("path", []) if q.get("ball")]
        if len(balls) < 2:
            continue
        team = ev.get("from_team")
        dx = balls[-1][0] - balls[0][0]
        gain = dx * signs[team] if direction_known and team in signs else abs(dx)
        completed += 1
        is_progressive = gain >= min_x_gain_m
        if is_progressive:
            progressive += 1
            gains.append(gain)
        if team in teams:
            teams[team]["completed"] += 1
            if is_progressive:
                teams[team]["progressive"] += 1
                teams[team]["gains"].append(gain)
    def share(part, whole):
        return round(100 * part / whole, 1) if whole else None
    def avg_gain(rows):
        return round(sum(rows) / len(rows), 1) if rows else None
    return {"min_x_gain_m": min_x_gain_m,
            "direction_known": direction_known,
            "completed_with_positions": completed,
            "progressive": progressive,
            "progressive_share_pct": share(progressive, completed),
            "avg_x_gain_m": avg_gain(gains),
            "teams": [{"team": t, "completed": teams[t]["completed"],
                       "progressive": teams[t]["progressive"],
                       "progressive_share_pct": share(teams[t]["progressive"],
                                                      teams[t]["completed"]),
                       "avg_x_gain_m": avg_gain(teams[t]["gains"])}
                      for t in (0, 1)],
            "note": ("Gains are toward each team attacking end."
                     if direction_known else
                     "Attacking direction is not known, so gain is "
                     "absolute pitch x movement and a long backward "
                     "pass counts too.")}


def switch_of_play_passes(events, min_lateral_shift_m=20.0):
    """Completed passes that switch play across the pitch (v17).

    A pass counts when the ball moves at least min_lateral_shift_m
    metres across pitch y, either way. Count, share of completed
    passes with positions, and average lateral shift of the switch
    passes are reported overall and per team. Only completed passes
    count, so an interception that happens to travel sideways does
    not inflate the numbers. The shift is absolute y movement.
    Which touchline is left or right depends on clip orientation
    and which way a team attacks, neither of which is known from a
    clip by default, so direction is reported only as toward low y
    or toward high y, never as left or right.
    """
    teams = {t: {"team": t, "completed": 0, "switches": 0, "shifts": [],
                 "to_low_y": 0, "to_high_y": 0} for t in (0, 1)}
    completed = 0
    switches = 0
    shifts = []
    to_low_y = 0
    to_high_y = 0
    for ev in events or []:
        if ev.get("outcome") != "completed":
            continue
        balls = [q["ball"] for q in ev.get("path", []) if q.get("ball")]
        if len(balls) < 2 or len(balls[0]) < 2 or len(balls[-1]) < 2:
            continue
        team = ev.get("from_team")
        dy = balls[-1][1] - balls[0][1]
        shift = abs(dy)
        completed += 1
        is_switch = shift >= min_lateral_shift_m
        if is_switch:
            switches += 1
            shifts.append(shift)
            if dy < 0:
                to_low_y += 1
            else:
                to_high_y += 1
        if team in teams:
            teams[team]["completed"] += 1
            if is_switch:
                teams[team]["switches"] += 1
                teams[team]["shifts"].append(shift)
                if dy < 0:
                    teams[team]["to_low_y"] += 1
                else:
                    teams[team]["to_high_y"] += 1
    def share(part, whole):
        return round(100 * part / whole, 1) if whole else None
    def avg_shift(rows):
        return round(sum(rows) / len(rows), 1) if rows else None
    return {"min_lateral_shift_m": min_lateral_shift_m,
            "completed_with_positions": completed,
            "switches": switches,
            "switch_share_pct": share(switches, completed),
            "avg_lateral_shift_m": avg_shift(shifts),
            "switches_to_low_y": to_low_y,
            "switches_to_high_y": to_high_y,
            "teams": [{"team": t, "completed": teams[t]["completed"],
                       "switches": teams[t]["switches"],
                       "switch_share_pct": share(teams[t]["switches"],
                                                 teams[t]["completed"]),
                       "avg_lateral_shift_m": avg_shift(teams[t]["shifts"]),
                       "switches_to_low_y": teams[t]["to_low_y"],
                       "switches_to_high_y": teams[t]["to_high_y"]}
                      for t in (0, 1)],
            "note": "Lateral shift is absolute pitch y movement. "
                    "Which touchline is left or right depends on "
                    "clip orientation, so direction is reported "
                    "only as toward low y or high y."}

def pass_length_distribution(events):
    """How long completed passes are, in length buckets (v18).

    Average pass length hides the shape of a team's passing. A side
    playing short combinations and a side mixing short passes with
    long diagonals can share the same average. Completed passes are
    bucketed by straight line length from release to reception:
    short under 10 m, medium 10 to under 20 m, long 20 to under
    35 m, and very long 35 m or more, with count, share of completed
    passes with positions, and per team counts. Only completed
    passes count, so an interception that travels a long way does
    not inflate a team's long passing numbers. Length is the
    straight line between the first and last ball positions in the
    event path, the same length pass_metrics reports, not the
    distance the ball actually rolled or flew.
    """
    bounds = [("short", 0.0, 10.0), ("medium", 10.0, 20.0),
              ("long", 20.0, 35.0), ("very_long", 35.0, None)]
    buckets = [{"label": label, "min_m": low, "max_m": high, "count": 0,
                "teams": [0, 0]} for label, low, high in bounds]
    completed = 0
    longest = None
    for ev in events or []:
        if ev.get("outcome") != "completed":
            continue
        balls = [q["ball"] for q in ev.get("path", []) if q.get("ball")]
        if len(balls) < 2:
            continue
        length = math.dist(balls[0], balls[-1])
        completed += 1
        longest = length if longest is None else max(longest, length)
        for bucket in buckets:
            if length >= bucket["min_m"] and (bucket["max_m"] is None
                                              or length < bucket["max_m"]):
                bucket["count"] += 1
                if ev.get("from_team") in (0, 1):
                    bucket["teams"][ev["from_team"]] += 1
                break
    for bucket in buckets:
        bucket["share_pct"] = (round(100 * bucket["count"] / completed, 1)
                               if completed else None)
    return {"completed_with_positions": completed,
            "buckets": buckets,
            "longest_m": round(longest, 1) if longest is not None else None,
            "note": "Length is the straight line from release to "
                    "reception, the same length pass_metrics "
                    "reports. Only completed passes count."}


def pass_direction_split(events, attacking_sign_by_team=None):
    """Which way completed passes travel: along x or sideways (v19).

    Every completed pass with positions is classed by its net ball
    movement from release to reception. When the x movement is at
    least the y movement, the pass counts as toward high x or toward
    low x by the sign of the x change. When the y movement is
    larger, it counts as sideways. A pass with no net movement is
    counted separately as no_net_movement, never forced into a
    direction. Counts and shares of completed passes with positions
    are reported overall and per team. Only completed passes count,
    so an interception or an unknown outcome does not shape a
    team's direction split.

    Toward high x is not called forward, because attacking
    direction is not known from a clip by default and forward
    depends on which goal a team attacks. When the caller knows,
    pass attacking_sign_by_team like {0: 1, 1: -1} and forward and
    backward counts and shares are filled in per team and overall.
    Without signs, forward and backward stay None, stated as
    unknown rather than guessed. Sideways is the same either way.
    """
    signs = attacking_sign_by_team or {}
    direction_known = all(signs.get(t) in (1, -1) for t in (0, 1))
    keys = ("toward_high_x", "toward_low_x", "sideways")
    teams = {t: {"team": t, "completed": 0, "no_net_movement": 0,
                 **{k: 0 for k in keys}} for t in (0, 1)}
    total = {"completed": 0, "no_net_movement": 0, **{k: 0 for k in keys}}
    for ev in events or []:
        if ev.get("outcome") != "completed":
            continue
        balls = [q["ball"] for q in ev.get("path", []) if q.get("ball")]
        if len(balls) < 2 or len(balls[0]) < 2 or len(balls[-1]) < 2:
            continue
        dx = balls[-1][0] - balls[0][0]
        dy = balls[-1][1] - balls[0][1]
        if dx == 0 and dy == 0:
            label = "no_net_movement"
        elif abs(dy) > abs(dx):
            label = "sideways"
        elif dx > 0:
            label = "toward_high_x"
        else:
            label = "toward_low_x"
        total["completed"] += 1
        total[label] += 1
        team = ev.get("from_team")
        if team in teams:
            teams[team]["completed"] += 1
            teams[team][label] += 1
    def share(part, whole):
        return round(100 * part / whole, 1) if whole else None
    def row(counts, team=None):
        out = {"completed": counts["completed"],
               "no_net_movement": counts["no_net_movement"]}
        for k in keys:
            out[k] = counts[k]
            out[k + "_share_pct"] = share(counts[k], counts["completed"])
        if direction_known and team is not None:
            forward_key = "toward_high_x" if signs[team] == 1 else "toward_low_x"
            backward_key = "toward_low_x" if signs[team] == 1 else "toward_high_x"
            out["forward"] = counts[forward_key]
            out["backward"] = counts[backward_key]
        elif direction_known:
            out["forward"] = sum(
                teams[t]["toward_high_x" if signs[t] == 1 else "toward_low_x"]
                for t in (0, 1))
            out["backward"] = sum(
                teams[t]["toward_low_x" if signs[t] == 1 else "toward_high_x"]
                for t in (0, 1))
        else:
            out["forward"] = None
            out["backward"] = None
        # Overall forward shares use completed passes with a known
        # team as the denominator, because a completed pass with an
        # unknown team cannot be classed forward or backward.
        denom = counts["completed"] if team is not None else sum(
            teams[t]["completed"] for t in (0, 1))
        out["forward_share_pct"] = (share(out["forward"], denom)
                                    if out["forward"] is not None else None)
        out["backward_share_pct"] = (share(out["backward"], denom)
                                     if out["backward"] is not None else None)
        return out
    result = {"direction_known": direction_known,
              "completed_with_positions": total["completed"]}
    result.update(row(total))
    result.pop("completed")
    result["teams"] = [{"team": t, **row(teams[t], team=t)} for t in (0, 1)]
    result["note"] = ("Forward and backward are toward each team's "
                      "attacking end." if direction_known else
                      "Attacking direction is not known, so passes "
                      "are reported as toward high x, toward low x, "
                      "or sideways, and forward and backward stay "
                      "unknown instead of being guessed.")
    return result

def pass_network(events, top_n=5):
    """Who actually connects with whom in completed passes (v20).

    Team pass counts hide whether play runs through one hub player
    and one repeated combination, or spreads across the whole side.
    Completed passes are grouped by ordered sender to receiver pair,
    so 4 to 8 and 8 to 4 are different connections. Reports distinct
    connections, repeat connections used at least twice, the top
    connections with their share of completed passes, and per player
    sent, received, total involvement, and distinct partners, plus
    the hub player with the most involvement. Only completed passes
    count, so an interception never becomes a connection between
    opponents, and unknown outcomes and passes with a missing or
    identical sender and receiver are skipped instead of guessed.
    Track ids are per clip, so a hub is a track in this clip, never
    a claim about a named player across games.
    """
    connections = {}
    players = {}
    completed = 0
    for ev in events or []:
        if ev.get("outcome") != "completed":
            continue
        sender, receiver = ev.get("from"), ev.get("to")
        if sender is None or receiver is None or sender == receiver:
            continue
        completed += 1
        team = ev.get("from_team") if ev.get("from_team") in (0, 1) else None
        key = (sender, receiver)
        row = connections.setdefault(key, {"from_track": sender,
                                           "to_track": receiver,
                                           "team": team, "passes": 0})
        if row["team"] != team:
            row["team"] = None
        row["passes"] += 1
        for track, field, partner in ((sender, "sent", receiver),
                                      (receiver, "received", sender)):
            player = players.setdefault(track, {"track": track, "sent": 0,
                                                "received": 0, "partners": set()})
            player[field] += 1
            player["partners"].add(partner)
    def share(part, whole):
        return round(100 * part / whole, 1) if whole else None
    ranked = sorted(connections.values(),
                    key=lambda r: (-r["passes"], str(r["from_track"]),
                                   str(r["to_track"])))
    for row in ranked:
        row["share_pct"] = share(row["passes"], completed)
    player_rows = []
    for player in players.values():
        total = player["sent"] + player["received"]
        player_rows.append({"track": player["track"], "sent": player["sent"],
                            "received": player["received"], "total": total,
                            "distinct_partners": len(player["partners"]),
                            "involvement_share_pct": share(total, 2 * completed)})
    player_rows.sort(key=lambda r: (-r["total"], -r["sent"], str(r["track"])))
    repeat = [r for r in ranked if r["passes"] >= 2]
    teams = []
    for team in (0, 1):
        rows = [r for r in ranked if r["team"] == team]
        team_completed = sum(r["passes"] for r in rows)
        teams.append({"team": team, "completed": team_completed,
                      "distinct_connections": len(rows),
                      "repeat_connections": sum(1 for r in rows if r["passes"] >= 2),
                      "top_connection_passes": rows[0]["passes"] if rows else 0,
                      "top_connection_share_pct": share(rows[0]["passes"], team_completed) if rows else None})
    return {"completed_passes": completed,
            "distinct_connections": len(ranked),
            "repeat_connections": len(repeat),
            "repeat_connection_passes": sum(r["passes"] for r in repeat),
            "top_connection": ranked[0] if ranked else None,
            "top_connections": ranked[:max(0, top_n)],
            "connections": ranked,
            "players_involved": len(player_rows),
            "hub_player": player_rows[0] if player_rows else None,
            "players": player_rows,
            "teams": teams,
            "note": "Connections are ordered sender to receiver pairs "
                    "from completed passes only. Track ids are per "
                    "clip, so the hub is a track in this clip, not a "
                    "named player across games."}


def pass_tempo(events, clip_duration_s=None):
    """How fast completed passes come, overall and per team (v21).

    Pass counts say how much a team passed, tempo says how quickly
    the ball moved between passes, which is the difference between
    patient circulation and one touch combinations. Tempo here is
    the gap between the start times of consecutive completed
    passes: median gap is the headline because one long stoppage
    wrecks a mean, so the mean and the longest gap are reported
    beside it to show that skew instead of hiding it. Passes per
    minute comes two ways and they answer different questions:
    clip tempo divides by the whole clip length, stoppages
    included, while median tempo is 60 over the median gap, the
    rate during typical flowing play. Only completed passes with a
    finite start time count. Interceptions, unknown outcomes, and
    passes with no timestamp are skipped instead of guessed, and a
    team with fewer than two timed completed passes reports no gap
    instead of a fake tempo. Gaps run across turnovers and
    stoppages inside the clip, so this is clip tempo, not a claim
    about in possession speed.
    """
    def finite(value):
        return isinstance(value, (int, float)) and math.isfinite(value)
    def median(values):
        ordered = sorted(values)
        mid = len(ordered) // 2
        if len(ordered) % 2:
            return ordered[mid]
        return (ordered[mid - 1] + ordered[mid]) / 2
    def row(times, team=None):
        times = sorted(times)
        gaps = [b - a for a, b in zip(times, times[1:])]
        med = median(gaps) if gaps else None
        out = {"completed_timed": len(times),
               "first_pass_s": round(times[0], 2) if times else None,
               "last_pass_s": round(times[-1], 2) if times else None,
               "median_gap_s": round(med, 2) if med is not None else None,
               "mean_gap_s": round(sum(gaps) / len(gaps), 2) if gaps else None,
               "longest_gap_s": round(max(gaps), 2) if gaps else None,
               "median_tempo_passes_per_min":
                   round(60 / med, 2) if med else None,
               "clip_passes_per_min":
                   round(len(times) / (clip_duration_s / 60), 2)
                   if finite(clip_duration_s) and clip_duration_s > 0
                   else None}
        if team is not None:
            out = {"team": team, **out}
        return out
    overall, by_team = [], {0: [], 1: []}
    for ev in events or []:
        if ev.get("outcome") != "completed" or not finite(ev.get("t_start")):
            continue
        overall.append(float(ev["t_start"]))
        if ev.get("from_team") in (0, 1):
            by_team[ev["from_team"]].append(float(ev["t_start"]))
    result = row(overall)
    result["clip_duration_s"] = (round(float(clip_duration_s), 2)
                                 if finite(clip_duration_s)
                                 and clip_duration_s > 0 else None)
    result["teams"] = [row(by_team[t], team=t) for t in (0, 1)]
    result["note"] = ("Tempo uses gaps between completed pass start "
                      "times. Median tempo is 60 over the median gap, "
                      "the rate in typical flowing play. Clip passes "
                      "per minute divides by the whole clip, "
                      "stoppages included. Gaps run across turnovers, "
                      "so this is clip tempo, not in possession speed.")
    return result


def penalty_box_entries(events, attacking_sign_by_team=None):
    """Completed passes received inside a penalty box (v22).

    Pass thirds say where play happens, box entries say whether a
    team actually gets the ball into the area chances come from.
    The penalty box on the 105 by 68 m pitch is 16.5 m deep and
    40.32 m wide, so it runs from x 0 to 16.5 at the low x end and
    x 88.5 to 105 at the high x end, with y from 13.84 to 54.16.
    An entry is a completed pass that starts outside a box and is
    received inside that same box. A pass that starts and ends
    inside the box is reported separately as ended in box, not as
    a new entry, so recycling the ball inside the area does not
    inflate the count. Only completed passes count, so an
    intercepted cross into the box is not an entry, and a dribble
    into the box is not counted at all because this only sees
    passes.

    Attacking direction is not known from a clip by default, so
    entries are reported by pitch end, low x box and high x box,
    never as attacking entries. When the caller knows which way
    each team attacks, pass attacking_sign_by_team like
    {0: 1, 1: -1} and attacking box entries are filled in per
    team and overall. Without signs they stay None instead of
    being guessed. Ball positions are estimates, so a reception
    right on the box line can be classed either way.
    """
    signs = attacking_sign_by_team or {}
    direction_known = all(signs.get(t) in (1, -1) for t in (0, 1))
    box_depth_m = 16.5
    box_y_min, box_y_max = 13.84, 54.16

    def box_of(pos):
        if not (isinstance(pos, (list, tuple)) and len(pos) >= 2):
            return None
        x, y = pos[0], pos[1]
        if not (isinstance(x, (int, float)) and isinstance(y, (int, float))
                and math.isfinite(x) and math.isfinite(y)):
            return None
        if not box_y_min <= y <= box_y_max:
            return None
        if x <= box_depth_m:
            return "low_x"
        if x >= PITCH_W - box_depth_m:
            return "high_x"
        return None

    def blank(team=None):
        row = {"completed": 0, "entries": 0, "low_x_entries": 0,
               "high_x_entries": 0, "ended_in_box": 0}
        if team is not None:
            row = {"team": team, **row}
        return row

    total = blank()
    teams = {t: blank(t) for t in (0, 1)}
    for ev in events or []:
        if ev.get("outcome") != "completed":
            continue
        balls = [q["ball"] for q in ev.get("path", []) if q.get("ball")]
        if len(balls) < 2:
            continue
        start, end = balls[0], balls[-1]
        if not all(isinstance(p, (list, tuple)) and len(p) >= 2
                   and isinstance(p[0], (int, float))
                   and isinstance(p[1], (int, float))
                   and math.isfinite(p[0]) and math.isfinite(p[1])
                   for p in (start, end)):
            continue
        end_box = box_of(end)
        is_entry = end_box is not None and box_of(start) != end_box
        for row in [total] + ([teams[ev["from_team"]]]
                              if ev.get("from_team") in teams else []):
            row["completed"] += 1
            if end_box is not None:
                row["ended_in_box"] += 1
            if is_entry:
                row["entries"] += 1
                row[end_box + "_entries"] += 1

    def finish(row, team=None):
        row["entry_share_pct"] = (round(100 * row["entries"] / row["completed"], 1)
                                  if row["completed"] else None)
        if direction_known and team is not None:
            key = "high_x_entries" if signs[team] == 1 else "low_x_entries"
            row["attacking_box_entries"] = row[key]
        elif direction_known:
            row["attacking_box_entries"] = sum(
                teams[t]["high_x_entries" if signs[t] == 1 else "low_x_entries"]
                for t in (0, 1))
        else:
            row["attacking_box_entries"] = None
        return row

    result = {"direction_known": direction_known,
              "box_depth_m": box_depth_m,
              "box_y_range_m": [box_y_min, box_y_max],
              "completed_with_positions": total["completed"]}
    result.update({k: v for k, v in finish(total).items()
                   if k != "completed"})
    result["teams"] = [finish(teams[t], team=t) for t in (0, 1)]
    result["note"] = ("Entries are completed passes received inside "
                      "a penalty box after starting outside it. "
                      + ("Attacking box entries are toward each team "
                         "attacking end." if direction_known else
                         "Attacking direction is not known, so entries "
                         "are reported by pitch end and attacking box "
                         "entries stay unknown instead of being guessed.")
                      + " Dribbles into the box are not counted, and "
                      "ball positions are estimates near the box line.")
    return result


def pass_completion_by_length(events):
    """Completion rate by pass length bucket (v23).

    Pass length distribution (v18) says what lengths a team
    completes. This says what lengths it can actually pull off:
    attempted passes, completed plus intercepted, bucketed short
    under 10 m, medium 10 to under 20 m, long 20 to under 35 m,
    and very long 35 m or more, the same buckets as v18 so the
    two read together. A team can look tidy overall while its
    long diagonals keep getting picked off, and the drop off from
    short completion to long plus (20 m or more) completion is
    that story in one number. Unknown outcome transfers are
    excluded and counted separately, never guessed into either
    column, and passes without usable ball positions are skipped.
    Length is start to end ball distance, an estimate, so a pass
    near a bucket edge can land either side. Buckets with fewer
    than five attempts are flagged small sample, because one
    interception in three attempts is not a 33 percent truth.
    """
    bucket_defs = [("short", "short under 10 m", 0.0, 10.0),
                   ("medium", "medium 10 to under 20 m", 10.0, 20.0),
                   ("long", "long 20 to under 35 m", 20.0, 35.0),
                   ("very_long", "very long 35 m or more", 35.0, None)]

    def blank(team=None):
        row = {"attempted": 0, "completed": 0, "intercepted": 0,
               "buckets": {name: {"bucket": name, "label": label,
                                  "min_m": lo, "max_m": hi,
                                  "attempted": 0, "completed": 0,
                                  "intercepted": 0}
                           for name, label, lo, hi in bucket_defs}}
        if team is not None:
            row = {"team": team, **row}
        return row

    total = blank()
    teams = {t: blank(t) for t in (0, 1)}
    unknown_excluded = 0
    for ev in events or []:
        if ev.get("outcome") not in ("completed", "intercepted"):
            if ev.get("outcome") == "unknown":
                unknown_excluded += 1
            continue
        balls = [q["ball"] for q in ev.get("path", []) if q.get("ball")]
        if len(balls) < 2 or not all(
                isinstance(p, (list, tuple)) and len(p) >= 2
                and isinstance(p[0], (int, float))
                and isinstance(p[1], (int, float))
                and math.isfinite(p[0]) and math.isfinite(p[1])
                for p in (balls[0], balls[-1])):
            continue
        length = math.dist(balls[0][:2], balls[-1][:2])
        bucket = next(name for name, _label, lo, hi in bucket_defs
                      if length >= lo and (hi is None or length < hi))
        for row in [total] + ([teams[ev["from_team"]]]
                              if ev.get("from_team") in teams else []):
            row["attempted"] += 1
            row[ev["outcome"]] += 1
            brow = row["buckets"][bucket]
            brow["attempted"] += 1
            brow[ev["outcome"]] += 1

    def pct(done, tried):
        return round(100 * done / tried, 1) if tried else None

    def finish(row):
        buckets = []
        for name, _label, _lo, _hi in bucket_defs:
            brow = row["buckets"][name]
            brow["completion_pct"] = pct(brow["completed"],
                                         brow["attempted"])
            brow["small_sample"] = brow["attempted"] < 5
            buckets.append(brow)
        row["buckets"] = buckets
        row["completion_pct"] = pct(row["completed"], row["attempted"])
        short = buckets[0]
        long_attempted = buckets[2]["attempted"] + buckets[3]["attempted"]
        long_completed = buckets[2]["completed"] + buckets[3]["completed"]
        row["short_attempted"] = short["attempted"]
        row["short_completion_pct"] = short["completion_pct"]
        row["long_plus_attempted"] = long_attempted
        row["long_plus_completed"] = long_completed
        row["long_plus_completion_pct"] = pct(long_completed,
                                              long_attempted)
        row["drop_off_pct_points"] = (
            round(short["completion_pct"]
                  - row["long_plus_completion_pct"], 1)
            if short["completion_pct"] is not None
            and row["long_plus_completion_pct"] is not None else None)
        return row

    result = finish(total)
    result["unknown_excluded"] = unknown_excluded
    result["teams"] = [finish(teams[t]) for t in (0, 1)]
    result["note"] = ("Attempted is completed plus intercepted passes "
                      "with usable ball positions, in the same length "
                      "buckets as the v18 distribution. Unknown outcome "
                      "transfers are excluded, not guessed. Length is "
                      "an estimate, and buckets under five attempts are "
                      "flagged small sample.")
    return result


def pass_completion_by_direction(events, attacking_sign_by_team=None):
    """Completion rate by pass direction (v24).

    The v19 direction split says which way completed passes
    travel. This says which directions a team can actually pull
    off: attempted passes, completed plus intercepted, classed by
    the same dominant net movement rule as v19, toward high x or
    toward low x when x movement is at least y movement, lateral
    (sideways) when y movement is larger. A pass with no net
    movement is counted separately and kept out of the direction
    buckets, never forced into one. Each direction reports
    attempted, completed, intercepted, share of attempted passes,
    completion rate, and a small sample flag under five attempts,
    overall and per team.

    Forward and backward need attacking direction, which a clip
    does not know by default, so they follow the v19 rule: pass
    attacking_sign_by_team like {0: 1, 1: -1} and forward,
    lateral and backward shares and completion rates are filled
    in per team and overall, with the forward minus backward
    completion gap as the headline. Without signs, forward and
    backward stay None, stated as unknown instead of guessed,
    while lateral is the same either way and toward high x and
    toward low x carry the numbers. Unknown outcome transfers
    are excluded and counted separately, and passes without
    usable ball positions are skipped. Direction is start to end
    ball movement, an estimate, so a pass near the diagonal can
    land either side of the lateral line.
    """
    signs = attacking_sign_by_team or {}
    direction_known = all(signs.get(t) in (1, -1) for t in (0, 1))
    direction_defs = [("toward_high_x", "toward high x"),
                      ("toward_low_x", "toward low x"),
                      ("lateral", "lateral")]

    def blank(team=None):
        row = {"attempted": 0, "completed": 0, "intercepted": 0,
               "no_net_movement": 0,
               "directions": {name: {"direction": name, "label": label,
                                     "attempted": 0, "completed": 0,
                                     "intercepted": 0}
                              for name, label in direction_defs}}
        if team is not None:
            row = {"team": team, **row}
        return row

    total = blank()
    teams = {t: blank(t) for t in (0, 1)}
    unknown_excluded = 0
    for ev in events or []:
        if ev.get("outcome") not in ("completed", "intercepted"):
            if ev.get("outcome") == "unknown":
                unknown_excluded += 1
            continue
        balls = [q["ball"] for q in ev.get("path", []) if q.get("ball")]
        if len(balls) < 2 or not all(
                isinstance(q, (list, tuple)) and len(q) >= 2
                and isinstance(q[0], (int, float))
                and isinstance(q[1], (int, float))
                and math.isfinite(q[0]) and math.isfinite(q[1])
                for q in (balls[0], balls[-1])):
            continue
        dx = balls[-1][0] - balls[0][0]
        dy = balls[-1][1] - balls[0][1]
        rows = [total] + ([teams[ev["from_team"]]]
                          if ev.get("from_team") in teams else [])
        if dx == 0 and dy == 0:
            for row in rows:
                row["no_net_movement"] += 1
            continue
        if abs(dy) > abs(dx):
            label = "lateral"
        elif dx > 0:
            label = "toward_high_x"
        else:
            label = "toward_low_x"
        for row in rows:
            row["attempted"] += 1
            row[ev["outcome"]] += 1
            drow = row["directions"][label]
            drow["attempted"] += 1
            drow[ev["outcome"]] += 1

    def pct(done, tried):
        return round(100 * done / tried, 1) if tried else None

    def finish(row, team=None):
        directions = []
        for name, _label in direction_defs:
            drow = row["directions"][name]
            drow["share_pct"] = pct(drow["attempted"], row["attempted"])
            drow["completion_pct"] = pct(drow["completed"],
                                         drow["attempted"])
            drow["small_sample"] = drow["attempted"] < 5
            directions.append(drow)
            row[name + "_attempted"] = drow["attempted"]
            row[name + "_share_pct"] = drow["share_pct"]
            row[name + "_completion_pct"] = drow["completion_pct"]
        row["directions"] = directions
        row["completion_pct"] = pct(row["completed"], row["attempted"])
        # Forward and backward combine the two x directions per
        # team attacking sign. Overall they sum the team rows, so
        # a pass with an unknown team counts toward high x, low x
        # and lateral but never toward forward or backward, and
        # their shares use attempted passes with a known team.
        def combine(pick):
            if not direction_known:
                return None, None
            # Team direction rows may already be finished into a
            # list, so read through a helper that handles both.
            def counts(t):
                dirs = teams[t]["directions"]
                if isinstance(dirs, dict):
                    src = dirs[pick(t)]
                else:
                    src = next(d for d in dirs
                               if d["direction"] == pick(t))
                return src["attempted"], src["completed"]
            if team is not None:
                return counts(team)
            pairs = [counts(t) for t in (0, 1)]
            return (sum(q[0] for q in pairs),
                    sum(q[1] for q in pairs))

        known_attempted = (row["attempted"] if team is not None else
                           sum(teams[t]["attempted"] for t in (0, 1)))
        for name, pick in (
                ("forward", lambda t: "toward_high_x" if signs[t] == 1
                 else "toward_low_x"),
                ("backward", lambda t: "toward_low_x" if signs[t] == 1
                 else "toward_high_x")):
            attempted, completed = combine(pick)
            row[name + "_attempted"] = attempted
            row[name + "_completed"] = completed
            row[name + "_share_pct"] = (
                pct(attempted, known_attempted)
                if attempted is not None else None)
            row[name + "_completion_pct"] = (
                pct(completed, attempted)
                if attempted is not None else None)
        row["lateral_completed"] = row["directions"][2]["completed"]
        row["forward_minus_backward_completion_pct_points"] = (
            round(row["forward_completion_pct"]
                  - row["backward_completion_pct"], 1)
            if row["forward_completion_pct"] is not None
            and row["backward_completion_pct"] is not None else None)
        return row

    result = finish(total)
    result["direction_known"] = direction_known
    result["unknown_excluded"] = unknown_excluded
    result["teams"] = [finish(teams[t], team=t) for t in (0, 1)]
    result["note"] = (
        "Attempted is completed plus intercepted passes with usable "
        "ball positions, classed by dominant net movement like the "
        "v19 split. Unknown outcome transfers are excluded, not "
        "guessed, no net movement passes are counted separately, "
        "and directions under five attempts are flagged small "
        "sample. " + (
            "Forward and backward are toward each team attacking end."
            if direction_known else
            "Attacking direction is not known, so forward and "
            "backward stay unknown instead of being guessed, and "
            "toward high x, toward low x and lateral carry the "
            "numbers."))
    return result



def pass_completion_by_third(events):
    """Completion rate by starting pitch third (v25).

    Pass thirds (v15) say where completed passes start. This
    says where a team can actually complete them: attempted
    passes, completed plus intercepted, bucketed by the third
    the pass starts in, the same three 35 m pitch x bands as
    v15. A team can look tidy overall while passes starting in
    one third keep getting picked off, and the high x minus
    low x completion gap is that story in one number. Attacking
    direction is not known from a clip, so the bands are named
    low x, middle and high x, never defensive or final third,
    and no band is dressed up as the attacking end. Each third
    reports attempted, completed, intercepted, share of
    attempted passes, and completion rate, overall and per
    team. Unknown outcome transfers are excluded and counted
    separately, never guessed into either column, and passes
    without usable ball positions are skipped. Start position
    is an estimate, so a pass starting near the 35 m or 70 m
    line can land either side. Thirds with fewer than five
    attempts are flagged small sample, because one
    interception in three attempts is not a 33 percent truth.
    """
    third_defs = [("low_x", "low x third under 35 m", 0.0, 35.0),
                  ("middle", "middle third 35 to under 70 m", 35.0, 70.0),
                  ("high_x", "high x third 70 m or more", 70.0, None)]

    def blank(team=None):
        row = {"attempted": 0, "completed": 0, "intercepted": 0,
               "thirds": {name: {"third": name, "label": label,
                                 "min_x_m": lo, "max_x_m": hi,
                                 "attempted": 0, "completed": 0,
                                 "intercepted": 0}
                          for name, label, lo, hi in third_defs}}
        if team is not None:
            row = {"team": team, **row}
        return row

    total = blank()
    teams = {t: blank(t) for t in (0, 1)}
    unknown_excluded = 0
    for ev in events or []:
        if ev.get("outcome") not in ("completed", "intercepted"):
            if ev.get("outcome") == "unknown":
                unknown_excluded += 1
            continue
        balls = [q["ball"] for q in ev.get("path", []) if q.get("ball")]
        if len(balls) < 2 or not all(
                isinstance(q, (list, tuple)) and len(q) >= 2
                and isinstance(q[0], (int, float))
                and isinstance(q[1], (int, float))
                and math.isfinite(q[0]) and math.isfinite(q[1])
                for q in (balls[0], balls[-1])):
            continue
        start_x = balls[0][0]
        # Clamp like pass_thirds, so a start a metre off the
        # calibrated pitch still lands in the nearest third
        # instead of vanishing from the count.
        third = ("low_x" if start_x < 35 else
                 "middle" if start_x < 70 else "high_x")
        for row in [total] + ([teams[ev["from_team"]]]
                              if ev.get("from_team") in teams else []):
            row["attempted"] += 1
            row[ev["outcome"]] += 1
            trow = row["thirds"][third]
            trow["attempted"] += 1
            trow[ev["outcome"]] += 1

    def pct(done, tried):
        return round(100 * done / tried, 1) if tried else None

    def finish(row):
        thirds = []
        for name, _label, _lo, _hi in third_defs:
            trow = row["thirds"][name]
            trow["share_pct"] = pct(trow["attempted"], row["attempted"])
            trow["completion_pct"] = pct(trow["completed"],
                                         trow["attempted"])
            trow["small_sample"] = trow["attempted"] < 5
            thirds.append(trow)
            row[name + "_attempted"] = trow["attempted"]
            row[name + "_share_pct"] = trow["share_pct"]
            row[name + "_completion_pct"] = trow["completion_pct"]
        row["thirds"] = thirds
        row["completion_pct"] = pct(row["completed"], row["attempted"])
        row["high_minus_low_completion_pct_points"] = (
            round(row["high_x_completion_pct"]
                  - row["low_x_completion_pct"], 1)
            if row["high_x_completion_pct"] is not None
            and row["low_x_completion_pct"] is not None else None)
        return row

    result = finish(total)
    result["unknown_excluded"] = unknown_excluded
    result["teams"] = [finish(teams[t]) for t in (0, 1)]
    result["note"] = ("Attempted is completed plus intercepted passes "
                      "with usable ball positions, bucketed by the "
                      "pitch x third the pass starts in, the same "
                      "35 m bands as v15. Attacking direction is not "
                      "known, so no third is labelled defensive or "
                      "final. Unknown outcome transfers are excluded, "
                      "not guessed. Start position is an estimate, "
                      "and thirds under five attempts are flagged "
                      "small sample.")
    return result


def pass_completion_by_channel(events):
    """Completion rate by starting lateral channel (v26).

    Completion by starting third (v25) splits the pitch along
    its length. This splits it across its width: attempted
    passes, completed plus intercepted, bucketed by the channel
    the pass starts in, three bands across the 68 m pitch width
    at 22.7 m and 45.3 m. Central passes are where a team plays
    through traffic and where an interception hurts most, wide
    passes have the touchline and more room, so the central
    minus combined wide completion gap is the headline. Clip
    orientation is not known, so the wide bands are named low y
    and high y, never left or right flank, and neither is
    dressed up as a named wing. Each channel reports attempted,
    completed, intercepted, share of attempted passes, and
    completion rate, overall and per team. Unknown outcome
    transfers are excluded and counted separately, never
    guessed into either column, and passes without usable ball
    positions are skipped. Start position is an estimate, so a
    pass starting near the 22.7 m or 45.3 m line can land
    either side. Channels with fewer than five attempts are
    flagged small sample, because one interception in three
    attempts is not a 33 percent truth.
    """
    channel_defs = [("low_y_wide", "low y wide channel under 22.7 m",
                     0.0, 22.7),
                    ("central", "central channel 22.7 to under 45.3 m",
                     22.7, 45.3),
                    ("high_y_wide", "high y wide channel 45.3 m or more",
                     45.3, None)]

    def blank(team=None):
        row = {"attempted": 0, "completed": 0, "intercepted": 0,
               "channels": {name: {"channel": name, "label": label,
                                   "min_y_m": lo, "max_y_m": hi,
                                   "attempted": 0, "completed": 0,
                                   "intercepted": 0}
                            for name, label, lo, hi in channel_defs}}
        if team is not None:
            row = {"team": team, **row}
        return row

    total = blank()
    teams = {t: blank(t) for t in (0, 1)}
    unknown_excluded = 0
    for ev in events or []:
        if ev.get("outcome") not in ("completed", "intercepted"):
            if ev.get("outcome") == "unknown":
                unknown_excluded += 1
            continue
        balls = [q["ball"] for q in ev.get("path", []) if q.get("ball")]
        if len(balls) < 2 or not all(
                isinstance(q, (list, tuple)) and len(q) >= 2
                and isinstance(q[0], (int, float))
                and isinstance(q[1], (int, float))
                and math.isfinite(q[0]) and math.isfinite(q[1])
                for q in (balls[0], balls[-1])):
            continue
        start_y = balls[0][1]
        # Clamp like pass_completion_by_third, so a start a metre
        # off the calibrated pitch still lands in the nearest
        # channel instead of vanishing from the count.
        channel = ("low_y_wide" if start_y < 22.7 else
                   "central" if start_y < 45.3 else "high_y_wide")
        for row in [total] + ([teams[ev["from_team"]]]
                              if ev.get("from_team") in teams else []):
            row["attempted"] += 1
            row[ev["outcome"]] += 1
            crow = row["channels"][channel]
            crow["attempted"] += 1
            crow[ev["outcome"]] += 1

    def pct(done, tried):
        return round(100 * done / tried, 1) if tried else None

    def finish(row):
        channels = []
        for name, _label, _lo, _hi in channel_defs:
            crow = row["channels"][name]
            crow["share_pct"] = pct(crow["attempted"], row["attempted"])
            crow["completion_pct"] = pct(crow["completed"],
                                         crow["attempted"])
            crow["small_sample"] = crow["attempted"] < 5
            channels.append(crow)
            row[name + "_attempted"] = crow["attempted"]
            row[name + "_share_pct"] = crow["share_pct"]
            row[name + "_completion_pct"] = crow["completion_pct"]
        row["channels"] = channels
        row["completion_pct"] = pct(row["completed"], row["attempted"])
        # Combined wide is both touchline channels together, the
        # honest comparison for central: one wide side alone can
        # be a small sample even when wide play overall is not.
        wide_attempted = (row["low_y_wide_attempted"]
                          + row["high_y_wide_attempted"])
        wide_completed = (channels[0]["completed"]
                          + channels[2]["completed"])
        row["wide_attempted"] = wide_attempted
        row["wide_share_pct"] = pct(wide_attempted, row["attempted"])
        row["wide_completion_pct"] = pct(wide_completed, wide_attempted)
        row["central_minus_wide_completion_pct_points"] = (
            round(row["central_completion_pct"]
                  - row["wide_completion_pct"], 1)
            if row["central_completion_pct"] is not None
            and row["wide_completion_pct"] is not None else None)
        return row

    result = finish(total)
    result["unknown_excluded"] = unknown_excluded
    result["teams"] = [finish(teams[t]) for t in (0, 1)]
    result["note"] = ("Attempted is completed plus intercepted passes "
                      "with usable ball positions, bucketed by the "
                      "lateral channel the pass starts in, three "
                      "bands across the 68 m pitch width at 22.7 m "
                      "and 45.3 m. Clip orientation is not known, "
                      "so wide channels are named low y and high y, "
                      "never left or right. Unknown outcome "
                      "transfers are excluded, not guessed. Start "
                      "position is an estimate, and channels under "
                      "five attempts are flagged small sample.")
    return result



def pass_completion_by_phase(events, clip_duration_s=None):
    """Completion rate by clip phase (v27).

    Completion by length, direction, third and channel split
    passes by where and how they were played. This splits them
    by when: attempted passes, completed plus intercepted,
    bucketed into the first, middle and final third of the
    clip by pass start time, with the final minus first
    completion gap as the headline. A team can look steady
    overall while its passing falls apart late in the clip, or
    the other way round, and two teams trending opposite ways
    can cancel out in the overall line. Clip phase is clip
    time only: a clip can start mid match, so no phase is
    labelled a half, a minute mark, or fatigue, and nothing
    here claims why a trend happened. When the clip duration
    is known the thirds are thirds of the clip, otherwise they
    are thirds of the span from the first to the last timed
    attempted pass, and the boundaries used are reported either
    way. Each phase reports attempted, completed, intercepted,
    share of attempted passes, and completion rate, overall
    and per team, on the same boundaries for both teams.
    Unknown outcome transfers are excluded and counted
    separately, never guessed into either column, and passes
    without a usable start time are excluded and counted as
    untimed. Phases with fewer than five attempts are flagged
    small sample, because one interception in three attempts
    is not a 33 percent truth.
    """
    phase_defs = [("first", "first third of the clip"),
                  ("middle", "middle third of the clip"),
                  ("final", "final third of the clip")]
    known = []
    unknown_excluded = 0
    untimed_excluded = 0
    for ev in events or []:
        if ev.get("outcome") not in ("completed", "intercepted"):
            if ev.get("outcome") == "unknown":
                unknown_excluded += 1
            continue
        t = ev.get("t_start")
        if not isinstance(t, (int, float)) or not math.isfinite(t):
            untimed_excluded += 1
            continue
        known.append(ev)
    # Boundaries: thirds of the clip when its duration is known
    # and usable, else thirds of the observed pass span. A zero
    # span puts every pass in the first phase and the gap stays
    # None, rather than inventing a trend from one moment.
    if isinstance(clip_duration_s, (int, float)) and \
            math.isfinite(clip_duration_s) and clip_duration_s > 0:
        start_s, end_s = 0.0, float(clip_duration_s)
        basis = "clip duration"
    elif known:
        times = [ev["t_start"] for ev in known]
        start_s, end_s = min(times), max(times)
        basis = "first to last timed attempted pass"
    else:
        start_s, end_s = 0.0, 0.0
        basis = "no timed attempted passes"
    width = (end_s - start_s) / 3.0
    bounds = [start_s, start_s + width, start_s + 2 * width, end_s]

    def phase_of(t):
        if width <= 0 or t < bounds[1]:
            return "first"
        if t < bounds[2]:
            return "middle"
        return "final"

    def blank(team=None):
        row = {"attempted": 0, "completed": 0, "intercepted": 0,
               "phases": {name: {"phase": name, "label": label,
                                 "start_s": round(bounds[i], 1),
                                 "end_s": round(bounds[i + 1], 1),
                                 "attempted": 0, "completed": 0,
                                 "intercepted": 0}
                          for i, (name, label) in enumerate(phase_defs)}}
        if team is not None:
            row = {"team": team, **row}
        return row

    total = blank()
    teams = {t: blank(t) for t in (0, 1)}
    for ev in known:
        phase = phase_of(ev["t_start"])
        for row in [total] + ([teams[ev["from_team"]]]
                              if ev.get("from_team") in teams else []):
            row["attempted"] += 1
            row[ev["outcome"]] += 1
            prow = row["phases"][phase]
            prow["attempted"] += 1
            prow[ev["outcome"]] += 1

    def pct(done, tried):
        return round(100 * done / tried, 1) if tried else None

    def finish(row):
        phases = []
        for name, _label in phase_defs:
            prow = row["phases"][name]
            prow["share_pct"] = pct(prow["attempted"], row["attempted"])
            prow["completion_pct"] = pct(prow["completed"],
                                         prow["attempted"])
            prow["small_sample"] = prow["attempted"] < 5
            phases.append(prow)
            row[name + "_attempted"] = prow["attempted"]
            row[name + "_share_pct"] = prow["share_pct"]
            row[name + "_completion_pct"] = prow["completion_pct"]
        row["phases"] = phases
        row["completion_pct"] = pct(row["completed"], row["attempted"])
        row["final_minus_first_completion_pct_points"] = (
            round(row["final_completion_pct"]
                  - row["first_completion_pct"], 1)
            if row["final_completion_pct"] is not None
            and row["first_completion_pct"] is not None else None)
        return row

    result = finish(total)
    result["unknown_excluded"] = unknown_excluded
    result["untimed_excluded"] = untimed_excluded
    result["phase_basis"] = basis
    result["clip_start_s"] = round(start_s, 1)
    result["clip_end_s"] = round(end_s, 1)
    result["teams"] = [finish(teams[t]) for t in (0, 1)]
    result["note"] = ("Attempted is completed plus intercepted passes "
                      "with a usable start time, bucketed into the "
                      "first, middle and final third of the clip by "
                      "pass start time. Clip phase is clip time only, "
                      "never a half, a minute mark, or fatigue, "
                      "because a clip can start mid match. Unknown "
                      "outcome and untimed passes are excluded and "
                      "counted, not guessed. Phases under five "
                      "attempts are flagged small sample.")
    return result

def pass_streaks(events):
    """Longest completed pass streak per team (v28).

    Possession sequences (v14) chain passes only when the
    receiver makes the next pass within 12 seconds, so a
    sequence can end while the same team still has the ball,
    through a dribble, a second touch by someone else, or a
    slow restart. This asks the simpler team question: how
    many completed passes did a team string together in a row
    before the run broke. Timed known outcome passes are read
    in start time order, and a streak is a maximal run of
    consecutive completed passes by the same team. It needs
    no receiver chain and has no time limit. An intercepted
    pass by either team ends the run and starts none, a
    completed pass by the other team ends it and starts a
    new one, and an unknown outcome transfer ends it too, so
    a streak is never stitched across an outcome that was
    not seen. Unknown outcome and untimed passes are excluded
    and counted separately, never guessed. Only detected
    transfers can break a streak, so a shot, a foul, the ball
    going out, or an undetected turnover in between does not
    end one, and with no time limit a streak can span a
    stoppage. It is consecutive detected completed passes,
    not proof of one continuous possession. Each row reports
    completed passes, streak count, longest streak with its
    start and end times, average streak length, the share of
    completed passes that came in streaks of five or more,
    and the streak length distribution, overall and per team.
    Rows with fewer than five streaks are flagged small
    sample, because one long run in three streaks is not a
    reliable share.
    """
    bucket_defs = [("one", "1 pass", 1, 1),
                   ("two", "2 passes", 2, 2),
                   ("three", "3 passes", 3, 3),
                   ("four", "4 passes", 4, 4),
                   ("five_plus", "5 or more passes", 5, None)]
    timed = []
    unknown_excluded = 0
    untimed_excluded = 0
    unknown_team_excluded = 0
    for ev in events or []:
        if ev.get("outcome") not in ("completed", "intercepted"):
            if ev.get("outcome") == "unknown":
                unknown_excluded += 1
                timed.append(ev)
            continue
        t = ev.get("t_start")
        if not isinstance(t, (int, float)) or not math.isfinite(t):
            untimed_excluded += 1
            continue
        if ev.get("outcome") == "completed" and \
                ev.get("from_team") not in (0, 1):
            unknown_team_excluded += 1
            timed.append(ev)
            continue
        timed.append(ev)
    # Unknown outcome and unknown team transfers stay in the
    # order only as breakers when timed. Untimed ones cannot
    # be placed, so they are counted above and left out, and
    # the note says a streak is over timed passes only.
    ordered = sorted(
        [ev for ev in timed
         if isinstance(ev.get("t_start"), (int, float))
         and math.isfinite(ev["t_start"])],
        key=lambda ev: ev["t_start"])
    streaks = []
    current = None

    def close():
        nonlocal current
        if current:
            streaks.append(current)
        current = None

    for ev in ordered:
        if ev.get("outcome") != "completed" or \
                ev.get("from_team") not in (0, 1):
            close()
            continue
        if current is None or current["team"] != ev["from_team"]:
            close()
            current = {"team": ev["from_team"], "passes": 0,
                       "t_start": ev["t_start"],
                       "t_end": ev.get("t_end")}
        current["passes"] += 1
        if isinstance(ev.get("t_end"), (int, float)) and \
                math.isfinite(ev["t_end"]):
            current["t_end"] = ev["t_end"]
        else:
            current["t_end"] = ev["t_start"]
    close()

    def pct(part, whole):
        return round(100 * part / whole, 1) if whole else None

    def finish(rows, team=None):
        completed = sum(q["passes"] for q in rows)
        longest = max(rows, key=lambda q: q["passes"], default=None)
        five_plus = [q for q in rows if q["passes"] >= 5]
        distribution = []
        row = {}
        if team is not None:
            row["team"] = team
        row.update({
            "completed": completed,
            "streak_count": len(rows),
            "longest_streak": longest["passes"] if longest else 0,
            "longest_streak_team": longest["team"] if longest else None,
            "longest_streak_start_s": (
                round(longest["t_start"], 1) if longest else None),
            "longest_streak_end_s": (
                round(longest["t_end"], 1) if longest else None),
            "avg_streak_length": (
                round(completed / len(rows), 2) if rows else None),
            "five_plus_streaks": len(five_plus),
            "five_plus_passes": sum(q["passes"] for q in five_plus),
            "five_plus_share_of_completed_pct": pct(
                sum(q["passes"] for q in five_plus), completed),
            "small_sample": len(rows) < 5,
        })
        for name, label, lo, hi in bucket_defs:
            count = sum(1 for q in rows
                        if q["passes"] >= lo
                        and (hi is None or q["passes"] <= hi))
            distribution.append({
                "bucket": name, "label": label,
                "min_passes": lo, "max_passes": hi,
                "streaks": count,
                "share_pct": pct(count, len(rows)),
                "small_sample": len(rows) < 5})
            row[name + "_streaks"] = count
            row[name + "_share_pct"] = pct(count, len(rows))
        row["distribution"] = distribution
        return row

    result = finish(streaks)
    result["unknown_excluded"] = unknown_excluded
    result["untimed_excluded"] = untimed_excluded
    result["unknown_team_excluded"] = unknown_team_excluded
    result["teams"] = [finish([q for q in streaks
                               if q["team"] == t], team=t)
                       for t in (0, 1)]
    result["note"] = ("A streak is consecutive timed detected "
                      "completed passes by the same team, with no "
                      "receiver chain and no time limit, unlike "
                      "possession sequences. An interception by "
                      "either team, a completed pass by the other "
                      "team, or a timed unknown outcome transfer ends "
                      "it. Unknown outcome, untimed, and unknown "
                      "team passes are excluded and counted, not "
                      "guessed. Only detected transfers break a "
                      "streak, so a shot, foul, ball out, or "
                      "undetected turnover does not, and a streak "
                      "can span a stoppage. Rows under five "
                      "streaks are flagged small sample.")
    return result


def pass_speed_distribution(events):
    """How fast completed passes travel, in speed buckets (v29).

    Pass length (v18) says how far completed passes go and
    pass tempo (v21) says how often they start, but neither
    says how quickly the ball itself moves. A side can play
    the same lengths as another while rolling the ball slowly
    or zipping it, and the receiver gets a very different
    amount of time either way. Completed passes are bucketed
    by estimated average ball speed, slow under 5 m/s, medium
    5 to under 10 m/s, fast 10 to under 15 m/s, and very fast
    15 m/s or more, with count, share, median, mean and
    fastest speed, and the fast plus share at 10 m/s or more,
    overall and per team. Speed is the straight line length
    from release to reception, the same length pass_metrics
    reports, divided by the detected release to reception
    time. It is an average over the pass, not peak ball
    speed, and not the distance the ball actually rolled or
    flew. Release and reception times come from sampled
    detection, so a short pass timed a fraction of a second
    off can land a bucket away, and the fastest single pass
    is the least reliable number here. Only completed passes
    count, so an intercepted ball travelling quickly does not
    inflate a team speed line. Unknown outcome and
    intercepted passes are excluded and counted separately,
    and completed passes without usable ball positions, a
    positive duration, or any ball movement are excluded and
    counted as unusable, never guessed. Buckets with fewer
    than five passes are flagged small sample, because one
    pass in three is not a 33 percent truth.
    """
    bucket_defs = [("slow", "slow under 5 m/s", 0.0, 5.0),
                   ("medium", "medium 5 to under 10 m/s", 5.0, 10.0),
                   ("fast", "fast 10 to under 15 m/s", 10.0, 15.0),
                   ("very_fast", "very fast 15 m/s or more",
                    15.0, None)]
    speeds = []
    team_speeds = {0: [], 1: []}
    unknown_excluded = 0
    intercepted_excluded = 0
    unusable_excluded = 0
    for ev in events or []:
        if ev.get("outcome") != "completed":
            if ev.get("outcome") == "unknown":
                unknown_excluded += 1
            elif ev.get("outcome") == "intercepted":
                intercepted_excluded += 1
            continue
        balls = [q["ball"] for q in ev.get("path", []) if q.get("ball")]
        t_start, t_end = ev.get("t_start"), ev.get("t_end")
        if len(balls) < 2 or not all(
                isinstance(q, (list, tuple)) and len(q) >= 2
                and isinstance(q[0], (int, float))
                and isinstance(q[1], (int, float))
                and math.isfinite(q[0]) and math.isfinite(q[1])
                for q in (balls[0], balls[-1])) or not (
                isinstance(t_start, (int, float))
                and isinstance(t_end, (int, float))
                and math.isfinite(t_start) and math.isfinite(t_end)
                and t_end > t_start):
            unusable_excluded += 1
            continue
        length = math.dist(balls[0], balls[-1])
        if length <= 0:
            unusable_excluded += 1
            continue
        speed = length / (t_end - t_start)
        speeds.append(speed)
        if ev.get("from_team") in team_speeds:
            team_speeds[ev["from_team"]].append(speed)

    def pct(part, whole):
        return round(100 * part / whole, 1) if whole else None

    def finish(rows, team=None):
        ordered = sorted(rows)
        count = len(ordered)
        if count:
            middle = count // 2
            median = (ordered[middle] if count % 2
                      else (ordered[middle - 1]
                            + ordered[middle]) / 2)
        else:
            median = None
        fast_plus = sum(1 for q in rows if q >= 10.0)
        row = {}
        if team is not None:
            row["team"] = team
        row.update({
            "completed_with_speed": count,
            "median_speed_mps": (round(median, 1)
                                 if median is not None else None),
            "mean_speed_mps": (round(sum(rows) / count, 1)
                               if count else None),
            "fastest_mps": (round(max(rows), 1) if count else None),
            "fast_plus_count": fast_plus,
            "fast_plus_share_pct": pct(fast_plus, count),
            "small_sample": count < 5,
        })
        buckets = []
        for name, label, lo, hi in bucket_defs:
            bucket_count = sum(1 for q in rows
                               if q >= lo
                               and (hi is None or q < hi))
            buckets.append({
                "bucket": name, "label": label,
                "min_mps": lo, "max_mps": hi,
                "count": bucket_count,
                "share_pct": pct(bucket_count, count),
                "small_sample": bucket_count < 5})
            row[name + "_count"] = bucket_count
            row[name + "_share_pct"] = pct(bucket_count, count)
        row["buckets"] = buckets
        return row

    result = finish(speeds)
    result["unknown_excluded"] = unknown_excluded
    result["intercepted_excluded"] = intercepted_excluded
    result["unusable_excluded"] = unusable_excluded
    result["teams"] = [finish(team_speeds[t], team=t) for t in (0, 1)]
    result["note"] = ("Speed is estimated average ball speed, the "
                      "straight line length from release to "
                      "reception divided by the detected release "
                      "to reception time. It is not peak ball "
                      "speed, and sampled detection timing makes "
                      "short passes especially noisy. Only "
                      "completed passes count. Unknown outcome, "
                      "intercepted, and unusable passes are "
                      "excluded and counted, not guessed. Buckets "
                      "under five passes are flagged small sample.")
    return result


def team_compactness(frames, min_visible_players=5,
                     compact_radius_m=15.0):
    """How compact each team shape is over time (v30).

    Team width and length already report the bounding box of
    the visible players, but a bounding box is set by the
    single widest or deepest player, so one winger hugging
    the touchline makes the whole team look stretched. This
    measures the shape with every visible player included.
    For each sampled frame and team, the compactness radius
    is the mean distance from each visible player to the
    team centroid, and nearest teammate spacing is the mean
    distance from each visible player to their closest
    teammate. A small radius with small spacing is a tight
    block, a large radius is a stretched shape, and the
    first third against final third median radius shows
    whether the shape tightened or stretched as the clip
    went on. A frame counts as compact when its radius is
    15 m or less, which is a defined cut for comparison,
    not a coaching standard.

    Only visible tracked players count, and that is the big
    limit. A normal clip does not show all 22 players, the
    camera crop cuts players out, and a team with its far
    side players off screen will look more compact than it
    really is. Frames with fewer than five visible players
    for a team are excluded and counted, because a radius
    from two or three players is not a team shape, and the
    average visible player count is reported beside every
    number so a radius built on five players is never read
    as one built on eleven. The goalkeeper is included
    when tracked, which stretches the radius of a team
    defending deep. Consecutive sampled frames are not
    independent observations, so fewer than 30 used frames
    is flagged small sample. Untimed frames, players with
    unusable positions, and players with unknown team are
    excluded and counted, never guessed.
    """
    rows = {0: [], 1: []}
    too_few = {0: 0, 1: 0}
    unusable_frames_excluded = 0
    invalid_position_excluded = 0
    unknown_team_excluded = 0

    def usable_number(value):
        return (isinstance(value, (int, float))
                and not isinstance(value, bool)
                and math.isfinite(value))

    for frame in frames or []:
        if not isinstance(frame, dict) or not usable_number(
                frame.get("t")):
            unusable_frames_excluded += 1
            continue
        by_team = {0: [], 1: []}
        for player in frame.get("players") or []:
            if not isinstance(player, dict):
                invalid_position_excluded += 1
                continue
            team = player.get("team")
            if team not in (0, 1) or isinstance(team, bool):
                unknown_team_excluded += 1
                continue
            pos = player.get("pos")
            if not (isinstance(pos, (list, tuple))
                    and len(pos) >= 2
                    and usable_number(pos[0])
                    and usable_number(pos[1])):
                invalid_position_excluded += 1
                continue
            by_team[team].append((float(pos[0]), float(pos[1])))
        for team in (0, 1):
            points = by_team[team]
            if len(points) < min_visible_players:
                too_few[team] += 1
                continue
            centroid = (sum(p[0] for p in points) / len(points),
                        sum(p[1] for p in points) / len(points))
            radius = (sum(math.dist(p, centroid) for p in points)
                      / len(points))
            spacing = (sum(min(math.dist(p, q) for q in points
                               if q is not p) for p in points)
                       / len(points))
            rows[team].append({"t": float(frame["t"]),
                               "visible": len(points),
                               "radius": radius,
                               "spacing": spacing})

    def median(values):
        if not values:
            return None
        ordered = sorted(values)
        middle = len(ordered) // 2
        if len(ordered) % 2:
            return ordered[middle]
        return (ordered[middle - 1] + ordered[middle]) / 2

    def rounded(value):
        if value is None:
            return None
        result = round(value, 1)
        return 0.0 if result == 0 else result

    def finish(team):
        team_rows = sorted(rows[team], key=lambda r: r["t"])
        radii = [r["radius"] for r in team_rows]
        spacings = [r["spacing"] for r in team_rows]
        count = len(team_rows)
        compact = sum(1 for r in radii if r <= compact_radius_m)
        first_median = final_median = change = None
        if count and team_rows[-1]["t"] > team_rows[0]["t"]:
            start = team_rows[0]["t"]
            span = team_rows[-1]["t"] - start
            first_median = median(
                [r["radius"] for r in team_rows
                 if r["t"] < start + span / 3])
            final_median = median(
                [r["radius"] for r in team_rows
                 if r["t"] >= start + 2 * span / 3])
            if first_median is not None and final_median is not None:
                change = final_median - first_median
        return {
            "team": team,
            "frames_used": count,
            "frames_excluded_too_few_visible": too_few[team],
            "avg_visible_players": (
                rounded(sum(r["visible"] for r in team_rows)
                        / count) if count else None),
            "median_radius_m": rounded(median(radii)),
            "mean_radius_m": (rounded(sum(radii) / count)
                              if count else None),
            "tightest_radius_m": (rounded(min(radii))
                                  if count else None),
            "widest_radius_m": (rounded(max(radii))
                                if count else None),
            "median_nearest_teammate_m": rounded(median(spacings)),
            "mean_nearest_teammate_m": (
                rounded(sum(spacings) / count) if count else None),
            "compact_frames": compact,
            "compact_frame_share_pct": (
                round(100 * compact / count, 1) if count else None),
            "first_third_median_radius_m": rounded(first_median),
            "final_third_median_radius_m": rounded(final_median),
            "final_minus_first_radius_m": rounded(change),
            "small_sample": count < 30,
        }

    return {
        "min_visible_players": min_visible_players,
        "compact_radius_m": compact_radius_m,
        "frames_total": len(frames or []),
        "unusable_frames_excluded": unusable_frames_excluded,
        "invalid_position_excluded": invalid_position_excluded,
        "unknown_team_excluded": unknown_team_excluded,
        "teams": [finish(0), finish(1)],
        "note": ("Compactness radius is the mean distance from "
                 "each visible tracked player to the team "
                 "centroid, and nearest teammate spacing is the "
                 "mean distance to the closest visible "
                 "teammate. Only visible tracked players count, "
                 "not the whole team, so players outside the "
                 "camera crop make a team look more compact "
                 "than it is. Frames with fewer than five "
                 "visible players for a team are excluded and "
                 "counted. A compact frame is a radius of 15 m "
                 "or less, a defined cut, not a standard. "
                 "Under 30 used frames is flagged small sample."),
    }


def team_stretch(frames, min_visible_players=5,
                 stretched_length_m=40.0, stretched_width_m=40.0):
    """Longitudinal and lateral team stretch over time (v31).

    Team width and length on the card are plain averages of
    the visible player bounding box, so they hide whether a
    team held one shape or stretched out as the clip went
    on, and a few extreme frames can pull the average. This
    reports the distribution instead. For each sampled frame
    and team, length is max x minus min x and width is max
    y minus min y across visible tracked players, with the
    bounding box area and length to width ratio beside
    them. Per team it reports median, mean, smallest and
    largest length and width, median area and ratio, the
    share of frames stretched to 40 m or more in length,
    in width, or in either, and first third against final
    third median length and width. The 40 m cuts are defined
    lines for comparison, not coaching standards. A long,
    narrow shape and a short, wide shape can share a
    compactness radius, so this sits beside v30 rather than
    repeating it: compactness says how far players sit from
    the centroid, stretch says which way the shape extends.

    Only visible tracked players count, and that is the big
    limit. The camera crop cuts players out, so a team with
    its far side or deepest players off screen measures
    shorter and narrower than it really is, and stretch
    from a cropped clip is a floor, not the true shape. A
    bounding box is also set by the single most extreme
    player each way, so one mis-tracked player, the
    goalkeeper standing deep, or the referee forced into a
    colour cluster can inflate a frame. Frames with fewer
    than five visible players for a team are excluded and
    counted, because a box around two or three players is
    not a team shape, and the average visible player count
    is reported beside every number. Consecutive sampled
    frames are not independent observations, so fewer than
    30 used frames is flagged small sample. Untimed frames,
    players with unusable positions, and players with
    unknown team are excluded and counted, never guessed.
    """
    rows = {0: [], 1: []}
    too_few = {0: 0, 1: 0}
    unusable_frames_excluded = 0
    invalid_position_excluded = 0
    unknown_team_excluded = 0

    def usable_number(value):
        return (isinstance(value, (int, float))
                and not isinstance(value, bool)
                and math.isfinite(value))

    for frame in frames or []:
        if not isinstance(frame, dict) or not usable_number(
                frame.get("t")):
            unusable_frames_excluded += 1
            continue
        by_team = {0: [], 1: []}
        for player in frame.get("players") or []:
            if not isinstance(player, dict):
                invalid_position_excluded += 1
                continue
            team = player.get("team")
            if team not in (0, 1) or isinstance(team, bool):
                unknown_team_excluded += 1
                continue
            pos = player.get("pos")
            if not (isinstance(pos, (list, tuple))
                    and len(pos) >= 2
                    and usable_number(pos[0])
                    and usable_number(pos[1])):
                invalid_position_excluded += 1
                continue
            by_team[team].append((float(pos[0]), float(pos[1])))
        for team in (0, 1):
            points = by_team[team]
            if len(points) < min_visible_players:
                too_few[team] += 1
                continue
            xs = [p[0] for p in points]
            ys = [p[1] for p in points]
            length = max(xs) - min(xs)
            width = max(ys) - min(ys)
            rows[team].append({
                "t": float(frame["t"]),
                "visible": len(points),
                "length": length,
                "width": width,
                "area": length * width,
                "ratio": length / width if width > 0 else None,
            })

    def median(values):
        values = [v for v in values if v is not None]
        if not values:
            return None
        ordered = sorted(values)
        middle = len(ordered) // 2
        if len(ordered) % 2:
            return ordered[middle]
        return (ordered[middle - 1] + ordered[middle]) / 2

    def rounded(value):
        if value is None:
            return None
        result = round(value, 1)
        return 0.0 if result == 0 else result

    def finish(team):
        team_rows = sorted(rows[team], key=lambda r: r["t"])
        lengths = [r["length"] for r in team_rows]
        widths = [r["width"] for r in team_rows]
        count = len(team_rows)
        length_stretched = sum(
            1 for v in lengths if v >= stretched_length_m)
        width_stretched = sum(
            1 for v in widths if v >= stretched_width_m)
        either_stretched = sum(
            1 for r in team_rows
            if r["length"] >= stretched_length_m
            or r["width"] >= stretched_width_m)

        def share(part):
            return round(100 * part / count, 1) if count else None

        def third_medians(key):
            if not count or team_rows[-1]["t"] <= team_rows[0]["t"]:
                return None, None, None
            start = team_rows[0]["t"]
            span = team_rows[-1]["t"] - start
            first = median([r[key] for r in team_rows
                            if r["t"] < start + span / 3])
            final = median([r[key] for r in team_rows
                            if r["t"] >= start + 2 * span / 3])
            change = (final - first if first is not None
                      and final is not None else None)
            return first, final, change

        first_len, final_len, len_change = third_medians("length")
        first_wid, final_wid, wid_change = third_medians("width")
        return {
            "team": team,
            "frames_used": count,
            "frames_excluded_too_few_visible": too_few[team],
            "avg_visible_players": (
                rounded(sum(r["visible"] for r in team_rows)
                        / count) if count else None),
            "median_length_m": rounded(median(lengths)),
            "mean_length_m": (rounded(sum(lengths) / count)
                              if count else None),
            "shortest_length_m": (rounded(min(lengths))
                                  if count else None),
            "longest_length_m": (rounded(max(lengths))
                                 if count else None),
            "median_width_m": rounded(median(widths)),
            "mean_width_m": (rounded(sum(widths) / count)
                             if count else None),
            "narrowest_width_m": (rounded(min(widths))
                                  if count else None),
            "widest_width_m": (rounded(max(widths))
                               if count else None),
            "median_bbox_area_m2": rounded(
                median([r["area"] for r in team_rows])),
            "median_length_width_ratio": rounded(
                median([r["ratio"] for r in team_rows])),
            "length_stretched_frames": length_stretched,
            "length_stretched_share_pct": share(length_stretched),
            "width_stretched_frames": width_stretched,
            "width_stretched_share_pct": share(width_stretched),
            "either_stretched_frames": either_stretched,
            "either_stretched_share_pct": share(either_stretched),
            "first_third_median_length_m": rounded(first_len),
            "final_third_median_length_m": rounded(final_len),
            "final_minus_first_length_m": rounded(len_change),
            "first_third_median_width_m": rounded(first_wid),
            "final_third_median_width_m": rounded(final_wid),
            "final_minus_first_width_m": rounded(wid_change),
            "small_sample": count < 30,
        }

    return {
        "min_visible_players": min_visible_players,
        "stretched_length_m": stretched_length_m,
        "stretched_width_m": stretched_width_m,
        "frames_total": len(frames or []),
        "unusable_frames_excluded": unusable_frames_excluded,
        "invalid_position_excluded": invalid_position_excluded,
        "unknown_team_excluded": unknown_team_excluded,
        "teams": [finish(0), finish(1)],
        "note": ("Stretch length is max x minus min x and "
                 "width is max y minus min y across visible "
                 "tracked players in each frame. Only visible "
                 "tracked players count, not the whole team, "
                 "so players outside the camera crop make a "
                 "team measure shorter and narrower than it "
                 "is, and one extreme or mis-tracked player "
                 "sets each edge of the box. Frames with "
                 "fewer than five visible players for a team "
                 "are excluded and counted. A stretched frame "
                 "is 40 m or more in length or width, a "
                 "defined cut, not a standard. Under 30 used "
                 "frames is flagged small sample."),
    }


def team_centroid(frames, min_visible_players=5):
    """Where each team visible centroid sits over time (v32).

    Compactness (v30) measures spread around the centroid and
    stretch (v31) measures the bounding box, but neither says
    where on the pitch the shape actually was. A team can be
    compact pinned in its own corner or compact camped high,
    and those are opposite stories. For each sampled frame
    and team, the centroid is the mean x and mean y of the
    visible tracked players. Per team this reports frames
    used, average visible players, median and mean centroid
    x and y, the share of frames with the centroid in each
    pitch third, first third against final third median
    centroid x, and the centroid x range from smallest to
    largest. Pitch thirds are absolute x bands on the 105 m
    pitch: low x under 35 m, middle 35 m to under 70 m, and
    high x 70 m or more, the same bands as pass thirds
    (v15). Attacking direction is not known from a clip, so
    no band is labelled own half or attacking half, and
    direction is not assumed for either team.

    Only visible tracked players count, and that is the big
    limit. The camera crop biases the centroid toward the
    visible side of the pitch: when play is at one end, the
    players left off screen at the other end cannot pull
    the centroid back, so the centroid of visible players
    is not team territory and not the true team centre
    when players are off screen. A centroid shift can mean
    the team moved, or only that the camera panned and a
    different subset of players became visible, and the
    average visible player count beside every number is
    the check on that. The goalkeeper is included when
    tracked, which pulls the centroid toward the goal the
    team is defending. Frames with fewer than five visible
    players for a team are excluded and counted, because a
    centroid of two or three players is not a team centre.
    Consecutive sampled frames are not independent
    observations, so fewer than 30 used frames is flagged
    small sample. Untimed frames, players with unusable
    positions, and players with unknown team are excluded
    and counted, never guessed.
    """
    rows = {0: [], 1: []}
    too_few = {0: 0, 1: 0}
    unusable_frames_excluded = 0
    invalid_position_excluded = 0
    unknown_team_excluded = 0

    def usable_number(value):
        return (isinstance(value, (int, float))
                and not isinstance(value, bool)
                and math.isfinite(value))

    for frame in frames or []:
        if not isinstance(frame, dict) or not usable_number(
                frame.get("t")):
            unusable_frames_excluded += 1
            continue
        by_team = {0: [], 1: []}
        for player in frame.get("players") or []:
            if not isinstance(player, dict):
                invalid_position_excluded += 1
                continue
            team = player.get("team")
            if team not in (0, 1) or isinstance(team, bool):
                unknown_team_excluded += 1
                continue
            pos = player.get("pos")
            if not (isinstance(pos, (list, tuple))
                    and len(pos) >= 2
                    and usable_number(pos[0])
                    and usable_number(pos[1])):
                invalid_position_excluded += 1
                continue
            by_team[team].append((float(pos[0]), float(pos[1])))
        for team in (0, 1):
            points = by_team[team]
            if len(points) < min_visible_players:
                too_few[team] += 1
                continue
            rows[team].append({
                "t": float(frame["t"]),
                "visible": len(points),
                "centroid_x": (sum(p[0] for p in points)
                               / len(points)),
                "centroid_y": (sum(p[1] for p in points)
                               / len(points)),
            })

    def median(values):
        if not values:
            return None
        ordered = sorted(values)
        middle = len(ordered) // 2
        if len(ordered) % 2:
            return ordered[middle]
        return (ordered[middle - 1] + ordered[middle]) / 2

    def rounded(value):
        if value is None:
            return None
        result = round(value, 1)
        return 0.0 if result == 0 else result

    third_width = PITCH_W / 3

    def finish(team):
        team_rows = sorted(rows[team], key=lambda r: r["t"])
        xs = [r["centroid_x"] for r in team_rows]
        ys = [r["centroid_y"] for r in team_rows]
        count = len(team_rows)
        low = sum(1 for v in xs if v < third_width)
        high = sum(1 for v in xs if v >= 2 * third_width)
        middle = count - low - high

        def share(part):
            return round(100 * part / count, 1) if count else None

        first_median = final_median = change = None
        if count and team_rows[-1]["t"] > team_rows[0]["t"]:
            start = team_rows[0]["t"]
            span = team_rows[-1]["t"] - start
            first_median = median(
                [r["centroid_x"] for r in team_rows
                 if r["t"] < start + span / 3])
            final_median = median(
                [r["centroid_x"] for r in team_rows
                 if r["t"] >= start + 2 * span / 3])
            if first_median is not None and final_median is not None:
                change = final_median - first_median
        return {
            "team": team,
            "frames_used": count,
            "frames_excluded_too_few_visible": too_few[team],
            "avg_visible_players": (
                rounded(sum(r["visible"] for r in team_rows)
                        / count) if count else None),
            "median_centroid_x_m": rounded(median(xs)),
            "mean_centroid_x_m": (rounded(sum(xs) / count)
                                  if count else None),
            "median_centroid_y_m": rounded(median(ys)),
            "mean_centroid_y_m": (rounded(sum(ys) / count)
                                  if count else None),
            "low_x_third_frames": low,
            "low_x_third_share_pct": share(low),
            "middle_third_frames": middle,
            "middle_third_share_pct": share(middle),
            "high_x_third_frames": high,
            "high_x_third_share_pct": share(high),
            "first_third_median_centroid_x_m": rounded(first_median),
            "final_third_median_centroid_x_m": rounded(final_median),
            "final_minus_first_centroid_x_m": rounded(change),
            "centroid_x_min_m": (rounded(min(xs))
                                 if count else None),
            "centroid_x_max_m": (rounded(max(xs))
                                 if count else None),
            "centroid_x_range_m": (rounded(max(xs) - min(xs))
                                   if count else None),
            "small_sample": count < 30,
        }

    return {
        "min_visible_players": min_visible_players,
        "pitch_length_m": PITCH_W,
        "third_width_m": rounded(third_width),
        "frames_total": len(frames or []),
        "unusable_frames_excluded": unusable_frames_excluded,
        "invalid_position_excluded": invalid_position_excluded,
        "unknown_team_excluded": unknown_team_excluded,
        "teams": [finish(0), finish(1)],
        "note": ("Centroid is the mean x and y of visible "
                 "tracked players in each frame. Only visible "
                 "tracked players count, not the whole team, "
                 "so the camera crop biases the centroid "
                 "toward the visible side and the centroid "
                 "of visible players is not team territory "
                 "when players are off screen. Thirds are "
                 "absolute pitch x bands, low x under 35 m, "
                 "middle 35 m to under 70 m, high x 70 m or "
                 "more. Attacking direction is not known, "
                 "so no band is labelled own or attacking "
                 "and direction is not assumed. Frames with "
                 "fewer than five visible players for a "
                 "team are excluded and counted. Under 30 "
                 "used frames is flagged small sample."),
    }


def opponent_pressure(frames, min_visible_players=5,
                      tight_m=2.0, free_m=5.0):
    """Nearest opponent distance per team over time (v33).

    Compactness (v30), stretch (v31), and centroid (v32)
    describe a team shape on its own. None of them says how
    close the other team was. For each sampled frame and
    team, every visible player gets the distance in metres
    to the nearest visible opponent, and those player frame
    distances are pooled per team. Per team this reports
    frames used, average visible players and opponents,
    player frames, median and mean nearest opponent
    distance, the share of player frames under 2 m (tight
    pressure) and over 5 m (free), and the first third
    against final third median change. Exactly 2 m is not
    tight and exactly 5 m is not free. The 2 m and 5 m
    bands are descriptive cutoffs chosen for readability,
    not validated pressure thresholds.

    Only visible tracked players count, and that limit cuts
    one way. An opponent off screen cannot be the nearest
    opponent in this measure, so every distance here is an
    upper bound: the true nearest opponent can only be as
    close or closer. The camera crop also biases the
    sample toward the ball side of the pitch, where players
    cluster, so tight shares describe the visible part of
    play, not the whole pitch. This is proximity for every
    visible player, goalkeeper included, not pressure on
    the ball carrier and not pressing intent. A frame is
    excluded for both teams when either team has fewer
    than five visible players, because nearest opponent is
    meaningless when most opponents are off screen.
    Consecutive sampled frames are not independent
    observations, so fewer than 30 used frames is flagged
    small sample. Untimed frames, players with unusable
    positions, and players with unknown team are excluded
    and counted, never guessed. Synthetic tests only so
    far; no real footage result is claimed for v33.
    """
    rows = {0: [], 1: []}
    too_few = {0: 0, 1: 0}
    unusable_frames_excluded = 0
    invalid_position_excluded = 0
    unknown_team_excluded = 0

    def usable_number(value):
        return (isinstance(value, (int, float))
                and not isinstance(value, bool)
                and math.isfinite(value))

    for frame in frames or []:
        if not isinstance(frame, dict) or not usable_number(
                frame.get("t")):
            unusable_frames_excluded += 1
            continue
        by_team = {0: [], 1: []}
        for player in frame.get("players") or []:
            if not isinstance(player, dict):
                invalid_position_excluded += 1
                continue
            team = player.get("team")
            if team not in (0, 1) or isinstance(team, bool):
                unknown_team_excluded += 1
                continue
            pos = player.get("pos")
            if not (isinstance(pos, (list, tuple))
                    and len(pos) >= 2
                    and usable_number(pos[0])
                    and usable_number(pos[1])):
                invalid_position_excluded += 1
                continue
            by_team[team].append((float(pos[0]), float(pos[1])))
        if (len(by_team[0]) < min_visible_players
                or len(by_team[1]) < min_visible_players):
            too_few[0] += 1
            too_few[1] += 1
            continue
        for team in (0, 1):
            opponents = by_team[1 - team]
            distances = [
                min(math.dist(point, opp) for opp in opponents)
                for point in by_team[team]]
            rows[team].append({
                "t": float(frame["t"]),
                "visible": len(by_team[team]),
                "visible_opponents": len(opponents),
                "distances": distances,
            })

    def median(values):
        if not values:
            return None
        ordered = sorted(values)
        middle = len(ordered) // 2
        if len(ordered) % 2:
            return ordered[middle]
        return (ordered[middle - 1] + ordered[middle]) / 2

    def rounded(value):
        if value is None:
            return None
        result = round(value, 1)
        return 0.0 if result == 0 else result

    def finish(team):
        team_rows = sorted(rows[team], key=lambda r: r["t"])
        distances = [d for r in team_rows
                     for d in r["distances"]]
        count = len(team_rows)
        player_frames = len(distances)
        tight = sum(1 for d in distances if d < tight_m)
        free = sum(1 for d in distances if d > free_m)

        def share(part):
            return (round(100 * part / player_frames, 1)
                    if player_frames else None)

        first_median = final_median = change = None
        if count and team_rows[-1]["t"] > team_rows[0]["t"]:
            start = team_rows[0]["t"]
            span = team_rows[-1]["t"] - start
            first_median = median(
                [d for r in team_rows
                 if r["t"] < start + span / 3
                 for d in r["distances"]])
            final_median = median(
                [d for r in team_rows
                 if r["t"] >= start + 2 * span / 3
                 for d in r["distances"]])
            if first_median is not None and final_median is not None:
                change = final_median - first_median
        return {
            "team": team,
            "frames_used": count,
            "frames_excluded_too_few_visible": too_few[team],
            "avg_visible_players": (
                rounded(sum(r["visible"] for r in team_rows)
                        / count) if count else None),
            "avg_visible_opponents": (
                rounded(sum(r["visible_opponents"]
                            for r in team_rows)
                        / count) if count else None),
            "player_frames": player_frames,
            "median_nearest_opponent_m": rounded(
                median(distances)),
            "mean_nearest_opponent_m": (
                rounded(sum(distances) / player_frames)
                if player_frames else None),
            "tight_player_frames": tight,
            "tight_share_pct": share(tight),
            "free_player_frames": free,
            "free_share_pct": share(free),
            "first_third_median_nearest_opponent_m": rounded(
                first_median),
            "final_third_median_nearest_opponent_m": rounded(
                final_median),
            "final_minus_first_nearest_opponent_m": rounded(
                change),
            "small_sample": count < 30,
        }

    return {
        "min_visible_players": min_visible_players,
        "tight_m": tight_m,
        "free_m": free_m,
        "frames_total": len(frames or []),
        "unusable_frames_excluded": unusable_frames_excluded,
        "invalid_position_excluded": invalid_position_excluded,
        "unknown_team_excluded": unknown_team_excluded,
        "teams": [finish(0), finish(1)],
        "note": ("Nearest opponent distance uses visible "
                 "tracked players only. An opponent off "
                 "screen cannot be counted, so each distance "
                 "is an upper bound and the true nearest "
                 "opponent can only be closer. The camera "
                 "crop biases the sample toward the ball "
                 "side, where players cluster. Tight is "
                 "under 2 m and free is over 5 m, descriptive "
                 "bands, not validated pressure thresholds. "
                 "A frame is excluded for both teams when "
                 "either team has fewer than five visible "
                 "players. Under 30 used frames is flagged "
                 "small sample."),
    }


def teammate_support(frames, min_visible_players=5,
                     close_m=5.0, isolated_m=15.0):
    """Nearest teammate distance per team over time (v34).

    Compactness (v30) reports a per frame mean nearest
    teammate spacing, then a median of those frame means,
    so it cannot say how many players were actually close
    to support or left isolated. Opponent pressure (v33)
    pools player frames for the other team. This pools
    player frames for the same team: for each sampled
    frame and team, every visible player gets the distance
    in metres to the nearest other visible teammate, and
    those player frame distances are pooled per team. Per
    team this reports frames used, average visible
    players, player frames, median and mean nearest
    teammate distance, the share of player frames under
    5 m (close support) and over 15 m (isolated), and the
    first third against final third median change. Exactly
    5 m is not close support and exactly 15 m is not
    isolated. The 5 m and 15 m bands are descriptive
    cutoffs chosen for readability, not validated support
    thresholds.

    Only visible tracked players count, and that limit cuts
    one way. A teammate off screen cannot be the nearest
    teammate in this measure, so every distance here is an
    upper bound: the true nearest teammate can only be as
    close or closer, and the isolated share can only be
    overstated. The camera crop also biases the sample
    toward the ball side of the pitch, where teammates
    cluster, so close support shares describe the visible
    part of play, not the whole pitch. Support distance is
    not pass option quality: a close teammate can be marked,
    behind the ball, or in a lane blocked by an opponent,
    and a distant teammate can be the open switch. This is
    proximity for every visible player, goalkeeper
    included, not support around the ball carrier. Frames
    are excluded per team when that team has fewer than
    five visible players, because a support distance from
    two or three players is not a team shape; the other
    team still counts in that frame. Consecutive sampled
    frames are not independent observations, so fewer than
    30 used frames is flagged small sample. Untimed frames,
    players with unusable positions, and players with
    unknown team are excluded and counted, never guessed.
    Synthetic tests only so far; no real footage result is
    claimed for v34.
    """
    rows = {0: [], 1: []}
    too_few = {0: 0, 1: 0}
    unusable_frames_excluded = 0
    invalid_position_excluded = 0
    unknown_team_excluded = 0

    def usable_number(value):
        return (isinstance(value, (int, float))
                and not isinstance(value, bool)
                and math.isfinite(value))

    for frame in frames or []:
        if not isinstance(frame, dict) or not usable_number(
                frame.get("t")):
            unusable_frames_excluded += 1
            continue
        by_team = {0: [], 1: []}
        for player in frame.get("players") or []:
            if not isinstance(player, dict):
                invalid_position_excluded += 1
                continue
            team = player.get("team")
            if team not in (0, 1) or isinstance(team, bool):
                unknown_team_excluded += 1
                continue
            pos = player.get("pos")
            if not (isinstance(pos, (list, tuple))
                    and len(pos) >= 2
                    and usable_number(pos[0])
                    and usable_number(pos[1])):
                invalid_position_excluded += 1
                continue
            by_team[team].append((float(pos[0]), float(pos[1])))
        for team in (0, 1):
            points = by_team[team]
            if len(points) < min_visible_players:
                too_few[team] += 1
                continue
            distances = [
                min(math.dist(point, other)
                    for j, other in enumerate(points)
                    if j != i)
                for i, point in enumerate(points)]
            rows[team].append({
                "t": float(frame["t"]),
                "visible": len(points),
                "distances": distances,
            })

    def median(values):
        if not values:
            return None
        ordered = sorted(values)
        middle = len(ordered) // 2
        if len(ordered) % 2:
            return ordered[middle]
        return (ordered[middle - 1] + ordered[middle]) / 2

    def rounded(value):
        if value is None:
            return None
        result = round(value, 1)
        return 0.0 if result == 0 else result

    def finish(team):
        team_rows = sorted(rows[team], key=lambda r: r["t"])
        distances = [d for r in team_rows
                     for d in r["distances"]]
        count = len(team_rows)
        player_frames = len(distances)
        close = sum(1 for d in distances if d < close_m)
        isolated = sum(1 for d in distances if d > isolated_m)

        def share(part):
            return (round(100 * part / player_frames, 1)
                    if player_frames else None)

        first_median = final_median = change = None
        if count and team_rows[-1]["t"] > team_rows[0]["t"]:
            start = team_rows[0]["t"]
            span = team_rows[-1]["t"] - start
            first_median = median(
                [d for r in team_rows
                 if r["t"] < start + span / 3
                 for d in r["distances"]])
            final_median = median(
                [d for r in team_rows
                 if r["t"] >= start + 2 * span / 3
                 for d in r["distances"]])
            if first_median is not None and final_median is not None:
                change = final_median - first_median
        return {
            "team": team,
            "frames_used": count,
            "frames_excluded_too_few_visible": too_few[team],
            "avg_visible_players": (
                rounded(sum(r["visible"] for r in team_rows)
                        / count) if count else None),
            "player_frames": player_frames,
            "median_support_distance_m": rounded(
                median(distances)),
            "mean_support_distance_m": (
                rounded(sum(distances) / player_frames)
                if player_frames else None),
            "close_support_player_frames": close,
            "close_support_share_pct": share(close),
            "isolated_player_frames": isolated,
            "isolated_share_pct": share(isolated),
            "first_third_median_support_distance_m": rounded(
                first_median),
            "final_third_median_support_distance_m": rounded(
                final_median),
            "final_minus_first_support_distance_m": rounded(
                change),
            "small_sample": count < 30,
        }

    return {
        "min_visible_players": min_visible_players,
        "close_m": close_m,
        "isolated_m": isolated_m,
        "frames_total": len(frames or []),
        "unusable_frames_excluded": unusable_frames_excluded,
        "invalid_position_excluded": invalid_position_excluded,
        "unknown_team_excluded": unknown_team_excluded,
        "teams": [finish(0), finish(1)],
        "note": ("Nearest teammate distance uses visible "
                 "tracked players only. A teammate off "
                 "screen cannot be counted, so each distance "
                 "is an upper bound and the true nearest "
                 "teammate can only be closer. Support "
                 "distance is not pass option quality: a "
                 "close teammate can be marked or in a "
                 "blocked lane. The camera crop biases the "
                 "sample toward the ball side, where "
                 "teammates cluster. Close support is under "
                 "5 m and isolated is over 15 m, descriptive "
                 "bands, not validated support thresholds. "
                 "Frames are excluded per team when that "
                 "team has fewer than five visible players. "
                 "Under 30 used frames is flagged small "
                 "sample."),
    }


def pitch_channel_occupancy(frames, min_visible_players=5):
    """Visible player channel occupancy per team (v35).

    Pass completion by channel (v26) says where passes
    start. It does not say where the visible players
    actually were. This splits the 68 m pitch width into
    three equal channels of about 22.7 m: low y under
    22.7 m, central from 22.7 m to under 45.3 m, and high
    y at 45.3 m or more, using exact thirds of the pitch
    width for the boundaries. For each sampled frame and
    team, every visible tracked player counts once in the
    channel their mapped y position falls in, and those
    player frames are pooled per team. Per team this
    reports frames used, average visible players, player
    frames, the player frame count and share in each
    channel, and the dominant channel with its share. A
    tie for the largest share is reported as tied, never
    broken by channel order. Shares are rounded to one
    decimal, so they can sum to 99.9 or 100.1 percent.
    Clip orientation is not known, so the wide channels
    are named low y and high y, never left or right flank,
    the same naming as v26. A mapped y just off the pitch
    still lands in the nearest wide channel instead of
    vanishing from the count, also as in v26.

    Only visible tracked players count, so the shares
    describe the visible players, not whole team shape.
    Camera framing decides who is visible: a crop that
    follows the ball on one side will load that side
    channel and hide far side players who would pull the
    shares back toward even, and a tight crop can make a
    team look central when its wide players are simply
    off screen. Occupancy is also not width held with
    intent, not a formation, and not where a team attacks,
    because it pools every visible player, goalkeeper
    included, in every sampled frame regardless of who
    has the ball. Frames are excluded per team when that
    team has fewer than five visible players, because
    channel shares from two or three players are not a
    team pattern; the other team still counts in that
    frame. Consecutive sampled frames are not independent
    observations, so fewer than 30 used frames is flagged
    small sample. Untimed frames, players with unusable
    positions, and players with unknown team are excluded
    and counted, never guessed. Synthetic tests only so
    far; no real footage result is claimed for v35.
    """
    rows = {0: [], 1: []}
    too_few = {0: 0, 1: 0}
    unusable_frames_excluded = 0
    invalid_position_excluded = 0
    unknown_team_excluded = 0
    channel_width = PITCH_H / 3

    def usable_number(value):
        return (isinstance(value, (int, float))
                and not isinstance(value, bool)
                and math.isfinite(value))

    for frame in frames or []:
        if not isinstance(frame, dict) or not usable_number(
                frame.get("t")):
            unusable_frames_excluded += 1
            continue
        by_team = {0: [], 1: []}
        for player in frame.get("players") or []:
            if not isinstance(player, dict):
                invalid_position_excluded += 1
                continue
            team = player.get("team")
            if team not in (0, 1) or isinstance(team, bool):
                unknown_team_excluded += 1
                continue
            pos = player.get("pos")
            if not (isinstance(pos, (list, tuple))
                    and len(pos) >= 2
                    and usable_number(pos[0])
                    and usable_number(pos[1])):
                invalid_position_excluded += 1
                continue
            by_team[team].append(float(pos[1]))
        for team in (0, 1):
            ys = by_team[team]
            if len(ys) < min_visible_players:
                too_few[team] += 1
                continue
            counts = {"low_y": 0, "central": 0, "high_y": 0}
            for y in ys:
                if y < channel_width:
                    counts["low_y"] += 1
                elif y < 2 * channel_width:
                    counts["central"] += 1
                else:
                    counts["high_y"] += 1
            rows[team].append({
                "t": float(frame["t"]),
                "visible": len(ys),
                "counts": counts,
            })

    def rounded(value):
        if value is None:
            return None
        result = round(value, 1)
        return 0.0 if result == 0 else result

    def finish(team):
        team_rows = rows[team]
        count = len(team_rows)
        player_frames = sum(r["visible"] for r in team_rows)
        counts = {name: sum(r["counts"][name]
                            for r in team_rows)
                  for name in ("low_y", "central", "high_y")}

        def share(part):
            return (round(100 * part / player_frames, 1)
                    if player_frames else None)

        dominant_channel = None
        dominant_share = None
        if player_frames:
            top = max(counts.values())
            leaders = [name for name, value in counts.items()
                       if value == top]
            dominant_channel = (leaders[0]
                                if len(leaders) == 1 else "tied")
            dominant_share = share(top)
        return {
            "team": team,
            "frames_used": count,
            "frames_excluded_too_few_visible": too_few[team],
            "avg_visible_players": (
                rounded(player_frames / count)
                if count else None),
            "player_frames": player_frames,
            "low_y_player_frames": counts["low_y"],
            "low_y_share_pct": share(counts["low_y"]),
            "central_player_frames": counts["central"],
            "central_share_pct": share(counts["central"]),
            "high_y_player_frames": counts["high_y"],
            "high_y_share_pct": share(counts["high_y"]),
            "dominant_channel": dominant_channel,
            "dominant_share_pct": dominant_share,
            "small_sample": count < 30,
        }

    return {
        "min_visible_players": min_visible_players,
        "pitch_width_m": PITCH_H,
        "channel_width_m": rounded(channel_width),
        "frames_total": len(frames or []),
        "unusable_frames_excluded": unusable_frames_excluded,
        "invalid_position_excluded": invalid_position_excluded,
        "unknown_team_excluded": unknown_team_excluded,
        "teams": [finish(0), finish(1)],
        "note": ("Channel occupancy uses visible tracked "
                 "players only, pooled as player frames "
                 "across the low y, central, and high y "
                 "thirds of the 68 m pitch width. The "
                 "shares describe the visible players, "
                 "not whole team shape: camera framing "
                 "decides who is visible, so a crop that "
                 "follows the ball loads the ball side "
                 "channel and hides far side players. "
                 "Clip orientation is not known, so wide "
                 "channels are named low y and high y, "
                 "never left or right flank. Frames are "
                 "excluded per team when that team has "
                 "fewer than five visible players. Under "
                 "30 used frames is flagged small sample."),
    }


def ball_side_overload(frames, min_visible_players=5,
                       radius_m=15.0):
    """Visible players near the ball per team (v36).

    Channel occupancy (v35) says where visible players
    were across the pitch width, and teammate support
    (v34) says how close visible teammates were to each
    other, but neither says which team had more bodies
    around the ball. For each sampled frame with a usable
    ball position, this counts the visible tracked
    players of each team within 15 m of the ball, with a
    player exactly 15 m away counting as within. Per team
    it reports the median and mean of that per frame
    count, the share of used frames where that team had
    strictly more players within 15 m than the opponent
    (the overload share), and the tied share, which is
    the same for both teams. The 15 m radius is a
    descriptive cutoff chosen for readability, not a
    validated overload threshold, and a bigger radius
    would pull in players who are near the ball only on
    a map.

    A frame counts only when the ball position is usable
    and both teams have at least five visible players,
    because the overload comparison is only fair when
    both sides are actually visible: a frame where one
    team is mostly off screen would hand the overload to
    the other team by framing alone. That is stricter
    than the per team exclusion in v34 and v35, where one
    team could still count on its own. Frames with no
    ball, frames with an unusable ball position, untimed
    frames, and frames where either team has too few
    visible players are excluded and counted separately,
    and players with unusable positions or unknown team
    are excluded and counted, never guessed. The shares
    use used frames as the denominator, so they describe
    ball known frames where both teams were visible
    enough to compare, not every sampled frame.

    Only visible tracked players count, and camera
    framing loads the ball side: the crop follows the
    ball, so players near the ball are the ones most
    likely to be on screen, while far side players who
    would even the count up are the ones most likely to
    be hidden. That inflates both counts and can tilt
    the comparison toward whichever team the crop happens
    to show more of. Counts near the ball also do not
    prove possession or control: a team can crowd the
    ball while chasing it, a loose ball can sit between
    two groups that neither controls, and the team with
    fewer players nearby can be the one holding the ball
    with space around it. This is bodies near the ball,
    goalkeeper and referee included if tracked, not
    pressure quality, not a passing option count, and
    not who should win the next duel. Consecutive sampled
    frames are not independent observations, so fewer
    than 30 used frames is flagged small sample.
    Synthetic tests only so far; no real footage result
    is claimed for v36.
    """
    rows = []
    unusable_frames_excluded = 0
    frames_excluded_no_ball = 0
    frames_excluded_bad_ball = 0
    frames_excluded_too_few_visible = 0
    invalid_position_excluded = 0
    unknown_team_excluded = 0

    def usable_number(value):
        return (isinstance(value, (int, float))
                and not isinstance(value, bool)
                and math.isfinite(value))

    def usable_point(value):
        return (isinstance(value, (list, tuple))
                and len(value) >= 2
                and usable_number(value[0])
                and usable_number(value[1]))

    for frame in frames or []:
        if not isinstance(frame, dict) or not usable_number(
                frame.get("t")):
            unusable_frames_excluded += 1
            continue
        ball = frame.get("ball")
        if ball is None:
            frames_excluded_no_ball += 1
            continue
        if not usable_point(ball):
            frames_excluded_bad_ball += 1
            continue
        ball_point = (float(ball[0]), float(ball[1]))
        by_team = {0: [], 1: []}
        for player in frame.get("players") or []:
            if not isinstance(player, dict):
                invalid_position_excluded += 1
                continue
            team = player.get("team")
            if team not in (0, 1) or isinstance(team, bool):
                unknown_team_excluded += 1
                continue
            pos = player.get("pos")
            if not usable_point(pos):
                invalid_position_excluded += 1
                continue
            by_team[team].append(
                (float(pos[0]), float(pos[1])))
        if (len(by_team[0]) < min_visible_players
                or len(by_team[1]) < min_visible_players):
            frames_excluded_too_few_visible += 1
            continue
        rows.append({
            "t": float(frame["t"]),
            "visible": {team: len(by_team[team])
                        for team in (0, 1)},
            "near": {team: sum(
                1 for point in by_team[team]
                if math.dist(point, ball_point) <= radius_m)
                for team in (0, 1)},
        })

    def median(values):
        if not values:
            return None
        ordered = sorted(values)
        middle = len(ordered) // 2
        if len(ordered) % 2:
            return ordered[middle]
        return (ordered[middle - 1] + ordered[middle]) / 2

    def rounded(value):
        if value is None:
            return None
        result = round(value, 1)
        return 0.0 if result == 0 else result

    count = len(rows)
    tied = sum(1 for r in rows
               if r["near"][0] == r["near"][1])

    def share(part):
        return (round(100 * part / count, 1)
                if count else None)

    def finish(team):
        near_counts = [r["near"][team] for r in rows]
        overload = sum(
            1 for r in rows
            if r["near"][team] > r["near"][1 - team])
        return {
            "team": team,
            "frames_used": count,
            "avg_visible_players": (
                rounded(sum(r["visible"][team]
                            for r in rows) / count)
                if count else None),
            "median_players_within_radius": rounded(
                median(near_counts)),
            "mean_players_within_radius": (
                rounded(sum(near_counts) / count)
                if count else None),
            "overload_frames": overload,
            "overload_share_pct": share(overload),
            "tied_frames": tied,
            "tied_share_pct": share(tied),
            "small_sample": count < 30,
        }

    return {
        "min_visible_players": min_visible_players,
        "radius_m": radius_m,
        "frames_total": len(frames or []),
        "frames_used": count,
        "unusable_frames_excluded": unusable_frames_excluded,
        "frames_excluded_no_ball": frames_excluded_no_ball,
        "frames_excluded_bad_ball": frames_excluded_bad_ball,
        "frames_excluded_too_few_visible":
            frames_excluded_too_few_visible,
        "invalid_position_excluded": invalid_position_excluded,
        "unknown_team_excluded": unknown_team_excluded,
        "tied_frames": tied,
        "tied_share_pct": share(tied),
        "teams": [finish(0), finish(1)],
        "note": ("Ball side overload counts visible "
                 "tracked players within 15 m of the ball, "
                 "exactly 15 m included, in frames with a "
                 "usable ball position where both teams "
                 "have at least five visible players. "
                 "Visible players only: camera framing "
                 "follows the ball and loads the ball side, "
                 "so near ball players are the most likely "
                 "to be on screen and far side players who "
                 "would even the count are the most likely "
                 "to be hidden. Counts near the ball do not "
                 "prove possession or control, since a team "
                 "can crowd the ball while chasing it. "
                 "Shares use used frames as the "
                 "denominator. Under 30 used frames is "
                 "flagged small sample."),
    }


def pitch_third_occupancy(frames, min_visible_players=5):
    """Visible player pitch third occupancy per team (v37).

    Team centroid (v32) says which third the average of
    the visible players sat in, but one centre point can
    hide a split shape: half the visible players deep and
    half high can average to a middle third centroid with
    nobody actually in the middle. Pass thirds (v15) and
    completion by starting third (v25) count passes, not
    bodies, and channel occupancy (v35) splits the pitch
    width, not its length. This splits the 105 m pitch
    length into the same three 35 m thirds as v15 and
    v32: low x under 35 m, middle from 35 m to under
    70 m, and high x at 70 m or more. For each sampled
    frame and team, every visible tracked player counts
    once in the third their mapped x position falls in,
    and those player frames are pooled per team. Per team
    this reports frames used, average visible players,
    player frames, the player frame count and share in
    each third, the dominant third with its share, and
    the high x share minus the low x share in percentage
    points, so a side camped at one end reads as a large
    positive or negative gap and a split shape reads near
    zero even when its centroid sits in the middle. A tie
    for the largest share is reported as tied, never
    broken by third order. Shares are rounded to one
    decimal, so they can sum to 99.9 or 100.1 percent.
    Attacking direction is not known from a clip, so the
    end thirds are named low x and high x, never
    defensive or attacking third, the same naming as v15,
    v25, and v32. A mapped x just off the pitch still
    lands in the nearest end third instead of vanishing
    from the count, also as in v35.

    Only visible tracked players count, so the shares
    describe the visible players, not whole team shape
    and not territory held. Camera framing decides who
    is visible: a crop that follows play at one end will
    load that end third and hide far end players who
    would pull the shares back toward even, and a tight
    crop can make a team look camped in one third when
    its players at the other end are simply off screen.
    Occupancy is also not a formation, not a defensive
    line, and not where a team attacks, because it pools
    every visible player, goalkeeper included, in every
    sampled frame regardless of who has the ball, so a
    goalkeeper standing deep adds low x or high x player
    frames in every frame. Frames are excluded per team
    when that team has fewer than five visible players,
    because third shares from two or three players are
    not a team pattern; the other team still counts in
    that frame. Consecutive sampled frames are not
    independent observations, so fewer than 30 used
    frames is flagged small sample. Untimed frames,
    players with unusable positions, and players with
    unknown team are excluded and counted, never guessed.
    Synthetic tests only so far; no real footage result
    is claimed for v37.
    """
    rows = {0: [], 1: []}
    too_few = {0: 0, 1: 0}
    unusable_frames_excluded = 0
    invalid_position_excluded = 0
    unknown_team_excluded = 0
    third_width = PITCH_W / 3

    def usable_number(value):
        return (isinstance(value, (int, float))
                and not isinstance(value, bool)
                and math.isfinite(value))

    for frame in frames or []:
        if not isinstance(frame, dict) or not usable_number(
                frame.get("t")):
            unusable_frames_excluded += 1
            continue
        by_team = {0: [], 1: []}
        for player in frame.get("players") or []:
            if not isinstance(player, dict):
                invalid_position_excluded += 1
                continue
            team = player.get("team")
            if team not in (0, 1) or isinstance(team, bool):
                unknown_team_excluded += 1
                continue
            pos = player.get("pos")
            if not (isinstance(pos, (list, tuple))
                    and len(pos) >= 2
                    and usable_number(pos[0])
                    and usable_number(pos[1])):
                invalid_position_excluded += 1
                continue
            by_team[team].append(float(pos[0]))
        for team in (0, 1):
            xs = by_team[team]
            if len(xs) < min_visible_players:
                too_few[team] += 1
                continue
            counts = {"low_x": 0, "middle": 0, "high_x": 0}
            for x in xs:
                if x < third_width:
                    counts["low_x"] += 1
                elif x < 2 * third_width:
                    counts["middle"] += 1
                else:
                    counts["high_x"] += 1
            rows[team].append({
                "t": float(frame["t"]),
                "visible": len(xs),
                "counts": counts,
            })

    def rounded(value):
        if value is None:
            return None
        result = round(value, 1)
        return 0.0 if result == 0 else result

    def finish(team):
        team_rows = rows[team]
        count = len(team_rows)
        player_frames = sum(r["visible"] for r in team_rows)
        counts = {name: sum(r["counts"][name]
                            for r in team_rows)
                  for name in ("low_x", "middle", "high_x")}

        def share(part):
            return (round(100 * part / player_frames, 1)
                    if player_frames else None)

        dominant_third = None
        dominant_share = None
        if player_frames:
            top = max(counts.values())
            leaders = [name for name, value in counts.items()
                       if value == top]
            dominant_third = (leaders[0]
                              if len(leaders) == 1 else "tied")
            dominant_share = share(top)
        return {
            "team": team,
            "frames_used": count,
            "frames_excluded_too_few_visible": too_few[team],
            "avg_visible_players": (
                rounded(player_frames / count)
                if count else None),
            "player_frames": player_frames,
            "low_x_player_frames": counts["low_x"],
            "low_x_share_pct": share(counts["low_x"]),
            "middle_player_frames": counts["middle"],
            "middle_share_pct": share(counts["middle"]),
            "high_x_player_frames": counts["high_x"],
            "high_x_share_pct": share(counts["high_x"]),
            "dominant_third": dominant_third,
            "dominant_share_pct": dominant_share,
            "high_minus_low_share_pct_points": (
                rounded(100 * (counts["high_x"]
                               - counts["low_x"])
                        / player_frames)
                if player_frames else None),
            "small_sample": count < 30,
        }

    return {
        "min_visible_players": min_visible_players,
        "pitch_length_m": PITCH_W,
        "third_width_m": rounded(third_width),
        "frames_total": len(frames or []),
        "unusable_frames_excluded": unusable_frames_excluded,
        "invalid_position_excluded": invalid_position_excluded,
        "unknown_team_excluded": unknown_team_excluded,
        "teams": [finish(0), finish(1)],
        "note": ("Pitch third occupancy uses visible "
                 "tracked players only, pooled as player "
                 "frames across the low x, middle, and "
                 "high x thirds of the 105 m pitch "
                 "length. The shares describe the "
                 "visible players, not whole team shape "
                 "and not territory held: camera framing "
                 "decides who is visible, so a crop that "
                 "follows play at one end loads that end "
                 "third and hides far end players. "
                 "Attacking direction is not known, so "
                 "end thirds are named low x and high "
                 "x, never defensive or attacking "
                 "third. Frames are excluded per team "
                 "when that team has fewer than five "
                 "visible players. Under 30 used frames "
                 "is flagged small sample."),
    }



def visible_line_gap(frames, min_visible_players=5,
                     disconnected_gap_m=15.0):
    """Largest visible x gap between teammates (v38).

    Team stretch (v31) reports total visible length and
    pitch third occupancy (v37) reports how visible
    players split across thirds, but neither says whether
    the visible players form one connected shape along
    the pitch or two groups with empty x space between
    them. For each sampled frame and team, visible
    tracked player x positions are sorted and the gaps
    between consecutive x values are measured. The
    largest gap is that frame line gap, and its midpoint
    x says where along the pitch the split sits. A tie
    for largest gap keeps the lowest x gap, so the
    midpoint rule is stated rather than hidden. Per team
    this reports frames used, average visible players,
    median, mean, and widest largest gap, median gap
    midpoint x, and the share of used frames where the
    largest gap is 15 m or more. The 15 m cut is a
    defined line for comparison, not a coaching
    standard, and exactly 15 m counts as disconnected.

    Only visible tracked players count, and that limit
    runs one way. A teammate off screen inside the gap
    would split it into smaller gaps, so the visible
    largest gap is an upper bound on the true largest
    gap, never an understatement. Camera framing can
    therefore manufacture a split: a crop that hides the
    bridging players makes one connected team look like
    two groups, and fewer visible players mechanically
    means larger gaps, which is why average visible
    players sits beside every number. This is an x only
    projection, not real lines or a formation: players
    at the same x but far apart in y count as no gap,
    a diagonal shape can show a small x gap while still
    being spread out, and one deep goalkeeper can create
    the largest gap on their own. It also says nothing
    about passing lanes, because an opponent standing in
    the gap is not counted here. Frames are excluded per
    team when that team has fewer than five visible
    players, because gaps from two or three players are
    not a team pattern; the other team still counts in
    that frame. Consecutive sampled frames are not
    independent observations, so fewer than 30 used
    frames is flagged small sample. Untimed frames,
    players with unusable positions, and players with
    unknown team are excluded and counted, never
    guessed. Synthetic tests only so far; no real
    footage result is claimed for v38.
    """
    rows = {0: [], 1: []}
    too_few = {0: 0, 1: 0}
    unusable_frames_excluded = 0
    invalid_position_excluded = 0
    unknown_team_excluded = 0

    def usable_number(value):
        return (isinstance(value, (int, float))
                and not isinstance(value, bool)
                and math.isfinite(value))

    for frame in frames or []:
        if not isinstance(frame, dict) or not usable_number(
                frame.get("t")):
            unusable_frames_excluded += 1
            continue
        by_team = {0: [], 1: []}
        for player in frame.get("players") or []:
            if not isinstance(player, dict):
                invalid_position_excluded += 1
                continue
            team = player.get("team")
            if team not in (0, 1) or isinstance(team, bool):
                unknown_team_excluded += 1
                continue
            pos = player.get("pos")
            if not (isinstance(pos, (list, tuple))
                    and len(pos) >= 2
                    and usable_number(pos[0])
                    and usable_number(pos[1])):
                invalid_position_excluded += 1
                continue
            by_team[team].append(float(pos[0]))
        for team in (0, 1):
            xs = sorted(by_team[team])
            if len(xs) < min_visible_players:
                too_few[team] += 1
                continue
            gaps = [(xs[i + 1] - xs[i],
                     (xs[i + 1] + xs[i]) / 2)
                    for i in range(len(xs) - 1)]
            # max keeps the first largest gap, which is
            # the lowest x one because xs is sorted.
            largest, midpoint = max(gaps, key=lambda g: g[0])
            rows[team].append({
                "t": float(frame["t"]),
                "visible": len(xs),
                "largest_gap": largest,
                "midpoint": midpoint,
            })

    def median(values):
        if not values:
            return None
        ordered = sorted(values)
        middle = len(ordered) // 2
        if len(ordered) % 2:
            return ordered[middle]
        return (ordered[middle - 1] + ordered[middle]) / 2

    def rounded(value):
        if value is None:
            return None
        result = round(value, 1)
        return 0.0 if result == 0 else result

    def finish(team):
        team_rows = rows[team]
        count = len(team_rows)
        gaps = [r["largest_gap"] for r in team_rows]
        disconnected = sum(
            1 for gap in gaps if gap >= disconnected_gap_m)
        return {
            "team": team,
            "frames_used": count,
            "frames_excluded_too_few_visible": too_few[team],
            "avg_visible_players": (
                rounded(sum(r["visible"]
                            for r in team_rows) / count)
                if count else None),
            "median_largest_x_gap_m": rounded(median(gaps)),
            "mean_largest_x_gap_m": (
                rounded(sum(gaps) / count)
                if count else None),
            "widest_largest_x_gap_m": (
                rounded(max(gaps)) if count else None),
            "median_largest_gap_midpoint_x_m": rounded(
                median([r["midpoint"] for r in team_rows])),
            "disconnected_frames": disconnected,
            "disconnected_share_pct": (
                round(100 * disconnected / count, 1)
                if count else None),
            "small_sample": count < 30,
        }

    return {
        "min_visible_players": min_visible_players,
        "disconnected_gap_m": disconnected_gap_m,
        "frames_total": len(frames or []),
        "unusable_frames_excluded": unusable_frames_excluded,
        "invalid_position_excluded": invalid_position_excluded,
        "unknown_team_excluded": unknown_team_excluded,
        "teams": [finish(0), finish(1)],
        "note": ("Visible line gap is the largest gap "
                 "between consecutive sorted visible "
                 "teammate x positions in each frame. "
                 "Visible players only: a teammate off "
                 "screen inside the gap would split it, "
                 "so the visible largest gap is an upper "
                 "bound and camera framing that hides "
                 "bridging players can manufacture a "
                 "split. It is an x only projection, not "
                 "real lines, a formation, or passing "
                 "lane space. Frames are excluded per "
                 "team when that team has fewer than "
                 "five visible players. Under 30 used "
                 "frames is flagged small sample."),
    }


def visible_centroid_separation(frames,
                                min_visible_players=5,
                                close_separation_m=10.0):
    """Visible inter team centroid separation (v39).

    Team centroid (v32) reports where each visible team
    centre sits on its own, and ball side overload (v36)
    counts bodies near the ball, but neither says how far
    apart the two visible team centres are in the same
    frame. For each sampled frame where both teams have
    at least five visible tracked players, each team
    centroid is the mean x and mean y of its visible
    players, and the separation is the Euclidean distance
    between the two centroids. This reports median, mean,
    smallest, and largest total separation, median and
    mean absolute x separation and absolute y separation,
    frames used, average visible players per team, and
    the share of used frames with separation under 10 m.
    The 10 m cut is a defined line for comparison, not a
    coaching standard, and the boundary is strict: a
    separation of exactly 10 m does not count as close,
    only separations below 10 m do.

    Only visible tracked players count, so both centroids
    are visible team centres, not whole team centres.
    Camera crop biases both centroids toward the ball and
    the play the camera is following, because the players
    near the action are the ones on screen and far side
    or far end players are the ones hidden. That pull on
    both centres usually shrinks the measured separation
    compared with the full teams, but it is not a proven
    bound in either direction: a crop that hides one
    team's far players and not the other's can move one
    centroid more than the other. Separation is not team
    shape quality and not pressing: two compact teams can
    sit far apart with no pressure on the ball, two
    stretched teams can share almost the same centroid,
    and a small separation can mean a midfield scrum or
    both teams squeezed into the visible crop. A centroid
    is an average point and can sit where no player is,
    for example in the empty middle of a ring or between
    a deep goalkeeper and a high line. The x and y splits
    are absolute distances only, because pitch orientation
    and attacking direction are unknown, so no attacking,
    defensive, left, or right label is attached to either
    component. Frames are used only when both teams have
    at least five visible players, because a centre from
    two or three visible players is not a team centre;
    frames where either team is too few are excluded and
    counted, with per team subcounts that can both count
    the same frame when both teams are too few.
    Consecutive sampled frames are not independent
    observations, so fewer than 30 used frames is flagged
    small sample. Untimed frames, players with unusable
    positions, and players with unknown team are excluded
    and counted, never guessed. Synthetic tests only so
    far; no real footage result is claimed for v39.
    """
    rows = []
    unusable_frames_excluded = 0
    invalid_position_excluded = 0
    unknown_team_excluded = 0
    frames_excluded_too_few_visible = 0
    too_few = {0: 0, 1: 0}

    def usable_number(value):
        return (isinstance(value, (int, float))
                and not isinstance(value, bool)
                and math.isfinite(value))

    for frame in frames or []:
        if not isinstance(frame, dict) or not usable_number(
                frame.get("t")):
            unusable_frames_excluded += 1
            continue
        by_team = {0: [], 1: []}
        for player in frame.get("players") or []:
            if not isinstance(player, dict):
                invalid_position_excluded += 1
                continue
            team = player.get("team")
            if team not in (0, 1) or isinstance(team, bool):
                unknown_team_excluded += 1
                continue
            pos = player.get("pos")
            if not (isinstance(pos, (list, tuple))
                    and len(pos) >= 2
                    and usable_number(pos[0])
                    and usable_number(pos[1])):
                invalid_position_excluded += 1
                continue
            by_team[team].append(
                (float(pos[0]), float(pos[1])))
        short = [team for team in (0, 1)
                 if len(by_team[team]) < min_visible_players]
        if short:
            frames_excluded_too_few_visible += 1
            for team in short:
                too_few[team] += 1
            continue
        centroids = {}
        for team in (0, 1):
            points = by_team[team]
            centroids[team] = (
                sum(p[0] for p in points) / len(points),
                sum(p[1] for p in points) / len(points))
        x_sep = abs(centroids[1][0] - centroids[0][0])
        y_sep = abs(centroids[1][1] - centroids[0][1])
        rows.append({
            "t": float(frame["t"]),
            "visible": {team: len(by_team[team])
                        for team in (0, 1)},
            "separation": math.hypot(x_sep, y_sep),
            "x_separation": x_sep,
            "y_separation": y_sep,
        })

    def median(values):
        if not values:
            return None
        ordered = sorted(values)
        middle = len(ordered) // 2
        if len(ordered) % 2:
            return ordered[middle]
        return (ordered[middle - 1] + ordered[middle]) / 2

    def rounded(value):
        if value is None:
            return None
        result = round(value, 1)
        return 0.0 if result == 0 else result

    count = len(rows)
    separations = [r["separation"] for r in rows]
    x_separations = [r["x_separation"] for r in rows]
    y_separations = [r["y_separation"] for r in rows]
    close_frames = sum(
        1 for sep in separations if sep < close_separation_m)

    def mean_of(values):
        return (rounded(sum(values) / count)
                if count else None)

    return {
        "min_visible_players": min_visible_players,
        "close_separation_m": close_separation_m,
        "frames_total": len(frames or []),
        "frames_used": count,
        "unusable_frames_excluded": unusable_frames_excluded,
        "invalid_position_excluded": invalid_position_excluded,
        "unknown_team_excluded": unknown_team_excluded,
        "frames_excluded_too_few_visible":
            frames_excluded_too_few_visible,
        "frames_excluded_too_few_team0": too_few[0],
        "frames_excluded_too_few_team1": too_few[1],
        "avg_visible_players_team0": (
            rounded(sum(r["visible"][0] for r in rows) / count)
            if count else None),
        "avg_visible_players_team1": (
            rounded(sum(r["visible"][1] for r in rows) / count)
            if count else None),
        "median_separation_m": rounded(median(separations)),
        "mean_separation_m": mean_of(separations),
        "min_separation_m": (
            rounded(min(separations)) if count else None),
        "max_separation_m": (
            rounded(max(separations)) if count else None),
        "median_x_separation_m": rounded(
            median(x_separations)),
        "mean_x_separation_m": mean_of(x_separations),
        "median_y_separation_m": rounded(
            median(y_separations)),
        "mean_y_separation_m": mean_of(y_separations),
        "close_frames": close_frames,
        "close_share_pct": (
            round(100 * close_frames / count, 1)
            if count else None),
        "small_sample": count < 30,
        "note": ("Visible centroid separation is the "
                 "distance between the two visible team "
                 "centroids in each frame where both "
                 "teams have at least five visible "
                 "players, with absolute x and y splits. "
                 "Visible players only: camera crop "
                 "biases both centroids toward the ball "
                 "and the visible play, so this is not "
                 "the full team centre distance. "
                 "Separation is not team shape quality "
                 "or pressing, a centroid can sit where "
                 "no player is, and x and y carry no "
                 "attacking or defensive label because "
                 "orientation is unknown. Exactly 10 m "
                 "does not count as close, only under "
                 "10 m does. Under 30 used frames is "
                 "flagged small sample."),
    }


def visible_hull_area(frames, min_visible_players=5,
                      compact_area_m2=500.0):
    """Visible convex hull area per team (v40).

    Team stretch (v31) reports the bounding box of the
    visible players, a rectangle that counts its empty
    corners as covered ground, and compactness (v30)
    reports mean distance from the centroid, but neither
    says how much ground the outermost visible players
    actually enclose. For each sampled frame and team
    with at least five visible tracked players, this
    builds the convex hull, the smallest convex polygon
    through the outermost visible players, and measures
    its area with the shoelace formula. Per team it
    reports frames used, average visible players,
    median, mean, smallest, and largest hull area,
    average hull vertices (players on the hull corners;
    interior players and players exactly on a hull edge
    are not vertices), and the share of used frames
    with hull area under 500 square metres. The 500
    square metre cut is a defined line for comparison,
    not a coaching standard, and the boundary is strict:
    exactly 500 does not count as compact, only areas
    below 500 do. All visible players on one line or at
    one point give an honest zero area with two or one
    hull vertices, never an invented shape.

    Only visible tracked players count, and that limit
    runs one way. Adding an off screen teammate can
    only grow the hull or leave it unchanged, never
    shrink it, so the visible hull area is a lower
    bound on the whole team hull area, and camera crop
    that hides wide or deep players truncates it.
    More visible players also mechanically tends to
    mean a larger hull, which is why average visible
    players sits beside every number, and hull areas
    from different visible counts are not directly
    comparable. Hull area is not shape quality,
    control, or territory: one deep goalkeeper and one
    high striker can inflate it while the middle is
    empty, a large hull can be stretched thin, and
    opponents inside the hull are not counted here.
    Frames are excluded per team when that team has
    fewer than five visible players, because a hull
    from two or three players is not a team surface;
    the other team still counts in that frame.
    Consecutive sampled frames are not independent
    observations, so fewer than 30 used frames is
    flagged small sample. Untimed frames, players with
    unusable positions, and players with unknown team
    are excluded and counted, never guessed. Synthetic
    tests only so far; no real footage result is
    claimed for v40.
    """
    rows = {0: [], 1: []}
    too_few = {0: 0, 1: 0}
    unusable_frames_excluded = 0
    invalid_position_excluded = 0
    unknown_team_excluded = 0

    def usable_number(value):
        return (isinstance(value, (int, float))
                and not isinstance(value, bool)
                and math.isfinite(value))

    def hull(points):
        # Monotone chain over distinct points. Popping on
        # a zero cross product keeps only corner points,
        # so a player exactly on a hull edge is not a
        # vertex. One distinct point returns itself and
        # collinear points return the two end points.
        distinct = sorted(set(points))
        if len(distinct) <= 1:
            return distinct

        def cross(origin, a, b):
            return ((a[0] - origin[0]) * (b[1] - origin[1])
                    - (a[1] - origin[1])
                    * (b[0] - origin[0]))

        lower = []
        for point in distinct:
            while (len(lower) >= 2
                   and cross(lower[-2], lower[-1],
                             point) <= 0):
                lower.pop()
            lower.append(point)
        upper = []
        for point in reversed(distinct):
            while (len(upper) >= 2
                   and cross(upper[-2], upper[-1],
                             point) <= 0):
                upper.pop()
            upper.append(point)
        return lower[:-1] + upper[:-1]

    def polygon_area(vertices):
        if len(vertices) < 3:
            return 0.0
        total = 0.0
        for i, (x, y) in enumerate(vertices):
            next_x, next_y = vertices[
                (i + 1) % len(vertices)]
            total += x * next_y - next_x * y
        return abs(total) / 2

    for frame in frames or []:
        if not isinstance(frame, dict) or not usable_number(
                frame.get("t")):
            unusable_frames_excluded += 1
            continue
        by_team = {0: [], 1: []}
        for player in frame.get("players") or []:
            if not isinstance(player, dict):
                invalid_position_excluded += 1
                continue
            team = player.get("team")
            if team not in (0, 1) or isinstance(team, bool):
                unknown_team_excluded += 1
                continue
            pos = player.get("pos")
            if not (isinstance(pos, (list, tuple))
                    and len(pos) >= 2
                    and usable_number(pos[0])
                    and usable_number(pos[1])):
                invalid_position_excluded += 1
                continue
            by_team[team].append(
                (float(pos[0]), float(pos[1])))
        for team in (0, 1):
            points = by_team[team]
            if len(points) < min_visible_players:
                too_few[team] += 1
                continue
            vertices = hull(points)
            rows[team].append({
                "t": float(frame["t"]),
                "visible": len(points),
                "area": polygon_area(vertices),
                "vertices": len(vertices),
            })

    def median(values):
        if not values:
            return None
        ordered = sorted(values)
        middle = len(ordered) // 2
        if len(ordered) % 2:
            return ordered[middle]
        return (ordered[middle - 1] + ordered[middle]) / 2

    def rounded(value):
        if value is None:
            return None
        result = round(value, 1)
        return 0.0 if result == 0 else result

    def finish(team):
        team_rows = rows[team]
        count = len(team_rows)
        areas = [r["area"] for r in team_rows]
        compact = sum(
            1 for area in areas if area < compact_area_m2)
        return {
            "team": team,
            "frames_used": count,
            "frames_excluded_too_few_visible": too_few[team],
            "avg_visible_players": (
                rounded(sum(r["visible"]
                            for r in team_rows) / count)
                if count else None),
            "median_hull_area_m2": rounded(median(areas)),
            "mean_hull_area_m2": (
                rounded(sum(areas) / count)
                if count else None),
            "min_hull_area_m2": (
                rounded(min(areas)) if count else None),
            "max_hull_area_m2": (
                rounded(max(areas)) if count else None),
            "avg_hull_vertices": (
                rounded(sum(r["vertices"]
                            for r in team_rows) / count)
                if count else None),
            "compact_frames": compact,
            "compact_share_pct": (
                round(100 * compact / count, 1)
                if count else None),
            "small_sample": count < 30,
        }

    return {
        "min_visible_players": min_visible_players,
        "compact_area_m2": compact_area_m2,
        "frames_total": len(frames or []),
        "unusable_frames_excluded": unusable_frames_excluded,
        "invalid_position_excluded": invalid_position_excluded,
        "unknown_team_excluded": unknown_team_excluded,
        "teams": [finish(0), finish(1)],
        "note": ("Visible hull area is the convex hull "
                 "area through the outermost visible "
                 "tracked players in each frame. Visible "
                 "players only: an off screen teammate "
                 "can only grow the hull, so the visible "
                 "area is a lower bound and camera crop "
                 "truncates it. More visible players "
                 "tends to mean a larger hull, so compare "
                 "only at similar visible counts. Hull "
                 "area is not shape quality, control, or "
                 "territory, and opponents inside the "
                 "hull are not counted. Exactly 500 "
                 "square metres does not count as "
                 "compact, only under 500 does. Frames "
                 "are excluded per team when that team "
                 "has fewer than five visible players. "
                 "Under 30 used frames is flagged small "
                 "sample."),
    }


def visible_core_spread(frames, min_visible_players=5,
                        stretched_core_x_m=20.0):
    """Visible middle half spread per team (v41).

    Team stretch (v31) reports the full visible bounding
    box, which is set by the single most extreme visible
    player each way, visible hull area (v40) reports the
    ground enclosed by the outermost visible players, and
    compactness (v30) reports mean distance from the
    centroid, but none of them says how spread out the
    middle half of the visible team is once the extremes
    are set aside. For each sampled frame and team with
    at least five visible tracked players, the first and
    third quartiles of the visible x positions and of
    the visible y positions are measured, and the core
    spread is third quartile minus first quartile on
    each axis. Quartiles use linear interpolation at
    rank p times (n minus 1) in the sorted values, so
    with five visible players the quartiles are the
    second and fourth sorted values. Per team it reports
    frames used, average visible players, median, mean,
    smallest, and largest core x spread, median and mean
    core y spread, median first and third quartile x so
    the core can be located on the pitch, and the share
    of used frames with core x spread of 20 metres or
    more. The 20 metre cut is a defined line for
    comparison, not a coaching standard, and the
    boundary is inclusive: exactly 20 counts as
    stretched core, only values below 20 do not.

    Only visible tracked players count, and unlike hull
    area this limit is not one way. An off screen
    teammate can move either quartile in either
    direction, so the visible core spread is not a lower
    or upper bound on the whole team core spread, and
    camera crop that hides a whole line of players
    shifts the quartiles toward the visible play. More
    visible players also changes which players sit at
    the quartiles, which is why average visible players
    sits beside every number. Core spread ignores the
    most extreme visible players by design, so a deep
    goalkeeper or a high striker outside the middle half
    does not widen it: it is not total team depth or
    width, and it is not shape quality, control, or
    territory. The x and y axes carry no attacking,
    defensive, left, or right label because clip
    orientation is unknown. Frames are excluded per team
    when that team has fewer than five visible players,
    because quartiles from two or three players are not
    a team core; the other team still counts in that
    frame. Consecutive sampled frames are not
    independent observations, so fewer than 30 used
    frames is flagged small sample. Untimed frames,
    players with unusable positions, and players with
    unknown team are excluded and counted, never
    guessed. Synthetic tests only so far; no real
    footage result is claimed for v41.
    """
    rows = {0: [], 1: []}
    too_few = {0: 0, 1: 0}
    unusable_frames_excluded = 0
    invalid_position_excluded = 0
    unknown_team_excluded = 0

    def usable_number(value):
        return (isinstance(value, (int, float))
                and not isinstance(value, bool)
                and math.isfinite(value))

    def quartile(sorted_values, fraction):
        # Linear interpolation at rank fraction * (n - 1),
        # the common percentile rule. With five values the
        # ranks are whole numbers, so the quartiles are the
        # second and fourth sorted values exactly.
        rank = fraction * (len(sorted_values) - 1)
        low = int(math.floor(rank))
        high = int(math.ceil(rank))
        if low == high:
            return sorted_values[low]
        return (sorted_values[low]
                + (rank - low)
                * (sorted_values[high]
                   - sorted_values[low]))

    for frame in frames or []:
        if not isinstance(frame, dict) or not usable_number(
                frame.get("t")):
            unusable_frames_excluded += 1
            continue
        by_team = {0: [], 1: []}
        for player in frame.get("players") or []:
            if not isinstance(player, dict):
                invalid_position_excluded += 1
                continue
            team = player.get("team")
            if team not in (0, 1) or isinstance(team, bool):
                unknown_team_excluded += 1
                continue
            pos = player.get("pos")
            if not (isinstance(pos, (list, tuple))
                    and len(pos) >= 2
                    and usable_number(pos[0])
                    and usable_number(pos[1])):
                invalid_position_excluded += 1
                continue
            by_team[team].append(
                (float(pos[0]), float(pos[1])))
        for team in (0, 1):
            points = by_team[team]
            if len(points) < min_visible_players:
                too_few[team] += 1
                continue
            xs = sorted(p[0] for p in points)
            ys = sorted(p[1] for p in points)
            q1_x = quartile(xs, 0.25)
            q3_x = quartile(xs, 0.75)
            rows[team].append({
                "t": float(frame["t"]),
                "visible": len(points),
                "core_x": q3_x - q1_x,
                "core_y": (quartile(ys, 0.75)
                           - quartile(ys, 0.25)),
                "q1_x": q1_x,
                "q3_x": q3_x,
            })

    def median(values):
        if not values:
            return None
        ordered = sorted(values)
        middle = len(ordered) // 2
        if len(ordered) % 2:
            return ordered[middle]
        return (ordered[middle - 1] + ordered[middle]) / 2

    def rounded(value):
        if value is None:
            return None
        result = round(value, 1)
        return 0.0 if result == 0 else result

    def finish(team):
        team_rows = rows[team]
        count = len(team_rows)
        core_x = [r["core_x"] for r in team_rows]
        core_y = [r["core_y"] for r in team_rows]
        stretched = sum(
            1 for value in core_x
            if value >= stretched_core_x_m)
        return {
            "team": team,
            "frames_used": count,
            "frames_excluded_too_few_visible": too_few[team],
            "avg_visible_players": (
                rounded(sum(r["visible"]
                            for r in team_rows) / count)
                if count else None),
            "median_core_x_spread_m": rounded(
                median(core_x)),
            "mean_core_x_spread_m": (
                rounded(sum(core_x) / count)
                if count else None),
            "min_core_x_spread_m": (
                rounded(min(core_x)) if count else None),
            "max_core_x_spread_m": (
                rounded(max(core_x)) if count else None),
            "median_core_y_spread_m": rounded(
                median(core_y)),
            "mean_core_y_spread_m": (
                rounded(sum(core_y) / count)
                if count else None),
            "median_q1_x_m": rounded(median(
                [r["q1_x"] for r in team_rows])),
            "median_q3_x_m": rounded(median(
                [r["q3_x"] for r in team_rows])),
            "stretched_core_frames": stretched,
            "stretched_core_share_pct": (
                round(100 * stretched / count, 1)
                if count else None),
            "small_sample": count < 30,
        }

    return {
        "min_visible_players": min_visible_players,
        "stretched_core_x_m": stretched_core_x_m,
        "frames_total": len(frames or []),
        "unusable_frames_excluded": unusable_frames_excluded,
        "invalid_position_excluded": invalid_position_excluded,
        "unknown_team_excluded": unknown_team_excluded,
        "teams": [finish(0), finish(1)],
        "note": ("Visible core spread is the third "
                 "quartile minus the first quartile of "
                 "visible tracked player positions on "
                 "each axis, the spread of the middle "
                 "half of the visible team. Visible "
                 "players only: an off screen teammate "
                 "can move either quartile either way, "
                 "so this is not a bound and camera "
                 "crop shifts it toward the visible "
                 "play. Core spread ignores the most "
                 "extreme visible players by design, so "
                 "it is not total depth or width and "
                 "not shape quality, control, or "
                 "territory. Exactly 20 metres counts "
                 "as stretched core, only below 20 "
                 "does not. Frames are excluded per "
                 "team when that team has fewer than "
                 "five visible players. Under 30 used "
                 "frames is flagged small sample."),
    }



def visible_pairwise_spacing(frames, min_visible_players=5,
                             wide_spacing_m=20.0):
    """Visible all pairs teammate spacing per team (v42).

    Teammate support (v34) reports each visible player
    distance to the single nearest visible teammate, and
    compactness (v30) reports mean distance from the
    centroid, but neither says how far apart the visible
    teammates are from each other across every pair. For
    each sampled frame and team with at least five visible
    tracked players, this measures the Euclidean distance
    for every unordered pair of visible teammates (10 pairs
    for five players, 55 pairs for eleven), then takes the
    mean and the median of those pair distances for the
    frame. Per team it reports frames used, average
    visible players, average pairs per frame, median,
    mean, smallest, and largest frame mean pair distance,
    median and mean frame median pair distance, and the
    share of used frames whose frame mean pair distance
    is 20 metres or more. The 20 metre cut is a defined
    line for comparison, not a coaching standard, and the
    boundary is inclusive: exactly 20 counts as wide,
    only values below 20 do not. The frame median sits
    beside the frame mean because a few very long pairs,
    for example a deep goalkeeper to a high striker, pull
    the mean up while most pairs stay close.

    Only visible tracked players count, and that limit is
    not one way. An off screen teammate near the middle
    would add short pairs and lower the mean, while an
    off screen teammate far away would add long pairs and
    raise it, so the visible mean pair distance is not a
    lower or upper bound on the whole team value, and
    camera crop that hides the far side of the team
    shifts it toward the visible play. More visible
    players also changes which pairs exist, which is why
    average visible players and average pairs per frame
    sit beside every number. Mean pair distance is not
    shape quality, control, or territory: two tight
    clusters far apart can give the same mean as one even
    spread, and opponents between teammates are not
    counted here. Frames are excluded per team when that
    team has fewer than five visible players, because
    pairs from two or three players are not a team
    spacing; the other team still counts in that frame.
    Consecutive sampled frames are not independent
    observations, so fewer than 30 used frames is flagged
    small sample. Untimed frames, players with unusable
    positions, and players with unknown team are excluded
    and counted, never guessed. Synthetic tests only so
    far; no real footage result is claimed for v42.
    """
    rows = {0: [], 1: []}
    too_few = {0: 0, 1: 0}
    unusable_frames_excluded = 0
    invalid_position_excluded = 0
    unknown_team_excluded = 0

    def usable_number(value):
        return (isinstance(value, (int, float))
                and not isinstance(value, bool)
                and math.isfinite(value))

    def median(values):
        if not values:
            return None
        ordered = sorted(values)
        middle = len(ordered) // 2
        if len(ordered) % 2:
            return ordered[middle]
        return (ordered[middle - 1] + ordered[middle]) / 2

    for frame in frames or []:
        if not isinstance(frame, dict) or not usable_number(
                frame.get("t")):
            unusable_frames_excluded += 1
            continue
        by_team = {0: [], 1: []}
        for player in frame.get("players") or []:
            if not isinstance(player, dict):
                invalid_position_excluded += 1
                continue
            team = player.get("team")
            if team not in (0, 1) or isinstance(team, bool):
                unknown_team_excluded += 1
                continue
            pos = player.get("pos")
            if not (isinstance(pos, (list, tuple))
                    and len(pos) >= 2
                    and usable_number(pos[0])
                    and usable_number(pos[1])):
                invalid_position_excluded += 1
                continue
            by_team[team].append(
                (float(pos[0]), float(pos[1])))
        for team in (0, 1):
            points = by_team[team]
            if len(points) < min_visible_players:
                too_few[team] += 1
                continue
            pair_distances = [
                math.dist(points[i], points[j])
                for i in range(len(points))
                for j in range(i + 1, len(points))]
            rows[team].append({
                "t": float(frame["t"]),
                "visible": len(points),
                "pairs": len(pair_distances),
                "mean_pair": (sum(pair_distances)
                              / len(pair_distances)),
                "median_pair": median(pair_distances),
            })

    def rounded(value):
        if value is None:
            return None
        result = round(value, 1)
        return 0.0 if result == 0 else result

    def finish(team):
        team_rows = rows[team]
        count = len(team_rows)
        mean_pairs = [r["mean_pair"] for r in team_rows]
        median_pairs = [r["median_pair"] for r in team_rows]
        wide = sum(
            1 for value in mean_pairs
            if value >= wide_spacing_m)
        return {
            "team": team,
            "frames_used": count,
            "frames_excluded_too_few_visible": too_few[team],
            "avg_visible_players": (
                rounded(sum(r["visible"]
                            for r in team_rows) / count)
                if count else None),
            "avg_pairs_per_frame": (
                rounded(sum(r["pairs"]
                            for r in team_rows) / count)
                if count else None),
            "median_mean_pair_distance_m": rounded(
                median(mean_pairs)),
            "mean_mean_pair_distance_m": (
                rounded(sum(mean_pairs) / count)
                if count else None),
            "min_mean_pair_distance_m": (
                rounded(min(mean_pairs)) if count else None),
            "max_mean_pair_distance_m": (
                rounded(max(mean_pairs)) if count else None),
            "median_median_pair_distance_m": rounded(
                median(median_pairs)),
            "mean_median_pair_distance_m": (
                rounded(sum(median_pairs) / count)
                if count else None),
            "wide_frames": wide,
            "wide_share_pct": (
                round(100 * wide / count, 1)
                if count else None),
            "small_sample": count < 30,
        }

    return {
        "min_visible_players": min_visible_players,
        "wide_spacing_m": wide_spacing_m,
        "frames_total": len(frames or []),
        "unusable_frames_excluded": unusable_frames_excluded,
        "invalid_position_excluded": invalid_position_excluded,
        "unknown_team_excluded": unknown_team_excluded,
        "teams": [finish(0), finish(1)],
        "note": ("Visible pairwise spacing is the mean "
                 "distance over every unordered pair of "
                 "visible tracked teammates in each "
                 "frame, with the median pair distance "
                 "beside it. Visible players only: an "
                 "off screen teammate can move the mean "
                 "either way, so this is not a bound and "
                 "camera crop shifts it toward the "
                 "visible play. Mean pair distance is "
                 "not shape quality, control, or "
                 "territory, and two tight clusters far "
                 "apart can match one even spread. "
                 "Exactly 20 metres counts as wide, "
                 "only below 20 does not. Frames are "
                 "excluded per team when that team has "
                 "fewer than five visible players. "
                 "Under 30 used frames is flagged small "
                 "sample."),
    }


def visible_ball_proximity(frames, min_visible_players=5,
                           close_m=2.0):
    """Nearest visible player to the ball per team (v43).

    Nearest opponent distance already exists as opponent
    pressure (v33), pooled over player frames, so this is
    a different question: in each sampled frame, how far
    is each team closest visible tracked player from the
    ball, and which team has the single closest visible
    player. Ball side overload (v36) counts bodies within
    15 m of the ball but never says how close the closest
    body is, and the possession estimate only records a
    team when its nearest player is within 4 m. For each
    sampled frame with a usable ball position where both
    teams have at least five visible tracked players, the
    nearest distance per team is the smallest Euclidean
    distance from the ball to a visible player of that
    team. Per team it reports frames used, average
    visible players, median, mean, smallest, and largest
    nearest distance, the share of used frames where the
    nearest visible player is 2 metres or less from the
    ball, the share of used frames where that team has
    the strictly closest visible player, the tied share,
    and the median and mean margin, defined as opponent
    nearest distance minus own nearest distance, so a
    positive margin means this team closest visible
    player was nearer the ball. The 2 metre cut is a
    defined line for comparison, not a coaching standard,
    and the boundary is inclusive: exactly 2 counts as
    close, only values above 2 do not. A tie needs the
    two nearest distances to be exactly equal, so near
    ties still count for the nearer team.

    A frame counts only when the ball position is usable
    and both teams have at least five visible players,
    the same stricter rule as v36, because the closest
    team comparison is only fair when both sides are
    actually visible: a frame where one team is mostly
    off screen would hand closest to the other team by
    framing alone. Frames with no ball, frames with an
    unusable ball position, untimed frames, and frames
    where either team has too few visible players are
    excluded and counted separately, and players with
    unusable positions or unknown team are excluded and
    counted, never guessed. Shares use used frames as
    the denominator, so they describe ball known frames
    where both teams were visible enough to compare, not
    every sampled frame.

    Only visible tracked players count. An off screen
    teammate nearer the ball would lower that team
    nearest distance, so each visible nearest distance
    is an upper bound on the whole team value, and an
    off screen player on either side can flip which
    team looks closest. Camera framing follows the ball,
    so the players nearest the ball are the ones most
    likely to be on screen, which softens that limit but
    does not remove it, and a wrong ball detection moves
    both distances at once. Nearest to the ball is not
    possession, control, or who wins the next duel: the
    closest visible player can be chasing a loose ball
    or closing down an opponent who already holds it,
    and goalkeeper and referee count here if tracked
    into a colour cluster. Consecutive sampled frames
    are not independent observations, so fewer than 30
    used frames is flagged small sample. Synthetic tests
    only so far; no real footage result is claimed for
    v43.
    """
    rows = []
    unusable_frames_excluded = 0
    frames_excluded_no_ball = 0
    frames_excluded_bad_ball = 0
    frames_excluded_too_few_visible = 0
    invalid_position_excluded = 0
    unknown_team_excluded = 0

    def usable_number(value):
        return (isinstance(value, (int, float))
                and not isinstance(value, bool)
                and math.isfinite(value))

    def usable_point(value):
        return (isinstance(value, (list, tuple))
                and len(value) >= 2
                and usable_number(value[0])
                and usable_number(value[1]))

    for frame in frames or []:
        if not isinstance(frame, dict) or not usable_number(
                frame.get("t")):
            unusable_frames_excluded += 1
            continue
        ball = frame.get("ball")
        if ball is None:
            frames_excluded_no_ball += 1
            continue
        if not usable_point(ball):
            frames_excluded_bad_ball += 1
            continue
        ball_point = (float(ball[0]), float(ball[1]))
        by_team = {0: [], 1: []}
        for player in frame.get("players") or []:
            if not isinstance(player, dict):
                invalid_position_excluded += 1
                continue
            team = player.get("team")
            if team not in (0, 1) or isinstance(team, bool):
                unknown_team_excluded += 1
                continue
            pos = player.get("pos")
            if not usable_point(pos):
                invalid_position_excluded += 1
                continue
            by_team[team].append(
                (float(pos[0]), float(pos[1])))
        if (len(by_team[0]) < min_visible_players
                or len(by_team[1]) < min_visible_players):
            frames_excluded_too_few_visible += 1
            continue
        rows.append({
            "t": float(frame["t"]),
            "visible": {team: len(by_team[team])
                        for team in (0, 1)},
            "nearest": {team: min(
                math.dist(point, ball_point)
                for point in by_team[team])
                for team in (0, 1)},
        })

    def median(values):
        if not values:
            return None
        ordered = sorted(values)
        middle = len(ordered) // 2
        if len(ordered) % 2:
            return ordered[middle]
        return (ordered[middle - 1] + ordered[middle]) / 2

    def rounded(value):
        if value is None:
            return None
        result = round(value, 1)
        return 0.0 if result == 0 else result

    count = len(rows)
    tied = sum(1 for r in rows
               if r["nearest"][0] == r["nearest"][1])

    def share(part):
        return (round(100 * part / count, 1)
                if count else None)

    def finish(team):
        nearest = [r["nearest"][team] for r in rows]
        margins = [r["nearest"][1 - team]
                   - r["nearest"][team] for r in rows]
        close = sum(1 for value in nearest
                    if value <= close_m)
        closest = sum(
            1 for r in rows
            if r["nearest"][team] < r["nearest"][1 - team])
        return {
            "team": team,
            "frames_used": count,
            "avg_visible_players": (
                rounded(sum(r["visible"][team]
                            for r in rows) / count)
                if count else None),
            "median_nearest_ball_m": rounded(
                median(nearest)),
            "mean_nearest_ball_m": (
                rounded(sum(nearest) / count)
                if count else None),
            "min_nearest_ball_m": (
                rounded(min(nearest)) if count else None),
            "max_nearest_ball_m": (
                rounded(max(nearest)) if count else None),
            "close_frames": close,
            "close_share_pct": share(close),
            "closest_frames": closest,
            "closest_share_pct": share(closest),
            "tied_frames": tied,
            "tied_share_pct": share(tied),
            "median_margin_m": rounded(median(margins)),
            "mean_margin_m": (
                rounded(sum(margins) / count)
                if count else None),
            "small_sample": count < 30,
        }

    return {
        "min_visible_players": min_visible_players,
        "close_m": close_m,
        "frames_total": len(frames or []),
        "frames_used": count,
        "unusable_frames_excluded": unusable_frames_excluded,
        "frames_excluded_no_ball": frames_excluded_no_ball,
        "frames_excluded_bad_ball": frames_excluded_bad_ball,
        "frames_excluded_too_few_visible":
            frames_excluded_too_few_visible,
        "invalid_position_excluded": invalid_position_excluded,
        "unknown_team_excluded": unknown_team_excluded,
        "tied_frames": tied,
        "tied_share_pct": share(tied),
        "teams": [finish(0), finish(1)],
        "note": ("Visible ball proximity is the distance "
                 "from the ball to each team closest "
                 "visible tracked player in frames with "
                 "a usable ball position where both "
                 "teams have at least five visible "
                 "players, with the share of frames each "
                 "team has the strictly closest visible "
                 "player and the margin over the "
                 "opponent nearest distance. Visible "
                 "players only: an off screen teammate "
                 "nearer the ball would lower the "
                 "distance, so each nearest distance is "
                 "an upper bound and an off screen "
                 "player can flip which team looks "
                 "closest, even though camera framing "
                 "follows the ball. Exactly 2 metres "
                 "counts as close, only above 2 does "
                 "not. Nearest to the ball is not "
                 "possession, control, or who wins the "
                 "next duel. Shares use used frames as "
                 "the denominator. Under 30 used frames "
                 "is flagged small sample."),
    }


def ball_track_audit(frames, jump_speed_mps=40.0,
                     max_pair_gap_s=1.0):
    """Audit the stored ball positions every ball stat trusts (v44).

    Possession, ball side overload (v36), visible ball
    proximity (v43), and detected passes all read the
    stored ball position, but nothing reported how often
    a usable ball position exists or whether consecutive
    positions imply a plausible ball speed. Detection
    quality covered players, camera, and calibration,
    never the ball. This audit reports, over timed sampled
    frames, how many carry a usable ball position (ball
    coverage), how many have no ball or an unusable ball
    position, the gaps between consecutive usable ball
    samples, and the implied speed between consecutive
    usable samples no more than 1 second apart: straight
    line distance over time gap, an average between
    samples and not peak ball speed. Pairs more than
    1 second apart are counted as long gap pairs and get
    no speed, because the ball can legitimately travel,
    stop, and restart across a long loss. Pairs with a
    nonpositive time step are counted and get no speed.
    A pair is flagged only when its implied speed is
    strictly above 40 metres per second (144 km/h):
    exactly 40 is not flagged. The flag is a prompt to
    check the replay, not proof of a wrong detection: a
    hard shot or clearance, a calibration jump, a camera
    shift, or a detection on a line marking or a white
    boot can all produce one. The audit never deletes or
    repairs a position, so every other ball stat still
    includes flagged positions exactly as stored.

    Coverage counts stored positions, not raw detections:
    in the real pipeline a stored position can be a
    smoothed detection or a brief coasted prediction
    after the ball is lost, so full coverage does not
    prove the ball was seen in every frame, and a low
    implied speed does not prove the position is right,
    because smoothing shrinks jumps. A missing ball can
    mean occlusion, the ball off screen, or a position
    mapped outside the pitch, not only detector failure.
    Low coverage or a long gap means possession, pass,
    overload, and proximity numbers rest on the frames
    where a ball position survived, which can bias them
    toward open play where the ball is easy to see.
    Untimed frames are excluded and counted, and a ball
    position with unusable coordinates is counted as bad,
    never guessed. Consecutive sampled frames are not
    independent observations, so fewer than 30 speed
    pairs is flagged small sample. Synthetic tests only
    so far; no real footage result is claimed for v44.
    """
    samples = []
    timed_frames = 0
    unusable_frames_excluded = 0
    frames_no_ball = 0
    frames_bad_ball = 0

    def usable_number(value):
        return (isinstance(value, (int, float))
                and not isinstance(value, bool)
                and math.isfinite(value))

    def usable_point(value):
        return (isinstance(value, (list, tuple))
                and len(value) >= 2
                and usable_number(value[0])
                and usable_number(value[1]))

    for frame in frames or []:
        if not isinstance(frame, dict) or not usable_number(
                frame.get("t")):
            unusable_frames_excluded += 1
            continue
        timed_frames += 1
        ball = frame.get("ball")
        if ball is None:
            frames_no_ball += 1
            continue
        if not usable_point(ball):
            frames_bad_ball += 1
            continue
        samples.append((float(frame["t"]),
                        (float(ball[0]), float(ball[1]))))

    gaps = []
    speeds = []
    pairs_excluded_long_gap = 0
    pairs_excluded_nonpositive_dt = 0
    for (t0, point0), (t1, point1) in zip(samples,
                                          samples[1:]):
        dt = t1 - t0
        if dt <= 0:
            pairs_excluded_nonpositive_dt += 1
            continue
        gaps.append(dt)
        if dt > max_pair_gap_s:
            pairs_excluded_long_gap += 1
            continue
        speeds.append(math.dist(point0, point1) / dt)

    def median(values):
        if not values:
            return None
        ordered = sorted(values)
        middle = len(ordered) // 2
        if len(ordered) % 2:
            return ordered[middle]
        return (ordered[middle - 1] + ordered[middle]) / 2

    def rounded(value, places=1):
        if value is None:
            return None
        result = round(value, places)
        return 0.0 if result == 0 else result

    ball_frames = len(samples)
    speed_pairs = len(speeds)
    flagged = sum(1 for speed in speeds
                  if speed > jump_speed_mps)
    times = [t for t, _point in samples]
    return {
        "jump_speed_mps": jump_speed_mps,
        "max_pair_gap_s": max_pair_gap_s,
        "frames_total": len(frames or []),
        "timed_frames": timed_frames,
        "unusable_frames_excluded": unusable_frames_excluded,
        "ball_frames": ball_frames,
        "frames_no_ball": frames_no_ball,
        "frames_bad_ball": frames_bad_ball,
        "ball_coverage_pct": (
            rounded(100 * ball_frames / timed_frames)
            if timed_frames else None),
        "first_ball_t_s": (
            rounded(min(times), 2) if times else None),
        "last_ball_t_s": (
            rounded(max(times), 2) if times else None),
        "ball_span_s": (
            rounded(max(times) - min(times), 2)
            if times else None),
        "gap_pairs": len(gaps),
        "median_gap_s": rounded(median(gaps), 2),
        "max_gap_s": (
            rounded(max(gaps), 2) if gaps else None),
        "gaps_over_max_pair_gap": pairs_excluded_long_gap,
        "speed_pairs": speed_pairs,
        "pairs_excluded_long_gap": pairs_excluded_long_gap,
        "pairs_excluded_nonpositive_dt":
            pairs_excluded_nonpositive_dt,
        "median_implied_speed_mps": rounded(median(speeds)),
        "mean_implied_speed_mps": (
            rounded(sum(speeds) / speed_pairs)
            if speed_pairs else None),
        "max_implied_speed_mps": (
            rounded(max(speeds)) if speed_pairs else None),
        "flagged_jump_pairs": flagged,
        "flagged_jump_share_pct": (
            rounded(100 * flagged / speed_pairs)
            if speed_pairs else None),
        "small_sample": speed_pairs < 30,
        "note": ("Ball track audit over timed sampled "
                 "frames: share carrying a usable stored "
                 "ball position, gaps between consecutive "
                 "usable ball samples, and implied speed "
                 "between samples no more than 1 second "
                 "apart, flagged only strictly above 40 "
                 "metres per second, exactly 40 is not "
                 "flagged. Implied speed is a straight "
                 "line average between samples, not peak "
                 "ball speed, and a flag is a prompt to "
                 "check the replay, not proof of a wrong "
                 "detection: a hard shot, a calibration "
                 "jump, a camera shift, or a detection on "
                 "a line marking can all produce one. "
                 "Coverage counts stored positions, which "
                 "can include smoothed or briefly coasted "
                 "positions, so full coverage does not "
                 "prove the ball was seen every frame. "
                 "The audit deletes nothing: other ball "
                 "stats still include flagged positions. "
                 "Low coverage means ball stats rest on "
                 "frames where a ball position survived. "
                 "Under 30 speed pairs is flagged small "
                 "sample."),
    }


def player_track_audit(frames, segment_gap_s=1.0,
                       short_track_appearances=5):
    """Audit continuity of stored player tracks (v45).

    Every player and team stat trusts stored track ids,
    but nothing in the result reported whether a track
    stays present through its own span or keeps dropping
    out and returning. Quality diagnostics carries one
    fragmentation ratio (tracks per visible player) for
    analysed clips, but it cannot show which stored
    tracks are broken up, how much of each track span is
    missing, or whether one id appears twice in a frame.
    This audit works over timed sampled frames in stored
    order. A track segment breaks when the track is
    absent from at least one timed sampled frame between
    appearances, or when consecutive appearances are
    more than 1 second apart even with no sampled frame
    between them (a sampling hole): exactly 1 second
    with no missing sampled frame does not break a
    segment. It reports distinct tracks, usable player
    entries, appearances (one per track per frame, so a
    duplicate id in one frame adds an entry but not an
    appearance), total and per track segments, tracks
    with more than one segment, missing timed frames
    inside each track first to last span, pooled and
    per track within span coverage, absence runs and
    return gaps, short tracks under 5 appearances,
    duplicate id entries, and average and median
    distinct visible tracks per timed frame.

    Within span coverage deliberately does not penalise
    a player who enters late or leaves early: frames
    before the first and after the last appearance are
    outside the denominator. An absence is not proof of
    detector failure: the player can be off screen,
    substituted, occluded, or outside the camera crop.
    A short track can be a brief genuine appearance.
    Distinct tracks are not distinct people: one player
    can be split across several ids, which this audit
    cannot reunite, and an id can swap to another player
    while staying present every frame, which continuity
    alone cannot see. Stored frames are after stitching,
    merging, cleaning, and smoothing, and short raw
    fragments are removed upstream, so this audits the
    tracks the stats actually used, not raw detections,
    and full continuity does not prove the positions or
    identities are right. The audit deletes nothing:
    distance, heatmap, and team stats still include
    fragmented and short tracks exactly as stored.
    Untimed frames are excluded and counted. Entries
    with an unusable track id or position are excluded
    and counted by cause, never guessed. An entry with
    an unknown team label still counts for presence and
    is counted separately, because presence does not
    need a team. Return gaps with a nonpositive time
    step are counted and get no gap value. Fewer than
    30 timed frames is flagged small sample. Synthetic
    tests only so far; no real footage result is
    claimed for v45.
    """
    timed_frames = 0
    unusable_frames_excluded = 0
    frames_bad_players = 0
    frames_with_players = 0
    player_entries = 0
    invalid_track_entries = 0
    invalid_position_entries = 0
    unknown_team_entries = 0
    duplicate_track_entries = 0
    frames_with_duplicate_track = 0
    visible_counts = []
    appearances_by_track = {}

    def usable_number(value):
        return (isinstance(value, (int, float))
                and not isinstance(value, bool)
                and math.isfinite(value))

    def usable_point(value):
        return (isinstance(value, (list, tuple))
                and len(value) >= 2
                and usable_number(value[0])
                and usable_number(value[1]))

    def usable_track_id(value):
        if isinstance(value, bool):
            return False
        if isinstance(value, int):
            return True
        return isinstance(value, str) and bool(value.strip())

    for frame in frames or []:
        if not isinstance(frame, dict) or not usable_number(
                frame.get("t")):
            unusable_frames_excluded += 1
            continue
        frame_index = timed_frames
        timed_frames += 1
        players = frame.get("players")
        if players is None:
            players = []
        if not isinstance(players, (list, tuple)):
            frames_bad_players += 1
            visible_counts.append(0)
            continue
        seen_in_frame = set()
        frame_has_duplicate = False
        for entry in players:
            if (not isinstance(entry, dict)
                    or not usable_track_id(entry.get("track"))):
                invalid_track_entries += 1
                continue
            if not usable_point(entry.get("pos")):
                invalid_position_entries += 1
                continue
            player_entries += 1
            if entry.get("team") not in (0, 1):
                unknown_team_entries += 1
            track_id = entry["track"]
            if track_id in seen_in_frame:
                duplicate_track_entries += 1
                frame_has_duplicate = True
                continue
            seen_in_frame.add(track_id)
            appearances_by_track.setdefault(
                track_id, []).append(
                    (frame_index, float(frame["t"])))
        if frame_has_duplicate:
            frames_with_duplicate_track += 1
        visible_counts.append(len(seen_in_frame))
        if seen_in_frame:
            frames_with_players += 1

    def median(values):
        if not values:
            return None
        ordered = sorted(values)
        middle = len(ordered) // 2
        if len(ordered) % 2:
            return ordered[middle]
        return (ordered[middle - 1] + ordered[middle]) / 2

    def rounded(value, places=1):
        if value is None:
            return None
        result = round(value, places)
        return 0.0 if result == 0 else result

    segments_per_track = []
    coverage_per_track = []
    span_per_track = []
    appearances_per_track = []
    absence_run_lengths = []
    return_gaps = []
    return_gaps_excluded_nonpositive_dt = 0
    total_appearances = 0
    total_span_slots = 0
    total_missing_frames = 0
    for appearances in appearances_by_track.values():
        count = len(appearances)
        appearances_per_track.append(count)
        total_appearances += count
        slots = appearances[-1][0] - appearances[0][0] + 1
        total_span_slots += slots
        total_missing_frames += slots - count
        coverage_per_track.append(100 * count / slots)
        times = [t for _index, t in appearances]
        span_per_track.append(max(times) - min(times))
        segments = 1
        for (index0, t0), (index1, t1) in zip(
                appearances, appearances[1:]):
            missing = index1 - index0 - 1
            dt = t1 - t0
            if missing > 0 or dt > segment_gap_s:
                segments += 1
                if missing > 0:
                    absence_run_lengths.append(missing)
                if dt > 0:
                    return_gaps.append(dt)
                else:
                    return_gaps_excluded_nonpositive_dt += 1
        segments_per_track.append(segments)

    distinct_tracks = len(appearances_by_track)
    total_segments = sum(segments_per_track)
    multi_segment_tracks = sum(
        1 for value in segments_per_track if value > 1)
    short_tracks = sum(
        1 for value in appearances_per_track
        if value < short_track_appearances)
    return {
        "segment_gap_s": segment_gap_s,
        "short_track_appearances": short_track_appearances,
        "frames_total": len(frames or []),
        "timed_frames": timed_frames,
        "unusable_frames_excluded": unusable_frames_excluded,
        "frames_bad_players": frames_bad_players,
        "frames_with_players": frames_with_players,
        "player_entries": player_entries,
        "invalid_track_entries": invalid_track_entries,
        "invalid_position_entries": invalid_position_entries,
        "unknown_team_entries": unknown_team_entries,
        "distinct_tracks": distinct_tracks,
        "appearances": total_appearances,
        "duplicate_track_entries": duplicate_track_entries,
        "frames_with_duplicate_track":
            frames_with_duplicate_track,
        "avg_visible_tracks_per_frame": (
            rounded(sum(visible_counts) / timed_frames)
            if timed_frames else None),
        "median_visible_tracks_per_frame":
            rounded(median(visible_counts)),
        "total_segments": total_segments,
        "extra_segments": total_segments - distinct_tracks,
        "median_segments_per_track":
            rounded(median(segments_per_track)),
        "mean_segments_per_track": (
            rounded(total_segments / distinct_tracks, 2)
            if distinct_tracks else None),
        "max_segments_per_track": (
            max(segments_per_track)
            if segments_per_track else None),
        "multi_segment_tracks": multi_segment_tracks,
        "multi_segment_track_share_pct": (
            rounded(100 * multi_segment_tracks
                    / distinct_tracks)
            if distinct_tracks else None),
        "span_frame_slots": total_span_slots,
        "missing_frames_in_span": total_missing_frames,
        "within_span_coverage_pct": (
            rounded(100 * total_appearances
                    / total_span_slots)
            if total_span_slots else None),
        "median_track_coverage_pct":
            rounded(median(coverage_per_track)),
        "mean_track_coverage_pct": (
            rounded(sum(coverage_per_track)
                    / distinct_tracks)
            if distinct_tracks else None),
        "absence_runs": len(absence_run_lengths),
        "median_absence_run_frames":
            rounded(median(absence_run_lengths)),
        "max_absence_run_frames": (
            max(absence_run_lengths)
            if absence_run_lengths else None),
        "return_gaps": len(return_gaps),
        "median_return_gap_s": rounded(median(return_gaps), 2),
        "max_return_gap_s": (
            rounded(max(return_gaps), 2)
            if return_gaps else None),
        "return_gaps_excluded_nonpositive_dt":
            return_gaps_excluded_nonpositive_dt,
        "median_appearances_per_track":
            rounded(median(appearances_per_track)),
        "median_track_span_s":
            rounded(median(span_per_track), 2),
        "short_tracks": short_tracks,
        "short_track_share_pct": (
            rounded(100 * short_tracks / distinct_tracks)
            if distinct_tracks else None),
        "small_sample": timed_frames < 30,
        "note": ("Player track audit over timed sampled "
                 "frames in stored order: segments per "
                 "track, missing frames inside each track "
                 "first to last span, within span "
                 "coverage, absence runs, return gaps, "
                 "short tracks, and duplicate id entries. "
                 "A segment breaks on a missing sampled "
                 "frame or a gap over 1 second, exactly "
                 "1 second with no missing frame does not "
                 "break. Coverage does not penalise "
                 "entering late or leaving early. An "
                 "absence can mean off screen, substituted, "
                 "occluded, or camera crop, not only "
                 "detector failure. Distinct tracks are "
                 "not distinct people: one player can be "
                 "split across ids, and an id can swap "
                 "player while staying present. Stored "
                 "frames are after stitching, cleaning, "
                 "and smoothing, so this audits the tracks "
                 "the stats used, not raw detections. The "
                 "audit deletes nothing: other stats still "
                 "include fragmented and short tracks. "
                 "Under 30 timed frames is flagged small "
                 "sample."),
    }


def frame_sampling_audit(frames, long_gap_multiple=2.0,
                         jitter_tolerance_pct=10.0):
    """Audit the stored frame timestamps themselves (v46).

    Every speed, distance, tempo, and pass speed number
    divides by a time step or assumes a sampling cadence,
    and the ball track audit (v44) and player track audit
    (v45) both trust that stored timestamps run forward
    at a regular rate. Nothing reported whether they do.
    This audit works over usable timestamps in stored
    order: a timestamp is usable when it is a finite
    number and not a bool. Unusable frames are excluded
    and counted, never guessed, and steps are then taken
    between consecutive usable timestamps, so a step can
    span over an excluded frame and look longer than the
    sampling cadence for that reason alone. It reports
    usable and unusable counts, first and last usable
    timestamp in stored order, the stored span (last
    minus first, which can be small or negative when
    timestamps run backwards) beside the full time range
    (maximum minus minimum), duplicate steps (time step
    exactly zero), backwards steps (negative time step),
    and, over positive steps only, the interval median,
    mean, minimum, maximum, and 10th and 90th percentiles
    by nearest rank. Typical sampled frames per second
    is one over the median interval. Overall stored
    frames per second is usable frames minus one, over
    the stored span: long gaps pull it down, while
    duplicate and backwards steps can inflate it, so it
    is reported beside the typical value and never
    instead of it. Jitter is the share of positive
    intervals within 10 percent of the median interval,
    boundary included, plus the share strictly below
    half the median. A long gap is a positive interval
    strictly over twice the median: exactly twice the
    median is not a long gap. For long gaps it reports
    the count, share, longest, total time, share of
    positive step time, and estimated missing sampled
    frames: for each long gap, the gap over the median
    interval rounded to the nearest whole number, minus
    one, summed. That estimate assumes the median cadence
    was meant to run through the gap.

    Limits, stated plainly. Stored frames are sampled
    frames, taken well below the source frame rate, so
    this audit cannot see dropped source frames between
    samples, and sampled frames per second is not the
    source video frame rate. It cannot check the source
    container timestamps, audio sync, or whether the
    whole timeline is shifted or uniformly scaled: a
    uniform shift or scale leaves intervals regular
    while every speed is still wrong, because there is
    no external clock to compare against. Regular
    timestamps do not prove the positions, identities,
    or calibration are right. Irregular timestamps do
    not prove the stats are wrong either: stored
    timestamps are rounded to hundredths of a second in
    this app, which makes small interval jitter on its
    own, and a variable frame rate source, a deliberate
    pause, a trimmed section, a clip splice, or a
    sampling rate change can all produce a long gap with
    no sampled frame missing, so the missing frame
    estimate is an estimate under a stated assumption,
    not a count of dropped frames. The audit deletes and
    repairs nothing: every other stat still uses the
    stored timestamps exactly as stored, so duplicate,
    backwards, or long gap steps mean speed and distance
    numbers around them deserve a look, not automatic
    distrust of the whole clip. With no positive interval
    the median, frames per second, jitter, and long gap
    share are unavailable, not zero. Fewer than 30
    positive intervals is flagged small sample, and
    consecutive intervals are not independent
    observations. Bad input never raises: anything that
    is not a list or tuple of frames is treated as no
    frames, and an unusable threshold falls back to its
    default. Synthetic tests only so far; no real
    footage result is claimed for v46.
    """
    def usable_number(value):
        return (isinstance(value, (int, float))
                and not isinstance(value, bool)
                and math.isfinite(value))

    if not (usable_number(long_gap_multiple)
            and long_gap_multiple > 0):
        long_gap_multiple = 2.0
    if not (usable_number(jitter_tolerance_pct)
            and jitter_tolerance_pct >= 0):
        jitter_tolerance_pct = 10.0
    long_gap_multiple = float(long_gap_multiple)
    jitter_tolerance_pct = float(jitter_tolerance_pct)

    frame_list = (frames if isinstance(frames, (list, tuple))
                  else [])
    times = []
    unusable_frames_excluded = 0
    for frame in frame_list:
        if not isinstance(frame, dict) or not usable_number(
                frame.get("t")):
            unusable_frames_excluded += 1
            continue
        times.append(float(frame["t"]))

    steps = [later - earlier
             for earlier, later in zip(times, times[1:])]
    intervals = [step for step in steps if step > 0]
    duplicate_steps = sum(1 for step in steps if step == 0)
    backwards_steps = sum(1 for step in steps if step < 0)

    def median(values):
        if not values:
            return None
        ordered = sorted(values)
        middle = len(ordered) // 2
        if len(ordered) % 2:
            return ordered[middle]
        return (ordered[middle - 1] + ordered[middle]) / 2

    def percentile(values, pct):
        if not values:
            return None
        ordered = sorted(values)
        rank = max(1, math.ceil(pct / 100 * len(ordered)))
        return ordered[rank - 1]

    def rounded(value, places=1):
        if value is None:
            return None
        result = round(value, places)
        return 0.0 if result == 0 else result

    timed_frames = len(times)
    median_interval = median(intervals)
    stored_span = (times[-1] - times[0]
                   if times else None)
    # Float timestamps rounded to hundredths can land a
    # hair either side of a boundary; a tiny epsilon keeps
    # an interval that is exactly on a boundary by the
    # stored values on the stated side of it.
    eps = 1e-9 * max(1.0, median_interval or 0.0)
    within_tolerance = 0
    below_half_median = 0
    long_gaps = []
    if median_interval is not None:
        tolerance = (median_interval
                     * jitter_tolerance_pct / 100)
        for interval in intervals:
            if abs(interval - median_interval) <= tolerance + eps:
                within_tolerance += 1
            if interval < median_interval / 2 - eps:
                below_half_median += 1
            if interval > long_gap_multiple * median_interval + eps:
                long_gaps.append(interval)
    estimated_missing = sum(
        max(0, int(math.floor(gap / median_interval + 0.5)) - 1)
        for gap in long_gaps) if median_interval else 0
    interval_total = sum(intervals)
    interval_count = len(intervals)

    def share_pct(count):
        if not interval_count:
            return None
        return rounded(100 * count / interval_count)

    return {
        "long_gap_multiple": long_gap_multiple,
        "jitter_tolerance_pct": jitter_tolerance_pct,
        "frames_total": len(frame_list),
        "timed_frames": timed_frames,
        "unusable_frames_excluded": unusable_frames_excluded,
        "first_t_s": (rounded(times[0], 3)
                      if times else None),
        "last_t_s": (rounded(times[-1], 3)
                     if times else None),
        "min_t_s": (rounded(min(times), 3)
                    if times else None),
        "max_t_s": (rounded(max(times), 3)
                    if times else None),
        "stored_span_s": rounded(stored_span, 3),
        "time_range_s": (
            rounded(max(times) - min(times), 3)
            if times else None),
        "steps_total": len(steps),
        "positive_steps": interval_count,
        "duplicate_steps": duplicate_steps,
        "backwards_steps": backwards_steps,
        "nonpositive_steps": duplicate_steps + backwards_steps,
        "intervals": interval_count,
        "median_interval_s": rounded(median_interval, 3),
        "mean_interval_s": (
            rounded(interval_total / interval_count, 3)
            if interval_count else None),
        "min_interval_s": (
            rounded(min(intervals), 3)
            if intervals else None),
        "max_interval_s": (
            rounded(max(intervals), 3)
            if intervals else None),
        "p10_interval_s": rounded(
            percentile(intervals, 10), 3),
        "p90_interval_s": rounded(
            percentile(intervals, 90), 3),
        "typical_sampled_fps_est": (
            rounded(1 / median_interval)
            if median_interval else None),
        "overall_stored_fps_est": (
            rounded((timed_frames - 1) / stored_span)
            if stored_span is not None and stored_span > 0
            else None),
        "intervals_within_tolerance": within_tolerance,
        "intervals_within_tolerance_share_pct":
            share_pct(within_tolerance),
        "intervals_below_half_median": below_half_median,
        "intervals_below_half_median_share_pct":
            share_pct(below_half_median),
        "long_gap_steps": len(long_gaps),
        "long_gap_share_pct": share_pct(len(long_gaps)),
        "longest_long_gap_s": (
            rounded(max(long_gaps), 3)
            if long_gaps else None),
        "long_gap_time_s": (
            rounded(sum(long_gaps), 3)
            if interval_count else None),
        "long_gap_time_share_pct": (
            rounded(100 * sum(long_gaps) / interval_total)
            if interval_total > 0 else None),
        "estimated_missing_sampled_frames":
            estimated_missing,
        "small_sample": interval_count < 30,
        "note": ("Frame sampling audit over usable stored "
                 "timestamps in stored order: duplicate "
                 "and backwards steps, positive interval "
                 "median, mean, extremes, and 10th and "
                 "90th percentiles, typical sampled "
                 "frames per second from the median "
                 "interval, share of intervals within "
                 "10 percent of the median, and long "
                 "gaps strictly over twice the median, "
                 "exactly twice is not a long gap, with "
                 "estimated missing sampled frames "
                 "assuming the median cadence was meant "
                 "to run through the gap. Stored frames "
                 "are sampled frames, so this cannot see "
                 "dropped source frames between samples "
                 "and sampled frames per second is not "
                 "the source video frame rate. It cannot "
                 "check a uniform timeline shift or "
                 "scale, and regular timestamps do not "
                 "prove positions or tracking are right. "
                 "Small jitter can come from timestamps "
                 "rounded to hundredths, and a pause, "
                 "trim, splice, or sampling change can "
                 "make a long gap with nothing missing. "
                 "The audit deletes and repairs nothing: "
                 "other stats still use stored timestamps "
                 "as stored. Under 30 positive intervals "
                 "is flagged small sample."),
    }


def detection_count_stability_audit(frames,
                                    low_count_fraction=0.5,
                                    high_count_multiple=1.5):
    """Audit how stable the detected player count is (v47).

    Every team shape, spacing, and occupancy number is
    built from however many players were stored in each
    sampled frame, and the player track audit (v45)
    reports only the average and median visible tracks
    per frame. Nothing reported whether the count itself
    holds steady, collapses for a run of frames, or
    jumps between neighbouring frames, which is the
    first thing to check before trusting a shape stat
    from a clip where detection kept dropping players.
    A usable frame is a dict whose players value is a
    list or tuple, the stored frame schema in this app.
    A frame that is not a dict, or whose players value
    is missing or not a list or tuple, is excluded and
    counted, never read as zero players. The count for
    a usable frame is the number of distinct usable
    track ids in it: an entry counts when it is a dict
    with a usable track id (an integer that is not a
    bool, or a non empty string) and a usable position
    (at least two finite numbers), the same entry rule
    as the player track audit. Entries failing that
    rule are excluded and counted by cause, a duplicate
    id in one frame adds an entry but not to the count,
    and an entry with an unknown team label still
    counts, because a detected player does not need a
    team to be present. A usable timestamp is not
    required for a frame to count, so frames with a
    missing or unusable timestamp still contribute
    their count and are reported separately; only the
    longest low run span in seconds needs timestamps.

    Over usable frame counts in stored order it reports
    the median, mean, minimum, maximum, and 10th and
    90th percentiles by nearest rank, the share of
    frames exactly at the median count, and the shares
    strictly below and strictly above the median, which
    with the at median share add to 100 percent apart
    from rounding. A low count frame is at most half
    the median count, boundary included, so exactly
    half the median is low. A high count frame is at
    least one and a half times the median count,
    boundary included. When the median count is zero
    the high threshold would be zero and every frame
    would read as high, so the high threshold, count,
    and share are unavailable, not zero. Zero detection
    frames are reported on their own. The longest run
    of consecutive low count frames is reported in
    frames and, when the first and last timestamps of
    that run are usable and run forward, as the span
    from the first to the last timestamp of the run,
    which excludes the sampling interval after the last
    low frame. Ties for the longest run go to the run
    with the longest usable span, then the earliest.
    Count changes are taken only between frames that
    are neighbours in the stored sequence and both
    usable, so an excluded frame breaks a step and a
    low run instead of being silently spanned. It
    reports the mean and median absolute change, the
    largest absolute jump, and the shares of steps
    unchanged, increasing, and decreasing.

    Limits, stated plainly. A stable count does not
    prove the identities, positions, or calibration
    are right: the same count can hide one player
    swapped for another, a shadow counted while a real
    player is missed, or every position shifted by a
    bad homography. An unstable count does not prove
    detection failed either. Occlusion, players moving
    out of frame, substitutions, a sending off, and a
    camera pan or zoom that changes how much of the
    pitch is visible all legitimately change the
    visible count, and a low count can be correct at
    the edges of a clip, during a close up, or in a
    passage where play is crowded into one corner of
    the frame. The median is the median of this clip,
    not a target of 22: a tight crop can hold a stable
    count of 12 all clip and still be missing half the
    match, so stability is about change inside the
    clip, not completeness against a full team. Stored
    frames are after stitching, merging, cleaning, and
    smoothing, and short raw fragments are removed
    upstream, so this audits the counts the stats used,
    not raw detections, and a count held steady by
    coasting a track through a miss will look stable
    here. The audit deletes and repairs nothing: every
    other stat still uses the stored frames exactly as
    stored, so low count runs and large jumps mean
    shape and spacing numbers around them deserve a
    look, not automatic distrust of the whole clip.
    With no usable frame the count stats and shares are
    unavailable, not zero, and with no neighbouring
    usable pair the change stats are unavailable.
    Fewer than 30 usable frames is flagged small
    sample, and consecutive frames are not independent
    observations. Bad input never raises: anything that
    is not a list or tuple of frames is treated as no
    frames, and an unusable threshold falls back to
    its default. Synthetic tests only so far; no real
    footage result is claimed for v47.
    """
    def usable_number(value):
        return (isinstance(value, (int, float))
                and not isinstance(value, bool)
                and math.isfinite(value))

    def usable_point(value):
        return (isinstance(value, (list, tuple))
                and len(value) >= 2
                and usable_number(value[0])
                and usable_number(value[1]))

    def usable_track_id(value):
        if isinstance(value, bool):
            return False
        if isinstance(value, int):
            return True
        return isinstance(value, str) and bool(value.strip())

    if not (usable_number(low_count_fraction)
            and 0 < low_count_fraction <= 1):
        low_count_fraction = 0.5
    if not (usable_number(high_count_multiple)
            and high_count_multiple > 1):
        high_count_multiple = 1.5
    low_count_fraction = float(low_count_fraction)
    high_count_multiple = float(high_count_multiple)

    frame_list = (frames if isinstance(frames, (list, tuple))
                  else [])
    counts = []
    times = []
    adjacent = []
    unusable_frames_excluded = 0
    frames_bad_players = 0
    frames_with_usable_timestamp = 0
    player_entries = 0
    invalid_track_entries = 0
    invalid_position_entries = 0
    unknown_team_entries = 0
    duplicate_track_entries = 0
    frames_with_duplicate_track = 0
    previous_usable = False
    for frame in frame_list:
        if not isinstance(frame, dict):
            unusable_frames_excluded += 1
            previous_usable = False
            continue
        players = frame.get("players")
        if not isinstance(players, (list, tuple)):
            unusable_frames_excluded += 1
            frames_bad_players += 1
            previous_usable = False
            continue
        seen_in_frame = set()
        frame_has_duplicate = False
        for entry in players:
            if (not isinstance(entry, dict)
                    or not usable_track_id(entry.get("track"))):
                invalid_track_entries += 1
                continue
            if not usable_point(entry.get("pos")):
                invalid_position_entries += 1
                continue
            player_entries += 1
            if entry.get("team") not in (0, 1):
                unknown_team_entries += 1
            track_id = entry["track"]
            if track_id in seen_in_frame:
                duplicate_track_entries += 1
                frame_has_duplicate = True
                continue
            seen_in_frame.add(track_id)
        if frame_has_duplicate:
            frames_with_duplicate_track += 1
        adjacent.append(previous_usable)
        previous_usable = True
        counts.append(len(seen_in_frame))
        if usable_number(frame.get("t")):
            frames_with_usable_timestamp += 1
            times.append(float(frame["t"]))
        else:
            times.append(None)

    def median(values):
        if not values:
            return None
        ordered = sorted(values)
        middle = len(ordered) // 2
        if len(ordered) % 2:
            return ordered[middle]
        return (ordered[middle - 1] + ordered[middle]) / 2

    def percentile(values, pct):
        if not values:
            return None
        ordered = sorted(values)
        rank = max(1, math.ceil(pct / 100 * len(ordered)))
        return ordered[rank - 1]

    def rounded(value, places=1):
        if value is None:
            return None
        result = round(value, places)
        return 0.0 if result == 0 else result

    usable_frames = len(counts)
    median_count = median(counts)
    low_threshold = (low_count_fraction * median_count
                     if median_count is not None else None)
    high_threshold = (high_count_multiple * median_count
                      if median_count else None)
    # Counts are whole numbers and the median is whole or
    # a half, so threshold boundaries are exact; the tiny
    # epsilon only guards a custom threshold fraction.
    eps = 1e-9

    def is_low(count):
        return (low_threshold is not None
                and count <= low_threshold + eps)

    at_median = sum(1 for count in counts
                    if count == median_count)
    below_median = sum(1 for count in counts
                       if median_count is not None
                       and count < median_count)
    above_median = sum(1 for count in counts
                       if median_count is not None
                       and count > median_count)
    low_frames = sum(1 for count in counts if is_low(count))
    high_frames = (sum(1 for count in counts
                       if count >= high_threshold - eps)
                   if high_threshold is not None else None)
    zero_frames = sum(1 for count in counts if count == 0)

    low_runs = 0
    longest_low_run_frames = 0
    longest_low_run_s = None
    run_start = None
    for index in range(usable_frames + 1):
        in_run = (index < usable_frames
                  and is_low(counts[index])
                  and (run_start is None
                       or adjacent[index]))
        if in_run and run_start is None:
            run_start = index
            low_runs += 1
        elif not in_run and run_start is not None:
            run_frames = index - run_start
            first_t = times[run_start]
            last_t = times[index - 1]
            run_span = (last_t - first_t
                        if first_t is not None
                        and last_t is not None
                        and last_t >= first_t else None)
            if (run_frames > longest_low_run_frames
                    or (run_frames == longest_low_run_frames
                        and run_span is not None
                        and (longest_low_run_s is None
                             or run_span
                             > longest_low_run_s))):
                longest_low_run_frames = run_frames
                longest_low_run_s = run_span
            run_start = (index if index < usable_frames
                         and is_low(counts[index]) else None)
            if run_start is not None:
                low_runs += 1

    changes = [counts[index] - counts[index - 1]
               for index in range(1, usable_frames)
               if adjacent[index]]
    abs_changes = [abs(change) for change in changes]
    unchanged_steps = sum(1 for change in changes
                          if change == 0)
    increase_steps = sum(1 for change in changes
                         if change > 0)
    decrease_steps = sum(1 for change in changes
                         if change < 0)

    def share_pct(count):
        if not usable_frames or count is None:
            return None
        return rounded(100 * count / usable_frames)

    def step_share_pct(count):
        if not changes:
            return None
        return rounded(100 * count / len(changes))

    return {
        "low_count_fraction": low_count_fraction,
        "high_count_multiple": high_count_multiple,
        "frames_total": len(frame_list),
        "usable_frames": usable_frames,
        "unusable_frames_excluded": unusable_frames_excluded,
        "frames_bad_players": frames_bad_players,
        "frames_with_usable_timestamp":
            frames_with_usable_timestamp,
        "player_entries": player_entries,
        "invalid_track_entries": invalid_track_entries,
        "invalid_position_entries": invalid_position_entries,
        "unknown_team_entries": unknown_team_entries,
        "duplicate_track_entries": duplicate_track_entries,
        "frames_with_duplicate_track":
            frames_with_duplicate_track,
        "detected_player_frames": sum(counts),
        "median_count": rounded(median_count),
        "mean_count": (
            rounded(sum(counts) / usable_frames, 2)
            if usable_frames else None),
        "min_count": min(counts) if counts else None,
        "max_count": max(counts) if counts else None,
        "p10_count": percentile(counts, 10),
        "p90_count": percentile(counts, 90),
        "frames_at_median_count": at_median,
        "frames_at_median_share_pct": share_pct(at_median),
        "frames_below_median": below_median,
        "frames_below_median_share_pct":
            share_pct(below_median),
        "frames_above_median": above_median,
        "frames_above_median_share_pct":
            share_pct(above_median),
        "low_count_threshold": rounded(low_threshold, 2),
        "frames_low_count": low_frames,
        "frames_low_count_share_pct": share_pct(low_frames),
        "high_count_threshold": rounded(high_threshold, 2),
        "frames_high_count": high_frames,
        "frames_high_count_share_pct": share_pct(high_frames),
        "frames_zero_detections": zero_frames,
        "frames_zero_detections_share_pct":
            share_pct(zero_frames),
        "low_runs": low_runs,
        "longest_low_run_frames": longest_low_run_frames,
        "longest_low_run_s": rounded(longest_low_run_s, 3),
        "steps_total": len(changes),
        "unchanged_steps": unchanged_steps,
        "unchanged_share_pct": step_share_pct(unchanged_steps),
        "increase_steps": increase_steps,
        "increase_share_pct": step_share_pct(increase_steps),
        "decrease_steps": decrease_steps,
        "decrease_share_pct": step_share_pct(decrease_steps),
        "mean_abs_change": (
            rounded(sum(abs_changes) / len(abs_changes), 2)
            if abs_changes else None),
        "median_abs_change": rounded(median(abs_changes)),
        "max_abs_change": (
            max(abs_changes) if abs_changes else None),
        "small_sample": usable_frames < 30,
        "note": ("Detection count stability audit over "
                 "usable stored frames in stored order: "
                 "distinct usable track ids per frame, "
                 "median, mean, extremes, and 10th and "
                 "90th percentile counts, share of frames "
                 "at, below, and above the median count, "
                 "low count frames at most half the "
                 "median, boundary included, high count "
                 "frames at least one and a half times "
                 "the median, zero detection frames, "
                 "longest consecutive low count run in "
                 "frames and in first to last timestamp "
                 "span, and count changes between "
                 "neighbouring usable frames. A stable "
                 "count does not prove identities, "
                 "positions, or calibration are right, "
                 "and the median is this clip median, "
                 "not a full team target. Occlusion, "
                 "players out of frame, substitutions, "
                 "a sending off, and camera pan or zoom "
                 "legitimately change the visible count, "
                 "and a low count can be correct at clip "
                 "edges or in a close up. Stored frames "
                 "are after stitching, cleaning, and "
                 "smoothing, so this audits the counts "
                 "the stats used, not raw detections. "
                 "The audit deletes and repairs nothing: "
                 "other stats still use stored frames as "
                 "stored. Under 30 usable frames is "
                 "flagged small sample."),
    }


def pitch_bounds_audit(frames, far_outside_m=5.0):
    """Audit stored positions against the pitch bounds (v48).

    Every distance, third, channel, shape, and proximity
    number trusts that stored player and ball positions
    sit on the 105 m by 68 m pitch the homography maps
    onto, yet nothing reported how many stored positions
    fall outside that rectangle. That is the first check
    when calibration extrapolates beyond the clicked
    landmarks: a homography fitted to landmarks in one
    part of the frame can throw far side detections
    metres past a touchline or goal line, and those
    positions then stretch team shape, shift centroids,
    and land in end thirds as if they were real. A
    usable frame is a dict whose players value is a
    list or tuple, the stored frame schema in this app.
    A frame that is not a dict, or whose players value
    is missing or not a list or tuple, is excluded and
    counted, never read as an empty pitch, and its ball
    value is not audited either. A player entry counts
    when it is a dict with a usable track id (an integer
    that is not a bool, or a non empty string) and a
    usable position (at least two finite numbers), the
    same entry rule as the player track audit. Entries
    failing that rule are excluded and counted by
    cause, an entry with an unknown team label still
    counts, and a duplicate track id in one frame is
    counted as its own stored entry, because the other
    stats read the stored list as stored, with the
    duplicate entries and frames carrying one reported
    separately. The ball is audited on the same usable
    frames: a missing or None ball is no ball, a usable
    point is a ball sample, and anything else is a bad
    ball position, counted and excluded.

    A position exactly on a line, x of 0 or 105 or y of
    0 or 68, is inside, boundary included. Outside is
    strictly past a line. Each outside entry is counted
    by side, low x, high x, low y, and high y, and a
    corner entry past two lines counts on both sides,
    so the side counts can sum to more than the number
    of outside entries. The overshoot of an outside
    entry is the largest single axis distance past a
    line, max of minus x, x minus 105, minus y, and y
    minus 68, so a corner entry 5 m past each line has
    an overshoot of 5 m, not the longer diagonal to the
    corner. It reports the median, mean, and largest
    player overshoot, the share of player entries and
    of usable frames with an outside player, how many
    distinct tracks ever sit outside, and the observed
    player x and y range. A far outside entry is
    strictly more than 5 m past a line, so exactly 5 m
    is outside but not far. The ball gets the same
    inside, outside, side, overshoot, and far outside
    treatment on its own samples, never pooled with
    players, because the ball legitimately leaves the
    pitch far more often than a player does.

    Limits, stated plainly. An outside position does
    not prove calibration or detection failed. Players
    step off the pitch to take a throw in or a corner,
    run past a goal line chasing a ball, stand behind
    the goal, or leave the field for treatment, and the
    ball is out of play for throw ins, goal kicks, and
    corners, so a small outside share near a line can
    be exactly right. A small overshoot can also be
    ordinary mapping noise: the stored point is a
    detection centre mapped through the homography, not
    a surveyed foot position, so a player standing on
    the line can store a metre past it. The pattern is
    what matters: many entries far outside, one side
    carrying almost all of the overshoot, or the same
    tracks outside for long stretches points at
    extrapolation beyond the landmarks, a wrong
    landmark, or detections on people who are not
    players, while a few entries a metre past a line
    near a restart do not. The reverse does not hold
    either: every position inside the rectangle does
    not prove calibration is right, because a shifted
    or squeezed homography can keep every stored point
    on the pitch while putting each one in the wrong
    place. Stored frames are after stitching, merging,
    cleaning, and smoothing, so this audits the
    positions the stats used, not raw detections, and
    smoothing can pull a raw outside point back inside
    or push an inside point out. The audit deletes and
    repairs nothing: every other stat still uses the
    stored positions exactly as stored, including
    outside ones, so a large far outside share means
    shape, third, and channel numbers deserve a look,
    not automatic distrust of the whole clip. With no
    usable player entry the player shares, range, and
    overshoot stats are unavailable, not zero, and with
    no outside entry the overshoot stats are
    unavailable rather than zero, because no overshoot
    was observed. The same rule holds for ball samples
    and ball overshoot. Fewer than 30 usable frames is
    flagged small sample, and consecutive frames are
    not independent observations. Bad input never
    raises: anything that is not a list or tuple of
    frames is treated as no frames, and an unusable
    far outside threshold falls back to its default.
    Synthetic tests only so far; no real footage result
    is claimed for v48.
    """
    def usable_number(value):
        return (isinstance(value, (int, float))
                and not isinstance(value, bool)
                and math.isfinite(value))

    def usable_point(value):
        return (isinstance(value, (list, tuple))
                and len(value) >= 2
                and usable_number(value[0])
                and usable_number(value[1]))

    def usable_track_id(value):
        if isinstance(value, bool):
            return False
        if isinstance(value, int):
            return True
        return isinstance(value, str) and bool(value.strip())

    if not (usable_number(far_outside_m)
            and far_outside_m > 0):
        far_outside_m = 5.0
    far_outside_m = float(far_outside_m)

    frame_list = (frames if isinstance(frames, (list, tuple))
                  else [])
    usable_frames = 0
    unusable_frames_excluded = 0
    frames_bad_players = 0
    player_entries = 0
    invalid_track_entries = 0
    invalid_position_entries = 0
    unknown_team_entries = 0
    duplicate_track_entries = 0
    frames_with_duplicate_track = 0
    frames_with_outside_player = 0
    player_outside = 0
    player_sides = {"low_x": 0, "high_x": 0,
                    "low_y": 0, "high_y": 0}
    player_overshoots = []
    player_far_outside = 0
    tracks_seen = set()
    tracks_outside = set()
    xs = []
    ys = []
    ball_samples = 0
    frames_no_ball = 0
    frames_bad_ball = 0
    ball_outside = 0
    ball_sides = {"low_x": 0, "high_x": 0,
                  "low_y": 0, "high_y": 0}
    ball_overshoots = []
    ball_far_outside = 0

    def audit_point(x, y, sides):
        overshoot = max(-x, x - PITCH_W, -y, y - PITCH_H)
        if overshoot <= 0:
            return None
        if x < 0:
            sides["low_x"] += 1
        if x > PITCH_W:
            sides["high_x"] += 1
        if y < 0:
            sides["low_y"] += 1
        if y > PITCH_H:
            sides["high_y"] += 1
        return overshoot

    for frame in frame_list:
        if not isinstance(frame, dict):
            unusable_frames_excluded += 1
            continue
        players = frame.get("players")
        if not isinstance(players, (list, tuple)):
            unusable_frames_excluded += 1
            frames_bad_players += 1
            continue
        usable_frames += 1
        seen_in_frame = set()
        frame_has_duplicate = False
        frame_has_outside = False
        for entry in players:
            if (not isinstance(entry, dict)
                    or not usable_track_id(entry.get("track"))):
                invalid_track_entries += 1
                continue
            if not usable_point(entry.get("pos")):
                invalid_position_entries += 1
                continue
            player_entries += 1
            if entry.get("team") not in (0, 1):
                unknown_team_entries += 1
            track_id = entry["track"]
            if track_id in seen_in_frame:
                duplicate_track_entries += 1
                frame_has_duplicate = True
            seen_in_frame.add(track_id)
            tracks_seen.add(track_id)
            x = float(entry["pos"][0])
            y = float(entry["pos"][1])
            xs.append(x)
            ys.append(y)
            overshoot = audit_point(x, y, player_sides)
            if overshoot is not None:
                player_outside += 1
                frame_has_outside = True
                tracks_outside.add(track_id)
                player_overshoots.append(overshoot)
                if overshoot > far_outside_m:
                    player_far_outside += 1
        if frame_has_duplicate:
            frames_with_duplicate_track += 1
        if frame_has_outside:
            frames_with_outside_player += 1
        ball = frame.get("ball")
        if ball is None:
            frames_no_ball += 1
        elif not usable_point(ball):
            frames_bad_ball += 1
        else:
            ball_samples += 1
            overshoot = audit_point(float(ball[0]),
                                    float(ball[1]),
                                    ball_sides)
            if overshoot is not None:
                ball_outside += 1
                ball_overshoots.append(overshoot)
                if overshoot > far_outside_m:
                    ball_far_outside += 1

    def median(values):
        if not values:
            return None
        ordered = sorted(values)
        middle = len(ordered) // 2
        if len(ordered) % 2:
            return ordered[middle]
        return (ordered[middle - 1] + ordered[middle]) / 2

    def rounded(value, places=1):
        if value is None:
            return None
        result = round(value, places)
        return 0.0 if result == 0 else result

    def share_pct(count, total):
        if not total:
            return None
        return rounded(100 * count / total)

    return {
        "pitch_w_m": PITCH_W,
        "pitch_h_m": PITCH_H,
        "far_outside_m": far_outside_m,
        "frames_total": len(frame_list),
        "usable_frames": usable_frames,
        "unusable_frames_excluded": unusable_frames_excluded,
        "frames_bad_players": frames_bad_players,
        "player_entries": player_entries,
        "invalid_track_entries": invalid_track_entries,
        "invalid_position_entries": invalid_position_entries,
        "unknown_team_entries": unknown_team_entries,
        "duplicate_track_entries": duplicate_track_entries,
        "frames_with_duplicate_track":
            frames_with_duplicate_track,
        "player_entries_inside": player_entries - player_outside,
        "player_entries_outside": player_outside,
        "player_outside_share_pct":
            share_pct(player_outside, player_entries),
        "frames_with_outside_player":
            frames_with_outside_player,
        "frames_with_outside_player_share_pct":
            share_pct(frames_with_outside_player,
                      usable_frames),
        "player_outside_low_x": player_sides["low_x"],
        "player_outside_high_x": player_sides["high_x"],
        "player_outside_low_y": player_sides["low_y"],
        "player_outside_high_y": player_sides["high_y"],
        "player_overshoot_median_m":
            rounded(median(player_overshoots), 2),
        "player_overshoot_mean_m": (
            rounded(sum(player_overshoots)
                    / len(player_overshoots), 2)
            if player_overshoots else None),
        "player_overshoot_max_m": (
            rounded(max(player_overshoots), 2)
            if player_overshoots else None),
        "player_far_outside_entries": player_far_outside,
        "player_far_outside_share_of_outside_pct":
            share_pct(player_far_outside, player_outside),
        "distinct_tracks": len(tracks_seen),
        "distinct_tracks_ever_outside": len(tracks_outside),
        "distinct_tracks_ever_outside_share_pct":
            share_pct(len(tracks_outside), len(tracks_seen)),
        "player_min_x_m": rounded(min(xs), 2) if xs else None,
        "player_max_x_m": rounded(max(xs), 2) if xs else None,
        "player_min_y_m": rounded(min(ys), 2) if ys else None,
        "player_max_y_m": rounded(max(ys), 2) if ys else None,
        "ball_samples": ball_samples,
        "frames_no_ball": frames_no_ball,
        "frames_bad_ball": frames_bad_ball,
        "ball_inside": ball_samples - ball_outside,
        "ball_outside": ball_outside,
        "ball_outside_share_pct":
            share_pct(ball_outside, ball_samples),
        "ball_outside_low_x": ball_sides["low_x"],
        "ball_outside_high_x": ball_sides["high_x"],
        "ball_outside_low_y": ball_sides["low_y"],
        "ball_outside_high_y": ball_sides["high_y"],
        "ball_overshoot_median_m":
            rounded(median(ball_overshoots), 2),
        "ball_overshoot_mean_m": (
            rounded(sum(ball_overshoots)
                    / len(ball_overshoots), 2)
            if ball_overshoots else None),
        "ball_overshoot_max_m": (
            rounded(max(ball_overshoots), 2)
            if ball_overshoots else None),
        "ball_far_outside_samples": ball_far_outside,
        "ball_far_outside_share_of_outside_pct":
            share_pct(ball_far_outside, ball_outside),
        "small_sample": usable_frames < 30,
        "note": ("Pitch bounds audit over usable stored "
                 "frames: stored player entries and ball "
                 "samples inside or strictly outside the "
                 "105 m by 68 m pitch rectangle, boundary "
                 "included as inside, outside counted by "
                 "side with a corner entry counting on "
                 "both sides, overshoot as the largest "
                 "single axis distance past a line, far "
                 "outside strictly more than 5 m past a "
                 "line, distinct tracks ever outside, and "
                 "the observed player x and y range, with "
                 "the ball reported on its own samples "
                 "and never pooled with players. An "
                 "outside position does not prove "
                 "calibration or detection failed: "
                 "players step off for a throw in or a "
                 "corner, run past a goal line, or stand "
                 "behind the goal, and the ball is out "
                 "of play for throw ins, goal kicks, and "
                 "corners, so a small outside share near "
                 "a line can be exactly right, and a "
                 "small overshoot can be ordinary mapping "
                 "noise. Many entries far outside, one "
                 "side carrying almost all of the "
                 "overshoot, or the same tracks outside "
                 "for long stretches points at "
                 "extrapolation beyond the landmarks or "
                 "a wrong landmark. Every position inside "
                 "does not prove calibration is right, "
                 "because a shifted or squeezed "
                 "homography can keep every point on the "
                 "pitch in the wrong place. Stored frames "
                 "are after stitching, cleaning, and "
                 "smoothing, so this audits the positions "
                 "the stats used, not raw detections. "
                 "The audit deletes and repairs nothing: "
                 "other stats still use stored positions "
                 "as stored, including outside ones. "
                 "Under 30 usable frames is flagged "
                 "small sample."),
    }


def player_motion_audit(frames, jump_speed_mps=11.0,
                        max_pair_gap_s=1.0):
    """Audit implied player speed between stored samples (v49).

    Distance and top speed in this app silently drop any
    track step whose implied speed is over 11 metres per
    second, yet nothing in the result reported how many
    stored steps that gate removes, how fast stored
    positions usually imply a player moved, or whether
    the flagged steps belong to one track or many. A
    flagged step is the first sign of an id swap to a
    distant player, a detection on a shadow or a line
    marking, a calibration jump when the camera moves,
    or a homography extrapolating past the landmarks,
    and a large flagged share means distance, top speed,
    and every shape number built on those positions
    deserve a look before they are quoted. This audit
    works over usable stored frames in stored order: a
    usable frame is a dict whose players value is a list
    or tuple and whose t value is a usable number. A
    frame that is not a dict, whose players value is
    missing or not a list or tuple, or whose t value is
    unusable is excluded and counted by cause, never
    read as an empty pitch or a zero time. A player
    entry counts when it is a dict with a usable track
    id (an integer that is not a bool, or a non empty
    string) and a usable position (at least two finite
    numbers), the same entry rule as the player track
    audit. Entries failing that rule are excluded and
    counted by cause, an entry with an unknown team
    label still counts, and a duplicate track id in one
    frame adds an entry but not an appearance, so a
    track never forms a motion pair with itself inside
    one frame, with duplicate entries and frames
    carrying one reported separately.

    For each track, consecutive appearances in stored
    order form an appearance pair. A pair gets an
    implied speed only when its time step is positive
    and no more than 1 second: straight line distance
    over time step, an average between samples and not
    peak speed. Pairs with a nonpositive time step and
    pairs more than 1 second apart are counted by cause
    and get no speed, because across a long loss a
    player can legitimately travel, stop, and restart,
    and a backwards or duplicate timestamp cannot price
    a step at all. A speed pair is flagged only when
    its implied speed is strictly above 11 metres per
    second (39.6 km/h), the same gate the distance and
    top speed calculation applies to track points:
    exactly 11 is not flagged. It reports the median,
    mean, and largest implied speed and step distance,
    the flagged share of speed pairs, the flagged step
    distance and its share of all step distance, how
    many tracks carry a flagged pair, and the most
    flagged pairs on one track. The audit reads stored
    frames while the distance gate reads track points,
    so the two counts can differ when stitching,
    cleaning, or smoothing has moved a position between
    the two views.

    Limits, stated plainly. A flagged step does not
    prove a wrong detection or an id swap. A genuine
    sprint can approach the gate, a small time step
    turns ordinary mapping noise into a large implied
    speed because the stored point is a detection
    centre mapped through the homography and not a
    surveyed foot position, and a camera pan that the
    calibration only partly follows shifts every stored
    position at once. The pattern is what matters: many
    flagged steps on one track points at that track
    swapping identity or sitting on a false detection,
    flagged steps on many tracks in the same stretch
    points at camera or calibration movement, and one
    isolated flagged step in a long clip is usually
    noise the distance gate already removed. The
    reverse does not hold either: no flagged step does
    not prove positions or identities are right,
    because smoothing shrinks jumps, an id can swap to
    a nearby opponent at a plausible speed, and a
    shifted homography can move every point smoothly
    to the wrong place. Stored frames are after
    stitching, merging, cleaning, and smoothing, so
    this audits the positions the stats used, not raw
    detections. The audit deletes and repairs nothing:
    every other stat still uses the stored positions
    exactly as stored, including flagged ones, and the
    distance gate still drops flagged track steps
    exactly as before. With no speed pair the speed,
    step distance, and flagged share stats are
    unavailable, not zero, and with no step distance
    observed the flagged distance share is unavailable
    rather than zero. Fewer than 30 speed pairs is
    flagged small sample, and consecutive frames are
    not independent observations. Bad input never
    raises: anything that is not a list or tuple of
    frames is treated as no frames, and unusable
    threshold or gap values fall back to their
    defaults. Synthetic tests only so far; no real
    footage result is claimed for v49.
    """
    def usable_number(value):
        return (isinstance(value, (int, float))
                and not isinstance(value, bool)
                and math.isfinite(value))

    def usable_point(value):
        return (isinstance(value, (list, tuple))
                and len(value) >= 2
                and usable_number(value[0])
                and usable_number(value[1]))

    def usable_track_id(value):
        if isinstance(value, bool):
            return False
        if isinstance(value, int):
            return True
        return isinstance(value, str) and bool(value.strip())

    if not (usable_number(jump_speed_mps)
            and jump_speed_mps > 0):
        jump_speed_mps = 11.0
    jump_speed_mps = float(jump_speed_mps)
    if not (usable_number(max_pair_gap_s)
            and max_pair_gap_s > 0):
        max_pair_gap_s = 1.0
    max_pair_gap_s = float(max_pair_gap_s)

    frame_list = (frames if isinstance(frames, (list, tuple))
                  else [])
    usable_frames = 0
    unusable_frames_excluded = 0
    frames_bad_players = 0
    frames_bad_time = 0
    player_entries = 0
    invalid_track_entries = 0
    invalid_position_entries = 0
    unknown_team_entries = 0
    duplicate_track_entries = 0
    frames_with_duplicate_track = 0
    appearances_by_track = {}

    for frame in frame_list:
        if not isinstance(frame, dict):
            unusable_frames_excluded += 1
            continue
        players = frame.get("players")
        if not isinstance(players, (list, tuple)):
            unusable_frames_excluded += 1
            frames_bad_players += 1
            continue
        if not usable_number(frame.get("t")):
            unusable_frames_excluded += 1
            frames_bad_time += 1
            continue
        usable_frames += 1
        seen_in_frame = set()
        frame_has_duplicate = False
        for entry in players:
            if (not isinstance(entry, dict)
                    or not usable_track_id(entry.get("track"))):
                invalid_track_entries += 1
                continue
            if not usable_point(entry.get("pos")):
                invalid_position_entries += 1
                continue
            player_entries += 1
            if entry.get("team") not in (0, 1):
                unknown_team_entries += 1
            track_id = entry["track"]
            if track_id in seen_in_frame:
                duplicate_track_entries += 1
                frame_has_duplicate = True
                continue
            seen_in_frame.add(track_id)
            appearances_by_track.setdefault(
                track_id, []).append(
                    (float(frame["t"]),
                     float(entry["pos"][0]),
                     float(entry["pos"][1])))
        if frame_has_duplicate:
            frames_with_duplicate_track += 1

    speeds = []
    step_distances = []
    appearance_pairs = 0
    pairs_excluded_long_gap = 0
    pairs_excluded_nonpositive_dt = 0
    flagged_pairs = 0
    flagged_distance = 0.0
    tracks_with_speed_pairs = 0
    tracks_with_flagged_pair = 0
    max_flagged_pairs_per_track = None
    for appearances in appearances_by_track.values():
        track_speed_pairs = 0
        track_flagged_pairs = 0
        for (t0, x0, y0), (t1, x1, y1) in zip(
                appearances, appearances[1:]):
            appearance_pairs += 1
            dt = t1 - t0
            if dt <= 0:
                pairs_excluded_nonpositive_dt += 1
                continue
            if dt > max_pair_gap_s:
                pairs_excluded_long_gap += 1
                continue
            distance = math.hypot(x1 - x0, y1 - y0)
            speed = distance / dt
            speeds.append(speed)
            step_distances.append(distance)
            track_speed_pairs += 1
            if speed > jump_speed_mps:
                flagged_pairs += 1
                flagged_distance += distance
                track_flagged_pairs += 1
        if track_speed_pairs:
            tracks_with_speed_pairs += 1
            if track_flagged_pairs:
                tracks_with_flagged_pair += 1
            if (max_flagged_pairs_per_track is None
                    or track_flagged_pairs
                    > max_flagged_pairs_per_track):
                max_flagged_pairs_per_track = (
                    track_flagged_pairs)

    def median(values):
        if not values:
            return None
        ordered = sorted(values)
        middle = len(ordered) // 2
        if len(ordered) % 2:
            return ordered[middle]
        return (ordered[middle - 1] + ordered[middle]) / 2

    def rounded(value, places=1):
        if value is None:
            return None
        result = round(value, places)
        return 0.0 if result == 0 else result

    def share_pct(count, total):
        if not total:
            return None
        return rounded(100 * count / total)

    speed_pairs = len(speeds)
    total_step_distance = sum(step_distances)
    return {
        "jump_speed_mps": jump_speed_mps,
        "max_pair_gap_s": max_pair_gap_s,
        "frames_total": len(frame_list),
        "usable_frames": usable_frames,
        "unusable_frames_excluded": unusable_frames_excluded,
        "frames_bad_players": frames_bad_players,
        "frames_bad_time": frames_bad_time,
        "player_entries": player_entries,
        "invalid_track_entries": invalid_track_entries,
        "invalid_position_entries": invalid_position_entries,
        "unknown_team_entries": unknown_team_entries,
        "duplicate_track_entries": duplicate_track_entries,
        "frames_with_duplicate_track":
            frames_with_duplicate_track,
        "distinct_tracks": len(appearances_by_track),
        "appearances": sum(
            len(values)
            for values in appearances_by_track.values()),
        "tracks_with_speed_pairs": tracks_with_speed_pairs,
        "appearance_pairs": appearance_pairs,
        "speed_pairs": speed_pairs,
        "pairs_excluded_long_gap": pairs_excluded_long_gap,
        "pairs_excluded_nonpositive_dt":
            pairs_excluded_nonpositive_dt,
        "median_implied_speed_mps":
            rounded(median(speeds), 2),
        "mean_implied_speed_mps": (
            rounded(sum(speeds) / speed_pairs, 2)
            if speed_pairs else None),
        "max_implied_speed_mps": (
            rounded(max(speeds), 2) if speed_pairs else None),
        "median_step_distance_m":
            rounded(median(step_distances), 2),
        "mean_step_distance_m": (
            rounded(total_step_distance / speed_pairs, 2)
            if speed_pairs else None),
        "max_step_distance_m": (
            rounded(max(step_distances), 2)
            if speed_pairs else None),
        "total_step_distance_m": (
            rounded(total_step_distance, 2)
            if speed_pairs else None),
        "flagged_jump_pairs": flagged_pairs,
        "flagged_jump_share_pct":
            share_pct(flagged_pairs, speed_pairs),
        "flagged_distance_m": (
            rounded(flagged_distance, 2)
            if speed_pairs else None),
        "flagged_distance_share_pct": (
            rounded(100 * flagged_distance
                    / total_step_distance)
            if total_step_distance else None),
        "tracks_with_flagged_pair": tracks_with_flagged_pair,
        "tracks_with_flagged_share_pct": share_pct(
            tracks_with_flagged_pair,
            tracks_with_speed_pairs),
        "max_flagged_pairs_per_track":
            max_flagged_pairs_per_track,
        "small_sample": speed_pairs < 30,
        "note": ("Player motion audit over usable stored "
                 "frames in stored order: implied speed "
                 "between consecutive appearances of the "
                 "same track no more than 1 second apart, "
                 "straight line distance over time step, "
                 "flagged only strictly above 11 metres "
                 "per second, exactly 11 is not flagged, "
                 "the same gate distance and top speed "
                 "apply to track points, with pairs over "
                 "a longer gap or with a nonpositive "
                 "time step counted and given no speed. "
                 "A flagged step does not prove a wrong "
                 "detection or an id swap: a genuine "
                 "sprint can approach the gate, a small "
                 "time step turns mapping noise into a "
                 "large implied speed, and a camera pan "
                 "the calibration only partly follows "
                 "shifts every stored position at once. "
                 "Many flagged steps on one track points "
                 "at that track swapping identity, "
                 "flagged steps on many tracks in the "
                 "same stretch points at camera or "
                 "calibration movement, and no flagged "
                 "step does not prove positions or "
                 "identities are right, because "
                 "smoothing shrinks jumps and an id can "
                 "swap to a nearby opponent at a "
                 "plausible speed. Stored frames are "
                 "after stitching, cleaning, and "
                 "smoothing, so this audits the "
                 "positions the stats used, not raw "
                 "detections. The audit deletes and "
                 "repairs nothing: other stats still "
                 "use stored positions as stored, "
                 "including flagged ones. Under 30 "
                 "speed pairs is flagged small sample."),
    }


def coincident_track_audit(frames, close_m=0.5,
                           near_identical_m=0.1):
    """Audit distinct tracks stored almost on top of each
    other in the same frame (v50).

    Detection suppression, stitching, and merging are meant
    to leave one stored track per player, yet nothing in
    the result reported whether two different track ids
    sit at nearly the same pitch position in the same
    sampled frame. That pattern is the first sign of one
    player detected twice and carried as two tracks, two
    tracks merged onto the same person after an occlusion,
    or a false detection pinned to a real player, and it
    double counts that spot in detection counts, team
    shape, occupancy, spacing, and space control. This
    audit works over usable stored frames in stored order:
    a usable frame is a dict whose players value is a list
    or tuple and whose t value is a usable number, the
    same frame rule as the player motion audit. A frame
    that is not a dict, whose players value is missing or
    not a list or tuple, or whose t value is unusable is
    excluded and counted by cause, never read as an empty
    pitch or a zero time. A player entry counts when it is
    a dict with a usable track id (an integer that is not
    a bool, or a non empty string) and a usable position
    (at least two finite numbers). Entries failing that
    rule are excluded and counted by cause, an entry with
    an unknown team label still counts, and a duplicate
    track id in one frame adds an entry but not an
    appearance, so a track never pairs with itself, with
    duplicate entries and frames carrying one reported
    separately.

    In each usable frame with at least two appearances,
    every unordered pair of distinct tracks gets its
    straight line distance. A pair instance is close when
    that distance is at most 0.5 metres, exactly 0.5
    counts as close, and near identical when it is at
    most 0.1 metres, exactly 0.1 counts. It reports the
    median, mean, and smallest of the closest pair
    distance in each pair frame, close and near identical
    pair instances and their frame shares, how many
    distinct unordered track pairs were ever close, the
    most close frames carried by one pair and that pair
    share of all close instances, how many tracks were
    ever in a close pair, and close instances split into
    same team, cross team, and unknown team. The split
    and the persistence are the diagnostic: one pair close
    in most frames points at a duplicated or merged track,
    while brief close pairs scattered across many pairings
    look like ordinary contests for the ball.

    Limits, stated plainly. A close pair does not prove a
    duplicate detection. Two real players shoulder to
    shoulder in a duel, a wall, a corner crowd, or a
    goalkeeper and a defender on the line can have mapped
    centres within half a metre, and the stored point is
    a detection centre mapped through the homography, not
    a surveyed foot position, so mapping noise alone can
    pull two nearby players together. The reverse does
    not hold either: no close pair does not prove every
    track is a different player, because a duplicated
    track can sit a metre or two away and still double
    count, and smoothing can pull two tracks apart.
    Stored frames are after stitching, merging, cleaning,
    and smoothing, so this audits the positions the stats
    used, not raw detections, and a pair the cleaning
    already removed leaves no trace here. The audit
    deletes and repairs nothing: every other stat still
    uses the stored positions exactly as stored,
    including close pairs, so a persistent close pair
    means counts and shape numbers deserve a look, not
    automatic distrust of the whole clip. With no pair
    frame the closest distance and close share stats are
    unavailable, not zero, and with pair frames but no
    close pair the close shares are real zeros while the
    most frequent pair share stays unavailable because
    there is no close instance to take a share of. Fewer
    than 30 pair frames is flagged small sample, and
    consecutive frames are not independent observations.
    Bad input never raises: anything that is not a list
    or tuple of frames is treated as no frames, and
    unusable threshold values fall back to their
    defaults. Synthetic tests only so far; no real
    footage result is claimed for v50.
    """
    def usable_number(value):
        return (isinstance(value, (int, float))
                and not isinstance(value, bool)
                and math.isfinite(value))

    def usable_point(value):
        return (isinstance(value, (list, tuple))
                and len(value) >= 2
                and usable_number(value[0])
                and usable_number(value[1]))

    def usable_track_id(value):
        if isinstance(value, bool):
            return False
        if isinstance(value, int):
            return True
        return isinstance(value, str) and bool(value.strip())

    if not (usable_number(close_m) and close_m > 0):
        close_m = 0.5
    close_m = float(close_m)
    if not (usable_number(near_identical_m)
            and 0 <= near_identical_m <= close_m):
        near_identical_m = min(0.1, close_m)
    near_identical_m = float(near_identical_m)

    frame_list = (frames if isinstance(frames, (list, tuple))
                  else [])
    usable_frames = 0
    unusable_frames_excluded = 0
    frames_bad_players = 0
    frames_bad_time = 0
    player_entries = 0
    invalid_track_entries = 0
    invalid_position_entries = 0
    unknown_team_entries = 0
    duplicate_track_entries = 0
    frames_with_duplicate_track = 0
    distinct_tracks = set()
    appearances = 0
    pair_frames = 0
    pair_instances = 0
    closest_distances = []
    close_pair_instances = 0
    frames_with_close_pair = 0
    near_identical_pair_instances = 0
    frames_with_near_identical_pair = 0
    close_frames_by_pair = {}
    tracks_ever_close = set()
    close_same_team = 0
    close_cross_team = 0
    close_unknown_team = 0

    for frame in frame_list:
        if not isinstance(frame, dict):
            unusable_frames_excluded += 1
            continue
        players = frame.get("players")
        if not isinstance(players, (list, tuple)):
            unusable_frames_excluded += 1
            frames_bad_players += 1
            continue
        if not usable_number(frame.get("t")):
            unusable_frames_excluded += 1
            frames_bad_time += 1
            continue
        usable_frames += 1
        seen_in_frame = set()
        frame_has_duplicate = False
        frame_appearances = []
        for entry in players:
            if (not isinstance(entry, dict)
                    or not usable_track_id(entry.get("track"))):
                invalid_track_entries += 1
                continue
            if not usable_point(entry.get("pos")):
                invalid_position_entries += 1
                continue
            player_entries += 1
            if entry.get("team") not in (0, 1):
                unknown_team_entries += 1
            track_id = entry["track"]
            if track_id in seen_in_frame:
                duplicate_track_entries += 1
                frame_has_duplicate = True
                continue
            seen_in_frame.add(track_id)
            distinct_tracks.add(track_id)
            appearances += 1
            frame_appearances.append(
                (track_id, entry.get("team"),
                 float(entry["pos"][0]),
                 float(entry["pos"][1])))
        if frame_has_duplicate:
            frames_with_duplicate_track += 1
        if len(frame_appearances) < 2:
            continue
        pair_frames += 1
        frame_closest = None
        frame_has_close = False
        frame_has_near_identical = False
        for i in range(len(frame_appearances)):
            id_a, team_a, x_a, y_a = frame_appearances[i]
            for j in range(i + 1, len(frame_appearances)):
                id_b, team_b, x_b, y_b = frame_appearances[j]
                pair_instances += 1
                distance = math.hypot(x_b - x_a, y_b - y_a)
                if (frame_closest is None
                        or distance < frame_closest):
                    frame_closest = distance
                if distance > close_m + 1e-9:
                    continue
                close_pair_instances += 1
                frame_has_close = True
                if distance <= near_identical_m + 1e-9:
                    near_identical_pair_instances += 1
                    frame_has_near_identical = True
                pair_key = frozenset((id_a, id_b))
                close_frames_by_pair[pair_key] = (
                    close_frames_by_pair.get(pair_key, 0) + 1)
                tracks_ever_close.add(id_a)
                tracks_ever_close.add(id_b)
                if team_a in (0, 1) and team_b in (0, 1):
                    if team_a == team_b:
                        close_same_team += 1
                    else:
                        close_cross_team += 1
                else:
                    close_unknown_team += 1
        closest_distances.append(frame_closest)
        if frame_has_close:
            frames_with_close_pair += 1
        if frame_has_near_identical:
            frames_with_near_identical_pair += 1

    def median(values):
        if not values:
            return None
        ordered = sorted(values)
        middle = len(ordered) // 2
        if len(ordered) % 2:
            return ordered[middle]
        return (ordered[middle - 1] + ordered[middle]) / 2

    def rounded(value, places=1):
        if value is None:
            return None
        result = round(value, places)
        return 0.0 if result == 0 else result

    def share_pct(count, total):
        if not total:
            return None
        return rounded(100 * count / total)

    max_close_frames_per_pair = (
        max(close_frames_by_pair.values())
        if close_frames_by_pair
        else (0 if pair_frames else None))
    return {
        "close_m": close_m,
        "near_identical_m": near_identical_m,
        "frames_total": len(frame_list),
        "usable_frames": usable_frames,
        "unusable_frames_excluded": unusable_frames_excluded,
        "frames_bad_players": frames_bad_players,
        "frames_bad_time": frames_bad_time,
        "player_entries": player_entries,
        "invalid_track_entries": invalid_track_entries,
        "invalid_position_entries": invalid_position_entries,
        "unknown_team_entries": unknown_team_entries,
        "duplicate_track_entries": duplicate_track_entries,
        "frames_with_duplicate_track":
            frames_with_duplicate_track,
        "distinct_tracks": len(distinct_tracks),
        "appearances": appearances,
        "pair_frames": pair_frames,
        "frames_without_pair": usable_frames - pair_frames,
        "pair_instances": pair_instances,
        "median_closest_pair_distance_m":
            rounded(median(closest_distances), 2),
        "mean_closest_pair_distance_m": (
            rounded(sum(closest_distances) / pair_frames, 2)
            if pair_frames else None),
        "min_closest_pair_distance_m": (
            rounded(min(closest_distances), 2)
            if pair_frames else None),
        "close_pair_instances": close_pair_instances,
        "close_share_of_pair_instances_pct": share_pct(
            close_pair_instances, pair_instances),
        "frames_with_close_pair": frames_with_close_pair,
        "frames_with_close_pair_share_pct": share_pct(
            frames_with_close_pair, pair_frames),
        "near_identical_pair_instances":
            near_identical_pair_instances,
        "frames_with_near_identical_pair":
            frames_with_near_identical_pair,
        "frames_with_near_identical_share_pct": share_pct(
            frames_with_near_identical_pair, pair_frames),
        "distinct_close_pairs": len(close_frames_by_pair),
        "max_close_frames_per_pair":
            max_close_frames_per_pair,
        "most_frequent_close_pair_share_pct": share_pct(
            max_close_frames_per_pair
            if close_frames_by_pair else 0,
            close_pair_instances),
        "tracks_ever_close": len(tracks_ever_close),
        "tracks_ever_close_share_pct": share_pct(
            len(tracks_ever_close), len(distinct_tracks)),
        "close_same_team_instances": close_same_team,
        "close_cross_team_instances": close_cross_team,
        "close_unknown_team_instances": close_unknown_team,
        "small_sample": pair_frames < 30,
        "note": ("Coincident track audit over usable stored "
                 "frames in stored order: every unordered "
                 "pair of distinct tracks in a frame, close "
                 "at most 0.5 metres apart with exactly 0.5 "
                 "counted as close, near identical at most "
                 "0.1 metres. A close pair does not prove a "
                 "duplicate detection: two real players "
                 "shoulder to shoulder in a duel, a wall, "
                 "or a corner crowd can have mapped centres "
                 "within half a metre, and mapping noise "
                 "can pull nearby players together. One "
                 "pair close in most frames points at a "
                 "duplicated or merged track, brief close "
                 "pairs across many pairings look like "
                 "ordinary contests, and no close pair does "
                 "not prove every track is a different "
                 "player. Stored frames are after "
                 "stitching, merging, cleaning, and "
                 "smoothing, so this audits the positions "
                 "the stats used, not raw detections. The "
                 "audit deletes and repairs nothing: other "
                 "stats still use stored positions as "
                 "stored, including close pairs. Under 30 "
                 "pair frames is flagged small sample."),
    }


def frozen_position_audit(frames, frozen_step_m=0.01,
                          max_pair_gap_s=1.0,
                          long_run_s=2.0):
    """Audit stored tracks that barely move between samples
    (v51).

    The player motion audit (v49) flags steps that are too
    fast, but nothing reported the opposite failure: a
    track stored at almost exactly the same pitch position
    sample after sample. That pattern is the first sign of
    a stale or coasted detection carried forward while the
    player moved, a smoothing window holding an old spot,
    or a position clamped at a pitch boundary, and every
    shape, spacing, occupancy, and space control stat
    then treats that frozen spot as a live player. This
    audit works over usable stored frames in stored order:
    a usable frame is a dict whose players value is a list
    or tuple and whose t value is a usable number, the
    same frame rule as the player motion audit. A frame
    that is not a dict, whose players value is missing or
    not a list or tuple, or whose t value is unusable is
    excluded and counted by cause, never read as an empty
    pitch or a zero time. A player entry counts when it
    is a dict with a usable track id (an integer that is
    not a bool, or a non empty string) and a usable
    position (at least two finite numbers). Entries
    failing that rule are excluded and counted by cause,
    an entry with an unknown team label still counts, and
    a duplicate track id in one frame adds an entry but
    not an appearance, with duplicate entries and frames
    carrying one reported separately.

    For each track, consecutive appearances in stored
    order form a step pair when the time step is positive
    and at most 1 second, exactly 1 second counts. Pairs
    over a longer gap or with a nonpositive time step are
    counted, given no step, and break any frozen run. A
    step is frozen when its straight line distance is at
    most 0.01 metres, exactly 0.01 counts, which is the
    centimetre rounding the cleaned positions are stored
    at, and exact zero when the distance is zero. A
    frozen run is a maximal run of consecutive frozen
    steps for one track, its duration is the last
    appearance time minus the first, and a run is long
    when that duration is at least 2 seconds, exactly 2
    counts. It reports frozen and exact zero step pairs
    and shares, frozen time and its share of step time,
    run count with median, mean, and longest run
    duration, the most steps in one run, long runs and
    their share of runs, tracks with a frozen step or a
    long run, and the most frozen steps on one track.
    The run length is the diagnostic: a brief frozen step
    or two is ordinary rounding, while one track frozen
    for many seconds while play moves is the spot to
    check in the replay.

    Limits, stated plainly. A frozen step does not prove
    a stale detection. A goalkeeper set for a shot, a
    player in a wall, a corner crowd, or anyone standing
    still at a stoppage can honestly stay within a
    centimetre of mapped centre for seconds, and the
    stored point is a detection centre mapped through the
    homography, not a surveyed foot position. The reverse
    does not hold either: no frozen step does not prove
    every position is fresh, because mapping noise and
    smoothing can jitter a coasted position by more than
    a centimetre each sample. Stored frames are after
    stitching, cleaning, and smoothing, so this audits
    the positions the stats used, not raw detections, and
    a stale stretch the cleaning already removed leaves
    no trace here. The audit deletes and repairs nothing:
    every other stat still uses the stored positions
    exactly as stored, including frozen ones, so a long
    frozen run means shape and spacing numbers around
    that spot deserve a look, not automatic distrust of
    the whole clip. With no step pair the frozen shares
    and frozen time are unavailable, not zero, and with
    step pairs but no frozen run the run duration stats
    and long run share stay unavailable rather than
    zero. Fewer than 30 step pairs is flagged small
    sample, and consecutive steps are not independent
    observations. Bad input never raises: anything that
    is not a list or tuple of frames is treated as no
    frames, and unusable threshold or gap values fall
    back to their defaults. Synthetic tests only so far;
    no real footage result is claimed for v51.
    """
    def usable_number(value):
        return (isinstance(value, (int, float))
                and not isinstance(value, bool)
                and math.isfinite(value))

    def usable_point(value):
        return (isinstance(value, (list, tuple))
                and len(value) >= 2
                and usable_number(value[0])
                and usable_number(value[1]))

    def usable_track_id(value):
        if isinstance(value, bool):
            return False
        if isinstance(value, int):
            return True
        return isinstance(value, str) and bool(value.strip())

    if not (usable_number(frozen_step_m)
            and frozen_step_m >= 0):
        frozen_step_m = 0.01
    frozen_step_m = float(frozen_step_m)
    if not (usable_number(max_pair_gap_s)
            and max_pair_gap_s > 0):
        max_pair_gap_s = 1.0
    max_pair_gap_s = float(max_pair_gap_s)
    if not (usable_number(long_run_s) and long_run_s > 0):
        long_run_s = 2.0
    long_run_s = float(long_run_s)

    frame_list = (frames if isinstance(frames, (list, tuple))
                  else [])
    usable_frames = 0
    unusable_frames_excluded = 0
    frames_bad_players = 0
    frames_bad_time = 0
    player_entries = 0
    invalid_track_entries = 0
    invalid_position_entries = 0
    unknown_team_entries = 0
    duplicate_track_entries = 0
    frames_with_duplicate_track = 0
    appearances_by_track = {}

    for frame in frame_list:
        if not isinstance(frame, dict):
            unusable_frames_excluded += 1
            continue
        players = frame.get("players")
        if not isinstance(players, (list, tuple)):
            unusable_frames_excluded += 1
            frames_bad_players += 1
            continue
        if not usable_number(frame.get("t")):
            unusable_frames_excluded += 1
            frames_bad_time += 1
            continue
        usable_frames += 1
        seen_in_frame = set()
        frame_has_duplicate = False
        for entry in players:
            if (not isinstance(entry, dict)
                    or not usable_track_id(entry.get("track"))):
                invalid_track_entries += 1
                continue
            if not usable_point(entry.get("pos")):
                invalid_position_entries += 1
                continue
            player_entries += 1
            if entry.get("team") not in (0, 1):
                unknown_team_entries += 1
            track_id = entry["track"]
            if track_id in seen_in_frame:
                duplicate_track_entries += 1
                frame_has_duplicate = True
                continue
            seen_in_frame.add(track_id)
            appearances_by_track.setdefault(
                track_id, []).append(
                    (float(frame["t"]),
                     float(entry["pos"][0]),
                     float(entry["pos"][1])))
        if frame_has_duplicate:
            frames_with_duplicate_track += 1

    appearance_pairs = 0
    step_pairs = 0
    pairs_excluded_long_gap = 0
    pairs_excluded_nonpositive_dt = 0
    frozen_step_pairs = 0
    exact_zero_step_pairs = 0
    frozen_time = 0.0
    step_time = 0.0
    run_durations = []
    run_steps = []
    tracks_with_step_pairs = 0
    tracks_with_frozen_step = 0
    tracks_with_long_run = 0
    max_frozen_steps_per_track = None
    for appearances in appearances_by_track.values():
        track_step_pairs = 0
        track_frozen_steps = 0
        track_has_long_run = False
        current_run_steps = 0
        current_run_start_t = None
        current_run_end_t = None

        def close_run():
            nonlocal current_run_steps, track_has_long_run
            if current_run_steps:
                duration = (current_run_end_t
                            - current_run_start_t)
                run_durations.append(duration)
                run_steps.append(current_run_steps)
                if duration >= long_run_s - 1e-9:
                    track_has_long_run = True
            current_run_steps = 0

        for (t0, x0, y0), (t1, x1, y1) in zip(
                appearances, appearances[1:]):
            appearance_pairs += 1
            dt = t1 - t0
            if dt <= 0:
                pairs_excluded_nonpositive_dt += 1
                close_run()
                continue
            if dt > max_pair_gap_s:
                pairs_excluded_long_gap += 1
                close_run()
                continue
            distance = math.hypot(x1 - x0, y1 - y0)
            step_pairs += 1
            track_step_pairs += 1
            step_time += dt
            if distance <= frozen_step_m + 1e-9:
                frozen_step_pairs += 1
                track_frozen_steps += 1
                frozen_time += dt
                if distance <= 1e-12:
                    exact_zero_step_pairs += 1
                if not current_run_steps:
                    current_run_start_t = t0
                current_run_steps += 1
                current_run_end_t = t1
            else:
                close_run()
        close_run()
        if track_step_pairs:
            tracks_with_step_pairs += 1
            if track_frozen_steps:
                tracks_with_frozen_step += 1
            if track_has_long_run:
                tracks_with_long_run += 1
            if (max_frozen_steps_per_track is None
                    or track_frozen_steps
                    > max_frozen_steps_per_track):
                max_frozen_steps_per_track = (
                    track_frozen_steps)

    def median(values):
        if not values:
            return None
        ordered = sorted(values)
        middle = len(ordered) // 2
        if len(ordered) % 2:
            return ordered[middle]
        return (ordered[middle - 1] + ordered[middle]) / 2

    def rounded(value, places=1):
        if value is None:
            return None
        result = round(value, places)
        return 0.0 if result == 0 else result

    def share_pct(count, total):
        if not total:
            return None
        return rounded(100 * count / total)

    frozen_runs = len(run_durations)
    long_runs = sum(
        1 for duration in run_durations
        if duration >= long_run_s - 1e-9)
    return {
        "frozen_step_m": frozen_step_m,
        "max_pair_gap_s": max_pair_gap_s,
        "long_run_s": long_run_s,
        "frames_total": len(frame_list),
        "usable_frames": usable_frames,
        "unusable_frames_excluded": unusable_frames_excluded,
        "frames_bad_players": frames_bad_players,
        "frames_bad_time": frames_bad_time,
        "player_entries": player_entries,
        "invalid_track_entries": invalid_track_entries,
        "invalid_position_entries": invalid_position_entries,
        "unknown_team_entries": unknown_team_entries,
        "duplicate_track_entries": duplicate_track_entries,
        "frames_with_duplicate_track":
            frames_with_duplicate_track,
        "distinct_tracks": len(appearances_by_track),
        "appearances": sum(
            len(values)
            for values in appearances_by_track.values()),
        "tracks_with_step_pairs": tracks_with_step_pairs,
        "appearance_pairs": appearance_pairs,
        "step_pairs": step_pairs,
        "pairs_excluded_long_gap": pairs_excluded_long_gap,
        "pairs_excluded_nonpositive_dt":
            pairs_excluded_nonpositive_dt,
        "frozen_step_pairs": frozen_step_pairs,
        "frozen_share_of_step_pairs_pct": share_pct(
            frozen_step_pairs, step_pairs),
        "exact_zero_step_pairs": exact_zero_step_pairs,
        "exact_zero_share_of_step_pairs_pct": share_pct(
            exact_zero_step_pairs, step_pairs),
        "exact_zero_share_of_frozen_pct": share_pct(
            exact_zero_step_pairs, frozen_step_pairs),
        "frozen_time_s": (
            rounded(frozen_time, 2) if step_pairs else None),
        "step_time_s": (
            rounded(step_time, 2) if step_pairs else None),
        "frozen_time_share_pct": (
            rounded(100 * frozen_time / step_time)
            if step_time else None),
        "frozen_runs": frozen_runs,
        "median_run_duration_s": rounded(
            median(run_durations), 2),
        "mean_run_duration_s": (
            rounded(sum(run_durations) / frozen_runs, 2)
            if frozen_runs else None),
        "max_run_duration_s": (
            rounded(max(run_durations), 2)
            if frozen_runs else None),
        "max_run_steps": (
            max(run_steps) if frozen_runs else None),
        "long_runs": long_runs,
        "long_run_share_of_runs_pct": share_pct(
            long_runs, frozen_runs),
        "tracks_with_frozen_step": tracks_with_frozen_step,
        "tracks_with_frozen_share_pct": share_pct(
            tracks_with_frozen_step, tracks_with_step_pairs),
        "tracks_with_long_run": tracks_with_long_run,
        "tracks_with_long_run_share_pct": share_pct(
            tracks_with_long_run, tracks_with_step_pairs),
        "max_frozen_steps_per_track":
            max_frozen_steps_per_track,
        "small_sample": step_pairs < 30,
        "note": ("Frozen position audit over usable stored "
                 "frames in stored order: consecutive "
                 "appearances of the same track no more "
                 "than 1 second apart, exactly 1 second "
                 "counted, a step frozen at most 0.01 "
                 "metres with exactly 0.01 counted as "
                 "frozen, exact zero steps counted on "
                 "their own, a frozen run long at 2 "
                 "seconds or more, with pairs over a "
                 "longer gap or with a nonpositive time "
                 "step counted, given no step, and "
                 "breaking any run. A frozen step does "
                 "not prove a stale detection: a "
                 "goalkeeper set for a shot, a player "
                 "in a wall, or anyone standing still "
                 "at a stoppage can honestly stay "
                 "within a centimetre of mapped centre "
                 "for seconds. A brief frozen step or "
                 "two is ordinary centimetre rounding, "
                 "while one track frozen for many "
                 "seconds while play moves points at a "
                 "stale or coasted detection, a "
                 "smoothing window holding an old spot, "
                 "or a position clamped at a pitch "
                 "boundary, and no frozen step does not "
                 "prove every position is fresh, "
                 "because mapping noise can jitter a "
                 "coasted position by more than a "
                 "centimetre each sample. Stored frames "
                 "are after stitching, cleaning, and "
                 "smoothing, so this audits the "
                 "positions the stats used, not raw "
                 "detections. The audit deletes and "
                 "repairs nothing: other stats still "
                 "use stored positions as stored, "
                 "including frozen ones. Under 30 step "
                 "pairs is flagged small sample."),
    }


def direction_reversal_audit(frames, reversal_angle_deg=150.0,
                             min_step_m=0.5,
                             max_pair_gap_s=1.0):
    """Audit stored tracks that sharply reverse direction (v52).

    The player motion audit (v49) flags steps that are too
    fast and the frozen position audit (v51) flags steps
    that barely move, but nothing reported the heading
    between one step and the next. A track that runs one
    way and then, one sample later, runs almost exactly
    back the way it came is a classic sign of an identity
    swap at a crossing, a detection bouncing between two
    nearby players, or mapping jitter, and every distance
    and speed stat then credits that zigzag as real
    running. This audit works over usable stored frames
    in stored order: a usable frame is a dict whose
    players value is a list or tuple and whose t value is
    a usable number, the same frame rule as the frozen
    position audit. A frame that is not a dict, whose
    players value is missing or not a list or tuple, or
    whose t value is unusable is excluded and counted by
    cause, never read as an empty pitch or a zero time.
    A player entry counts when it is a dict with a usable
    track id (an integer that is not a bool, or a non
    empty string) and a usable position (at least two
    finite numbers). Entries failing that rule are
    excluded and counted by cause, an entry with an
    unknown team label still counts, and a duplicate
    track id in one frame adds an entry but not an
    appearance, with duplicate entries and frames
    carrying one reported separately.

    For each track, consecutive appearances in stored
    order form a step pair when the time step is positive
    and at most 1 second, exactly 1 second counts. Pairs
    over a longer gap or with a nonpositive time step are
    counted and given no step. Two consecutive step pairs
    of one track form a turn candidate. A turn is
    eligible only when both steps are valid pairs and
    both step lengths are at least 0.5 metres, exactly
    0.5 counts, because the heading of a shorter step is
    mostly mapping noise. Turn candidates with a valid
    pair on both sides but a short step, and candidates
    touching an excluded pair, are counted separately
    and given no angle. The heading change of an
    eligible turn is the angle between the two step
    vectors, from 0 degrees for running straight on to
    180 degrees for running exactly back, and a turn is
    a reversal when that angle is strictly above 150
    degrees, exactly 150 does not count. A reversal run
    is a maximal run of consecutive reversal turns for
    one track, its duration is the last appearance time
    of the run minus the first, and a run is a zigzag
    run when it holds at least 3 reversal turns. It
    reports eligible turns and the excluded turn
    candidates by cause, reversal turns and their share
    of eligible turns, median, mean, and largest heading
    change over eligible turns, run count with median,
    mean, and longest run duration, the most turns in
    one run, zigzag runs and their share of runs, tracks
    with a reversal or a zigzag run, and the most
    reversals on one track. The run length is the
    diagnostic: one reversal can be a real cut back,
    while one track reversing sample after sample is
    the spot to check in the replay.

    Limits, stated plainly. A reversal does not prove
    an identity swap. A real sharp turn, a cut back
    inside a defender, a player checking back to the
    ball, or a goalkeeper resetting can honestly reverse
    heading between samples, and at a slow sample rate a
    curved run can look like a reversal because the
    stored points only show where the player was at each
    sample, not the path between them. The 0.5 metre
    step floor cuts both ways: it keeps centimetre
    jitter out, but a swap between two close players can
    hide in short steps and leave no eligible turn. The
    reverse does not hold either: no reversal does not
    prove identities are right, because a swap onto a
    player running the same way changes no heading.
    Stored frames are after stitching, cleaning, and
    smoothing, so this audits the positions the stats
    used, not raw detections, and a zigzag the cleaning
    already removed leaves no trace here. The audit
    deletes and repairs nothing: every other stat still
    uses the stored positions exactly as stored,
    including reversing ones, so a long zigzag run means
    distance and speed numbers for that track deserve a
    look, not automatic distrust of the whole clip. With
    no eligible turn the reversal share and heading
    change stats are unavailable, not zero, and with
    eligible turns but no reversal run the run duration
    stats and zigzag share stay unavailable rather than
    zero. Fewer than 30 eligible turns is flagged small
    sample, and consecutive turns share a step, so they
    are not independent observations. Bad input never
    raises: anything that is not a list or tuple of
    frames is treated as no frames, and unusable
    threshold, step floor, or gap values fall back to
    their defaults. Synthetic tests only so far; no real
    footage result is claimed for v52.
    """
    def usable_number(value):
        return (isinstance(value, (int, float))
                and not isinstance(value, bool)
                and math.isfinite(value))

    def usable_point(value):
        return (isinstance(value, (list, tuple))
                and len(value) >= 2
                and usable_number(value[0])
                and usable_number(value[1]))

    def usable_track_id(value):
        if isinstance(value, bool):
            return False
        if isinstance(value, int):
            return True
        return isinstance(value, str) and bool(value.strip())

    if not (usable_number(reversal_angle_deg)
            and 0 <= reversal_angle_deg < 180):
        reversal_angle_deg = 150.0
    reversal_angle_deg = float(reversal_angle_deg)
    if not (usable_number(min_step_m) and min_step_m > 0):
        min_step_m = 0.5
    min_step_m = float(min_step_m)
    if not (usable_number(max_pair_gap_s)
            and max_pair_gap_s > 0):
        max_pair_gap_s = 1.0
    max_pair_gap_s = float(max_pair_gap_s)

    frame_list = (frames if isinstance(frames, (list, tuple))
                  else [])
    usable_frames = 0
    unusable_frames_excluded = 0
    frames_bad_players = 0
    frames_bad_time = 0
    player_entries = 0
    invalid_track_entries = 0
    invalid_position_entries = 0
    unknown_team_entries = 0
    duplicate_track_entries = 0
    frames_with_duplicate_track = 0
    appearances_by_track = {}

    for frame in frame_list:
        if not isinstance(frame, dict):
            unusable_frames_excluded += 1
            continue
        players = frame.get("players")
        if not isinstance(players, (list, tuple)):
            unusable_frames_excluded += 1
            frames_bad_players += 1
            continue
        if not usable_number(frame.get("t")):
            unusable_frames_excluded += 1
            frames_bad_time += 1
            continue
        usable_frames += 1
        seen_in_frame = set()
        frame_has_duplicate = False
        for entry in players:
            if (not isinstance(entry, dict)
                    or not usable_track_id(entry.get("track"))):
                invalid_track_entries += 1
                continue
            if not usable_point(entry.get("pos")):
                invalid_position_entries += 1
                continue
            player_entries += 1
            if entry.get("team") not in (0, 1):
                unknown_team_entries += 1
            track_id = entry["track"]
            if track_id in seen_in_frame:
                duplicate_track_entries += 1
                frame_has_duplicate = True
                continue
            seen_in_frame.add(track_id)
            appearances_by_track.setdefault(
                track_id, []).append(
                    (float(frame["t"]),
                     float(entry["pos"][0]),
                     float(entry["pos"][1])))
        if frame_has_duplicate:
            frames_with_duplicate_track += 1

    appearance_pairs = 0
    step_pairs = 0
    pairs_excluded_long_gap = 0
    pairs_excluded_nonpositive_dt = 0
    turn_candidates = 0
    eligible_turns = 0
    turns_excluded_short_step = 0
    turns_excluded_invalid_step = 0
    reversal_turns = 0
    heading_changes = []
    run_durations = []
    run_turns = []
    tracks_with_step_pairs = 0
    tracks_with_eligible_turns = 0
    tracks_with_reversal = 0
    tracks_with_zigzag_run = 0
    max_reversals_per_track = None
    for appearances in appearances_by_track.values():
        # One step record per consecutive appearance pair:
        # (valid, dx, dy, length). Invalid pairs keep a
        # placeholder so turn candidates touching them
        # are counted, not silently skipped.
        steps = []
        for (t0, x0, y0), (t1, x1, y1) in zip(
                appearances, appearances[1:]):
            appearance_pairs += 1
            dt = t1 - t0
            if dt <= 0:
                pairs_excluded_nonpositive_dt += 1
                steps.append(None)
                continue
            if dt > max_pair_gap_s:
                pairs_excluded_long_gap += 1
                steps.append(None)
                continue
            step_pairs += 1
            steps.append((x1 - x0, y1 - y0,
                          math.hypot(x1 - x0, y1 - y0)))
        if any(step is not None for step in steps):
            tracks_with_step_pairs += 1
        track_eligible_turns = 0
        track_reversals = 0
        track_has_zigzag_run = False
        current_run_turns = 0
        current_run_start_t = None
        current_run_end_t = None

        def close_run():
            nonlocal current_run_turns, track_has_zigzag_run
            if current_run_turns:
                run_durations.append(
                    current_run_end_t - current_run_start_t)
                run_turns.append(current_run_turns)
                if current_run_turns >= 3:
                    track_has_zigzag_run = True
            current_run_turns = 0

        for index in range(len(steps) - 1):
            turn_candidates += 1
            first, second = steps[index], steps[index + 1]
            if first is None or second is None:
                turns_excluded_invalid_step += 1
                close_run()
                continue
            if (first[2] < min_step_m - 1e-9
                    or second[2] < min_step_m - 1e-9):
                turns_excluded_short_step += 1
                close_run()
                continue
            eligible_turns += 1
            track_eligible_turns += 1
            cosine = ((first[0] * second[0]
                       + first[1] * second[1])
                      / (first[2] * second[2]))
            cosine = max(-1.0, min(1.0, cosine))
            angle = math.degrees(math.acos(cosine))
            heading_changes.append(angle)
            if angle > reversal_angle_deg + 1e-9:
                reversal_turns += 1
                track_reversals += 1
                if not current_run_turns:
                    current_run_start_t = appearances[index][0]
                current_run_turns += 1
                current_run_end_t = appearances[index + 2][0]
            else:
                close_run()
        close_run()
        if track_eligible_turns:
            tracks_with_eligible_turns += 1
            if track_reversals:
                tracks_with_reversal += 1
            if track_has_zigzag_run:
                tracks_with_zigzag_run += 1
            if (max_reversals_per_track is None
                    or track_reversals
                    > max_reversals_per_track):
                max_reversals_per_track = track_reversals

    def median(values):
        if not values:
            return None
        ordered = sorted(values)
        middle = len(ordered) // 2
        if len(ordered) % 2:
            return ordered[middle]
        return (ordered[middle - 1] + ordered[middle]) / 2

    def rounded(value, places=1):
        if value is None:
            return None
        result = round(value, places)
        return 0.0 if result == 0 else result

    def share_pct(count, total):
        if not total:
            return None
        return rounded(100 * count / total)

    reversal_runs = len(run_durations)
    zigzag_runs = sum(1 for turns in run_turns if turns >= 3)
    return {
        "reversal_angle_deg": reversal_angle_deg,
        "min_step_m": min_step_m,
        "max_pair_gap_s": max_pair_gap_s,
        "frames_total": len(frame_list),
        "usable_frames": usable_frames,
        "unusable_frames_excluded": unusable_frames_excluded,
        "frames_bad_players": frames_bad_players,
        "frames_bad_time": frames_bad_time,
        "player_entries": player_entries,
        "invalid_track_entries": invalid_track_entries,
        "invalid_position_entries": invalid_position_entries,
        "unknown_team_entries": unknown_team_entries,
        "duplicate_track_entries": duplicate_track_entries,
        "frames_with_duplicate_track":
            frames_with_duplicate_track,
        "distinct_tracks": len(appearances_by_track),
        "appearances": sum(
            len(values)
            for values in appearances_by_track.values()),
        "tracks_with_step_pairs": tracks_with_step_pairs,
        "appearance_pairs": appearance_pairs,
        "step_pairs": step_pairs,
        "pairs_excluded_long_gap": pairs_excluded_long_gap,
        "pairs_excluded_nonpositive_dt":
            pairs_excluded_nonpositive_dt,
        "turn_candidates": turn_candidates,
        "eligible_turns": eligible_turns,
        "turns_excluded_short_step": turns_excluded_short_step,
        "turns_excluded_invalid_step":
            turns_excluded_invalid_step,
        "reversal_turns": reversal_turns,
        "reversal_share_of_eligible_pct": share_pct(
            reversal_turns, eligible_turns),
        "median_heading_change_deg": rounded(
            median(heading_changes)),
        "mean_heading_change_deg": (
            rounded(sum(heading_changes) / eligible_turns)
            if eligible_turns else None),
        "max_heading_change_deg": (
            rounded(max(heading_changes))
            if eligible_turns else None),
        "reversal_runs": reversal_runs,
        "median_run_duration_s": rounded(
            median(run_durations), 2),
        "mean_run_duration_s": (
            rounded(sum(run_durations) / reversal_runs, 2)
            if reversal_runs else None),
        "max_run_duration_s": (
            rounded(max(run_durations), 2)
            if reversal_runs else None),
        "max_run_turns": (
            max(run_turns) if reversal_runs else None),
        "zigzag_runs": zigzag_runs,
        "zigzag_share_of_runs_pct": share_pct(
            zigzag_runs, reversal_runs),
        "tracks_with_eligible_turns":
            tracks_with_eligible_turns,
        "tracks_with_reversal": tracks_with_reversal,
        "tracks_with_reversal_share_pct": share_pct(
            tracks_with_reversal, tracks_with_eligible_turns),
        "tracks_with_zigzag_run": tracks_with_zigzag_run,
        "tracks_with_zigzag_share_pct": share_pct(
            tracks_with_zigzag_run,
            tracks_with_eligible_turns),
        "max_reversals_per_track": max_reversals_per_track,
        "small_sample": eligible_turns < 30,
        "note": ("Direction reversal audit over usable "
                 "stored frames in stored order: "
                 "consecutive appearances of the same "
                 "track no more than 1 second apart, "
                 "exactly 1 second counted, a turn "
                 "eligible only when both steps are at "
                 "least 0.5 metres with exactly 0.5 "
                 "counted, a reversal when the heading "
                 "change between the two step vectors "
                 "is strictly above 150 degrees with "
                 "exactly 150 not counted, a zigzag "
                 "run at 3 or more consecutive "
                 "reversal turns, with turn candidates "
                 "touching a short step, a longer gap, "
                 "or a nonpositive time step counted, "
                 "given no angle, and breaking any "
                 "run. A reversal does not prove an "
                 "identity swap: a real sharp turn, a "
                 "cut back inside a defender, or a "
                 "player checking back to the ball can "
                 "honestly reverse heading between "
                 "samples, and at a slow sample rate a "
                 "curved run can look like a reversal. "
                 "One reversal can be a real cut back, "
                 "while one track reversing sample "
                 "after sample points at an identity "
                 "swap at a crossing, a detection "
                 "bouncing between two nearby players, "
                 "or mapping jitter, and no reversal "
                 "does not prove identities are right, "
                 "because a swap onto a player running "
                 "the same way changes no heading and "
                 "a swap between close players can "
                 "hide in short steps. Stored frames "
                 "are after stitching, cleaning, and "
                 "smoothing, so this audits the "
                 "positions the stats used, not raw "
                 "detections. The audit deletes and "
                 "repairs nothing: other stats still "
                 "use stored positions as stored, "
                 "including reversing ones. Under 30 "
                 "eligible turns is flagged small "
                 "sample."),
    }


def player_acceleration_audit(frames, accel_flag_mps2=8.0,
                              max_pair_gap_s=1.0):
    """Audit implied player acceleration between steps (v53).

    The player motion audit (v49) flags steps that are too
    fast, the frozen position audit (v51) flags steps that
    barely move, and the direction reversal audit (v52)
    flags heading flips, but none of them reports how
    abruptly a track velocity changes. A track can stay
    under the 11 m/s speed gate and never reverse heading
    yet jump from standing to near sprint, or stop dead,
    between two samples, which no player does and which
    distance and top speed stats still credit as real.
    This audit works over usable stored frames in stored
    order: a usable frame is a dict whose players value is
    a list or tuple and whose t value is a usable number,
    the same frame rule as the direction reversal audit.
    A frame that is not a dict, whose players value is
    missing or not a list or tuple, or whose t value is
    unusable is excluded and counted by cause, never read
    as an empty pitch or a zero time. A player entry
    counts when it is a dict with a usable track id (an
    integer that is not a bool, or a non empty string)
    and a usable position (at least two finite numbers).
    Entries failing that rule are excluded and counted by
    cause, an entry with an unknown team label still
    counts, and a duplicate track id in one frame adds an
    entry but not an appearance, with duplicate entries
    and frames carrying one reported separately.

    For each track, consecutive appearances in stored
    order form a step when the time step is positive and
    at most 1 second, exactly 1 second counts, and the
    step velocity is the displacement divided by the time
    step. Pairs over a longer gap or with a nonpositive
    time step are counted and given no velocity. Two
    consecutive steps of one track form an acceleration
    candidate, eligible only when both steps are valid.
    The implied acceleration is the magnitude of the
    velocity change divided by the time between the two
    step midpoints, which is half the sum of the two time
    steps, so uneven sampling is handled by the same
    formula. A candidate is flagged when the implied
    acceleration is strictly above 8 metres per second
    squared, exactly 8 does not count. A flagged run is a
    maximal run of consecutive flagged candidates for one
    track, its duration is the last appearance time of
    the run minus the first, and a run is a burst run
    when it holds at least 3 flagged candidates. It
    reports eligible candidates and candidates touching
    an excluded step, flagged candidates and their share
    of eligible candidates, median, mean, and largest
    implied acceleration and velocity change, run count
    with median, mean, and longest run duration, the most
    flagged candidates in one run, burst runs and their
    share of runs, tracks with a flag or a burst run, and
    the most flags on one track. The run length is the
    diagnostic: one flag can be a real explosive first
    step or a hard stop, while one track flagging sample
    after sample is the spot to check in the replay.

    Limits, stated plainly. A flag does not prove a wrong
    detection or an identity swap. A real explosive first
    step, a hard deceleration into a tackle or a turn, a
    jump and landing, or a goalkeeper diving can honestly
    change velocity fast, and this is an average over the
    time between step midpoints, not a peak acceleration,
    so it can miss a brief real burst inside one step.
    Short time steps cut the other way: the same mapping
    noise divided by a shorter midpoint gap gives a
    larger implied acceleration, so clips sampled faster
    flag more for the same position noise and flag shares
    are not comparable across sample rates. The reverse
    does not hold either: no flag does not prove positions
    or identities are right, because a swap onto a player
    moving at a similar velocity changes little. Stored
    frames are after stitching, cleaning, and smoothing,
    so this audits the positions the stats used, not raw
    detections, and smoothing can both hide a real burst
    and spread one bad position over neighbouring steps.
    The audit deletes and repairs nothing: every other
    stat still uses the stored positions exactly as
    stored, including flagged ones, so a long burst run
    means distance and speed numbers for that track
    deserve a look, not automatic distrust of the whole
    clip. With no eligible candidate the flagged share
    and acceleration stats are unavailable, not zero, and
    with eligible candidates but no flagged run the run
    duration stats and burst share stay unavailable
    rather than zero. Fewer than 30 eligible candidates
    is flagged small sample, and consecutive candidates
    share a step, so they are not independent
    observations. Bad input never raises: anything that
    is not a list or tuple of frames is treated as no
    frames, and unusable threshold or gap values fall
    back to their defaults. Synthetic tests only so far;
    no real footage result is claimed for v53.
    """
    def usable_number(value):
        return (isinstance(value, (int, float))
                and not isinstance(value, bool)
                and math.isfinite(value))

    def usable_point(value):
        return (isinstance(value, (list, tuple))
                and len(value) >= 2
                and usable_number(value[0])
                and usable_number(value[1]))

    def usable_track_id(value):
        if isinstance(value, bool):
            return False
        if isinstance(value, int):
            return True
        return isinstance(value, str) and bool(value.strip())

    if not (usable_number(accel_flag_mps2)
            and accel_flag_mps2 > 0):
        accel_flag_mps2 = 8.0
    accel_flag_mps2 = float(accel_flag_mps2)
    if not (usable_number(max_pair_gap_s)
            and max_pair_gap_s > 0):
        max_pair_gap_s = 1.0
    max_pair_gap_s = float(max_pair_gap_s)

    frame_list = (frames if isinstance(frames, (list, tuple))
                  else [])
    usable_frames = 0
    unusable_frames_excluded = 0
    frames_bad_players = 0
    frames_bad_time = 0
    player_entries = 0
    invalid_track_entries = 0
    invalid_position_entries = 0
    unknown_team_entries = 0
    duplicate_track_entries = 0
    frames_with_duplicate_track = 0
    appearances_by_track = {}

    for frame in frame_list:
        if not isinstance(frame, dict):
            unusable_frames_excluded += 1
            continue
        players = frame.get("players")
        if not isinstance(players, (list, tuple)):
            unusable_frames_excluded += 1
            frames_bad_players += 1
            continue
        if not usable_number(frame.get("t")):
            unusable_frames_excluded += 1
            frames_bad_time += 1
            continue
        usable_frames += 1
        seen_in_frame = set()
        frame_has_duplicate = False
        for entry in players:
            if (not isinstance(entry, dict)
                    or not usable_track_id(entry.get("track"))):
                invalid_track_entries += 1
                continue
            if not usable_point(entry.get("pos")):
                invalid_position_entries += 1
                continue
            player_entries += 1
            if entry.get("team") not in (0, 1):
                unknown_team_entries += 1
            track_id = entry["track"]
            if track_id in seen_in_frame:
                duplicate_track_entries += 1
                frame_has_duplicate = True
                continue
            seen_in_frame.add(track_id)
            appearances_by_track.setdefault(
                track_id, []).append(
                    (float(frame["t"]),
                     float(entry["pos"][0]),
                     float(entry["pos"][1])))
        if frame_has_duplicate:
            frames_with_duplicate_track += 1

    appearance_pairs = 0
    step_pairs = 0
    pairs_excluded_long_gap = 0
    pairs_excluded_nonpositive_dt = 0
    accel_candidates = 0
    eligible_candidates = 0
    candidates_excluded_invalid_step = 0
    flagged_candidates = 0
    accelerations = []
    velocity_changes = []
    run_durations = []
    run_candidates = []
    tracks_with_step_pairs = 0
    tracks_with_eligible_candidates = 0
    tracks_with_flag = 0
    tracks_with_burst_run = 0
    max_flags_per_track = None
    for appearances in appearances_by_track.values():
        # One step record per consecutive appearance pair:
        # (dt, vx, vy). Invalid pairs keep a placeholder
        # so candidates touching them are counted, not
        # silently skipped.
        steps = []
        for (t0, x0, y0), (t1, x1, y1) in zip(
                appearances, appearances[1:]):
            appearance_pairs += 1
            dt = t1 - t0
            if dt <= 0:
                pairs_excluded_nonpositive_dt += 1
                steps.append(None)
                continue
            if dt > max_pair_gap_s:
                pairs_excluded_long_gap += 1
                steps.append(None)
                continue
            step_pairs += 1
            steps.append((dt, (x1 - x0) / dt, (y1 - y0) / dt))
        if any(step is not None for step in steps):
            tracks_with_step_pairs += 1
        track_eligible = 0
        track_flags = 0
        track_has_burst_run = False
        current_run = 0
        current_run_start_t = None
        current_run_end_t = None

        def close_run():
            nonlocal current_run, track_has_burst_run
            if current_run:
                run_durations.append(
                    current_run_end_t - current_run_start_t)
                run_candidates.append(current_run)
                if current_run >= 3:
                    track_has_burst_run = True
            current_run = 0

        for index in range(len(steps) - 1):
            accel_candidates += 1
            first, second = steps[index], steps[index + 1]
            if first is None or second is None:
                candidates_excluded_invalid_step += 1
                close_run()
                continue
            eligible_candidates += 1
            track_eligible += 1
            dv = math.hypot(second[1] - first[1],
                            second[2] - first[2])
            midpoint_gap = (first[0] + second[0]) / 2
            accel = dv / midpoint_gap
            velocity_changes.append(dv)
            accelerations.append(accel)
            if accel > accel_flag_mps2 + 1e-9:
                flagged_candidates += 1
                track_flags += 1
                if not current_run:
                    current_run_start_t = appearances[index][0]
                current_run += 1
                current_run_end_t = appearances[index + 2][0]
            else:
                close_run()
        close_run()
        if track_eligible:
            tracks_with_eligible_candidates += 1
            if track_flags:
                tracks_with_flag += 1
            if track_has_burst_run:
                tracks_with_burst_run += 1
            if (max_flags_per_track is None
                    or track_flags > max_flags_per_track):
                max_flags_per_track = track_flags

    def median(values):
        if not values:
            return None
        ordered = sorted(values)
        middle = len(ordered) // 2
        if len(ordered) % 2:
            return ordered[middle]
        return (ordered[middle - 1] + ordered[middle]) / 2

    def rounded(value, places=1):
        if value is None:
            return None
        result = round(value, places)
        return 0.0 if result == 0 else result

    def share_pct(count, total):
        if not total:
            return None
        return rounded(100 * count / total)

    flagged_runs = len(run_durations)
    burst_runs = sum(
        1 for count in run_candidates if count >= 3)
    return {
        "accel_flag_mps2": accel_flag_mps2,
        "max_pair_gap_s": max_pair_gap_s,
        "frames_total": len(frame_list),
        "usable_frames": usable_frames,
        "unusable_frames_excluded": unusable_frames_excluded,
        "frames_bad_players": frames_bad_players,
        "frames_bad_time": frames_bad_time,
        "player_entries": player_entries,
        "invalid_track_entries": invalid_track_entries,
        "invalid_position_entries": invalid_position_entries,
        "unknown_team_entries": unknown_team_entries,
        "duplicate_track_entries": duplicate_track_entries,
        "frames_with_duplicate_track":
            frames_with_duplicate_track,
        "distinct_tracks": len(appearances_by_track),
        "appearances": sum(
            len(values)
            for values in appearances_by_track.values()),
        "tracks_with_step_pairs": tracks_with_step_pairs,
        "appearance_pairs": appearance_pairs,
        "step_pairs": step_pairs,
        "pairs_excluded_long_gap": pairs_excluded_long_gap,
        "pairs_excluded_nonpositive_dt":
            pairs_excluded_nonpositive_dt,
        "accel_candidates": accel_candidates,
        "eligible_candidates": eligible_candidates,
        "candidates_excluded_invalid_step":
            candidates_excluded_invalid_step,
        "flagged_candidates": flagged_candidates,
        "flagged_share_of_eligible_pct": share_pct(
            flagged_candidates, eligible_candidates),
        "median_accel_mps2": rounded(median(accelerations)),
        "mean_accel_mps2": (
            rounded(sum(accelerations) / eligible_candidates)
            if eligible_candidates else None),
        "max_accel_mps2": (
            rounded(max(accelerations))
            if eligible_candidates else None),
        "median_velocity_change_mps": rounded(
            median(velocity_changes)),
        "mean_velocity_change_mps": (
            rounded(sum(velocity_changes)
                    / eligible_candidates)
            if eligible_candidates else None),
        "max_velocity_change_mps": (
            rounded(max(velocity_changes))
            if eligible_candidates else None),
        "flagged_runs": flagged_runs,
        "median_run_duration_s": rounded(
            median(run_durations), 2),
        "mean_run_duration_s": (
            rounded(sum(run_durations) / flagged_runs, 2)
            if flagged_runs else None),
        "max_run_duration_s": (
            rounded(max(run_durations), 2)
            if flagged_runs else None),
        "max_run_candidates": (
            max(run_candidates) if flagged_runs else None),
        "burst_runs": burst_runs,
        "burst_share_of_runs_pct": share_pct(
            burst_runs, flagged_runs),
        "tracks_with_eligible_candidates":
            tracks_with_eligible_candidates,
        "tracks_with_flag": tracks_with_flag,
        "tracks_with_flag_share_pct": share_pct(
            tracks_with_flag, tracks_with_eligible_candidates),
        "tracks_with_burst_run": tracks_with_burst_run,
        "tracks_with_burst_share_pct": share_pct(
            tracks_with_burst_run,
            tracks_with_eligible_candidates),
        "max_flags_per_track": max_flags_per_track,
        "small_sample": eligible_candidates < 30,
        "note": ("Player acceleration audit over usable "
                 "stored frames in stored order: "
                 "consecutive appearances of the same "
                 "track no more than 1 second apart, "
                 "exactly 1 second counted, step "
                 "velocity is displacement over time "
                 "step, implied acceleration is the "
                 "velocity change magnitude over the "
                 "time between step midpoints, flagged "
                 "strictly above 8 metres per second "
                 "squared with exactly 8 not counted, "
                 "a burst run at 3 or more consecutive "
                 "flagged candidates, with candidates "
                 "touching a longer gap or nonpositive "
                 "time step counted, given no "
                 "acceleration, and breaking any run. "
                 "A flag does not prove a wrong "
                 "detection or an identity swap: a "
                 "real explosive first step, a hard "
                 "deceleration into a tackle or a "
                 "turn, or a goalkeeper diving can "
                 "honestly change velocity fast, and "
                 "this average over step midpoints is "
                 "not a peak acceleration. Shorter "
                 "time steps turn the same mapping "
                 "noise into larger implied "
                 "acceleration, so flag shares are not "
                 "comparable across sample rates. One "
                 "flag can be a real burst, while one "
                 "track flagging sample after sample "
                 "points at an identity swap, a "
                 "detection bouncing between nearby "
                 "players, or mapping jitter, and no "
                 "flag does not prove positions or "
                 "identities are right. Stored frames "
                 "are after stitching, cleaning, and "
                 "smoothing, so this audits the "
                 "positions the stats used, not raw "
                 "detections. The audit deletes and "
                 "repairs nothing: other stats still "
                 "use stored positions as stored, "
                 "including flagged ones. Under 30 "
                 "eligible candidates is flagged "
                 "small sample."),
    }


def team_count_balance_audit(frames, max_team_players=11,
                             imbalance_gap_players=4):
    """Audit visible player counts split by team (v54).

    The detection count stability audit (v47) reports how
    many distinct tracks are stored per frame in total,
    but no audit splits that count by team, and the total
    can look right while the split is impossible: 12
    stored tracks labelled team 0 beside 10 labelled
    team 1 is still 22 in total, yet one side cannot
    field 12 players in an 11 a side match, so at least
    one stored track is a duplicate, a fragment of a
    player already counted, a non player such as the
    referee, or a player given the wrong team label, and
    every team stat for that frame credits the extra
    track to that team. This audit works over usable
    stored frames in stored order: a usable frame is a
    dict whose players value is a list or tuple and
    whose t value is a usable number, the same frame
    rule as the player acceleration audit. A frame that
    is not a dict, whose players value is missing or not
    a list or tuple, or whose t value is unusable is
    excluded and counted by cause, never read as an
    empty pitch or a zero time, and it breaks any
    overfull run because continuity across it is
    unknown. A player entry counts when it is a dict
    with a usable track id (an integer that is not a
    bool, or a non empty string) and a usable position
    (at least two finite numbers). Entries failing that
    rule are excluded and counted by cause, and a
    duplicate track id in one frame adds an entry but
    not an appearance, with duplicate entries and frames
    carrying one reported separately. An appearance has
    a known team only when its team value is the integer
    0 or the integer 1, so a bool, a string, or any
    other value is an unknown team appearance, counted
    in the frame total but in neither team count.

    A usable frame is overfull for a team when that
    team count is strictly above 11, so exactly 11 is a
    full team and not overfull, and overfull overall
    when either team is overfull. Excess appearances
    sum how far each team count sits above 11, so a
    13 beside 12 frame carries 3 excess appearances.
    An overfull run is a maximal run of consecutive
    usable frames that are overfull for either team,
    its duration is the last frame time of the run
    minus the first, and a run is a sustained run at 3
    or more overfull frames. A frame is imbalanced when
    the absolute difference between the two team counts
    is at least 4 players, exactly 4 counts. The audit
    reports appearances split by team and unknown label
    with their shares, distinct tracks overall and per
    team label, tracks carrying both team labels or an
    unknown label, median, mean, smallest, and largest
    count per team, median, mean, and largest absolute
    count difference and the mean signed difference
    (team 0 minus team 1), frames at exactly 11 per
    team and both teams full, overfull frames overall,
    per team, and both teams with shares, excess
    appearances and the largest single frame excess,
    imbalanced frames overall and by which team is
    ahead, frames with a team count of zero, overfull
    runs with median, mean, and longest run in frames
    and seconds, and sustained runs and their share of
    runs. The run length is the diagnostic: one
    overfull frame can be a brief duplicate detection,
    while one team overfull sample after sample points
    at a fragmented track, a non player tracked all
    clip, or a wrong team label on a real player.

    Limits, stated plainly. An overfull frame does not
    prove a duplicate detection. Team grouping forces
    every track, including goalkeepers and the referee,
    into one of two colour clusters, so a tracked
    referee alone makes one team show 12 beside 11 with
    nothing else wrong, and substitutes warming up, a
    coach, or another non player inside the pitch
    rectangle can do the same. The 11 player cap also
    assumes an 11 a side match: a smaller sided format
    needs a lower cap, which the max_team_players
    argument allows, and a sending off or an injury
    honestly lowers the real count below the cap. The
    reverse does not hold either: no overfull frame
    does not prove the split is right, because a
    missing player and a duplicate track can cancel
    out, a tracked referee can hide behind one
    undetected player, and two players with swapped
    team labels leave both counts unchanged. An
    imbalanced frame is weaker evidence still and is
    not an error flag: the camera crop, occlusion, and
    one team pushed into a corner legitimately show far
    more of one team than the other, so imbalance is
    context for how much of each team the team stats
    could see, not a fault. Stored frames are after
    stitching, merging, cleaning, and smoothing, short
    raw fragments are removed upstream, and the stored
    team label is one label per track from colour
    clustering stamped onto every frame, so this audits
    the counts and labels the stats used, not raw
    detections or per frame jersey reads, and a wrong
    cluster assignment moves a whole track to the wrong
    team in every frame it appears. The audit deletes
    and repairs nothing: every other stat still uses
    the stored frames exactly as stored, including
    overfull ones, so a long sustained run means team
    numbers for that stretch deserve a look, not
    automatic distrust of the whole clip. With no
    usable frame the count stats and shares are
    unavailable, not zero, and with usable frames but
    no overfull run the run stats and sustained share
    stay unavailable rather than zero. Fewer than 30
    usable frames is flagged small sample, and
    neighbouring frames are not independent
    observations because the same tracks persist across
    them. Bad input never raises: anything that is not
    a list or tuple of frames is treated as no frames,
    and unusable cap or gap values fall back to their
    defaults. Synthetic tests only so far; no real
    footage result is claimed for v54.
    """
    def usable_number(value):
        return (isinstance(value, (int, float))
                and not isinstance(value, bool)
                and math.isfinite(value))

    def usable_point(value):
        return (isinstance(value, (list, tuple))
                and len(value) >= 2
                and usable_number(value[0])
                and usable_number(value[1]))

    def usable_track_id(value):
        if isinstance(value, bool):
            return False
        if isinstance(value, int):
            return True
        return isinstance(value, str) and bool(value.strip())

    def usable_count_setting(value, default):
        if (usable_number(value) and value >= 1
                and float(value).is_integer()):
            return int(value)
        return default

    max_team_players = usable_count_setting(
        max_team_players, 11)
    imbalance_gap_players = usable_count_setting(
        imbalance_gap_players, 4)

    frame_list = (frames if isinstance(frames, (list, tuple))
                  else [])
    usable_frames = 0
    unusable_frames_excluded = 0
    frames_bad_players = 0
    frames_bad_time = 0
    player_entries = 0
    invalid_track_entries = 0
    invalid_position_entries = 0
    unknown_team_entries = 0
    duplicate_track_entries = 0
    frames_with_duplicate_track = 0
    appearances = 0
    appearances_team0 = 0
    appearances_team1 = 0
    appearances_unknown_team = 0
    labels_by_track = {}
    tracks_with_unknown_label = set()
    counts_team0 = []
    counts_team1 = []
    abs_differences = []
    signed_differences = []
    frames_at_max_team0 = 0
    frames_at_max_team1 = 0
    frames_both_at_max = 0
    frames_overfull = 0
    frames_overfull_team0 = 0
    frames_overfull_team1 = 0
    frames_both_overfull = 0
    excess_appearances = 0
    max_frame_excess = None
    frames_imbalanced = 0
    frames_team0_ahead_by_gap = 0
    frames_team1_ahead_by_gap = 0
    frames_team0_zero = 0
    frames_team1_zero = 0
    frames_no_appearances = 0
    run_frames = []
    run_durations = []
    current_run = 0
    current_run_start_t = None
    current_run_end_t = None

    def close_run():
        nonlocal current_run
        if current_run:
            run_frames.append(current_run)
            run_durations.append(
                current_run_end_t - current_run_start_t)
        current_run = 0

    for frame in frame_list:
        if not isinstance(frame, dict):
            unusable_frames_excluded += 1
            close_run()
            continue
        players = frame.get("players")
        if not isinstance(players, (list, tuple)):
            unusable_frames_excluded += 1
            frames_bad_players += 1
            close_run()
            continue
        if not usable_number(frame.get("t")):
            unusable_frames_excluded += 1
            frames_bad_time += 1
            close_run()
            continue
        usable_frames += 1
        seen_in_frame = set()
        frame_has_duplicate = False
        count_team0 = 0
        count_team1 = 0
        count_unknown = 0
        for entry in players:
            if (not isinstance(entry, dict)
                    or not usable_track_id(entry.get("track"))):
                invalid_track_entries += 1
                continue
            if not usable_point(entry.get("pos")):
                invalid_position_entries += 1
                continue
            player_entries += 1
            team = entry.get("team")
            known_team = (team if isinstance(team, int)
                          and not isinstance(team, bool)
                          and team in (0, 1) else None)
            if known_team is None:
                unknown_team_entries += 1
            track_id = entry["track"]
            if track_id in seen_in_frame:
                duplicate_track_entries += 1
                frame_has_duplicate = True
                continue
            seen_in_frame.add(track_id)
            appearances += 1
            labels_by_track.setdefault(track_id, set())
            if known_team == 0:
                count_team0 += 1
                appearances_team0 += 1
                labels_by_track[track_id].add(0)
            elif known_team == 1:
                count_team1 += 1
                appearances_team1 += 1
                labels_by_track[track_id].add(1)
            else:
                count_unknown += 1
                appearances_unknown_team += 1
                tracks_with_unknown_label.add(track_id)
        if frame_has_duplicate:
            frames_with_duplicate_track += 1
        counts_team0.append(count_team0)
        counts_team1.append(count_team1)
        abs_differences.append(abs(count_team0 - count_team1))
        signed_differences.append(count_team0 - count_team1)
        if count_team0 == max_team_players:
            frames_at_max_team0 += 1
        if count_team1 == max_team_players:
            frames_at_max_team1 += 1
        if (count_team0 == max_team_players
                and count_team1 == max_team_players):
            frames_both_at_max += 1
        overfull_team0 = count_team0 > max_team_players
        overfull_team1 = count_team1 > max_team_players
        if overfull_team0:
            frames_overfull_team0 += 1
        if overfull_team1:
            frames_overfull_team1 += 1
        if overfull_team0 and overfull_team1:
            frames_both_overfull += 1
        frame_excess = (max(0, count_team0 - max_team_players)
                        + max(0, count_team1 - max_team_players))
        excess_appearances += frame_excess
        if (max_frame_excess is None
                or frame_excess > max_frame_excess):
            max_frame_excess = frame_excess
        if count_team0 - count_team1 >= imbalance_gap_players:
            frames_imbalanced += 1
            frames_team0_ahead_by_gap += 1
        elif count_team1 - count_team0 >= imbalance_gap_players:
            frames_imbalanced += 1
            frames_team1_ahead_by_gap += 1
        if count_team0 == 0:
            frames_team0_zero += 1
        if count_team1 == 0:
            frames_team1_zero += 1
        if count_team0 + count_team1 + count_unknown == 0:
            frames_no_appearances += 1
        if overfull_team0 or overfull_team1:
            frames_overfull += 1
            if not current_run:
                current_run_start_t = float(frame["t"])
            current_run += 1
            current_run_end_t = float(frame["t"])
        else:
            close_run()
    close_run()

    def median(values):
        if not values:
            return None
        ordered = sorted(values)
        middle = len(ordered) // 2
        if len(ordered) % 2:
            return ordered[middle]
        return (ordered[middle - 1] + ordered[middle]) / 2

    def rounded(value, places=1):
        if value is None:
            return None
        result = round(value, places)
        return 0.0 if result == 0 else result

    def share_pct(count, total):
        if not total:
            return None
        return rounded(100 * count / total)

    def mean_of(values):
        if not values:
            return None
        return rounded(sum(values) / len(values))

    overfull_runs = len(run_frames)
    sustained_runs = sum(
        1 for count in run_frames if count >= 3)
    return {
        "max_team_players": max_team_players,
        "imbalance_gap_players": imbalance_gap_players,
        "frames_total": len(frame_list),
        "usable_frames": usable_frames,
        "unusable_frames_excluded": unusable_frames_excluded,
        "frames_bad_players": frames_bad_players,
        "frames_bad_time": frames_bad_time,
        "player_entries": player_entries,
        "invalid_track_entries": invalid_track_entries,
        "invalid_position_entries": invalid_position_entries,
        "unknown_team_entries": unknown_team_entries,
        "duplicate_track_entries": duplicate_track_entries,
        "frames_with_duplicate_track":
            frames_with_duplicate_track,
        "distinct_tracks": len(labels_by_track),
        "distinct_tracks_team0": sum(
            1 for labels in labels_by_track.values()
            if 0 in labels),
        "distinct_tracks_team1": sum(
            1 for labels in labels_by_track.values()
            if 1 in labels),
        "tracks_with_both_team_labels": sum(
            1 for labels in labels_by_track.values()
            if labels == {0, 1}),
        "tracks_with_unknown_label":
            len(tracks_with_unknown_label),
        "appearances": appearances,
        "appearances_team0": appearances_team0,
        "appearances_team1": appearances_team1,
        "appearances_unknown_team": appearances_unknown_team,
        "appearances_team0_share_pct": share_pct(
            appearances_team0, appearances),
        "appearances_team1_share_pct": share_pct(
            appearances_team1, appearances),
        "appearances_unknown_team_share_pct": share_pct(
            appearances_unknown_team, appearances),
        "median_count_team0": rounded(median(counts_team0)),
        "mean_count_team0": mean_of(counts_team0),
        "min_count_team0": (
            min(counts_team0) if counts_team0 else None),
        "max_count_team0": (
            max(counts_team0) if counts_team0 else None),
        "median_count_team1": rounded(median(counts_team1)),
        "mean_count_team1": mean_of(counts_team1),
        "min_count_team1": (
            min(counts_team1) if counts_team1 else None),
        "max_count_team1": (
            max(counts_team1) if counts_team1 else None),
        "median_abs_count_difference": rounded(
            median(abs_differences)),
        "mean_abs_count_difference": mean_of(abs_differences),
        "max_abs_count_difference": (
            max(abs_differences) if abs_differences else None),
        "mean_signed_count_difference": mean_of(
            signed_differences),
        "frames_at_max_team0": frames_at_max_team0,
        "frames_at_max_team1": frames_at_max_team1,
        "frames_both_at_max": frames_both_at_max,
        "frames_both_at_max_share_pct": share_pct(
            frames_both_at_max, usable_frames),
        "frames_overfull": frames_overfull,
        "frames_overfull_share_pct": share_pct(
            frames_overfull, usable_frames),
        "frames_overfull_team0": frames_overfull_team0,
        "frames_overfull_team1": frames_overfull_team1,
        "frames_both_overfull": frames_both_overfull,
        "excess_appearances": excess_appearances,
        "max_frame_excess": max_frame_excess,
        "frames_imbalanced": frames_imbalanced,
        "frames_imbalanced_share_pct": share_pct(
            frames_imbalanced, usable_frames),
        "frames_team0_ahead_by_gap":
            frames_team0_ahead_by_gap,
        "frames_team1_ahead_by_gap":
            frames_team1_ahead_by_gap,
        "frames_team0_zero": frames_team0_zero,
        "frames_team1_zero": frames_team1_zero,
        "frames_no_appearances": frames_no_appearances,
        "overfull_runs": overfull_runs,
        "median_run_frames": rounded(median(run_frames)),
        "mean_run_frames": mean_of(run_frames),
        "max_run_frames": (
            max(run_frames) if run_frames else None),
        "median_run_duration_s": rounded(
            median(run_durations), 2),
        "mean_run_duration_s": (
            rounded(sum(run_durations) / overfull_runs, 2)
            if overfull_runs else None),
        "max_run_duration_s": (
            rounded(max(run_durations), 2)
            if overfull_runs else None),
        "sustained_runs": sustained_runs,
        "sustained_share_of_runs_pct": share_pct(
            sustained_runs, overfull_runs),
        "small_sample": usable_frames < 30,
        "note": ("Team count balance audit over usable "
                 "stored frames in stored order: "
                 "appearances are distinct track ids "
                 "per frame split by stored team label, "
                 "a frame is overfull for a team "
                 "strictly above 11 stored tracks so "
                 "exactly 11 is a full team and not "
                 "overfull, excess appearances sum how "
                 "far each team count sits above 11, "
                 "an overfull run is consecutive usable "
                 "frames overfull for either team with "
                 "a sustained run at 3 or more frames, "
                 "and a frame is imbalanced when the "
                 "absolute team count difference is at "
                 "least 4 with exactly 4 counted. An "
                 "overfull frame does not prove a "
                 "duplicate detection: team grouping "
                 "forces every track, including the "
                 "referee, into one of two colour "
                 "clusters, so a tracked referee alone "
                 "makes one team show 12 beside 11, "
                 "and substitutes or other non players "
                 "inside the pitch rectangle can do "
                 "the same. The 11 player cap assumes "
                 "an 11 a side match and a sending off "
                 "honestly lowers the real count. No "
                 "overfull frame does not prove the "
                 "split is right, because a missing "
                 "player and a duplicate track can "
                 "cancel out and swapped team labels "
                 "leave both counts unchanged. An "
                 "imbalanced frame is not an error "
                 "flag: camera crop and occlusion "
                 "legitimately show far more of one "
                 "team, so imbalance is context for "
                 "what the team stats could see. "
                 "Stored frames are after stitching, "
                 "merging, cleaning, and smoothing and "
                 "the stored team label is one label "
                 "per track from colour clustering, so "
                 "this audits the counts and labels "
                 "the stats used, not raw detections "
                 "or per frame jersey reads. The audit "
                 "deletes and repairs nothing: other "
                 "stats still use stored frames as "
                 "stored, including overfull ones. "
                 "Under 30 usable frames is flagged "
                 "small sample."),
    }


def boundary_clamp_audit(frames, edge_tolerance_m=0.01,
                         near_band_m=1.0):
    """Audit player positions pinned on a pitch line (v55).

    The pitch bounds audit (v48) reports positions stored
    strictly outside the 105 m by 68 m rectangle and
    counts a position exactly on a line as inside, but
    nothing reported how many stored positions sit
    exactly on a line. That gap matters because the
    cleaning step clamps every smoothed player position
    into the pitch rectangle before storing it, so a
    calibration that maps a player past a touchline or
    goal line does not store an outside position for
    v48 to count. It stores the line itself, and the
    overshoot distance is lost. A pile up of positions
    exactly on one line, especially the same track
    pinned to the same line sample after sample, is
    the visible fingerprint that clamping may have
    hidden. This audit works over usable stored frames
    in stored order: a usable frame is a dict whose
    players value is a list or tuple and whose t value
    is a usable number, the same frame rule as the
    team count balance audit. A frame that is not a
    dict, whose players value is missing or not a list
    or tuple, or whose t value is unusable is excluded
    and counted by cause, never read as an empty pitch
    or a zero time, and it breaks any pinned run
    because continuity across it is unknown. A player
    entry counts when it is a dict with a usable track
    id (an integer that is not a bool, or a non empty
    string) and a usable position (at least two finite
    numbers). Entries failing that rule are excluded
    and counted by cause, and a duplicate track id in
    one frame adds an entry but not an appearance, so
    one track is never counted twice in one frame,
    with duplicate entries and frames carrying one
    reported separately. An appearance has a known
    team only when its team value is the integer 0 or
    the integer 1, so a bool, a string, or any other
    value is an unknown team appearance.

    An appearance is outside when x is below 0 or
    above 105 or y is below 0 or above 68, strictly
    past a line, the same outside rule as v48, and an
    outside appearance is never also on boundary. For
    an inside appearance the distance to the nearest
    line is the smallest of x, 105 minus x, y, and 68
    minus y. It is on boundary when that distance is
    at most 0.01 m, exactly 0.01 counts, which is the
    centimetre rounding cleaned positions are stored
    at, so a clamped position and a position rounded
    onto the line both land in this bucket. Each on
    boundary appearance is counted by side, low x,
    high x, low y, and high y, and a corner appearance
    within tolerance of two lines counts on both
    sides and once as a corner, so the side counts
    can sum to more than the on boundary total. An
    inside appearance that is not on boundary is in
    the near band when its nearest line distance is
    at most 1 m, exactly 1 counts, and interior when
    it is more than 1 m from every line. The band is
    the comparison that gives the pile up meaning:
    players who honestly play near a touchline should
    also populate the metre just inside it, while
    clamped overshoot lands on the line itself and
    adds nothing to the band, so the audit reports
    the on boundary to near band ratio beside both
    counts. A pinned run is a maximal run of
    consecutive usable frames where the same track is
    on boundary on the same side, its duration is the
    last frame time of the run minus the first, and a
    run is a sustained run at 3 or more frames. A
    corner track pinned in a corner carries one run
    per side. The audit reports on boundary, near
    band, interior, and outside appearances with
    shares, on boundary appearances by side, corner
    appearances, and by team label, frames carrying
    an on boundary appearance with median, mean, and
    largest on boundary count per usable frame,
    distinct tracks and tracks ever on boundary with
    the largest on boundary count on one track, and
    pinned runs with median, mean, and longest run in
    frames and seconds, sustained runs and their
    share of runs, and tracks with a sustained run.
    The ball is not audited here: the clamp in the
    cleaning step applies to player tracks, the ball
    position is not clamped there, and the pitch
    bounds audit already reports ball positions
    outside the rectangle on their own samples.

    Limits, stated plainly. An on boundary position
    does not prove clamping or calibration failed. A
    winger hugging the touchline, a full back taking
    a throw in, a corner taker at the flag, and a
    goalkeeper standing on the goal line can all
    honestly store on a line, and centimetre rounding
    puts a position a few millimetres inside the line
    onto the line itself. The near band comparison is
    context, not proof either: a team playing very
    wide populates the line and the band together,
    and a clip cropped to one touchline can show many
    honest line positions with little band. The run
    length is the stronger diagnostic, and even that
    is not proof, because a wide player can stay on
    the touchline for a whole phase of play. The
    reverse does not hold either: no on boundary pile
    up does not prove calibration is right, because a
    shifted or squeezed homography can keep every
    stored point inside the rectangle and off the
    lines while putting each one in the wrong place,
    and clamping only ever hides overshoot past the
    rectangle, never error inside it. Stored frames
    are after stitching, merging, cleaning, and
    smoothing, so this audits the positions the stats
    used, not raw detections, and the original
    overshoot distance of a clamped position cannot
    be recovered from the stored line value. The
    audit deletes and repairs nothing: every other
    stat still uses the stored positions exactly as
    stored, including pinned ones, so distance along
    a line and team width for a pinned stretch can be
    understated, and a large sustained pile up on one
    side means shape and width numbers for that
    stretch deserve a look, not automatic distrust of
    the whole clip. With no usable appearance the
    shares and the ratio are unavailable, not zero,
    and with appearances but no pinned run the run
    stats and sustained share stay unavailable rather
    than zero. Fewer than 30 usable frames is flagged
    small sample, and neighbouring frames are not
    independent observations because the same tracks
    persist across them. Bad input never raises:
    anything that is not a list or tuple of frames is
    treated as no frames, and unusable tolerance or
    band values fall back to their defaults.
    Synthetic tests only so far; no real footage
    result is claimed for v55.
    """
    def usable_number(value):
        return (isinstance(value, (int, float))
                and not isinstance(value, bool)
                and math.isfinite(value))

    def usable_point(value):
        return (isinstance(value, (list, tuple))
                and len(value) >= 2
                and usable_number(value[0])
                and usable_number(value[1]))

    def usable_track_id(value):
        if isinstance(value, bool):
            return False
        if isinstance(value, int):
            return True
        return isinstance(value, str) and bool(value.strip())

    if not (usable_number(edge_tolerance_m)
            and 0 <= edge_tolerance_m < PITCH_H / 2):
        edge_tolerance_m = 0.01
    edge_tolerance_m = float(edge_tolerance_m)
    if not (usable_number(near_band_m)
            and near_band_m > edge_tolerance_m
            and near_band_m < PITCH_H / 2):
        near_band_m = 1.0
    near_band_m = float(near_band_m)

    frame_list = (frames if isinstance(frames, (list, tuple))
                  else [])
    usable_frames = 0
    unusable_frames_excluded = 0
    frames_bad_players = 0
    frames_bad_time = 0
    player_entries = 0
    invalid_track_entries = 0
    invalid_position_entries = 0
    unknown_team_entries = 0
    duplicate_track_entries = 0
    frames_with_duplicate_track = 0
    appearances = 0
    on_boundary = 0
    near_band = 0
    interior = 0
    outside = 0
    sides = {"low_x": 0, "high_x": 0,
             "low_y": 0, "high_y": 0}
    corner_appearances = 0
    on_boundary_team0 = 0
    on_boundary_team1 = 0
    on_boundary_unknown_team = 0
    on_boundary_per_frame = []
    frames_with_on_boundary = 0
    tracks_seen = set()
    pinned_by_track = {}
    run_frames = []
    run_durations = []
    run_tracks = []
    active_runs = {}

    def close_run(key):
        count, start_t, end_t = active_runs.pop(key)
        run_frames.append(count)
        run_durations.append(end_t - start_t)
        run_tracks.append(key[0])

    def close_all_runs():
        for key in list(active_runs):
            close_run(key)

    for frame in frame_list:
        if not isinstance(frame, dict):
            unusable_frames_excluded += 1
            close_all_runs()
            continue
        players = frame.get("players")
        if not isinstance(players, (list, tuple)):
            unusable_frames_excluded += 1
            frames_bad_players += 1
            close_all_runs()
            continue
        if not usable_number(frame.get("t")):
            unusable_frames_excluded += 1
            frames_bad_time += 1
            close_all_runs()
            continue
        usable_frames += 1
        t = float(frame["t"])
        seen_in_frame = set()
        frame_has_duplicate = False
        frame_on_boundary = 0
        pinned_this_frame = set()
        for entry in players:
            if (not isinstance(entry, dict)
                    or not usable_track_id(entry.get("track"))):
                invalid_track_entries += 1
                continue
            if not usable_point(entry.get("pos")):
                invalid_position_entries += 1
                continue
            player_entries += 1
            team = entry.get("team")
            known_team = (team if isinstance(team, int)
                          and not isinstance(team, bool)
                          and team in (0, 1) else None)
            if known_team is None:
                unknown_team_entries += 1
            track_id = entry["track"]
            if track_id in seen_in_frame:
                duplicate_track_entries += 1
                frame_has_duplicate = True
                continue
            seen_in_frame.add(track_id)
            tracks_seen.add(track_id)
            appearances += 1
            x = float(entry["pos"][0])
            y = float(entry["pos"][1])
            if x < 0 or x > PITCH_W or y < 0 or y > PITCH_H:
                outside += 1
                continue
            nearest = min(x, PITCH_W - x, y, PITCH_H - y)
            if nearest > near_band_m + 1e-9:
                interior += 1
                continue
            if nearest > edge_tolerance_m + 1e-9:
                near_band += 1
                continue
            on_boundary += 1
            frame_on_boundary += 1
            pinned_by_track[track_id] = (
                pinned_by_track.get(track_id, 0) + 1)
            if known_team == 0:
                on_boundary_team0 += 1
            elif known_team == 1:
                on_boundary_team1 += 1
            else:
                on_boundary_unknown_team += 1
            on_x_side = False
            on_y_side = False
            if x <= edge_tolerance_m + 1e-9:
                sides["low_x"] += 1
                on_x_side = True
                pinned_this_frame.add((track_id, "low_x"))
            if PITCH_W - x <= edge_tolerance_m + 1e-9:
                sides["high_x"] += 1
                on_x_side = True
                pinned_this_frame.add((track_id, "high_x"))
            if y <= edge_tolerance_m + 1e-9:
                sides["low_y"] += 1
                on_y_side = True
                pinned_this_frame.add((track_id, "low_y"))
            if PITCH_H - y <= edge_tolerance_m + 1e-9:
                sides["high_y"] += 1
                on_y_side = True
                pinned_this_frame.add((track_id, "high_y"))
            if on_x_side and on_y_side:
                corner_appearances += 1
        if frame_has_duplicate:
            frames_with_duplicate_track += 1
        on_boundary_per_frame.append(frame_on_boundary)
        if frame_on_boundary:
            frames_with_on_boundary += 1
        for key in list(active_runs):
            if key not in pinned_this_frame:
                close_run(key)
        for key in pinned_this_frame:
            if key in active_runs:
                count, start_t, _ = active_runs[key]
                active_runs[key] = (count + 1, start_t, t)
            else:
                active_runs[key] = (1, t, t)
    close_all_runs()

    def median(values):
        if not values:
            return None
        ordered = sorted(values)
        middle = len(ordered) // 2
        if len(ordered) % 2:
            return ordered[middle]
        return (ordered[middle - 1] + ordered[middle]) / 2

    def rounded(value, places=1):
        if value is None:
            return None
        result = round(value, places)
        return 0.0 if result == 0 else result

    def share_pct(count, total):
        if not total:
            return None
        return rounded(100 * count / total)

    def mean_of(values):
        if not values:
            return None
        return rounded(sum(values) / len(values))

    pinned_runs = len(run_frames)
    sustained_runs = sum(
        1 for count in run_frames if count >= 3)
    tracks_with_sustained = len({
        track for track, count in zip(run_tracks, run_frames)
        if count >= 3})
    return {
        "edge_tolerance_m": edge_tolerance_m,
        "near_band_m": near_band_m,
        "frames_total": len(frame_list),
        "usable_frames": usable_frames,
        "unusable_frames_excluded": unusable_frames_excluded,
        "frames_bad_players": frames_bad_players,
        "frames_bad_time": frames_bad_time,
        "player_entries": player_entries,
        "invalid_track_entries": invalid_track_entries,
        "invalid_position_entries": invalid_position_entries,
        "unknown_team_entries": unknown_team_entries,
        "duplicate_track_entries": duplicate_track_entries,
        "frames_with_duplicate_track":
            frames_with_duplicate_track,
        "distinct_tracks": len(tracks_seen),
        "appearances": appearances,
        "on_boundary_appearances": on_boundary,
        "on_boundary_share_pct": share_pct(
            on_boundary, appearances),
        "near_band_appearances": near_band,
        "near_band_share_pct": share_pct(
            near_band, appearances),
        "interior_appearances": interior,
        "interior_share_pct": share_pct(
            interior, appearances),
        "outside_appearances": outside,
        "outside_share_pct": share_pct(
            outside, appearances),
        "on_boundary_to_near_band_ratio": (
            rounded(on_boundary / near_band, 2)
            if near_band else None),
        "on_boundary_low_x": sides["low_x"],
        "on_boundary_high_x": sides["high_x"],
        "on_boundary_low_y": sides["low_y"],
        "on_boundary_high_y": sides["high_y"],
        "corner_appearances": corner_appearances,
        "on_boundary_team0": on_boundary_team0,
        "on_boundary_team1": on_boundary_team1,
        "on_boundary_unknown_team": on_boundary_unknown_team,
        "frames_with_on_boundary": frames_with_on_boundary,
        "frames_with_on_boundary_share_pct": share_pct(
            frames_with_on_boundary, usable_frames),
        "median_on_boundary_per_frame": rounded(
            median(on_boundary_per_frame)),
        "mean_on_boundary_per_frame": mean_of(
            on_boundary_per_frame),
        "max_on_boundary_per_frame": (
            max(on_boundary_per_frame)
            if on_boundary_per_frame else None),
        "tracks_ever_on_boundary": len(pinned_by_track),
        "tracks_ever_on_boundary_share_pct": share_pct(
            len(pinned_by_track), len(tracks_seen)),
        "max_on_boundary_per_track": (
            max(pinned_by_track.values())
            if pinned_by_track else None),
        "pinned_runs": pinned_runs,
        "median_run_frames": rounded(median(run_frames)),
        "mean_run_frames": mean_of(run_frames),
        "max_run_frames": (
            max(run_frames) if run_frames else None),
        "median_run_duration_s": rounded(
            median(run_durations), 2),
        "mean_run_duration_s": (
            rounded(sum(run_durations) / pinned_runs, 2)
            if pinned_runs else None),
        "max_run_duration_s": (
            rounded(max(run_durations), 2)
            if pinned_runs else None),
        "sustained_runs": sustained_runs,
        "sustained_share_of_runs_pct": share_pct(
            sustained_runs, pinned_runs),
        "tracks_with_sustained_run": tracks_with_sustained,
        "small_sample": usable_frames < 30,
        "note": ("Boundary clamp audit over usable "
                 "stored frames in stored order: "
                 "appearances are distinct track ids "
                 "per frame, an appearance is outside "
                 "strictly past a pitch line and never "
                 "also on boundary, an inside "
                 "appearance is on boundary when its "
                 "nearest line distance is at most "
                 "0.01 m with exactly 0.01 counted, in "
                 "the near band when that distance is "
                 "at most 1 m with exactly 1 counted, "
                 "and interior beyond that, a corner "
                 "appearance counts on both of its "
                 "sides and once as a corner, and a "
                 "pinned run is consecutive usable "
                 "frames with the same track on "
                 "boundary on the same side with a "
                 "sustained run at 3 or more frames. "
                 "The cleaning step clamps smoothed "
                 "player positions into the pitch "
                 "rectangle, so calibration overshoot "
                 "past a line can store as the line "
                 "itself with the overshoot distance "
                 "lost, which the pitch bounds audit "
                 "cannot see because it counts exactly "
                 "on a line as inside. An on boundary "
                 "position does not prove clamping or "
                 "calibration failed: a winger hugging "
                 "the touchline, a throw in, a corner "
                 "taker, and a goalkeeper on the goal "
                 "line can all honestly store on a "
                 "line, and centimetre rounding puts "
                 "a position just inside the line onto "
                 "it. The near band ratio is context, "
                 "not proof, because a team playing "
                 "very wide populates the line and the "
                 "band together. No on boundary pile "
                 "up does not prove calibration is "
                 "right, because a shifted or squeezed "
                 "homography can keep every point "
                 "inside and off the lines while "
                 "putting each one in the wrong place. "
                 "The ball is not audited here because "
                 "the player clamp does not apply to "
                 "it and the pitch bounds audit "
                 "already reports ball positions "
                 "outside. Stored frames are after "
                 "stitching, merging, cleaning, and "
                 "smoothing, so this audits the "
                 "positions the stats used, not raw "
                 "detections. The audit deletes and "
                 "repairs nothing: other stats still "
                 "use stored positions as stored, "
                 "including pinned ones. Under 30 "
                 "usable frames is flagged small "
                 "sample."),
    }


def ball_ownership_margin_audit(frames, owner_radius_m=2.2,
                                contested_margin_m=0.5):
    """Audit how contested ball ownership calls are (v56).

    Pass detection names a ball owner as the nearest
    tracked player strictly inside 2.2 m of the stored
    ball position, with no margin check: a player 0.01 m
    nearer than an opponent wins the call exactly as
    surely as a player alone with the ball, and three
    such frames in a row make a stable owner who can
    send or receive a detected pass. The visible ball
    proximity audit (v43) reports team level nearest
    distances and margins in frames with at least five
    visible players per team, but nothing reported the
    individual owner call the pass detector actually
    makes, how close the runner up was, or whether that
    runner up was a teammate or an opponent. That gap
    matters because an opponent runner up within a
    small margin is the case where a small position
    error can flip the owner team, and with it a
    completed pass into an interception, while a
    teammate runner up can only flip which sender or
    receiver the pass network credits. This audit works
    over usable stored frames in stored order: a usable
    frame is a dict whose players value is a list or
    tuple and whose t value is a usable number, the
    same frame rule as the boundary clamp audit. A
    frame that is not a dict, whose players value is
    missing or not a list or tuple, or whose t value
    is unusable is excluded and counted by cause, never
    read as an empty pitch or a zero time, and it
    breaks any ownership spell because continuity
    across it is unknown. A player entry counts when
    it is a dict with a usable track id (an integer
    that is not a bool, or a non empty string) and a
    usable position (at least two finite numbers).
    Entries failing that rule are excluded and counted
    by cause, and a duplicate track id in one frame
    adds an entry but not an appearance, so the first
    stored entry for a track is the one ownership
    reads, with duplicate entries and frames carrying
    one reported separately. An appearance has a known
    team only when its team value is the integer 0 or
    the integer 1, so a bool, a string, or any other
    value is an unknown team appearance. A usable ball
    position is at least two finite numbers. A frame
    with no ball value and a frame with an unusable
    ball value are counted separately, and neither
    names an owner.

    The owner of a usable frame with a usable ball is
    the appearance nearest the ball when that distance
    is strictly below 2.2 m, exactly 2.2 m names no
    owner, the same strict rule pass detection uses,
    and a tie for nearest goes to the appearance
    stored first, also as pass detection reads it. The
    margin is the runner up distance, the nearest
    appearance of a different track, minus the owner
    distance. An owned frame is contested when a
    runner up exists and the margin is at most 0.5 m,
    exactly 0.5 counts, and contested frames split by
    whether the runner up is a known opponent, a known
    teammate, or a team comparison that cannot be made
    because either team is unknown. An owned frame
    with no other appearance has no margin and is
    counted on its own, never read as a large margin.
    An owned frame is near the cutoff when the owner
    distance is more than 2.2 minus 0.5 m, so the same
    half metre of position error that could swap a
    contested owner could also erase this owner
    entirely. An ownership spell is a maximal run of
    consecutive usable frames with the same owner
    track, its duration is the last frame time of the
    run minus the first, and a spell is stable at 3 or
    more frames, the run pass detection asks for. The
    audit reports owned frames with their share of
    usable frames and split by owner team, frames with
    a usable ball but no owner, frames with no ball
    and with an unusable ball, owner distance median,
    mean, and largest, margin median, mean, and
    smallest, contested frames with their share of
    owned frames and the opponent, teammate, and
    unknown split, near cutoff frames with their share
    of owned frames, distinct owner tracks with the
    largest owned frame count on one track, owner
    changes between consecutive usable frames that
    both name an owner, and ownership spells with
    median, mean, and longest spell in frames and
    seconds and stable spells with their share of
    spells. This audit mirrors the 2.2 m pass
    detection radius only: the possession estimate
    names a team from the nearest player within 4 m,
    a different and looser call this audit does not
    grade.

    Limits, stated plainly. Nearest inside 2.2 m is a
    proxy for ownership, not a touch: a loose ball
    rolling past a player names that player owner, and
    a player shielding the ball with a body between
    the stored position and the ball can read farther
    than the opponent pressing them. A contested frame
    does not prove the owner call is wrong, because a
    real duel, a tackle, and a crowded box all put two
    players honestly within half a metre of the ball
    distance, and the nearer stored position can still
    be the player in control. The reverse does not
    hold either: no contested frames does not prove
    ownership is right, because a ball position error,
    a calibration shift that moves every player the
    same way, or a nearer player the detector missed
    entirely can name the wrong owner with a wide
    margin over every tracked runner up, and this
    audit can only compare appearances that were
    stored. Stored frames are after stitching, merging,
    cleaning, and smoothing, so this audits the
    positions pass detection used, not raw detections,
    and smoothing can shrink or stretch a real margin.
    The audit deletes and repairs nothing: pass
    detection still names the nearest player inside
    2.2 m exactly as before, including in contested
    frames, so a large contested opponent share means
    completed and intercepted counts for that stretch
    deserve a look, not automatic distrust of the
    whole clip. With no owned frame the owned shares,
    distance stats, and margin stats are unavailable,
    not zero, and with owned frames but no spell the
    spell stats stay unavailable rather than zero.
    Fewer than 30 usable frames is flagged small
    sample, and neighbouring frames are not
    independent observations because the same owner
    persists across them. Bad input never raises:
    anything that is not a list or tuple of frames is
    treated as no frames, and unusable radius or
    margin values fall back to their defaults.
    Synthetic tests only so far; no real footage
    result is claimed for v56.
    """
    def usable_number(value):
        return (isinstance(value, (int, float))
                and not isinstance(value, bool)
                and math.isfinite(value))

    def usable_point(value):
        return (isinstance(value, (list, tuple))
                and len(value) >= 2
                and usable_number(value[0])
                and usable_number(value[1]))

    def usable_track_id(value):
        if isinstance(value, bool):
            return False
        if isinstance(value, int):
            return True
        return isinstance(value, str) and bool(value.strip())

    if not (usable_number(owner_radius_m)
            and 0 < owner_radius_m <= 20):
        owner_radius_m = 2.2
    owner_radius_m = float(owner_radius_m)
    if not (usable_number(contested_margin_m)
            and 0 <= contested_margin_m < owner_radius_m):
        contested_margin_m = (
            0.5 if 0.5 < owner_radius_m
            else owner_radius_m / 2)
    contested_margin_m = float(contested_margin_m)

    frame_list = (frames if isinstance(frames, (list, tuple))
                  else [])
    usable_frames = 0
    unusable_frames_excluded = 0
    frames_bad_players = 0
    frames_bad_time = 0
    frames_no_ball = 0
    frames_bad_ball = 0
    frames_ball_no_owner = 0
    player_entries = 0
    invalid_track_entries = 0
    invalid_position_entries = 0
    unknown_team_entries = 0
    duplicate_track_entries = 0
    frames_with_duplicate_track = 0
    appearances = 0
    owned_frames = 0
    owned_team0 = 0
    owned_team1 = 0
    owned_unknown_team = 0
    owner_distances = []
    margins = []
    contested_frames = 0
    contested_by_opponent = 0
    contested_by_teammate = 0
    contested_unknown_team = 0
    owner_frames_without_runner_up = 0
    near_cutoff_frames = 0
    owner_frames_by_track = {}
    owner_changes = 0
    spell_frames = []
    spell_durations = []
    active_spell = None
    previous_owner = None

    def close_spell():
        nonlocal active_spell
        if active_spell is not None:
            count, start_t, end_t = active_spell[1:]
            spell_frames.append(count)
            spell_durations.append(end_t - start_t)
            active_spell = None

    for frame in frame_list:
        if not isinstance(frame, dict):
            unusable_frames_excluded += 1
            close_spell()
            previous_owner = None
            continue
        players = frame.get("players")
        if not isinstance(players, (list, tuple)):
            unusable_frames_excluded += 1
            frames_bad_players += 1
            close_spell()
            previous_owner = None
            continue
        if not usable_number(frame.get("t")):
            unusable_frames_excluded += 1
            frames_bad_time += 1
            close_spell()
            previous_owner = None
            continue
        usable_frames += 1
        t = float(frame["t"])
        seen_in_frame = set()
        frame_has_duplicate = False
        frame_appearances = []
        for entry in players:
            if (not isinstance(entry, dict)
                    or not usable_track_id(entry.get("track"))):
                invalid_track_entries += 1
                continue
            if not usable_point(entry.get("pos")):
                invalid_position_entries += 1
                continue
            player_entries += 1
            team = entry.get("team")
            known_team = (team if isinstance(team, int)
                          and not isinstance(team, bool)
                          and team in (0, 1) else None)
            if known_team is None:
                unknown_team_entries += 1
            track_id = entry["track"]
            if track_id in seen_in_frame:
                duplicate_track_entries += 1
                frame_has_duplicate = True
                continue
            seen_in_frame.add(track_id)
            appearances += 1
            frame_appearances.append(
                (track_id, known_team,
                 float(entry["pos"][0]),
                 float(entry["pos"][1])))
        if frame_has_duplicate:
            frames_with_duplicate_track += 1
        ball = frame.get("ball")
        if ball is None:
            frames_no_ball += 1
            close_spell()
            previous_owner = None
            continue
        if not usable_point(ball):
            frames_bad_ball += 1
            close_spell()
            previous_owner = None
            continue
        ball_x = float(ball[0])
        ball_y = float(ball[1])
        ranked = sorted(
            ((math.hypot(x - ball_x, y - ball_y), order,
              track_id, known_team)
             for order, (track_id, known_team, x, y)
             in enumerate(frame_appearances)),
            key=lambda row: (row[0], row[1]))
        if not ranked or ranked[0][0] >= owner_radius_m:
            frames_ball_no_owner += 1
            close_spell()
            previous_owner = None
            continue
        owner_distance, _, owner_track, owner_team = ranked[0]
        owned_frames += 1
        owner_distances.append(owner_distance)
        if owner_team == 0:
            owned_team0 += 1
        elif owner_team == 1:
            owned_team1 += 1
        else:
            owned_unknown_team += 1
        owner_frames_by_track[owner_track] = (
            owner_frames_by_track.get(owner_track, 0) + 1)
        if owner_distance > (owner_radius_m
                             - contested_margin_m):
            near_cutoff_frames += 1
        if len(ranked) < 2:
            owner_frames_without_runner_up += 1
        else:
            runner_distance = ranked[1][0]
            runner_team = ranked[1][3]
            margin = runner_distance - owner_distance
            margins.append(margin)
            if margin <= contested_margin_m + 1e-9:
                contested_frames += 1
                if (owner_team is not None
                        and runner_team is not None):
                    if runner_team == owner_team:
                        contested_by_teammate += 1
                    else:
                        contested_by_opponent += 1
                else:
                    contested_unknown_team += 1
        if (previous_owner is not None
                and previous_owner != owner_track):
            owner_changes += 1
        previous_owner = owner_track
        if (active_spell is not None
                and active_spell[0] == owner_track):
            active_spell = (owner_track,
                            active_spell[1] + 1,
                            active_spell[2], t)
        else:
            close_spell()
            active_spell = (owner_track, 1, t, t)
    close_spell()

    def median(values):
        if not values:
            return None
        ordered = sorted(values)
        middle = len(ordered) // 2
        if len(ordered) % 2:
            return ordered[middle]
        return (ordered[middle - 1] + ordered[middle]) / 2

    def rounded(value, places=1):
        if value is None:
            return None
        result = round(value, places)
        return 0.0 if result == 0 else result

    def share_pct(count, total):
        if not total:
            return None
        return rounded(100 * count / total)

    def mean_of(values, places=2):
        if not values:
            return None
        return rounded(sum(values) / len(values), places)

    spells = len(spell_frames)
    stable_spells = sum(
        1 for count in spell_frames if count >= 3)
    return {
        "owner_radius_m": owner_radius_m,
        "contested_margin_m": contested_margin_m,
        "frames_total": len(frame_list),
        "usable_frames": usable_frames,
        "unusable_frames_excluded": unusable_frames_excluded,
        "frames_bad_players": frames_bad_players,
        "frames_bad_time": frames_bad_time,
        "frames_no_ball": frames_no_ball,
        "frames_bad_ball": frames_bad_ball,
        "frames_ball_no_owner": frames_ball_no_owner,
        "player_entries": player_entries,
        "invalid_track_entries": invalid_track_entries,
        "invalid_position_entries": invalid_position_entries,
        "unknown_team_entries": unknown_team_entries,
        "duplicate_track_entries": duplicate_track_entries,
        "frames_with_duplicate_track":
            frames_with_duplicate_track,
        "appearances": appearances,
        "owned_frames": owned_frames,
        "owned_share_pct": share_pct(
            owned_frames, usable_frames),
        "owned_team0": owned_team0,
        "owned_team1": owned_team1,
        "owned_unknown_team": owned_unknown_team,
        "median_owner_distance_m": rounded(
            median(owner_distances), 2),
        "mean_owner_distance_m": mean_of(owner_distances),
        "max_owner_distance_m": (
            rounded(max(owner_distances), 2)
            if owner_distances else None),
        "median_margin_m": rounded(median(margins), 2),
        "mean_margin_m": mean_of(margins),
        "min_margin_m": (
            rounded(min(margins), 2) if margins else None),
        "contested_frames": contested_frames,
        "contested_share_of_owned_pct": share_pct(
            contested_frames, owned_frames),
        "contested_by_opponent": contested_by_opponent,
        "contested_by_opponent_share_of_owned_pct":
            share_pct(contested_by_opponent, owned_frames),
        "contested_by_teammate": contested_by_teammate,
        "contested_unknown_team": contested_unknown_team,
        "owner_frames_without_runner_up":
            owner_frames_without_runner_up,
        "near_cutoff_frames": near_cutoff_frames,
        "near_cutoff_share_of_owned_pct": share_pct(
            near_cutoff_frames, owned_frames),
        "distinct_owner_tracks": len(owner_frames_by_track),
        "max_owned_frames_per_track": (
            max(owner_frames_by_track.values())
            if owner_frames_by_track else None),
        "owner_changes": owner_changes,
        "ownership_spells": spells,
        "median_spell_frames": rounded(median(spell_frames)),
        "mean_spell_frames": mean_of(spell_frames, 1),
        "max_spell_frames": (
            max(spell_frames) if spell_frames else None),
        "median_spell_duration_s": rounded(
            median(spell_durations), 2),
        "mean_spell_duration_s": mean_of(spell_durations),
        "max_spell_duration_s": (
            rounded(max(spell_durations), 2)
            if spell_durations else None),
        "stable_spells": stable_spells,
        "stable_share_of_spells_pct": share_pct(
            stable_spells, spells),
        "small_sample": usable_frames < 30,
        "note": ("Ball ownership margin audit over usable "
                 "stored frames in stored order: the "
                 "owner is the appearance nearest the "
                 "stored ball strictly inside 2.2 m, "
                 "exactly 2.2 m names no owner, a tie "
                 "for nearest goes to the appearance "
                 "stored first, the margin is the "
                 "runner up distance minus the owner "
                 "distance, an owned frame is contested "
                 "when the margin is at most 0.5 m with "
                 "exactly 0.5 counted and split by "
                 "opponent, teammate, or unknown team "
                 "runner up, an owned frame is near "
                 "the cutoff when the owner distance "
                 "is more than 1.7 m, and an ownership "
                 "spell is consecutive usable frames "
                 "with the same owner track with a "
                 "stable spell at 3 or more frames. "
                 "Pass detection names the nearest "
                 "player inside 2.2 m with no margin "
                 "check, so a contested opponent frame "
                 "is where a small position error can "
                 "flip the owner team and with it a "
                 "completed pass into an interception, "
                 "while a contested teammate frame can "
                 "only flip which sender or receiver "
                 "is credited. Nearest inside 2.2 m is "
                 "a proxy, not a touch: a loose ball "
                 "rolling past a player names that "
                 "player owner. A contested frame does "
                 "not prove the owner call is wrong, "
                 "because a real duel or a crowded box "
                 "puts two players honestly close to "
                 "the ball. No contested frames does "
                 "not prove ownership is right, because "
                 "a ball position error, a calibration "
                 "shift, or a nearer player the "
                 "detector missed can name the wrong "
                 "owner with a wide margin over every "
                 "tracked runner up. This audit mirrors "
                 "the 2.2 m pass detection radius only "
                 "and does not grade the 4 m possession "
                 "estimate. Stored frames are after "
                 "stitching, merging, cleaning, and "
                 "smoothing, so this audits the "
                 "positions pass detection used, not "
                 "raw detections. The audit deletes "
                 "and repairs nothing: pass detection "
                 "still names the nearest player inside "
                 "2.2 m exactly as before, including "
                 "in contested frames. Under 30 usable "
                 "frames is flagged small sample."),
    }


def possession_estimate_margin_audit(
        frames, credit_radius_m=4.0,
        contested_margin_m=0.5, owner_radius_m=2.2):
    """Audit how contested the possession estimate is (v57).

    The headline possession estimate credits each stored
    frame to the team of the single nearest tracked
    player when that player is strictly inside 4 m of
    the stored ball, then reports each team share of
    credited frames, or 50 and 50 when no frame is
    credited. The ball ownership margin audit (v56)
    grades the tighter 2.2 m owner call pass detection
    makes and states plainly that it does not grade
    this looser 4 m call, so until now nothing reported
    how many credited frames had an opponent almost as
    close to the ball, how many credits went to a player
    too far away to be a pass owner at all, or how far
    the reported share could move if the close calls
    flipped. A usable frame is a dict whose players
    value is a list or tuple and whose t value is a
    usable number, and a player entry counts when it is
    a dict with a usable track id and a usable position,
    the same entry rule as the ball ownership margin
    audit. A duplicate track id in one frame adds an
    entry but not an appearance, so the first stored
    entry for a track is the one the credit reads. An
    appearance has a known team only when its team value
    is the integer 0 or the integer 1. A frame with no
    ball value and a frame with an unusable ball value
    are counted separately, and neither is credited.

    A frame is credited when the nearest appearance is
    strictly inside 4 m, exactly 4 m credits nobody,
    and that nearest appearance has a known team, which
    is the call the possession estimate makes, with a
    tie for nearest going to the appearance stored
    first. A nearest appearance inside 4 m with an
    unknown team blocks the credit entirely, even when
    a known team player is next nearest inside 4 m,
    and those blocked frames are counted on their own,
    as are frames whose nearest appearance is at or
    beyond 4 m and frames with a usable ball but no
    appearance at all. The opponent margin is the
    distance of the nearest known opponent appearance
    minus the credited distance, so a teammate runner
    up, who cannot flip the credited team, never makes
    a frame contested here. A credited frame is
    contested when a known opponent exists and the
    opponent margin is at most 0.5 m, exactly 0.5
    counts. A credited frame is loose when the credited
    distance is at least 2.2 m, so the credited player
    is inside the possession radius but outside the
    strict pass owner radius and pass detection would
    name no owner from that player. A credited frame is
    near the cutoff when the credited distance is more
    than 3.5 m. A credited frame has both teams inside
    the radius when the nearest known opponent is also
    strictly inside 4 m, whatever the margin. A
    possession spell is a maximal run of consecutive
    usable frames credited to the same team, and its
    duration is the last frame time of the run minus
    the first. The audit also reports the team 0 share
    of credited frames beside the range that share
    would span if every contested frame credited to
    team 0 flipped to team 1 at one end, or every
    contested frame credited to team 1 flipped to team
    0 at the other, so the width of that range is the
    contested share itself. That range is a sensitivity
    bound on close calls only, not a confidence
    interval.

    Limits, stated plainly. Nearest inside 4 m is a
    proxy for possession, not control: a loose ball
    rolling toward a defender credits the defending
    team, a player 3.9 m away with no touch credits
    their team, and the team actually keeping the ball
    can lose the credit whenever an opponent presses
    closer to the stored ball position than the player
    on it. A contested frame does not prove the credit
    is wrong, because a real press puts an opponent
    honestly within half a metre of the ball distance
    while the credited team keeps possession. No
    contested frames does not prove the share is right
    either, because a ball position error, a calibration
    shift, a nearer player the detector missed, or a
    wrong team label can credit the wrong team with a
    wide opponent margin, and this audit can only
    compare appearances that were stored. The flip range
    understates total error for the same reason: it
    only moves frames already flagged contested, so
    uncontested wrong credits and uncredited frames
    where one team plainly had the ball sit outside it.
    Credited shares weight every stored frame equally,
    so they inherit the sampling cadence of the stored
    frames and are not time weighted possession. Stored
    frames are after stitching, merging, cleaning, and
    smoothing, so this audits the positions the
    possession estimate used, not raw detections. The
    audit deletes and repairs nothing: the possession
    estimate still credits the nearest player inside
    4 m exactly as before, including in contested and
    loose frames, and still shows 50 and 50 when no
    frame is credited, which this audit reports as an
    unavailable share rather than a measured tie. With
    no credited frame the credited shares, distance
    stats, margin stats, and flip range are unavailable,
    not zero. Fewer than 30 usable frames is flagged
    small sample, and neighbouring frames are not
    independent observations because the same team
    keeps the ball across them. Bad input never raises:
    anything that is not a list or tuple of frames is
    treated as no frames, and unusable radius or margin
    values fall back to their defaults. Synthetic tests
    only so far; no real footage result is claimed for
    v57.
    """
    def usable_number(value):
        return (isinstance(value, (int, float))
                and not isinstance(value, bool)
                and math.isfinite(value))

    def usable_point(value):
        return (isinstance(value, (list, tuple))
                and len(value) >= 2
                and usable_number(value[0])
                and usable_number(value[1]))

    def usable_track_id(value):
        if isinstance(value, bool):
            return False
        if isinstance(value, int):
            return True
        return isinstance(value, str) and bool(value.strip())

    if not (usable_number(credit_radius_m)
            and 0 < credit_radius_m <= 20):
        credit_radius_m = 4.0
    credit_radius_m = float(credit_radius_m)
    if not (usable_number(contested_margin_m)
            and 0 <= contested_margin_m < credit_radius_m):
        contested_margin_m = (
            0.5 if 0.5 < credit_radius_m
            else credit_radius_m / 2)
    contested_margin_m = float(contested_margin_m)
    if not (usable_number(owner_radius_m)
            and 0 < owner_radius_m < credit_radius_m):
        owner_radius_m = (
            2.2 if 2.2 < credit_radius_m
            else credit_radius_m / 2)
    owner_radius_m = float(owner_radius_m)

    frame_list = (frames if isinstance(frames, (list, tuple))
                  else [])
    usable_frames = 0
    unusable_frames_excluded = 0
    frames_bad_players = 0
    frames_bad_time = 0
    frames_no_ball = 0
    frames_bad_ball = 0
    frames_ball_no_appearance = 0
    frames_ball_beyond_radius = 0
    frames_blocked_unknown_team = 0
    player_entries = 0
    invalid_track_entries = 0
    invalid_position_entries = 0
    unknown_team_entries = 0
    duplicate_track_entries = 0
    frames_with_duplicate_track = 0
    appearances = 0
    credited_frames = 0
    credited_team0 = 0
    credited_team1 = 0
    credited_distances = []
    opponent_margins = []
    contested_frames = 0
    contested_team0 = 0
    contested_team1 = 0
    credited_without_opponent = 0
    loose_frames = 0
    near_cutoff_frames = 0
    both_teams_inside_frames = 0
    team_changes = 0
    spell_frames = []
    spell_durations = []
    active_spell = None
    previous_team = None

    def close_spell():
        nonlocal active_spell
        if active_spell is not None:
            count, start_t, end_t = active_spell[1:]
            spell_frames.append(count)
            spell_durations.append(end_t - start_t)
            active_spell = None

    for frame in frame_list:
        if not isinstance(frame, dict):
            unusable_frames_excluded += 1
            close_spell()
            previous_team = None
            continue
        players = frame.get("players")
        if not isinstance(players, (list, tuple)):
            unusable_frames_excluded += 1
            frames_bad_players += 1
            close_spell()
            previous_team = None
            continue
        if not usable_number(frame.get("t")):
            unusable_frames_excluded += 1
            frames_bad_time += 1
            close_spell()
            previous_team = None
            continue
        usable_frames += 1
        t = float(frame["t"])
        seen_in_frame = set()
        frame_has_duplicate = False
        frame_appearances = []
        for entry in players:
            if (not isinstance(entry, dict)
                    or not usable_track_id(entry.get("track"))):
                invalid_track_entries += 1
                continue
            if not usable_point(entry.get("pos")):
                invalid_position_entries += 1
                continue
            player_entries += 1
            team = entry.get("team")
            known_team = (team if isinstance(team, int)
                          and not isinstance(team, bool)
                          and team in (0, 1) else None)
            if known_team is None:
                unknown_team_entries += 1
            track_id = entry["track"]
            if track_id in seen_in_frame:
                duplicate_track_entries += 1
                frame_has_duplicate = True
                continue
            seen_in_frame.add(track_id)
            appearances += 1
            frame_appearances.append(
                (track_id, known_team,
                 float(entry["pos"][0]),
                 float(entry["pos"][1])))
        if frame_has_duplicate:
            frames_with_duplicate_track += 1
        ball = frame.get("ball")
        if ball is None:
            frames_no_ball += 1
            close_spell()
            previous_team = None
            continue
        if not usable_point(ball):
            frames_bad_ball += 1
            close_spell()
            previous_team = None
            continue
        if not frame_appearances:
            frames_ball_no_appearance += 1
            close_spell()
            previous_team = None
            continue
        ball_x = float(ball[0])
        ball_y = float(ball[1])
        ranked = sorted(
            ((math.hypot(x - ball_x, y - ball_y), order,
              known_team)
             for order, (track_id, known_team, x, y)
             in enumerate(frame_appearances)),
            key=lambda row: (row[0], row[1]))
        nearest_distance, _, nearest_team = ranked[0]
        if nearest_distance >= credit_radius_m:
            frames_ball_beyond_radius += 1
            close_spell()
            previous_team = None
            continue
        if nearest_team is None:
            frames_blocked_unknown_team += 1
            close_spell()
            previous_team = None
            continue
        credited_frames += 1
        credited_distances.append(nearest_distance)
        if nearest_team == 0:
            credited_team0 += 1
        else:
            credited_team1 += 1
        if nearest_distance >= owner_radius_m:
            loose_frames += 1
        if nearest_distance > (credit_radius_m
                               - contested_margin_m):
            near_cutoff_frames += 1
        opponent_distances = [
            distance for distance, _, team in ranked
            if team is not None and team != nearest_team]
        if not opponent_distances:
            credited_without_opponent += 1
        else:
            opponent_distance = min(opponent_distances)
            margin = opponent_distance - nearest_distance
            opponent_margins.append(margin)
            if opponent_distance < credit_radius_m:
                both_teams_inside_frames += 1
            if margin <= contested_margin_m + 1e-9:
                contested_frames += 1
                if nearest_team == 0:
                    contested_team0 += 1
                else:
                    contested_team1 += 1
        if (previous_team is not None
                and previous_team != nearest_team):
            team_changes += 1
        previous_team = nearest_team
        if (active_spell is not None
                and active_spell[0] == nearest_team):
            active_spell = (nearest_team,
                            active_spell[1] + 1,
                            active_spell[2], t)
        else:
            close_spell()
            active_spell = (nearest_team, 1, t, t)
    close_spell()

    def median(values):
        if not values:
            return None
        ordered = sorted(values)
        middle = len(ordered) // 2
        if len(ordered) % 2:
            return ordered[middle]
        return (ordered[middle - 1] + ordered[middle]) / 2

    def rounded(value, places=1):
        if value is None:
            return None
        result = round(value, places)
        return 0.0 if result == 0 else result

    def share_pct(count, total):
        if not total:
            return None
        return rounded(100 * count / total)

    def mean_of(values, places=2):
        if not values:
            return None
        return rounded(sum(values) / len(values), places)

    spells = len(spell_frames)
    return {
        "credit_radius_m": credit_radius_m,
        "contested_margin_m": contested_margin_m,
        "owner_radius_m": owner_radius_m,
        "frames_total": len(frame_list),
        "usable_frames": usable_frames,
        "unusable_frames_excluded": unusable_frames_excluded,
        "frames_bad_players": frames_bad_players,
        "frames_bad_time": frames_bad_time,
        "frames_no_ball": frames_no_ball,
        "frames_bad_ball": frames_bad_ball,
        "frames_ball_no_appearance":
            frames_ball_no_appearance,
        "frames_ball_beyond_radius":
            frames_ball_beyond_radius,
        "frames_blocked_unknown_team":
            frames_blocked_unknown_team,
        "player_entries": player_entries,
        "invalid_track_entries": invalid_track_entries,
        "invalid_position_entries": invalid_position_entries,
        "unknown_team_entries": unknown_team_entries,
        "duplicate_track_entries": duplicate_track_entries,
        "frames_with_duplicate_track":
            frames_with_duplicate_track,
        "appearances": appearances,
        "credited_frames": credited_frames,
        "credited_share_pct": share_pct(
            credited_frames, usable_frames),
        "credited_team0": credited_team0,
        "credited_team1": credited_team1,
        "team0_share_of_credited_pct": share_pct(
            credited_team0, credited_frames),
        "team1_share_of_credited_pct": share_pct(
            credited_team1, credited_frames),
        "team0_share_flip_low_pct": share_pct(
            credited_team0 - contested_team0,
            credited_frames),
        "team0_share_flip_high_pct": share_pct(
            credited_team0 + contested_team1,
            credited_frames),
        "median_credited_distance_m": rounded(
            median(credited_distances), 2),
        "mean_credited_distance_m": mean_of(
            credited_distances),
        "max_credited_distance_m": (
            rounded(max(credited_distances), 2)
            if credited_distances else None),
        "median_opponent_margin_m": rounded(
            median(opponent_margins), 2),
        "mean_opponent_margin_m": mean_of(opponent_margins),
        "min_opponent_margin_m": (
            rounded(min(opponent_margins), 2)
            if opponent_margins else None),
        "contested_frames": contested_frames,
        "contested_share_of_credited_pct": share_pct(
            contested_frames, credited_frames),
        "contested_team0": contested_team0,
        "contested_team1": contested_team1,
        "credited_without_opponent":
            credited_without_opponent,
        "loose_frames": loose_frames,
        "loose_share_of_credited_pct": share_pct(
            loose_frames, credited_frames),
        "near_cutoff_frames": near_cutoff_frames,
        "near_cutoff_share_of_credited_pct": share_pct(
            near_cutoff_frames, credited_frames),
        "both_teams_inside_frames": both_teams_inside_frames,
        "both_teams_inside_share_of_credited_pct":
            share_pct(both_teams_inside_frames,
                      credited_frames),
        "team_changes": team_changes,
        "possession_spells": spells,
        "median_spell_frames": rounded(median(spell_frames)),
        "mean_spell_frames": mean_of(spell_frames, 1),
        "max_spell_frames": (
            max(spell_frames) if spell_frames else None),
        "median_spell_duration_s": rounded(
            median(spell_durations), 2),
        "mean_spell_duration_s": mean_of(spell_durations),
        "max_spell_duration_s": (
            rounded(max(spell_durations), 2)
            if spell_durations else None),
        "small_sample": usable_frames < 30,
        "note": ("Possession estimate margin audit over "
                 "usable stored frames in stored order: "
                 "a frame is credited to the team of "
                 "the appearance nearest the stored "
                 "ball strictly inside 4 m, exactly "
                 "4 m credits nobody, a tie for nearest "
                 "goes to the appearance stored first, "
                 "and a nearest appearance with an "
                 "unknown team blocks the credit even "
                 "when a known team player is next "
                 "nearest. The opponent margin is the "
                 "nearest known opponent distance "
                 "minus the credited distance, so a "
                 "teammate runner up never makes a "
                 "frame contested, and a credited "
                 "frame is contested when that margin "
                 "is at most 0.5 m with exactly 0.5 "
                 "counted. A credited frame is loose "
                 "when the credited distance is at "
                 "least 2.2 m, inside the possession "
                 "radius but outside the strict pass "
                 "owner radius, and near the cutoff "
                 "when it is more than 3.5 m. The "
                 "team 0 flip range moves every "
                 "contested frame to the other team "
                 "at each end and is a sensitivity "
                 "bound on close calls only, not a "
                 "confidence interval, because "
                 "uncontested wrong credits and "
                 "uncredited frames sit outside it. "
                 "Nearest inside 4 m is a proxy, not "
                 "control: a loose ball rolling "
                 "toward a defender credits the "
                 "defending team. A contested frame "
                 "does not prove the credit is wrong, "
                 "because a real press puts an "
                 "opponent honestly close while the "
                 "credited team keeps the ball. No "
                 "contested frames does not prove "
                 "the share is right, because a ball "
                 "position error, a calibration "
                 "shift, a missed nearer player, or "
                 "a wrong team label can credit the "
                 "wrong team with a wide margin. "
                 "Credited shares weight every "
                 "stored frame equally and are not "
                 "time weighted possession. Stored "
                 "frames are after stitching, "
                 "merging, cleaning, and smoothing. "
                 "The audit deletes and repairs "
                 "nothing: the possession estimate "
                 "still credits the nearest player "
                 "inside 4 m exactly as before and "
                 "still shows 50 and 50 when no "
                 "frame is credited, which this "
                 "audit reports as an unavailable "
                 "share rather than a measured tie. "
                 "Under 30 usable frames is flagged "
                 "small sample."),
    }


def library_summary(results):
    """Cross game summary over saved analyses, oldest first (v13).

    Compares only values stored in each result. A trend needs at least
    two analyses. Track ids are per clip, so this never claims the same
    track id is the same person across games.
    """
    rows = []
    for r in sorted(results or [], key=lambda x: x.get("created", 0)):
        players = r.get("players", [])
        metrics = r.get("pass_metrics") or {}
        teams = r.get("teams", [])
        rows.append({"id": r.get("id"), "created": r.get("created"), "source": r.get("source"),
                     "tracks": len(players),
                     "total_distance_m": round(sum(p.get("distance_m", 0) for p in players), 1),
                     "avg_top_speed_kmh": round(sum(p.get("top_speed_kmh", 0) for p in players) / len(players), 1) if players else None,
                     "possession_team0_pct": teams[0].get("possession_est_pct") if teams else None,
                     "pass_completion_pct": metrics.get("completion_pct"),
                     "passes_attempted": metrics.get("attempted")})
    trend = None
    if len(rows) >= 2:
        first, last = rows[0], rows[-1]
        def delta(key):
            a, b = first.get(key), last.get(key)
            return round(b - a, 1) if isinstance(a, (int, float)) and isinstance(b, (int, float)) else None
        trend = {"games": len(rows), "total_distance_m_change": delta("total_distance_m"),
                 "avg_top_speed_kmh_change": delta("avg_top_speed_kmh"),
                 "possession_team0_pct_change": delta("possession_team0_pct"),
                 "pass_completion_pct_change": delta("pass_completion_pct")}
    return {"games": rows, "trend_first_to_latest": trend}

def box_iou(a, b):
    ax, ay, aw, ah = a; bx, by, bw, bh = b
    x0, y0 = max(ax, bx), max(ay, by)
    x1, y1 = min(ax + aw, bx + bw), min(ay + ah, by + bh)
    inter = max(0, x1 - x0) * max(0, y1 - y0)
    return inter / max(1, aw * ah + bw * bh - inter)


def suppress_duplicates(detections):
    """Keep the strongest detection when boxes overlap or map to one spot.

    V8 is much stricter than v7. One player can produce a torso blob, a
    leg blob, a shadow blob, and a HOG box in the same frame. Those must
    become one person, not four. A soccer frame cannot contain more than
    22 players plus the referee on the pitch, so the final list is capped
    at 23 by score. The cap is a sanity limit, not a claim that 23 were
    really seen.
    """
    kept = []
    for det in sorted(detections, key=lambda d: -d.get("score", 0)):
        duplicate = False
        dx, dy, dw, dh = det["box"]
        dcx, dcy = dx + dw / 2, dy + dh / 2
        for other in kept:
            ox, oy, ow, oh = other["box"]
            ocx, ocy = ox + ow / 2, oy + oh / 2
            overlap_x = max(0, min(dx + dw, ox + ow) - max(dx, ox))
            overlap_y = max(0, min(dy + dh, oy + oh) - max(dy, oy))
            containment = overlap_x * overlap_y / max(1, min(dw * dh, ow * oh))
            centre_dist = math.hypot(dcx - ocx, dcy - ocy)
            if box_iou(det["box"], other["box"]) > 0.16:
                duplicate = True; break
            if containment > 0.42:
                duplicate = True; break
            if centre_dist < 0.62 * min(dh, oh):
                duplicate = True; break
            if overlap_x > 0.55 * min(dw, ow) and abs((dy + dh) - (oy + oh)) < 0.45 * min(dh, oh):
                duplicate = True; break
            if math.dist(det["pos"], other["pos"]) < 1.7:
                duplicate = True; break
        if not duplicate:
            kept.append(det)
            if len(kept) >= 23:
                break
    return kept


def stitch_tracks(tracks):
    """Join track fragments from the same player after brief occlusions."""
    tracks = [dict(t, points=sorted(t["points"], key=lambda q: q["t"])) for t in tracks if len(t["points"]) >= 3]
    changed = True
    while changed:
        changed = False
        candidates = []
        for a in tracks:
            if not a["points"]:
                continue
            end = a["points"][-1]
            vel = [0.0, 0.0]
            if len(a["points"]) >= 2:
                prev = a["points"][-2]; dt = max(0.1, end["t"] - prev["t"])
                vel = [(end["pos"][k] - prev["pos"][k]) / dt for k in (0, 1)]
                speed = math.hypot(*vel)
                if speed > 9:
                    vel = [v / speed * 9 for v in vel]
            for b in tracks:
                if a is b or not b["points"]:
                    continue
                start = b["points"][0]; gap = start["t"] - end["t"]
                if not (0.2 <= gap <= 8.0):
                    continue
                predicted = [end["pos"][k] + vel[k] * gap for k in (0, 1)]
                dist = math.dist(predicted, start["pos"])
                if dist > max(4.0, gap * 5.0):
                    continue
                colour_penalty = 0.0
                if a.get("colours") and b.get("colours"):
                    colour_penalty = float(np.linalg.norm(np.median(a["colours"], axis=0) - np.median(b["colours"], axis=0)))
                    if colour_penalty > 115:
                        continue
                candidates.append((dist + colour_penalty / 60.0, id(a), id(b)))
        by_obj = {id(t): t for t in tracks}
        used = set()
        for _cost, aid, bid in sorted(candidates):
            if aid in used or bid in used:
                continue
            a, b = by_obj[aid], by_obj[bid]
            a["points"] = sorted(a["points"] + b["points"], key=lambda q: q["t"])
            a["colours"] = (a.get("colours", []) + b.get("colours", []))[:40]
            b["points"] = []
            used.update((aid, bid)); changed = True
        tracks = [t for t in tracks if t["points"]]
    return tracks



def merge_overlapping_tracks(tracks):
    """Merge concurrent duplicate tracks that follow the same player.

    Stitching only joins fragments separated in time. Shadows and split
    blobs can instead create a second track at the same time as the real
    player. If two tracks overlap in time, stay close on the pitch, and
    have similar colours, keep the longer one and drop the duplicate.
    """
    tracks = [t for t in tracks if len(t.get("points", [])) >= 3]
    changed = True
    while changed:
        changed = False
        tracks.sort(key=lambda t: -len(t["points"]))
        drop = set()
        for i, a in enumerate(tracks):
            if id(a) in drop:
                continue
            a_by_t = {round(q["t"], 2): q["pos"] for q in a["points"]}
            for b in tracks[i + 1:]:
                if id(b) in drop:
                    continue
                common = [t for t in (round(q["t"], 2) for q in b["points"]) if t in a_by_t]
                if len(common) < 4:
                    continue
                b_by_t = {round(q["t"], 2): q["pos"] for q in b["points"]}
                close = sum(1 for t in common if math.dist(a_by_t[t], b_by_t[t]) < 2.2)
                colour_ok = True
                if a.get("colours") and b.get("colours"):
                    colour_ok = float(np.linalg.norm(np.median(a["colours"], axis=0) - np.median(b["colours"], axis=0))) < 120
                if colour_ok and close >= max(4, 0.65 * len(common)):
                    drop.add(id(b)); changed = True
        tracks = [t for t in tracks if id(t) not in drop]
    return tracks

def _track_jump_metrics(frames):
    """Dot movement by track ID, never by list position."""
    prev={}; jumps=[]
    for frame in frames:
        cur={}
        for pl in frame.get("players",[]):
            tid=pl["track"]; cur[tid]=pl["pos"]
            if tid in prev:
                pt,ppos=prev[tid]; dt=frame["t"]-pt
                if 0<dt<=1.0: jumps.append(math.dist(ppos,pl["pos"]))
        for tid,pos in cur.items(): prev[tid]=(frame["t"],pos)
    return {"max_jump_m":round(max(jumps,default=0),2),
            "mean_jump_m":round(float(np.mean(jumps)),3) if jumps else 0,
            "jump_samples":len(jumps)}


def build_2d_frames(tracks, frames_out):
    """Uniform 2D timeline interpolated per track ID.

    A dot is always the same track ID. Gaps up to 2 seconds interpolate
    and fade. A track holds and fades for 0.6 seconds after its last
    point, then disappears instead of teleporting to another player.
    """
    if not frames_out: return []
    times=[f["t"] for f in frames_out]
    diffs=[b-a for a,b in zip(times,times[1:]) if 0.03<b-a<2]
    dt=float(np.median(diffs)) if diffs else 0.2
    dt=min(0.5,max(0.1,dt))
    ball_by_t={round(f["t"],2):f.get("ball") for f in frames_out}
    out=[]; t=times[0]
    series={tr["id"]:(tr,sorted(tr["points"],key=lambda q:q["t"])) for tr in tracks}
    while t<=times[-1]+1e-6:
        players=[]
        for tid,(tr,pts) in series.items():
            if not pts: continue
            alpha=None; pos=None
            if t<pts[0]["t"]:
                if pts[0]["t"]-t<=0.6: pos=pts[0]["pos"]; alpha=max(0.15,1-(pts[0]["t"]-t)/0.6)
            elif t>pts[-1]["t"]:
                if t-pts[-1]["t"]<=0.6: pos=pts[-1]["pos"]; alpha=max(0.15,1-(t-pts[-1]["t"])/0.6)
            else:
                for a,b in zip(pts,pts[1:]):
                    if a["t"]<=t<=b["t"]:
                        gap=b["t"]-a["t"]
                        if gap<=2.0:
                            frac=0 if gap==0 else (t-a["t"])/gap
                            pos=[a["pos"][k]+(b["pos"][k]-a["pos"][k])*frac for k in (0,1)]
                            alpha=1.0 if gap<=0.45 else max(0.35,1-0.45*math.sin(math.pi*frac))
                        elif t-a["t"]<=0.6:
                            pos=a["pos"]; alpha=max(0.15,1-(t-a["t"])/0.6)
                        elif b["t"]-t<=0.6:
                            pos=b["pos"]; alpha=max(0.15,1-(b["t"]-t)/0.6)
                        break
                if pos is None and pts[-1]["t"]==t: pos=pts[-1]["pos"]; alpha=1.0
            if pos is not None:
                players.append({"track":tid,"team":tr.get("team",0),
                                "pos":[round(float(pos[0]),2),round(float(pos[1]),2)],
                                "alpha":round(float(alpha),2)})
        nearest=min(ball_by_t,key=lambda bt:abs(bt-t),default=None)
        ball=ball_by_t.get(nearest) if nearest is not None and abs(nearest-t)<=dt else None
        out.append({"t":round(t,2),"players":players,"ball":ball})
        t=round(t+dt,4)
    return out


def visible_pitch_bounds(tracks, landmarks_norm=None):
    pts=[]
    if landmarks_norm:
        pts += [c["pitch"] for c in landmarks_norm if isinstance(c,dict) and "pitch" in c]
    for tr in tracks:
        pts += [q["pos"] for q in tr.get("points",[])]
    if len(pts)<4: return [0,0,PITCH_W,PITCH_H]
    arr=np.array(pts,dtype=float)
    lo=np.percentile(arr,2,axis=0); hi=np.percentile(arr,98,axis=0)
    pad=np.maximum((hi-lo)*0.12,[4,3]); lo-=pad; hi+=pad
    # Keep a usable minimum window so a box-only clip is zoomed, not microscopic.
    for k,minimum,limit in [(0,42,PITCH_W),(1,30,PITCH_H)]:
        if hi[k]-lo[k]<minimum:
            mid=(hi[k]+lo[k])/2; lo[k]=mid-minimum/2; hi[k]=mid+minimum/2
    lo=np.clip(lo,[0,0],[PITCH_W,PITCH_H]); hi=np.clip(hi,[0,0],[PITCH_W,PITCH_H])
    return [round(float(lo[0]),1),round(float(lo[1]),1),round(float(hi[0]),1),round(float(hi[1]),1)]


def clean_and_smooth_tracks(tracks, frames_out):
    """V12: remove fragments, kill jump outliers, smooth by track ID.

    Median window 5, then EMA. Any step faster than 10 m/s is clamped
    toward the detection instead of teleporting. Short tracks under
    8 points or 1.6 seconds are removed from stats and the 2D render.
    """
    cleaned=[]
    for track in tracks:
        pts=sorted(track["points"],key=lambda q:q["t"])
        deduped=[]
        for pt in pts:
            if deduped and abs(pt["t"]-deduped[-1]["t"])<0.01: continue
            deduped.append({"t":float(pt["t"]),"pos":[float(pt["pos"][0]),float(pt["pos"][1])]})
        if len(deduped)<8 or deduped[-1]["t"]-deduped[0]["t"]<1.6:
            continue
        medians=[]
        for i,pt in enumerate(deduped):
            window=deduped[max(0,i-2):i+3]
            medians.append({"t":pt["t"],"pos":[float(np.median([q["pos"][k] for q in window])) for k in (0,1)]})
        smoothed=[]
        for pt in medians:
            pos=list(pt["pos"])
            if smoothed:
                prev=smoothed[-1]; dt=max(0.05,pt["t"]-prev["t"])
                alpha=1-math.exp(-dt/0.35)
                pos=[prev["pos"][k]+alpha*(pos[k]-prev["pos"][k]) for k in (0,1)]
                step=math.dist(prev["pos"],pos); max_step=10.0*dt
                if step>max_step:
                    pos=[prev["pos"][k]+(pos[k]-prev["pos"][k])*max_step/step for k in (0,1)]
            pos=[min(PITCH_W,max(0,pos[0])),min(PITCH_H,max(0,pos[1]))]
            smoothed.append({"t":pt["t"],"pos":[round(pos[0],2),round(pos[1],2)]})
        track=dict(track); track["points"]=smoothed; cleaned.append(track)
    raw_boxes={}
    for frame in frames_out:
        for pl in frame.get("players",[]):
            if pl.get("box"): raw_boxes.setdefault(pl["track"],[]).append((frame["t"],[float(v) for v in pl["box"]]))
    for track_id,series in list(raw_boxes.items()):
        series=sorted(series); sm=[]
        for i,(t,box) in enumerate(series):
            window=series[max(0,i-1):i+2]
            med=[float(np.median([q[1][k] for q in window])) for k in range(4)]
            if sm: med=[0.55*med[k]+0.45*sm[-1][1][k] for k in range(4)]
            sm.append((t,med))
        raw_boxes[track_id]=sm
    def smoothed_box_at(track_id,t):
        series=raw_boxes.get(track_id) or []
        if not series: return None
        if t<=series[0][0]: return series[0][1] if series[0][0]-t<=1 else None
        if t>=series[-1][0]: return series[-1][1] if t-series[-1][0]<=1 else None
        for (ta,ba),(tb,bb) in zip(series,series[1:]):
            if ta<=t<=tb:
                if tb-ta>2: return ba if t-ta<=0.6 else (bb if tb-t<=0.6 else None)
                frac=0 if tb==ta else (t-ta)/(tb-ta)
                return [ba[k]+(bb[k]-ba[k])*frac for k in range(4)]
        return None
    by_time={}
    for track in cleaned:
        for pt in track["points"]:
            entry={"track":track["id"],"pos":pt["pos"]}
            box=smoothed_box_at(track["id"],pt["t"])
            if box: entry["box"]=[round(v,1) for v in box]
            by_time.setdefault(round(pt["t"],2),[]).append(entry)
    new_frames=[]
    for frame in frames_out:
        players=list(by_time.get(round(frame["t"],2),[]))
        new_frames.append({"t":frame["t"],"players":players,"ball":frame.get("ball"),
                           "ball_px":frame.get("ball_px"),"cam_h":frame.get("cam_h")})
    return cleaned,new_frames


def calibration_spread(landmarks_norm, homography=None, width=960, height=540):
    """Check whether landmarks can make a believable pitch map.

    The failure this catches is the vertical strip: landmarks chosen
    mostly on one line, for example center spot plus halfway line points,
    can make a homography that crushes most players into a narrow strip
    near the center circle. Image spread alone misses that, because the
    clicks can be spread up and down the frame while their pitch points
    all share almost the same pitch x coordinate.
    """
    image_pts = [c["image"] if isinstance(c, dict) else c for c in landmarks_norm]
    pitch_pts = [c["pitch"] for c in landmarks_norm if isinstance(c, dict) and "pitch" in c]
    if len(image_pts) < 2:
        return {"image_width": 0, "image_height": 0, "clustered": True,
                "strip_risk": True, "pitch_x_range": 0, "pitch_y_range": 0,
                "mapped_frame_width_m": 0, "mapped_frame_height_m": 0,
                "warning": "Not enough landmarks to make a pitch map."}
    xs = [q[0] for q in image_pts]; ys = [q[1] for q in image_pts]
    w = round(max(xs) - min(xs), 2); h = round(max(ys) - min(ys), 2)
    pitch_x = round(max(q[0] for q in pitch_pts) - min(q[0] for q in pitch_pts), 1) if pitch_pts else 0
    pitch_y = round(max(q[1] for q in pitch_pts) - min(q[1] for q in pitch_pts), 1) if pitch_pts else 0
    mapped_w = mapped_h = 0.0
    anisotropy = 0.0
    if homography is not None:
        corners = np.array([[[0, 0], [width, 0], [width, height], [0, height]]], dtype=np.float32)
        try:
            mapped = cv2.perspectiveTransform(corners, homography)[0]
            if np.all(np.isfinite(mapped)):
                clipped = np.clip(mapped, [-30, -20], [PITCH_W + 30, PITCH_H + 20])
                mapped_w = round(float(clipped[:, 0].max() - clipped[:, 0].min()), 1)
                mapped_h = round(float(clipped[:, 1].max() - clipped[:, 1].min()), 1)
            # Local stretch at frame center. A very large ratio means one
            # pitch direction is being crushed compared with the other.
            eps = 8.0
            probe = np.array([[[width / 2, height / 2], [width / 2 + eps, height / 2],
                               [width / 2, height / 2 + eps]]], dtype=np.float32)
            pm = cv2.perspectiveTransform(probe, homography)[0]
            if np.all(np.isfinite(pm)):
                jacobian = np.column_stack([(pm[1] - pm[0]) / eps, (pm[2] - pm[0]) / eps])
                singular = np.linalg.svd(jacobian, compute_uv=False)
                if singular[-1] > 1e-9:
                    anisotropy = round(float(singular[0] / singular[-1]), 1)
        except cv2.error:
            pass
    clustered = bool(w < 0.35 or h < 0.22)
    strip_risk = bool((pitch_pts and pitch_x < 30) or (pitch_pts and pitch_y < 18)
                      or anisotropy > 7 or (mapped_w and mapped_w < 32))
    warning = ""
    if strip_risk:
        warning = ("Calibration may crush players into a narrow strip. Your landmarks cover only "
                   f"{pitch_x} m across the pitch length and {pitch_y} m across the width. "
                   "Add visible landmarks far left and far right of the halfway line, 6 to 8 total, "
                   "for example a penalty spot or box line crossing plus a center or halfway landmark.")
    elif clustered:
        warning = "Landmarks are clustered in one part of the frame. Add landmarks spread left, right, near, and far."
    return {"image_width": w, "image_height": h, "clustered": clustered,
            "strip_risk": strip_risk, "pitch_x_range": pitch_x, "pitch_y_range": pitch_y,
            "mapped_frame_width_m": mapped_w, "mapped_frame_height_m": mapped_h,
            "anisotropy": anisotropy, "warning": warning}


def quality_diagnostics(frames_out, tracks, camera_tracked, landmarks_norm, homography=None, width=960, height=540):
    counts = [len(f["players"]) for f in frames_out] or [0]
    avg = float(np.mean(counts))
    with_players = float(np.mean([c > 0 for c in counts]) * 100)
    cam_pct = round(camera_tracked / max(1, len(frames_out)) * 100)
    spread = calibration_spread(landmarks_norm, homography, width, height)
    durations = [t["points"][-1]["t"] - t["points"][0]["t"] for t in tracks] or [0]
    median_duration = round(float(np.median(durations)), 1)
    count_std = round(float(np.std(counts)), 1)
    fragmentation = round(len(tracks) / max(avg, 1.0), 1)
    median_count = float(np.median(counts))
    stable_pct = round(float(np.mean([c >= max(4, median_count * 0.6) for c in counts]) * 100))
    score = 0
    score += min(32, avg / 14 * 32)          # players found
    score += with_players * 0.18             # coverage
    score += min(12, cam_pct / 60 * 12)      # camera tracking
    score += 10 if not spread["clustered"] else 3
    score += min(12, median_duration / 20 * 12)
    score += stable_pct * 0.08               # steady player count
    score += max(0, 8 - max(0, fragmentation - 2) * 2.4)
    score = int(round(max(0, min(100, score))))
    # Hard caps. Fragmentation 8.7 means about nine track pieces per
    # visible player, so it can never be called Good, however many blobs
    # were found. A strip calibration also caps the grade.
    if fragmentation > 6:
        score = min(score, 44)
    elif fragmentation > 4:
        score = min(score, 59)
    elif fragmentation > 3:
        score = min(score, 69)
    if spread.get("strip_risk"):
        score = min(score, 54)
    if len(landmarks_norm) < 6:
        score = min(score, 69)
    grade = "Good" if score >= 70 else "Usable" if score >= 45 else "Poor"
    suggestions = []
    if avg < 6:
        suggestions.append("Few players were found. Try a wider frame time, or analyse a section where more players are visible.")
    if spread.get("warning"):
        suggestions.append(spread["warning"])
    elif spread["clustered"]:
        suggestions.append("Your landmarks are clustered in one part of the frame. Add landmarks spread left, right, near, and far so the pitch map is steadier.")
    if len(landmarks_norm) < 6:
        suggestions.append("Add 6 to 8 visible landmarks if you can. More spread out landmarks usually means a steadier 2D map.")
    if cam_pct < 30:
        suggestions.append("Camera tracking covered few frames. Pick landmarks on clear white lines and avoid frames with lots of players standing on the lines.")
    if fragmentation > 5 and tracks:
        suggestions.append("Many short track fragments were found for the number of players visible. Stats may split one player into several tracks, so treat distance totals carefully.")
    if count_std > max(3.0, avg * 0.45) and avg > 0:
        suggestions.append("The player count jumps a lot between frames. A wider or steadier section usually gives a cleaner count.")
    if median_duration < 5 and tracks:
        suggestions.append("Tracks are short, which means players are being lost and found again. A steadier, wider clip will give cleaner stats.")
    if not suggestions:
        suggestions.append("Detection looks healthy. Check the 2D replay against the video before trusting distance and speed numbers.")
    return {
        "frames_with_players": int(sum(1 for c in counts if c)),
        "frames_with_players_pct": round(with_players),
        "average_players_per_frame": round(avg, 1),
        "calibration_points": len(landmarks_norm),
        "calibration_spread": spread,
        "camera_tracked_frames": camera_tracked,
        "camera_tracked_pct": cam_pct,
        "tracks_kept": len(tracks),
        "median_track_seconds": median_duration,
        "player_count_std": count_std, "stable_frames_pct": stable_pct,
        "track_fragmentation": fragmentation,
        "quality_score": score, "quality_grade": grade,
        "suggestions": suggestions}


def analyse_video(path: Path, landmarks_norm: list[list[float]], progress=None, cancelled=None, calibration_time: float = 0, max_duration: float = 0) -> dict:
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
    width -= width % 2; height -= height % 2
    image_points, pitch_points = [], []
    default_pitch = [[0, 0], [PITCH_W, 0], [PITCH_W, PITCH_H], [0, PITCH_H]]
    for i, c in enumerate(landmarks_norm):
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
    grass_low, grass_high = np.array([32, 35, 25]), np.array([95, 255, 255])
    if ok_ref:
        ref_hsv = cv2.cvtColor(resized(ref_raw), cv2.COLOR_BGR2HSV)
        grass_seed = cv2.inRange(ref_hsv, grass_low, grass_high) > 0
        if grass_seed.sum() > 1000:
            hue = float(np.median(ref_hsv[:, :, 0][grass_seed]))
            sat = float(np.median(ref_hsv[:, :, 1][grass_seed]))
            grass_low = np.array([max(0, hue - 30), max(22, sat - 85), 18])
            grass_high = np.array([min(179, hue + 30), 255, 255])
    current_homography = homography.copy(); camera_tracked = 0; camera_valid = False; last_ball = None
    ball_state = None; ball_vel = [0.0, 0.0]; ball_lost_s = 99.0; ball_found_frames = 0

    hog = None
    if hasattr(cv2, "HOGDescriptor") and hasattr(cv2, "HOGDescriptor_getDefaultPeopleDetector"):
        hog = cv2.HOGDescriptor()
        hog.setSVMDetector(cv2.HOGDescriptor_getDefaultPeopleDetector())
    cap = cv2.VideoCapture(str(path))
    tracks, active, frames_out, next_id = [], [], [], 1
    prev_gray = None; prev_gray_ball = None; prev_cam_h = None; current_cam_h = None
    prev_kp = None; prev_desc = None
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
        cam_updated = False
        # Sequential camera tracking: match this frame to the previous
        # sampled frame, where the pan is small, then compose back to
        # the calibration reference. Matching straight to a far away
        # calibration frame breaks once the camera has panned a lot,
        # because pitch lines repeat and ORB matches the wrong line.
        kp, desc = orb.detectAndCompute(gray, None)
        def match_homography(query_kp, query_desc, train_kp, train_desc):
            if query_desc is None or train_desc is None or len(query_kp) < 20 or len(train_kp) < 20:
                return None
            matches = sorted(matcher.match(query_desc, train_desc), key=lambda m: m.distance)[:200]
            if len(matches) < 18:
                return None
            src_pts = np.float32([query_kp[m.queryIdx].pt for m in matches]).reshape(-1, 1, 2)
            dst_pts = np.float32([train_kp[m.trainIdx].pt for m in matches]).reshape(-1, 1, 2)
            h, inliers = cv2.findHomography(src_pts, dst_pts, cv2.RANSAC, 4.0)
            if h is None or inliers is None or int(inliers.sum()) < 14:
                return None
            return h
        if current_cam_h is not None and prev_desc is not None:
            step_h = match_homography(kp, desc, prev_kp, prev_desc)
            if step_h is not None and sane_camera_step(step_h, width, height):
                candidate_cam = current_cam_h @ step_h
                if sane_camera_step(candidate_cam, width, height, max_shift_frac=1.6):
                    current_cam_h = candidate_cam
                    current_homography = homography @ current_cam_h
                    camera_valid = True; cam_updated = True
        if not cam_updated and current_cam_h is None and ref_desc is not None:
            first_h = match_homography(kp, desc, ref_kp, ref_desc)
            if first_h is not None and sane_camera_step(first_h, width, height, max_shift_frac=1.6):
                current_cam_h = first_h
                current_homography = homography @ current_cam_h
                camera_valid = True; cam_updated = True
        if kp is not None and desc is not None:
            prev_kp, prev_desc = kp, desc
        if not cam_updated and prev_gray is not None and current_cam_h is not None:
            # Optical flow style fallback: phase correlation gives the
            # camera translation between sampled frames when ORB line
            # matching fails, so trails still stick to the field.
            try:
                shift, response = cv2.phaseCorrelate(
                    np.float32(prev_gray), np.float32(gray))
                if response > 0.25 and abs(shift[0]) < width * 0.25 and abs(shift[1]) < height * 0.25:
                    step_h = np.array([[1, 0, -shift[0]], [0, 1, -shift[1]], [0, 0, 1]], dtype=np.float64)
                    if not sane_camera_step(step_h, width, height):
                        raise cv2.error("phase shift too large")
                    current_cam_h = current_cam_h @ step_h
                    current_homography = homography @ current_cam_h
                    camera_valid = True; cam_updated = True
            except cv2.error:
                pass
        if camera_valid:
            camera_tracked += 1
        # Detection ensemble: moving/non-green objects on the grass.
        hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
        green = cv2.inRange(hsv, grass_low, grass_high)
        field = cv2.morphologyEx(green, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
        non_green = cv2.bitwise_not(green)
        bg_raw = cv2.absdiff(gray, background)
        noise = float(np.median(bg_raw))
        bg_thr = int(max(14, min(34, 14 + noise * 1.6)))
        bg_diff = cv2.threshold(bg_raw, bg_thr, 255, cv2.THRESH_BINARY)[1]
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
            diff_raw = cv2.absdiff(gray, aligned_prev)
            motion_noise = float(np.median(diff_raw))
            motion_thr = int(max(11, min(30, 11 + motion_noise * 2.0)))
            frame_diff = cv2.threshold(diff_raw, motion_thr, 255, cv2.THRESH_BINARY)[1]
        prev_gray_ball = prev_gray
        prev_gray = gray; prev_cam_h = current_cam_h
        # Players move relative to the pitch; pitch lines mostly cancel out
        # after camera alignment. Keep non-green moving blobs only.
        motion_mask = cv2.bitwise_and(non_green, frame_diff)
        strong_bg = cv2.threshold(bg_raw, min(255, bg_thr + 12), 255, cv2.THRESH_BINARY)[1]
        stationary_mask = cv2.bitwise_and(non_green, strong_bg)
        mask = cv2.bitwise_or(motion_mask, cv2.morphologyEx(stationary_mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8)))
        # Long dark shadows are usually low value and grass hued. Removing
        # them reduces fake wide blobs beside players on sunny days.
        shadow = cv2.inRange(hsv, np.array([grass_low[0], 18, 0]), np.array([grass_high[0], 150, 68]))
        mask = cv2.bitwise_and(mask, cv2.bitwise_not(cv2.dilate(shadow, np.ones((3, 3), np.uint8))))
        mask = cv2.bitwise_and(mask, cv2.dilate(field, np.ones((9, 9), np.uint8)))
        # Long thin line paint only. A tall player also contains a
        # vertical kernel, so keep only line components that are thin
        # across their short side, never whole player blobs.
        def thin_lines(opened, horizontal):
            keep = np.zeros_like(opened)
            contours, _ = cv2.findContours(opened, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            for c in contours:
                x, y, w, h = cv2.boundingRect(c)
                if (horizontal and h <= 7 and w >= 31) or (not horizontal and w <= 7 and h >= 31):
                    cv2.drawContours(keep, [c], -1, 255, -1)
            return keep
        horiz = thin_lines(cv2.morphologyEx(non_green, cv2.MORPH_OPEN,
                           cv2.getStructuringElement(cv2.MORPH_RECT, (31, 1))), True)
        vert = thin_lines(cv2.morphologyEx(non_green, cv2.MORPH_OPEN,
                          cv2.getStructuringElement(cv2.MORPH_RECT, (1, 31))), False)
        line_mask = cv2.dilate(cv2.bitwise_or(horiz, vert), np.ones((3, 3), np.uint8))
        mask = cv2.bitwise_and(mask, cv2.bitwise_not(line_mask))
        # Remove long thin pitch lines: players are compact vertical blobs.
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (3, 7)))
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        detections = []
        min_area = max(16, width * height * 0.000028); max_area = width * height * 0.06
        def add_detection(x, y, w, h, score):
            # Plausible player size for where the feet are in the frame.
            # Far players near the top are small, near players at the
            # bottom are larger. Long shadows and sideline clutter often
            # fail this shape test.
            feet_y_frac = (y + h) / max(height, 1)
            min_h = height * (0.008 + 0.014 * feet_y_frac)
            max_h = height * (0.16 + 0.30 * feet_y_frac)
            if h < min_h or h > max_h:
                return
            if w > h * 1.35:
                return
            # Shadow check inside the box: dark, grass hued pixels with
            # low value are mostly shadow, not a jersey.
            crop_hsv = hsv[max(0, int(y)):int(y + h), max(0, int(x)):int(x + w)]
            if crop_hsv.size and h < 30 and w < 24:
                white_frac = float(((crop_hsv[:, :, 1] < 85) & (crop_hsv[:, :, 2] > 175)).mean())
                if white_frac > 0.5:
                    return  # small round white blob: the ball, not a player
            if crop_hsv.size:
                shadow_px = ((crop_hsv[:, :, 2] < 62) &
                             (crop_hsv[:, :, 0] >= grass_low[0]) &
                             (crop_hsv[:, :, 0] <= grass_high[0]))
                shadow_frac = float(shadow_px.mean())
                if shadow_frac > 0.78:
                    return
                score -= shadow_frac * 1.6
            feet = np.array([[[x + w / 2, y + h]]], dtype=np.float32)
            mapped = cv2.perspectiveTransform(feet, current_homography)[0][0]
            if -18 <= mapped[0] <= PITCH_W + 18 and -12 <= mapped[1] <= PITCH_H + 12:
                detections.append({"pos": [round(float(np.clip(mapped[0], 0, PITCH_W)), 2),
                                           round(float(np.clip(mapped[1], 0, PITCH_H)), 2)],
                                   "box": [int(x), int(y), int(w), int(h)], "score": round(float(score), 2),
                                   "colour": jersey_colour(frame, int(x), int(y), int(w), int(h)).tolist()})
        raw_boxes = []
        for c in contours:
            x, y, w, h = cv2.boundingRect(c); area = cv2.contourArea(c)
            if not (min_area <= area <= max_area and h > height * 0.011):
                continue
            extent = area / max(1, w * h)
            hull_area = cv2.contourArea(cv2.convexHull(c)) or 1
            solidity = area / hull_area
            aspect = h / max(w, 1)
            if extent < 0.11 or solidity < 0.28:
                continue
            score = min(3.0, area / max(min_area, 1)) + min(1.5, aspect) + extent + solidity
            if w > h * 1.45 and w > 54:
                # Two players merged into one wide blob: split into halves.
                raw_boxes.append([x, y, w // 2, h, score])
                raw_boxes.append([x + w // 2, y, w - w // 2, h, score])
            elif aspect > 0.52:
                raw_boxes.append([x, y, w, h, score])
        # Merge head, torso, and leg fragments stacked in one column.
        raw_boxes.sort(key=lambda b: (b[0], b[1]))
        merged_boxes = []
        for box in raw_boxes:
            merged = False
            for other in merged_boxes:
                overlap = max(0, min(box[0] + box[2], other[0] + other[2]) - max(box[0], other[0]))
                vertical_gap = max(box[1] - (other[1] + other[3]), other[1] - (box[1] + box[3]))
                if max(box[3], other[3]) < height * 0.07 and overlap > 0.65 * min(box[2], other[2]) and 0 <= vertical_gap < 0.25 * max(box[3], other[3]):
                    x0, y0 = min(box[0], other[0]), min(box[1], other[1])
                    x1 = max(box[0] + box[2], other[0] + other[2])
                    y1 = max(box[1] + box[3], other[1] + other[3])
                    other[:] = [x0, y0, x1 - x0, y1 - y0, max(box[4], other[4]) + 0.2]
                    merged = True; break
            if not merged:
                merged_boxes.append(box)
        for x, y, w, h, score in merged_boxes:
            add_detection(x, y, w, h, score)
        # HOG people detector as a second opinion on some frames. It helps
        # on real footage when motion masks miss a standing player. It is
        # not a neural network and it never replaces the motion ensemble.
        if hog is not None and sampled % 3 == 1:
            try:
                hog_boxes, hog_weights = hog.detectMultiScale(
                    frame, winStride=(8, 8), padding=(8, 8), scale=1.06)
                for (hx, hy, hw, hh), weight in zip(hog_boxes, hog_weights):
                    if hh > height * 0.05 and float(weight) > 0.35:
                        add_detection(int(hx), int(hy), int(hw), int(hh), 2.0 + float(weight))
            except cv2.error:
                pass
        detections = suppress_duplicates(detections)
        t = round(frame_no / fps, 2)
        active = [tr for tr in active if t - tr["points"][-1]["t"] <= 6.0]
        # Global greedy matching: closest detection-track pairs first, with
        # velocity prediction and a small jersey colour bonus. This reduces
        # identity swaps when players cross.
        pairs = []
        for di, det in enumerate(detections):
            for track in active:
                last = track["points"][-1]
                predicted = last["pos"]
                if len(track["points"]) >= 2:
                    prev = track["points"][-2]; dt = max(0.1, last["t"] - prev["t"])
                    gap = min(2.0, t - last["t"])
                    vx = (last["pos"][0] - prev["pos"][0]) / dt
                    vy = (last["pos"][1] - prev["pos"][1]) / dt
                    speed = math.hypot(vx, vy)
                    if speed > 11:
                        vx, vy = vx / speed * 11, vy / speed * 11
                    predicted = [last["pos"][0] + vx * gap, last["pos"][1] + vy * gap]
                dist = math.dist(predicted, det["pos"])
                if track["colours"]:
                    colour_dist = float(np.linalg.norm(np.array(det["colour"]) - np.median(track["colours"], axis=0)))
                    dist += min(3.0, colour_dist / 90.0)
                if dist < 14.0:
                    pairs.append((dist, di, track["id"]))
        pairs.sort()
        det_to_track, used_tracks = {}, set()
        track_by_id = {tr["id"]: tr for tr in active}
        for dist, di, tid in pairs:
            if di in det_to_track or tid in used_tracks:
                continue
            det_to_track[di] = track_by_id[tid]; used_tracks.add(tid)
        frame_players = []
        for di, det in enumerate(detections):
            best = det_to_track.get(di)
            if best is None:
                best = {"id": next_id, "points": [], "colours": []}; next_id += 1
                tracks.append(best); active.append(best)
            best["points"].append({"t": t, "pos": det["pos"]})
            if len(best["colours"]) < 40 and len(best["points"]) % 10 == 1:
                best["colours"].append(det["colour"])
            frame_players.append({"track": best["id"], "pos": det["pos"], "box": det["box"]})
        sample_dt = step / fps
        predicted = None
        if ball_state is not None and ball_lost_s <= 1.0:
            predicted = [ball_state[k] + ball_vel[k] * sample_dt for k in (0, 1)]
        found_px = detect_ball(frame, prev_gray_ball, predicted)
        ball_px = None
        if found_px is not None:
            if predicted is not None and math.dist(found_px, predicted) > 150:
                found_px = None  # jump to a line marking, not the ball
        if found_px is not None:
            if ball_state is not None and ball_lost_s <= 1.0:
                raw_vel = [(found_px[k] - ball_state[k]) / max(sample_dt, 0.05) for k in (0, 1)]
                ball_vel = [0.55 * ball_vel[k] + 0.45 * raw_vel[k] for k in (0, 1)]
                ball_px = [0.45 * ball_state[k] + 0.55 * found_px[k] for k in (0, 1)]
            else:
                ball_vel = [0.0, 0.0]; ball_px = list(found_px)
            ball_state = list(ball_px); ball_lost_s = 0.0; ball_found_frames += 1
        else:
            ball_lost_s += sample_dt
            if ball_state is not None and ball_lost_s <= 0.4:
                ball_state = [ball_state[k] + ball_vel[k] * sample_dt for k in (0, 1)]
                ball_px = list(ball_state)  # brief coast, then honestly lost
            else:
                ball_state = None; ball_vel = [0.0, 0.0]
        last_ball = ball_px; ball = None
        if ball_px:
            mapped = cv2.perspectiveTransform(np.array([[ball_px]], dtype=np.float32), current_homography)[0][0]
            if 0 <= mapped[0] <= PITCH_W and 0 <= mapped[1] <= PITCH_H:
                ball = [round(float(mapped[0]), 2), round(float(mapped[1]), 2)]
            else:
                ball_px = None
        frames_out.append({"t": t, "players": frame_players, "ball": ball,
                           "ball_px": [round(float(ball_px[0]), 1), round(float(ball_px[1]), 1)] if ball_px else None,
                           "cam_h": [[round(float(v), 6) for v in row] for row in current_cam_h] if current_cam_h is not None else None})
        if progress and sampled % 50 == 0:
            elapsed = time.time() - started
            progress(min(99, round(sampled / expected * 100)), sampled, expected,
                     round(elapsed / max(sampled, 1) * max(expected - sampled, 0)))
        frame_no += 1
    cap.release()
    if progress:
        progress(100, sampled, expected, 0)
    tracks = merge_overlapping_tracks(stitch_tracks(tracks))
    tracks = stitch_tracks(tracks)
    tracks, frames_out = clean_and_smooth_tracks(tracks, frames_out)
    assign_teams(tracks)
    result = build_result(info, tracks, frames_out, source=path.name, landmarks_norm=landmarks_norm)
    result["diagnostics"] = quality_diagnostics(frames_out, tracks, camera_tracked, landmarks_norm, homography, width, height)
    result["diagnostics"].update(result.get("jump_metrics_2d", {}))
    result["analysis"] = {"sample_fps": sample_fps, "sampled_frames": sampled, "ball_found_frames": ball_found_frames, "camera_compensated_frames": camera_tracked,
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


def build_result(info, tracks, frames_out, source="demo", landmarks_norm=None) -> dict:
    team_of = {t["id"]: t.get("team", 0) for t in tracks}
    for frame in frames_out:
        for p in frame["players"]:
            p["team"] = team_of.get(p["track"], 0)
    players = []
    for track in tracks:
        pts = track["points"]
        if not pts: continue
        distance, speeds = 0.0, []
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
            "id": track["id"], "name": f"Track {track['id']}", "jersey_number": "", "team": track.get("team", 0),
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
            if math.dist(nearest["pos"], frame["ball"]) < 4 and nearest["team"] in (0, 1):
                possession[nearest["team"]] += 1
    teams_out = []
    for team in (0, 1):
        rows = team_frames[team]
        def avg(key): return round(float(np.mean([r[key] for r in rows])), 1) if rows else 0
        teams_out.append({"team": team, "name": "Blue" if team == 0 else "White",
                          "space_control_pct": round(float(np.mean([c[team] for c in controls])), 1) if controls else 50,
                          "avg_pos": [avg("avg_x"), avg("avg_y")], "width_m": avg("width"),
                          "length_m": avg("length"), "line_height_m": avg("line"),
                          # No ball ownership observed means unknown, shown as 50/50
                          # rather than 0 percent for both teams.
                          "possession_est_pct": round(possession[team] / sum(possession) * 100, 1) if sum(possession) else 50.0})
    frames_2d = build_2d_frames(tracks, frames_out)
    passes = pass_metrics(detect_pass_events(frames_out), team_of)
    return {"id": uuid.uuid4().hex[:10], "created": int(time.time()), "source": source, "version": VERSION,
            "video": info, "players": sorted(players, key=lambda p: -p["distance_m"]),
            "teams": teams_out, "frames": frames_out, "frames_2d": frames_2d,
            "visible_bounds": visible_pitch_bounds(tracks, landmarks_norm),
            "jump_metrics_2d": _track_jump_metrics(frames_2d), "events": [],
            "passes": passes["events"], "pass_metrics": {k: v for k, v in passes.items() if k != "events"},
            "possession_sequences": possession_sequences(passes["events"]),
            "pass_thirds": pass_thirds(passes["events"]),
            "progressive_passes": progressive_passes(passes["events"]),
            "switch_of_play_passes": switch_of_play_passes(passes["events"]),
            "pass_length_distribution": pass_length_distribution(passes["events"]),
            "pass_direction_split": pass_direction_split(passes["events"]),
            "pass_network": pass_network(passes["events"]),
            "pass_tempo": pass_tempo(passes["events"],
                                     clip_duration_s=(info or {}).get("duration")),
            "penalty_box_entries": penalty_box_entries(passes["events"]),
            "pass_completion_by_length":
                pass_completion_by_length(passes["events"]),
            "pass_completion_by_direction":
                pass_completion_by_direction(passes["events"]),
            "pass_completion_by_third":
                pass_completion_by_third(passes["events"]),
            "pass_completion_by_channel":
                pass_completion_by_channel(passes["events"]),
            "pass_completion_by_phase":
                pass_completion_by_phase(
                    passes["events"],
                    clip_duration_s=(info or {}).get("duration")),
            "pass_streaks": pass_streaks(passes["events"]),
            "pass_speed_distribution":
                pass_speed_distribution(passes["events"]),
            "team_compactness": team_compactness(frames_out),
            "team_stretch": team_stretch(frames_out),
            "team_centroid": team_centroid(frames_out),
            "opponent_pressure": opponent_pressure(frames_out),
            "teammate_support": teammate_support(frames_out),
            "pitch_channel_occupancy":
                pitch_channel_occupancy(frames_out),
            "ball_side_overload":
                ball_side_overload(frames_out),
            "pitch_third_occupancy":
                pitch_third_occupancy(frames_out),
            "visible_line_gap":
                visible_line_gap(frames_out),
            "visible_centroid_separation":
                visible_centroid_separation(frames_out),
            "visible_hull_area":
                visible_hull_area(frames_out),
            "visible_core_spread":
                visible_core_spread(frames_out),
            "visible_pairwise_spacing":
                visible_pairwise_spacing(frames_out),
            "visible_ball_proximity":
                visible_ball_proximity(frames_out),
            "ball_track_audit": ball_track_audit(frames_out),
            "player_track_audit":
                player_track_audit(frames_out),
            "frame_sampling_audit":
                frame_sampling_audit(frames_out),
            "detection_count_stability_audit":
                detection_count_stability_audit(frames_out),
            "pitch_bounds_audit":
                pitch_bounds_audit(frames_out),
            "player_motion_audit":
                player_motion_audit(frames_out),
            "coincident_track_audit":
                coincident_track_audit(frames_out),
            "frozen_position_audit":
                frozen_position_audit(frames_out),
            "direction_reversal_audit":
                direction_reversal_audit(frames_out),
            "player_acceleration_audit":
                player_acceleration_audit(frames_out),
            "team_count_balance_audit":
                team_count_balance_audit(frames_out),
            "boundary_clamp_audit":
                boundary_clamp_audit(frames_out),
            "ball_ownership_margin_audit":
                ball_ownership_margin_audit(frames_out),
            "possession_estimate_margin_audit":
                possession_estimate_margin_audit(frames_out)}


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
    if Path(file.filename).suffix.lower() not in (".mp4", ".mov", ".avi", ".mkv", ".webm", ".m4v"):
        return jsonify(error="That does not look like a video file. Use mp4, mov, avi, mkv or webm."), 400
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


@app.get("/api/suggest-landmarks")
def suggest_landmarks():
    """Suggest white line crossing points. Suggestions only: the user still
    chooses which named landmark each point is, because the app cannot know
    whether a crossing is a penalty box crossing or a halfway line point."""
    path = UPLOADS / Path(request.args.get("file", "")).name
    if not path.exists():
        return jsonify(error="Upload the video again."), 404
    cap = cv2.VideoCapture(str(path)); fps = cap.get(cv2.CAP_PROP_FPS) or 30
    cap.set(cv2.CAP_PROP_POS_FRAMES, int(float(request.args.get("t", 0)) * fps))
    ok, frame = cap.read(); cap.release()
    if not ok:
        return jsonify(error="Could not load that frame."), 400
    h, w = frame.shape[:2]
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    white = cv2.inRange(hsv, np.array([0, 0, 185]), np.array([180, 65, 255]))
    edges = cv2.Canny(white, 50, 150)
    lines = cv2.HoughLinesP(edges, 1, np.pi / 180, threshold=max(35, w // 16),
                            minLineLength=max(40, w // 14), maxLineGap=18)
    segments = []
    if lines is not None:
        for x1, y1, x2, y2 in np.array(lines).reshape(-1, 4):
            angle = abs(math.degrees(math.atan2(y2 - y1, x2 - x1))) % 180
            segments.append((x1, y1, x2, y2, angle))
    points = []
    for i, a in enumerate(segments):
        for b in segments[i + 1:]:
            if abs(a[4] - b[4]) < 25 or abs(abs(a[4] - b[4]) - 180) < 25:
                continue
            # Line intersection
            x1, y1, x2, y2, _ = a; x3, y3, x4, y4, _ = b
            den = (x1 - x2) * (y3 - y4) - (y1 - y2) * (x3 - x4)
            if abs(den) < 1e-6:
                continue
            t = ((x1 - x3) * (y3 - y4) - (y1 - y3) * (x3 - x4)) / den
            px, py = x1 + t * (x2 - x1), y1 + t * (y2 - y1)
            if 0 <= px < w and 0 <= py < h:
                points.append((px / w, py / h))
    # Fallback suggestions: ends of long white lines and small white spots
    # are often useful landmarks even when no crossing is detected.
    for x1, y1, x2, y2, _angle in segments:
        points.append((x1 / w, y1 / h)); points.append((x2 / w, y2 / h))
    contours, _ = cv2.findContours(white, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    for c in contours:
        area = cv2.contourArea(c); x, y, cw, ch = cv2.boundingRect(c)
        if 20 <= area <= 900 and 0.5 <= cw / max(ch, 1) <= 2.0:
            points.append(((x + cw / 2) / w, (y + ch / 2) / h))
    clustered = []
    for px, py in points:
        for c in clustered:
            if math.dist((px, py), (c[0], c[1])) < 0.045:
                c[2] += 1; break
        else:
            clustered.append([px, py, 1])
    clustered.sort(key=lambda c: -c[2])
    selected = []
    for c in clustered:
        if all(math.dist((c[0], c[1]), (q[0], q[1])) >= 0.09 for q in selected):
            selected.append(c)
        if len(selected) >= 12:
            break
    for c in clustered:
        if len(selected) >= 12:
            break
        if c not in selected:
            selected.append(c)
    return jsonify(points=[{"x": round(c[0], 3), "y": round(c[1], 3), "strength": c[2]}
                           for c in selected[:12]])


@app.post("/api/analyse")
def analyse():
    body = request.get_json(force=True)
    path = UPLOADS / Path(body.get("file", "")).name
    clicked = body.get("landmarks") or []
    if not path.exists():
        return jsonify(error="Upload the video again."), 400
    if len(clicked) < 4:
        return jsonify(error="Click at least four calibration points first."), 400
    try:
        result = analyse_video(path, clicked, calibration_time=float(body.get("calibration_time", 0)), max_duration=float(body.get("max_duration", 0)))
    except Exception as exc:
        return jsonify(error=str(exc)), 400
    save_result(result)
    return jsonify(result)


JOBS = {}

@app.post("/api/analyse/start")
def analyse_start():
    body = request.get_json(force=True)
    path = UPLOADS / Path(body.get("file", "")).name
    clicked = body.get("landmarks") or []
    if not path.exists():
        return jsonify(error="Upload the video again."), 400
    if len(clicked) < 4:
        return jsonify(error="Click at least four calibration points first."), 400
    job_id = uuid.uuid4().hex[:10]
    job = {"status": "running", "percent": 0, "sampled": 0, "expected": 0,
           "eta_s": None, "cancel": False, "result": None, "error": None}
    JOBS[job_id] = job
    def run():
        try:
            result = analyse_video(
                path, clicked,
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
            pm = r.get("pass_metrics") or {}
            rows.append({"id": r["id"], "source": r["source"], "created": r["created"], "players": len(r["players"]),
                         "version": r.get("version"), "passes_attempted": pm.get("attempted"),
                         "pass_completion_pct": pm.get("completion_pct")})
        except Exception:
            pass
    return jsonify(rows)


@app.get("/api/library")
def library():
    results = []
    for path in DATA.glob("*.json"):
        try:
            results.append(json.loads(path.read_text()))
        except Exception:
            pass
    return jsonify(library_summary(results))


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
        writer.writerow([e.get("type", ""), e.get("team", ""), e.get("player", ""), e.get("t", "")])
    writer.writerow([]); writer.writerow(["pass", "from_track", "to_track", "outcome", "length_m_est", "forward_m_est", "t_start_s", "t_end_s"])
    for e in result.get("passes", []):
        writer.writerow(["pass", e.get("from", ""), e.get("to", ""), e.get("outcome", ""), e.get("length_m", ""), e.get("forward_m", ""), e.get("t_start", ""), e.get("t_end", "")])
    seqs = (result.get("possession_sequences") or {}).get("sequences", [])
    writer.writerow([]); writer.writerow(["possession_sequence", "team", "passes", "players", "net_x_change_m_est", "t_start_s", "t_end_s"])
    for q in seqs:
        writer.writerow(["possession_sequence", q.get("team", ""), q.get("passes", ""),
                         " ".join(str(x) for x in q.get("players", [])), q.get("net_x_change_m", ""),
                         q.get("t_start", ""), q.get("t_end", "")])
    prog = result.get("progressive_passes") or {}
    if prog:
        writer.writerow([]); writer.writerow(["progressive_passes", "team", "completed", "progressive", "progressive_share_pct", "avg_x_gain_m_est", "min_x_gain_m", "direction_known"])
        for q in prog.get("teams", []):
            writer.writerow(["progressive_passes", q.get("team", ""), q.get("completed", ""),
                             q.get("progressive", ""), q.get("progressive_share_pct", ""),
                             q.get("avg_x_gain_m", ""), prog.get("min_x_gain_m", ""),
                             prog.get("direction_known", "")])
    sw = result.get("switch_of_play_passes") or {}
    if sw:
        writer.writerow([]); writer.writerow(["switch_of_play_passes", "team", "completed", "switches", "switch_share_pct", "avg_lateral_shift_m_est", "switches_to_low_y", "switches_to_high_y", "min_lateral_shift_m"])
        for q in sw.get("teams", []):
            writer.writerow(["switch_of_play_passes", q.get("team", ""), q.get("completed", ""),
                             q.get("switches", ""), q.get("switch_share_pct", ""),
                             q.get("avg_lateral_shift_m", ""), q.get("switches_to_low_y", ""),
                             q.get("switches_to_high_y", ""), sw.get("min_lateral_shift_m", "")])
    dist = result.get("pass_length_distribution") or {}
    if dist:
        writer.writerow([]); writer.writerow(["pass_length_distribution", "bucket", "min_m", "max_m", "count", "share_pct", "team0_count", "team1_count", "longest_m_est"])
        for q in dist.get("buckets", []):
            teams = q.get("teams") or [0, 0]
            writer.writerow(["pass_length_distribution", q.get("label", ""),
                             q.get("min_m", ""), q.get("max_m", ""),
                             q.get("count", ""), q.get("share_pct", ""),
                             teams[0] if len(teams) > 0 else "",
                             teams[1] if len(teams) > 1 else "",
                             dist.get("longest_m", "")])
    split = result.get("pass_direction_split") or {}
    if split:
        writer.writerow([]); writer.writerow(["pass_direction_split", "team", "completed", "toward_high_x", "toward_low_x", "sideways", "toward_high_x_share_pct", "toward_low_x_share_pct", "sideways_share_pct", "forward", "backward", "forward_share_pct", "backward_share_pct", "no_net_movement", "direction_known"])
        for q in split.get("teams", []):
            writer.writerow(["pass_direction_split", q.get("team", ""), q.get("completed", ""),
                             q.get("toward_high_x", ""), q.get("toward_low_x", ""),
                             q.get("sideways", ""), q.get("toward_high_x_share_pct", ""),
                             q.get("toward_low_x_share_pct", ""), q.get("sideways_share_pct", ""),
                             q.get("forward", ""), q.get("backward", ""),
                             q.get("forward_share_pct", ""), q.get("backward_share_pct", ""),
                             q.get("no_net_movement", ""), split.get("direction_known", "")])
    network = result.get("pass_network") or {}
    if network:
        writer.writerow([]); writer.writerow(["pass_network", "from_track", "to_track", "team", "passes", "share_pct", "completed_passes", "distinct_connections", "repeat_connections", "hub_track", "hub_total_involvements"])
        hub = network.get("hub_player") or {}
        for q in network.get("connections", []):
            writer.writerow(["pass_network", q.get("from_track", ""), q.get("to_track", ""),
                             q.get("team", ""), q.get("passes", ""), q.get("share_pct", ""),
                             network.get("completed_passes", ""),
                             network.get("distinct_connections", ""),
                             network.get("repeat_connections", ""),
                             hub.get("track", ""), hub.get("total", "")])
    tempo = result.get("pass_tempo") or {}
    if tempo:
        writer.writerow([]); writer.writerow(["pass_tempo", "team", "completed_timed", "first_pass_s", "last_pass_s", "median_gap_s", "mean_gap_s", "longest_gap_s", "median_tempo_passes_per_min", "clip_passes_per_min", "clip_duration_s"])
        for q in [dict(tempo, team="overall")] + list(tempo.get("teams", [])):
            writer.writerow(["pass_tempo", q.get("team", ""), q.get("completed_timed", ""),
                             q.get("first_pass_s", ""), q.get("last_pass_s", ""),
                             q.get("median_gap_s", ""), q.get("mean_gap_s", ""),
                             q.get("longest_gap_s", ""),
                             q.get("median_tempo_passes_per_min", ""),
                             q.get("clip_passes_per_min", ""),
                             tempo.get("clip_duration_s", "")])
    box = result.get("penalty_box_entries") or {}
    if box:
        writer.writerow([]); writer.writerow(["penalty_box_entries", "team", "completed", "entries", "entry_share_pct", "low_x_entries", "high_x_entries", "ended_in_box", "attacking_box_entries", "direction_known"])
        for q in [dict(box, team="overall", completed=box.get("completed_with_positions"))] + list(box.get("teams", [])):
            writer.writerow(["penalty_box_entries", q.get("team", ""), q.get("completed", ""),
                             q.get("entries", ""), q.get("entry_share_pct", ""),
                             q.get("low_x_entries", ""), q.get("high_x_entries", ""),
                             q.get("ended_in_box", ""),
                             q.get("attacking_box_entries", ""),
                             box.get("direction_known", "")])
    by_length = result.get("pass_completion_by_length") or {}
    if by_length:
        writer.writerow([]); writer.writerow(["pass_completion_by_length", "team", "bucket", "attempted", "completed", "intercepted", "completion_pct", "small_sample", "short_completion_pct", "long_plus_attempted", "long_plus_completion_pct", "drop_off_pct_points", "unknown_excluded"])
        for q in [dict(by_length, team="overall")] + list(by_length.get("teams", [])):
            for brow in q.get("buckets", []):
                writer.writerow(["pass_completion_by_length", q.get("team", ""),
                                 brow.get("bucket", ""), brow.get("attempted", ""),
                                 brow.get("completed", ""), brow.get("intercepted", ""),
                                 brow.get("completion_pct", ""), brow.get("small_sample", ""),
                                 q.get("short_completion_pct", ""),
                                 q.get("long_plus_attempted", ""),
                                 q.get("long_plus_completion_pct", ""),
                                 q.get("drop_off_pct_points", ""),
                                 by_length.get("unknown_excluded", "")])
    by_direction = result.get("pass_completion_by_direction") or {}
    if by_direction:
        writer.writerow([]); writer.writerow(["pass_completion_by_direction", "team", "direction", "attempted", "completed", "intercepted", "completion_pct", "share_pct", "small_sample", "forward_attempted", "forward_share_pct", "forward_completion_pct", "lateral_completion_pct", "backward_attempted", "backward_share_pct", "backward_completion_pct", "forward_minus_backward_completion_pct_points", "unknown_excluded", "direction_known"])
        for q in [dict(by_direction, team="overall")] + list(by_direction.get("teams", [])):
            for drow in q.get("directions", []):
                writer.writerow(["pass_completion_by_direction", q.get("team", ""),
                                 drow.get("direction", ""), drow.get("attempted", ""),
                                 drow.get("completed", ""), drow.get("intercepted", ""),
                                 drow.get("completion_pct", ""), drow.get("share_pct", ""),
                                 drow.get("small_sample", ""),
                                 q.get("forward_attempted", ""),
                                 q.get("forward_share_pct", ""),
                                 q.get("forward_completion_pct", ""),
                                 q.get("lateral_completion_pct", ""),
                                 q.get("backward_attempted", ""),
                                 q.get("backward_share_pct", ""),
                                 q.get("backward_completion_pct", ""),
                                 q.get("forward_minus_backward_completion_pct_points", ""),
                                 by_direction.get("unknown_excluded", ""),
                                 by_direction.get("direction_known", "")])
    by_third = result.get("pass_completion_by_third") or {}
    if by_third:
        writer.writerow([]); writer.writerow(["pass_completion_by_third", "team", "third", "attempted", "completed", "intercepted", "completion_pct", "share_pct", "small_sample", "low_x_completion_pct", "middle_completion_pct", "high_x_completion_pct", "high_minus_low_completion_pct_points", "unknown_excluded"])
        for q in [dict(by_third, team="overall")] + list(by_third.get("teams", [])):
            for trow in q.get("thirds", []):
                writer.writerow(["pass_completion_by_third", q.get("team", ""),
                                 trow.get("third", ""), trow.get("attempted", ""),
                                 trow.get("completed", ""), trow.get("intercepted", ""),
                                 trow.get("completion_pct", ""), trow.get("share_pct", ""),
                                 trow.get("small_sample", ""),
                                 q.get("low_x_completion_pct", ""),
                                 q.get("middle_completion_pct", ""),
                                 q.get("high_x_completion_pct", ""),
                                 q.get("high_minus_low_completion_pct_points", ""),
                                 by_third.get("unknown_excluded", "")])
    by_channel = result.get("pass_completion_by_channel") or {}
    if by_channel:
        writer.writerow([]); writer.writerow(["pass_completion_by_channel", "team", "channel", "attempted", "completed", "intercepted", "completion_pct", "share_pct", "small_sample", "central_completion_pct", "wide_attempted", "wide_completion_pct", "central_minus_wide_completion_pct_points", "unknown_excluded"])
        for q in [dict(by_channel, team="overall")] + list(by_channel.get("teams", [])):
            for crow in q.get("channels", []):
                writer.writerow(["pass_completion_by_channel", q.get("team", ""),
                                 crow.get("channel", ""), crow.get("attempted", ""),
                                 crow.get("completed", ""), crow.get("intercepted", ""),
                                 crow.get("completion_pct", ""), crow.get("share_pct", ""),
                                 crow.get("small_sample", ""),
                                 q.get("central_completion_pct", ""),
                                 q.get("wide_attempted", ""),
                                 q.get("wide_completion_pct", ""),
                                 q.get("central_minus_wide_completion_pct_points", ""),
                                 by_channel.get("unknown_excluded", "")])
    by_phase = result.get("pass_completion_by_phase") or {}
    if by_phase:
        writer.writerow([]); writer.writerow(["pass_completion_by_phase", "team", "phase", "phase_start_s", "phase_end_s", "attempted", "completed", "intercepted", "completion_pct", "share_pct", "small_sample", "first_completion_pct", "final_completion_pct", "final_minus_first_completion_pct_points", "unknown_excluded", "untimed_excluded", "phase_basis"])
        for q in [dict(by_phase, team="overall")] + list(by_phase.get("teams", [])):
            for prow in q.get("phases", []):
                writer.writerow(["pass_completion_by_phase", q.get("team", ""),
                                 prow.get("phase", ""), prow.get("start_s", ""),
                                 prow.get("end_s", ""), prow.get("attempted", ""),
                                 prow.get("completed", ""),
                                 prow.get("intercepted", ""),
                                 prow.get("completion_pct", ""),
                                 prow.get("share_pct", ""),
                                 prow.get("small_sample", ""),
                                 q.get("first_completion_pct", ""),
                                 q.get("final_completion_pct", ""),
                                 q.get("final_minus_first_completion_pct_points", ""),
                                 by_phase.get("unknown_excluded", ""),
                                 by_phase.get("untimed_excluded", ""),
                                 by_phase.get("phase_basis", "")])
    streaks = result.get("pass_streaks") or {}
    if streaks:
        writer.writerow([]); writer.writerow(["pass_streaks", "team", "bucket", "min_passes", "max_passes", "streaks", "share_pct", "small_sample", "completed", "streak_count", "longest_streak", "longest_streak_team", "longest_streak_start_s", "longest_streak_end_s", "avg_streak_length", "five_plus_streaks", "five_plus_passes", "five_plus_share_of_completed_pct", "unknown_excluded", "untimed_excluded", "unknown_team_excluded"])
        for q in [dict(streaks, team="overall")] + list(streaks.get("teams", [])):
            for drow in q.get("distribution", []):
                writer.writerow(["pass_streaks", q.get("team", ""),
                                 drow.get("bucket", ""),
                                 drow.get("min_passes", ""),
                                 drow.get("max_passes", ""),
                                 drow.get("streaks", ""),
                                 drow.get("share_pct", ""),
                                 drow.get("small_sample", ""),
                                 q.get("completed", ""),
                                 q.get("streak_count", ""),
                                 q.get("longest_streak", ""),
                                 q.get("longest_streak_team", ""),
                                 q.get("longest_streak_start_s", ""),
                                 q.get("longest_streak_end_s", ""),
                                 q.get("avg_streak_length", ""),
                                 q.get("five_plus_streaks", ""),
                                 q.get("five_plus_passes", ""),
                                 q.get("five_plus_share_of_completed_pct", ""),
                                 streaks.get("unknown_excluded", ""),
                                 streaks.get("untimed_excluded", ""),
                                 streaks.get("unknown_team_excluded", "")])
    speeds = result.get("pass_speed_distribution") or {}
    if speeds:
        writer.writerow([]); writer.writerow(["pass_speed_distribution", "team", "bucket", "min_mps", "max_mps", "count", "share_pct", "small_sample", "completed_with_speed", "median_speed_mps", "mean_speed_mps", "fastest_mps", "fast_plus_count", "fast_plus_share_pct", "unknown_excluded", "intercepted_excluded", "unusable_excluded"])
        for q in [dict(speeds, team="overall")] + list(speeds.get("teams", [])):
            for brow in q.get("buckets", []):
                writer.writerow(["pass_speed_distribution", q.get("team", ""),
                                 brow.get("bucket", ""),
                                 brow.get("min_mps", ""),
                                 brow.get("max_mps", ""),
                                 brow.get("count", ""),
                                 brow.get("share_pct", ""),
                                 brow.get("small_sample", ""),
                                 q.get("completed_with_speed", ""),
                                 q.get("median_speed_mps", ""),
                                 q.get("mean_speed_mps", ""),
                                 q.get("fastest_mps", ""),
                                 q.get("fast_plus_count", ""),
                                 q.get("fast_plus_share_pct", ""),
                                 speeds.get("unknown_excluded", ""),
                                 speeds.get("intercepted_excluded", ""),
                                 speeds.get("unusable_excluded", "")])
    compactness = result.get("team_compactness") or {}
    if compactness:
        writer.writerow([]); writer.writerow(["team_compactness", "team", "frames_used", "frames_excluded_too_few_visible", "avg_visible_players", "median_radius_m_est", "mean_radius_m_est", "tightest_radius_m_est", "widest_radius_m_est", "median_nearest_teammate_m_est", "mean_nearest_teammate_m_est", "compact_frames", "compact_frame_share_pct", "compact_radius_m", "min_visible_players", "first_third_median_radius_m_est", "final_third_median_radius_m_est", "final_minus_first_radius_m_est", "small_sample", "frames_total", "unusable_frames_excluded", "invalid_position_excluded", "unknown_team_excluded"])
        for q in compactness.get("teams", []):
            writer.writerow(["team_compactness", q.get("team", ""),
                             q.get("frames_used", ""),
                             q.get("frames_excluded_too_few_visible", ""),
                             q.get("avg_visible_players", ""),
                             q.get("median_radius_m", ""),
                             q.get("mean_radius_m", ""),
                             q.get("tightest_radius_m", ""),
                             q.get("widest_radius_m", ""),
                             q.get("median_nearest_teammate_m", ""),
                             q.get("mean_nearest_teammate_m", ""),
                             q.get("compact_frames", ""),
                             q.get("compact_frame_share_pct", ""),
                             compactness.get("compact_radius_m", ""),
                             compactness.get("min_visible_players", ""),
                             q.get("first_third_median_radius_m", ""),
                             q.get("final_third_median_radius_m", ""),
                             q.get("final_minus_first_radius_m", ""),
                             q.get("small_sample", ""),
                             compactness.get("frames_total", ""),
                             compactness.get("unusable_frames_excluded", ""),
                             compactness.get("invalid_position_excluded", ""),
                             compactness.get("unknown_team_excluded", "")])
    stretch = result.get("team_stretch") or {}
    if stretch:
        writer.writerow([]); writer.writerow(["team_stretch", "team", "frames_used", "frames_excluded_too_few_visible", "avg_visible_players", "median_length_m_est", "mean_length_m_est", "shortest_length_m_est", "longest_length_m_est", "median_width_m_est", "mean_width_m_est", "narrowest_width_m_est", "widest_width_m_est", "median_bbox_area_m2_est", "median_length_width_ratio", "length_stretched_frames", "length_stretched_share_pct", "width_stretched_frames", "width_stretched_share_pct", "either_stretched_frames", "either_stretched_share_pct", "stretched_length_m", "stretched_width_m", "min_visible_players", "first_third_median_length_m_est", "final_third_median_length_m_est", "final_minus_first_length_m_est", "first_third_median_width_m_est", "final_third_median_width_m_est", "final_minus_first_width_m_est", "small_sample", "frames_total", "unusable_frames_excluded", "invalid_position_excluded", "unknown_team_excluded"])
        for q in stretch.get("teams", []):
            writer.writerow(["team_stretch", q.get("team", ""),
                             q.get("frames_used", ""),
                             q.get("frames_excluded_too_few_visible", ""),
                             q.get("avg_visible_players", ""),
                             q.get("median_length_m", ""),
                             q.get("mean_length_m", ""),
                             q.get("shortest_length_m", ""),
                             q.get("longest_length_m", ""),
                             q.get("median_width_m", ""),
                             q.get("mean_width_m", ""),
                             q.get("narrowest_width_m", ""),
                             q.get("widest_width_m", ""),
                             q.get("median_bbox_area_m2", ""),
                             q.get("median_length_width_ratio", ""),
                             q.get("length_stretched_frames", ""),
                             q.get("length_stretched_share_pct", ""),
                             q.get("width_stretched_frames", ""),
                             q.get("width_stretched_share_pct", ""),
                             q.get("either_stretched_frames", ""),
                             q.get("either_stretched_share_pct", ""),
                             stretch.get("stretched_length_m", ""),
                             stretch.get("stretched_width_m", ""),
                             stretch.get("min_visible_players", ""),
                             q.get("first_third_median_length_m", ""),
                             q.get("final_third_median_length_m", ""),
                             q.get("final_minus_first_length_m", ""),
                             q.get("first_third_median_width_m", ""),
                             q.get("final_third_median_width_m", ""),
                             q.get("final_minus_first_width_m", ""),
                             q.get("small_sample", ""),
                             stretch.get("frames_total", ""),
                             stretch.get("unusable_frames_excluded", ""),
                             stretch.get("invalid_position_excluded", ""),
                             stretch.get("unknown_team_excluded", "")])
    centroid = result.get("team_centroid") or {}
    if centroid:
        writer.writerow([]); writer.writerow(["team_centroid", "team", "frames_used", "frames_excluded_too_few_visible", "avg_visible_players", "median_centroid_x_m_est", "mean_centroid_x_m_est", "median_centroid_y_m_est", "mean_centroid_y_m_est", "low_x_third_frames", "low_x_third_share_pct", "middle_third_frames", "middle_third_share_pct", "high_x_third_frames", "high_x_third_share_pct", "first_third_median_centroid_x_m_est", "final_third_median_centroid_x_m_est", "final_minus_first_centroid_x_m_est", "centroid_x_min_m_est", "centroid_x_max_m_est", "centroid_x_range_m_est", "pitch_length_m", "third_width_m", "min_visible_players", "small_sample", "frames_total", "unusable_frames_excluded", "invalid_position_excluded", "unknown_team_excluded"])
        for q in centroid.get("teams", []):
            writer.writerow(["team_centroid", q.get("team", ""),
                             q.get("frames_used", ""),
                             q.get("frames_excluded_too_few_visible", ""),
                             q.get("avg_visible_players", ""),
                             q.get("median_centroid_x_m", ""),
                             q.get("mean_centroid_x_m", ""),
                             q.get("median_centroid_y_m", ""),
                             q.get("mean_centroid_y_m", ""),
                             q.get("low_x_third_frames", ""),
                             q.get("low_x_third_share_pct", ""),
                             q.get("middle_third_frames", ""),
                             q.get("middle_third_share_pct", ""),
                             q.get("high_x_third_frames", ""),
                             q.get("high_x_third_share_pct", ""),
                             q.get("first_third_median_centroid_x_m", ""),
                             q.get("final_third_median_centroid_x_m", ""),
                             q.get("final_minus_first_centroid_x_m", ""),
                             q.get("centroid_x_min_m", ""),
                             q.get("centroid_x_max_m", ""),
                             q.get("centroid_x_range_m", ""),
                             centroid.get("pitch_length_m", ""),
                             centroid.get("third_width_m", ""),
                             centroid.get("min_visible_players", ""),
                             q.get("small_sample", ""),
                             centroid.get("frames_total", ""),
                             centroid.get("unusable_frames_excluded", ""),
                             centroid.get("invalid_position_excluded", ""),
                             centroid.get("unknown_team_excluded", "")])
    pressure = result.get("opponent_pressure") or {}
    if pressure:
        writer.writerow([]); writer.writerow(["opponent_pressure", "team", "frames_used", "frames_excluded_too_few_visible", "avg_visible_players", "avg_visible_opponents", "player_frames", "median_nearest_opponent_m_est_upper_bound", "mean_nearest_opponent_m_est_upper_bound", "tight_player_frames", "tight_share_pct", "free_player_frames", "free_share_pct", "tight_m", "free_m", "min_visible_players", "first_third_median_nearest_opponent_m_est", "final_third_median_nearest_opponent_m_est", "final_minus_first_nearest_opponent_m_est", "small_sample", "frames_total", "unusable_frames_excluded", "invalid_position_excluded", "unknown_team_excluded"])
        for q in pressure.get("teams", []):
            writer.writerow(["opponent_pressure", q.get("team", ""),
                             q.get("frames_used", ""),
                             q.get("frames_excluded_too_few_visible", ""),
                             q.get("avg_visible_players", ""),
                             q.get("avg_visible_opponents", ""),
                             q.get("player_frames", ""),
                             q.get("median_nearest_opponent_m", ""),
                             q.get("mean_nearest_opponent_m", ""),
                             q.get("tight_player_frames", ""),
                             q.get("tight_share_pct", ""),
                             q.get("free_player_frames", ""),
                             q.get("free_share_pct", ""),
                             pressure.get("tight_m", ""),
                             pressure.get("free_m", ""),
                             pressure.get("min_visible_players", ""),
                             q.get("first_third_median_nearest_opponent_m", ""),
                             q.get("final_third_median_nearest_opponent_m", ""),
                             q.get("final_minus_first_nearest_opponent_m", ""),
                             q.get("small_sample", ""),
                             pressure.get("frames_total", ""),
                             pressure.get("unusable_frames_excluded", ""),
                             pressure.get("invalid_position_excluded", ""),
                             pressure.get("unknown_team_excluded", "")])
    support = result.get("teammate_support") or {}
    if support:
        writer.writerow([]); writer.writerow(["teammate_support", "team", "frames_used", "frames_excluded_too_few_visible", "avg_visible_players", "player_frames", "median_support_distance_m_est_upper_bound", "mean_support_distance_m_est_upper_bound", "close_support_player_frames", "close_support_share_pct", "isolated_player_frames", "isolated_share_pct", "close_m", "isolated_m", "min_visible_players", "first_third_median_support_distance_m_est", "final_third_median_support_distance_m_est", "final_minus_first_support_distance_m_est", "small_sample", "frames_total", "unusable_frames_excluded", "invalid_position_excluded", "unknown_team_excluded"])
        for q in support.get("teams", []):
            writer.writerow(["teammate_support", q.get("team", ""),
                             q.get("frames_used", ""),
                             q.get("frames_excluded_too_few_visible", ""),
                             q.get("avg_visible_players", ""),
                             q.get("player_frames", ""),
                             q.get("median_support_distance_m", ""),
                             q.get("mean_support_distance_m", ""),
                             q.get("close_support_player_frames", ""),
                             q.get("close_support_share_pct", ""),
                             q.get("isolated_player_frames", ""),
                             q.get("isolated_share_pct", ""),
                             support.get("close_m", ""),
                             support.get("isolated_m", ""),
                             support.get("min_visible_players", ""),
                             q.get("first_third_median_support_distance_m", ""),
                             q.get("final_third_median_support_distance_m", ""),
                             q.get("final_minus_first_support_distance_m", ""),
                             q.get("small_sample", ""),
                             support.get("frames_total", ""),
                             support.get("unusable_frames_excluded", ""),
                             support.get("invalid_position_excluded", ""),
                             support.get("unknown_team_excluded", "")])
    occupancy = result.get("pitch_channel_occupancy") or {}
    if occupancy:
        writer.writerow([]); writer.writerow(["pitch_channel_occupancy", "team", "frames_used", "frames_excluded_too_few_visible", "avg_visible_players", "player_frames", "low_y_player_frames", "low_y_share_pct", "central_player_frames", "central_share_pct", "high_y_player_frames", "high_y_share_pct", "dominant_channel", "dominant_share_pct", "pitch_width_m", "channel_width_m", "min_visible_players", "small_sample", "frames_total", "unusable_frames_excluded", "invalid_position_excluded", "unknown_team_excluded"])
        for q in occupancy.get("teams", []):
            writer.writerow(["pitch_channel_occupancy", q.get("team", ""),
                             q.get("frames_used", ""),
                             q.get("frames_excluded_too_few_visible", ""),
                             q.get("avg_visible_players", ""),
                             q.get("player_frames", ""),
                             q.get("low_y_player_frames", ""),
                             q.get("low_y_share_pct", ""),
                             q.get("central_player_frames", ""),
                             q.get("central_share_pct", ""),
                             q.get("high_y_player_frames", ""),
                             q.get("high_y_share_pct", ""),
                             q.get("dominant_channel", ""),
                             q.get("dominant_share_pct", ""),
                             occupancy.get("pitch_width_m", ""),
                             occupancy.get("channel_width_m", ""),
                             occupancy.get("min_visible_players", ""),
                             q.get("small_sample", ""),
                             occupancy.get("frames_total", ""),
                             occupancy.get("unusable_frames_excluded", ""),
                             occupancy.get("invalid_position_excluded", ""),
                             occupancy.get("unknown_team_excluded", "")])
    third_occupancy = result.get("pitch_third_occupancy") or {}
    if third_occupancy:
        writer.writerow([]); writer.writerow(["pitch_third_occupancy", "team", "frames_used", "frames_excluded_too_few_visible", "avg_visible_players", "player_frames", "low_x_player_frames", "low_x_share_pct", "middle_player_frames", "middle_share_pct", "high_x_player_frames", "high_x_share_pct", "dominant_third", "dominant_share_pct", "high_minus_low_share_pct_points", "pitch_length_m", "third_width_m", "min_visible_players", "small_sample", "frames_total", "unusable_frames_excluded", "invalid_position_excluded", "unknown_team_excluded"])
        for q in third_occupancy.get("teams", []):
            writer.writerow(["pitch_third_occupancy", q.get("team", ""),
                             q.get("frames_used", ""),
                             q.get("frames_excluded_too_few_visible", ""),
                             q.get("avg_visible_players", ""),
                             q.get("player_frames", ""),
                             q.get("low_x_player_frames", ""),
                             q.get("low_x_share_pct", ""),
                             q.get("middle_player_frames", ""),
                             q.get("middle_share_pct", ""),
                             q.get("high_x_player_frames", ""),
                             q.get("high_x_share_pct", ""),
                             q.get("dominant_third", ""),
                             q.get("dominant_share_pct", ""),
                             q.get("high_minus_low_share_pct_points", ""),
                             third_occupancy.get("pitch_length_m", ""),
                             third_occupancy.get("third_width_m", ""),
                             third_occupancy.get("min_visible_players", ""),
                             q.get("small_sample", ""),
                             third_occupancy.get("frames_total", ""),
                             third_occupancy.get("unusable_frames_excluded", ""),
                             third_occupancy.get("invalid_position_excluded", ""),
                             third_occupancy.get("unknown_team_excluded", "")])
    line_gap = result.get("visible_line_gap") or {}
    if line_gap:
        writer.writerow([]); writer.writerow(["visible_line_gap", "team", "frames_used", "frames_excluded_too_few_visible", "avg_visible_players", "median_largest_x_gap_m_est_upper_bound", "mean_largest_x_gap_m_est_upper_bound", "widest_largest_x_gap_m_est_upper_bound", "median_largest_gap_midpoint_x_m", "disconnected_frames", "disconnected_share_pct", "disconnected_gap_m", "min_visible_players", "small_sample", "frames_total", "unusable_frames_excluded", "invalid_position_excluded", "unknown_team_excluded"])
        for q in line_gap.get("teams", []):
            writer.writerow(["visible_line_gap", q.get("team", ""),
                             q.get("frames_used", ""),
                             q.get("frames_excluded_too_few_visible", ""),
                             q.get("avg_visible_players", ""),
                             q.get("median_largest_x_gap_m", ""),
                             q.get("mean_largest_x_gap_m", ""),
                             q.get("widest_largest_x_gap_m", ""),
                             q.get("median_largest_gap_midpoint_x_m", ""),
                             q.get("disconnected_frames", ""),
                             q.get("disconnected_share_pct", ""),
                             line_gap.get("disconnected_gap_m", ""),
                             line_gap.get("min_visible_players", ""),
                             q.get("small_sample", ""),
                             line_gap.get("frames_total", ""),
                             line_gap.get("unusable_frames_excluded", ""),
                             line_gap.get("invalid_position_excluded", ""),
                             line_gap.get("unknown_team_excluded", "")])
    centroid_sep = result.get("visible_centroid_separation") or {}
    if centroid_sep:
        writer.writerow([]); writer.writerow(["visible_centroid_separation", "frames_used", "avg_visible_players_team0", "avg_visible_players_team1", "median_separation_m_est", "mean_separation_m_est", "min_separation_m_est", "max_separation_m_est", "median_x_separation_m_est", "mean_x_separation_m_est", "median_y_separation_m_est", "mean_y_separation_m_est", "close_frames_under_10m", "close_share_pct", "close_separation_m", "min_visible_players", "small_sample", "frames_total", "unusable_frames_excluded", "invalid_position_excluded", "unknown_team_excluded", "frames_excluded_too_few_visible", "frames_excluded_too_few_team0", "frames_excluded_too_few_team1"])
        writer.writerow(["visible_centroid_separation",
                         centroid_sep.get("frames_used", ""),
                         centroid_sep.get("avg_visible_players_team0", ""),
                         centroid_sep.get("avg_visible_players_team1", ""),
                         centroid_sep.get("median_separation_m", ""),
                         centroid_sep.get("mean_separation_m", ""),
                         centroid_sep.get("min_separation_m", ""),
                         centroid_sep.get("max_separation_m", ""),
                         centroid_sep.get("median_x_separation_m", ""),
                         centroid_sep.get("mean_x_separation_m", ""),
                         centroid_sep.get("median_y_separation_m", ""),
                         centroid_sep.get("mean_y_separation_m", ""),
                         centroid_sep.get("close_frames", ""),
                         centroid_sep.get("close_share_pct", ""),
                         centroid_sep.get("close_separation_m", ""),
                         centroid_sep.get("min_visible_players", ""),
                         centroid_sep.get("small_sample", ""),
                         centroid_sep.get("frames_total", ""),
                         centroid_sep.get("unusable_frames_excluded", ""),
                         centroid_sep.get("invalid_position_excluded", ""),
                         centroid_sep.get("unknown_team_excluded", ""),
                         centroid_sep.get("frames_excluded_too_few_visible", ""),
                         centroid_sep.get("frames_excluded_too_few_team0", ""),
                         centroid_sep.get("frames_excluded_too_few_team1", "")])
    hull_area = result.get("visible_hull_area") or {}
    if hull_area:
        writer.writerow([]); writer.writerow(["visible_hull_area", "team", "frames_used", "frames_excluded_too_few_visible", "avg_visible_players", "median_hull_area_m2_est_lower_bound", "mean_hull_area_m2_est_lower_bound", "min_hull_area_m2_est_lower_bound", "max_hull_area_m2_est_lower_bound", "avg_hull_vertices", "compact_frames_under_500m2", "compact_share_pct", "compact_area_m2", "min_visible_players", "small_sample", "frames_total", "unusable_frames_excluded", "invalid_position_excluded", "unknown_team_excluded"])
        for q in hull_area.get("teams", []):
            writer.writerow(["visible_hull_area", q.get("team", ""),
                             q.get("frames_used", ""),
                             q.get("frames_excluded_too_few_visible", ""),
                             q.get("avg_visible_players", ""),
                             q.get("median_hull_area_m2", ""),
                             q.get("mean_hull_area_m2", ""),
                             q.get("min_hull_area_m2", ""),
                             q.get("max_hull_area_m2", ""),
                             q.get("avg_hull_vertices", ""),
                             q.get("compact_frames", ""),
                             q.get("compact_share_pct", ""),
                             hull_area.get("compact_area_m2", ""),
                             hull_area.get("min_visible_players", ""),
                             q.get("small_sample", ""),
                             hull_area.get("frames_total", ""),
                             hull_area.get("unusable_frames_excluded", ""),
                             hull_area.get("invalid_position_excluded", ""),
                             hull_area.get("unknown_team_excluded", "")])
    core_spread = result.get("visible_core_spread") or {}
    if core_spread:
        writer.writerow([]); writer.writerow(["visible_core_spread", "team", "frames_used", "frames_excluded_too_few_visible", "avg_visible_players", "median_core_x_spread_m_est", "mean_core_x_spread_m_est", "min_core_x_spread_m_est", "max_core_x_spread_m_est", "median_core_y_spread_m_est", "mean_core_y_spread_m_est", "median_q1_x_m_est", "median_q3_x_m_est", "stretched_core_frames_at_least_20m", "stretched_core_share_pct", "stretched_core_x_m", "min_visible_players", "small_sample", "frames_total", "unusable_frames_excluded", "invalid_position_excluded", "unknown_team_excluded"])
        for q in core_spread.get("teams", []):
            writer.writerow(["visible_core_spread", q.get("team", ""),
                             q.get("frames_used", ""),
                             q.get("frames_excluded_too_few_visible", ""),
                             q.get("avg_visible_players", ""),
                             q.get("median_core_x_spread_m", ""),
                             q.get("mean_core_x_spread_m", ""),
                             q.get("min_core_x_spread_m", ""),
                             q.get("max_core_x_spread_m", ""),
                             q.get("median_core_y_spread_m", ""),
                             q.get("mean_core_y_spread_m", ""),
                             q.get("median_q1_x_m", ""),
                             q.get("median_q3_x_m", ""),
                             q.get("stretched_core_frames", ""),
                             q.get("stretched_core_share_pct", ""),
                             core_spread.get("stretched_core_x_m", ""),
                             core_spread.get("min_visible_players", ""),
                             q.get("small_sample", ""),
                             core_spread.get("frames_total", ""),
                             core_spread.get("unusable_frames_excluded", ""),
                             core_spread.get("invalid_position_excluded", ""),
                             core_spread.get("unknown_team_excluded", "")])
    pairwise = result.get("visible_pairwise_spacing") or {}
    if pairwise:
        writer.writerow([]); writer.writerow(["visible_pairwise_spacing", "team", "frames_used", "frames_excluded_too_few_visible", "avg_visible_players", "avg_pairs_per_frame", "median_mean_pair_distance_m_est", "mean_mean_pair_distance_m_est", "min_mean_pair_distance_m_est", "max_mean_pair_distance_m_est", "median_median_pair_distance_m_est", "mean_median_pair_distance_m_est", "wide_frames_at_least_20m", "wide_share_pct", "wide_spacing_m", "min_visible_players", "small_sample", "frames_total", "unusable_frames_excluded", "invalid_position_excluded", "unknown_team_excluded"])
        for q in pairwise.get("teams", []):
            writer.writerow(["visible_pairwise_spacing", q.get("team", ""),
                             q.get("frames_used", ""),
                             q.get("frames_excluded_too_few_visible", ""),
                             q.get("avg_visible_players", ""),
                             q.get("avg_pairs_per_frame", ""),
                             q.get("median_mean_pair_distance_m", ""),
                             q.get("mean_mean_pair_distance_m", ""),
                             q.get("min_mean_pair_distance_m", ""),
                             q.get("max_mean_pair_distance_m", ""),
                             q.get("median_median_pair_distance_m", ""),
                             q.get("mean_median_pair_distance_m", ""),
                             q.get("wide_frames", ""),
                             q.get("wide_share_pct", ""),
                             pairwise.get("wide_spacing_m", ""),
                             pairwise.get("min_visible_players", ""),
                             q.get("small_sample", ""),
                             pairwise.get("frames_total", ""),
                             pairwise.get("unusable_frames_excluded", ""),
                             pairwise.get("invalid_position_excluded", ""),
                             pairwise.get("unknown_team_excluded", "")])
    proximity = result.get("visible_ball_proximity") or {}
    if proximity:
        writer.writerow([]); writer.writerow(["visible_ball_proximity", "team", "frames_used", "avg_visible_players", "median_nearest_ball_m_est_upper_bound", "mean_nearest_ball_m_est_upper_bound", "min_nearest_ball_m_est_upper_bound", "max_nearest_ball_m_est_upper_bound", "close_frames_at_most_2m", "close_share_pct", "closest_frames", "closest_share_pct", "tied_frames", "tied_share_pct", "median_margin_m_est", "mean_margin_m_est", "close_m", "min_visible_players", "small_sample", "frames_total", "unusable_frames_excluded", "frames_excluded_no_ball", "frames_excluded_bad_ball", "frames_excluded_too_few_visible", "invalid_position_excluded", "unknown_team_excluded"])
        for q in proximity.get("teams", []):
            writer.writerow(["visible_ball_proximity", q.get("team", ""),
                             q.get("frames_used", ""),
                             q.get("avg_visible_players", ""),
                             q.get("median_nearest_ball_m", ""),
                             q.get("mean_nearest_ball_m", ""),
                             q.get("min_nearest_ball_m", ""),
                             q.get("max_nearest_ball_m", ""),
                             q.get("close_frames", ""),
                             q.get("close_share_pct", ""),
                             q.get("closest_frames", ""),
                             q.get("closest_share_pct", ""),
                             q.get("tied_frames", ""),
                             q.get("tied_share_pct", ""),
                             q.get("median_margin_m", ""),
                             q.get("mean_margin_m", ""),
                             proximity.get("close_m", ""),
                             proximity.get("min_visible_players", ""),
                             q.get("small_sample", ""),
                             proximity.get("frames_total", ""),
                             proximity.get("unusable_frames_excluded", ""),
                             proximity.get("frames_excluded_no_ball", ""),
                             proximity.get("frames_excluded_bad_ball", ""),
                             proximity.get("frames_excluded_too_few_visible", ""),
                             proximity.get("invalid_position_excluded", ""),
                             proximity.get("unknown_team_excluded", "")])
    audit = result.get("ball_track_audit") or {}
    if audit:
        writer.writerow([]); writer.writerow(["ball_track_audit", "frames_total", "timed_frames", "unusable_frames_excluded", "ball_frames", "frames_no_ball", "frames_bad_ball", "ball_coverage_pct", "first_ball_t_s", "last_ball_t_s", "ball_span_s", "gap_pairs", "median_gap_s", "max_gap_s", "gaps_over_max_pair_gap", "speed_pairs", "pairs_excluded_long_gap", "pairs_excluded_nonpositive_dt", "median_implied_speed_mps_est", "mean_implied_speed_mps_est", "max_implied_speed_mps_est", "flagged_jump_pairs", "flagged_jump_share_pct", "jump_speed_mps", "max_pair_gap_s", "small_sample"])
        writer.writerow(["ball_track_audit",
                         audit.get("frames_total", ""),
                         audit.get("timed_frames", ""),
                         audit.get("unusable_frames_excluded", ""),
                         audit.get("ball_frames", ""),
                         audit.get("frames_no_ball", ""),
                         audit.get("frames_bad_ball", ""),
                         audit.get("ball_coverage_pct", ""),
                         audit.get("first_ball_t_s", ""),
                         audit.get("last_ball_t_s", ""),
                         audit.get("ball_span_s", ""),
                         audit.get("gap_pairs", ""),
                         audit.get("median_gap_s", ""),
                         audit.get("max_gap_s", ""),
                         audit.get("gaps_over_max_pair_gap", ""),
                         audit.get("speed_pairs", ""),
                         audit.get("pairs_excluded_long_gap", ""),
                         audit.get("pairs_excluded_nonpositive_dt", ""),
                         audit.get("median_implied_speed_mps", ""),
                         audit.get("mean_implied_speed_mps", ""),
                         audit.get("max_implied_speed_mps", ""),
                         audit.get("flagged_jump_pairs", ""),
                         audit.get("flagged_jump_share_pct", ""),
                         audit.get("jump_speed_mps", ""),
                         audit.get("max_pair_gap_s", ""),
                         audit.get("small_sample", "")])
    player_audit = result.get("player_track_audit") or {}
    if player_audit:
        writer.writerow([]); writer.writerow(["player_track_audit", "frames_total", "timed_frames", "unusable_frames_excluded", "frames_bad_players", "frames_with_players", "player_entries", "invalid_track_entries", "invalid_position_entries", "unknown_team_entries", "distinct_tracks", "appearances", "duplicate_track_entries", "frames_with_duplicate_track", "avg_visible_tracks_per_frame", "median_visible_tracks_per_frame", "total_segments", "extra_segments", "median_segments_per_track", "mean_segments_per_track", "max_segments_per_track", "multi_segment_tracks", "multi_segment_track_share_pct", "span_frame_slots", "missing_frames_in_span", "within_span_coverage_pct", "median_track_coverage_pct", "mean_track_coverage_pct", "absence_runs", "median_absence_run_frames", "max_absence_run_frames", "return_gaps", "median_return_gap_s", "max_return_gap_s", "return_gaps_excluded_nonpositive_dt", "median_appearances_per_track", "median_track_span_s", "short_tracks", "short_track_share_pct", "segment_gap_s", "short_track_appearances", "small_sample"])
        writer.writerow(["player_track_audit",
                         player_audit.get("frames_total", ""),
                         player_audit.get("timed_frames", ""),
                         player_audit.get("unusable_frames_excluded", ""),
                         player_audit.get("frames_bad_players", ""),
                         player_audit.get("frames_with_players", ""),
                         player_audit.get("player_entries", ""),
                         player_audit.get("invalid_track_entries", ""),
                         player_audit.get("invalid_position_entries", ""),
                         player_audit.get("unknown_team_entries", ""),
                         player_audit.get("distinct_tracks", ""),
                         player_audit.get("appearances", ""),
                         player_audit.get("duplicate_track_entries", ""),
                         player_audit.get("frames_with_duplicate_track", ""),
                         player_audit.get("avg_visible_tracks_per_frame", ""),
                         player_audit.get("median_visible_tracks_per_frame", ""),
                         player_audit.get("total_segments", ""),
                         player_audit.get("extra_segments", ""),
                         player_audit.get("median_segments_per_track", ""),
                         player_audit.get("mean_segments_per_track", ""),
                         player_audit.get("max_segments_per_track", ""),
                         player_audit.get("multi_segment_tracks", ""),
                         player_audit.get("multi_segment_track_share_pct", ""),
                         player_audit.get("span_frame_slots", ""),
                         player_audit.get("missing_frames_in_span", ""),
                         player_audit.get("within_span_coverage_pct", ""),
                         player_audit.get("median_track_coverage_pct", ""),
                         player_audit.get("mean_track_coverage_pct", ""),
                         player_audit.get("absence_runs", ""),
                         player_audit.get("median_absence_run_frames", ""),
                         player_audit.get("max_absence_run_frames", ""),
                         player_audit.get("return_gaps", ""),
                         player_audit.get("median_return_gap_s", ""),
                         player_audit.get("max_return_gap_s", ""),
                         player_audit.get("return_gaps_excluded_nonpositive_dt", ""),
                         player_audit.get("median_appearances_per_track", ""),
                         player_audit.get("median_track_span_s", ""),
                         player_audit.get("short_tracks", ""),
                         player_audit.get("short_track_share_pct", ""),
                         player_audit.get("segment_gap_s", ""),
                         player_audit.get("short_track_appearances", ""),
                         player_audit.get("small_sample", "")])
    sampling_audit = result.get("frame_sampling_audit") or {}
    if sampling_audit:
        writer.writerow([]); writer.writerow(["frame_sampling_audit", "frames_total", "timed_frames", "unusable_frames_excluded", "first_t_s", "last_t_s", "min_t_s", "max_t_s", "stored_span_s", "time_range_s", "steps_total", "positive_steps", "duplicate_steps", "backwards_steps", "nonpositive_steps", "intervals", "median_interval_s", "mean_interval_s", "min_interval_s", "max_interval_s", "p10_interval_s", "p90_interval_s", "typical_sampled_fps_est", "overall_stored_fps_est", "intervals_within_tolerance", "intervals_within_tolerance_share_pct", "intervals_below_half_median", "intervals_below_half_median_share_pct", "long_gap_steps", "long_gap_share_pct", "longest_long_gap_s", "long_gap_time_s", "long_gap_time_share_pct", "estimated_missing_sampled_frames", "long_gap_multiple", "jitter_tolerance_pct", "small_sample"])
        writer.writerow(["frame_sampling_audit",
                         sampling_audit.get("frames_total", ""),
                         sampling_audit.get("timed_frames", ""),
                         sampling_audit.get("unusable_frames_excluded", ""),
                         sampling_audit.get("first_t_s", ""),
                         sampling_audit.get("last_t_s", ""),
                         sampling_audit.get("min_t_s", ""),
                         sampling_audit.get("max_t_s", ""),
                         sampling_audit.get("stored_span_s", ""),
                         sampling_audit.get("time_range_s", ""),
                         sampling_audit.get("steps_total", ""),
                         sampling_audit.get("positive_steps", ""),
                         sampling_audit.get("duplicate_steps", ""),
                         sampling_audit.get("backwards_steps", ""),
                         sampling_audit.get("nonpositive_steps", ""),
                         sampling_audit.get("intervals", ""),
                         sampling_audit.get("median_interval_s", ""),
                         sampling_audit.get("mean_interval_s", ""),
                         sampling_audit.get("min_interval_s", ""),
                         sampling_audit.get("max_interval_s", ""),
                         sampling_audit.get("p10_interval_s", ""),
                         sampling_audit.get("p90_interval_s", ""),
                         sampling_audit.get("typical_sampled_fps_est", ""),
                         sampling_audit.get("overall_stored_fps_est", ""),
                         sampling_audit.get("intervals_within_tolerance", ""),
                         sampling_audit.get("intervals_within_tolerance_share_pct", ""),
                         sampling_audit.get("intervals_below_half_median", ""),
                         sampling_audit.get("intervals_below_half_median_share_pct", ""),
                         sampling_audit.get("long_gap_steps", ""),
                         sampling_audit.get("long_gap_share_pct", ""),
                         sampling_audit.get("longest_long_gap_s", ""),
                         sampling_audit.get("long_gap_time_s", ""),
                         sampling_audit.get("long_gap_time_share_pct", ""),
                         sampling_audit.get("estimated_missing_sampled_frames", ""),
                         sampling_audit.get("long_gap_multiple", ""),
                         sampling_audit.get("jitter_tolerance_pct", ""),
                         sampling_audit.get("small_sample", "")])
    count_audit = result.get("detection_count_stability_audit") or {}
    if count_audit:
        writer.writerow([]); writer.writerow(["detection_count_stability_audit", "frames_total", "usable_frames", "unusable_frames_excluded", "frames_bad_players", "frames_with_usable_timestamp", "player_entries", "invalid_track_entries", "invalid_position_entries", "unknown_team_entries", "duplicate_track_entries", "frames_with_duplicate_track", "detected_player_frames", "median_count", "mean_count", "min_count", "max_count", "p10_count", "p90_count", "frames_at_median_count", "frames_at_median_share_pct", "frames_below_median", "frames_below_median_share_pct", "frames_above_median", "frames_above_median_share_pct", "low_count_threshold", "frames_low_count", "frames_low_count_share_pct", "high_count_threshold", "frames_high_count", "frames_high_count_share_pct", "frames_zero_detections", "frames_zero_detections_share_pct", "low_runs", "longest_low_run_frames", "longest_low_run_s", "steps_total", "unchanged_steps", "unchanged_share_pct", "increase_steps", "increase_share_pct", "decrease_steps", "decrease_share_pct", "mean_abs_change", "median_abs_change", "max_abs_change", "low_count_fraction", "high_count_multiple", "small_sample"])
        writer.writerow(["detection_count_stability_audit",
                         count_audit.get("frames_total", ""),
                         count_audit.get("usable_frames", ""),
                         count_audit.get("unusable_frames_excluded", ""),
                         count_audit.get("frames_bad_players", ""),
                         count_audit.get("frames_with_usable_timestamp", ""),
                         count_audit.get("player_entries", ""),
                         count_audit.get("invalid_track_entries", ""),
                         count_audit.get("invalid_position_entries", ""),
                         count_audit.get("unknown_team_entries", ""),
                         count_audit.get("duplicate_track_entries", ""),
                         count_audit.get("frames_with_duplicate_track", ""),
                         count_audit.get("detected_player_frames", ""),
                         count_audit.get("median_count", ""),
                         count_audit.get("mean_count", ""),
                         count_audit.get("min_count", ""),
                         count_audit.get("max_count", ""),
                         count_audit.get("p10_count", ""),
                         count_audit.get("p90_count", ""),
                         count_audit.get("frames_at_median_count", ""),
                         count_audit.get("frames_at_median_share_pct", ""),
                         count_audit.get("frames_below_median", ""),
                         count_audit.get("frames_below_median_share_pct", ""),
                         count_audit.get("frames_above_median", ""),
                         count_audit.get("frames_above_median_share_pct", ""),
                         count_audit.get("low_count_threshold", ""),
                         count_audit.get("frames_low_count", ""),
                         count_audit.get("frames_low_count_share_pct", ""),
                         count_audit.get("high_count_threshold", ""),
                         count_audit.get("frames_high_count", ""),
                         count_audit.get("frames_high_count_share_pct", ""),
                         count_audit.get("frames_zero_detections", ""),
                         count_audit.get("frames_zero_detections_share_pct", ""),
                         count_audit.get("low_runs", ""),
                         count_audit.get("longest_low_run_frames", ""),
                         count_audit.get("longest_low_run_s", ""),
                         count_audit.get("steps_total", ""),
                         count_audit.get("unchanged_steps", ""),
                         count_audit.get("unchanged_share_pct", ""),
                         count_audit.get("increase_steps", ""),
                         count_audit.get("increase_share_pct", ""),
                         count_audit.get("decrease_steps", ""),
                         count_audit.get("decrease_share_pct", ""),
                         count_audit.get("mean_abs_change", ""),
                         count_audit.get("median_abs_change", ""),
                         count_audit.get("max_abs_change", ""),
                         count_audit.get("low_count_fraction", ""),
                         count_audit.get("high_count_multiple", ""),
                         count_audit.get("small_sample", "")])
    bounds_audit = result.get("pitch_bounds_audit") or {}
    if bounds_audit:
        writer.writerow([]); writer.writerow(["pitch_bounds_audit", "frames_total", "usable_frames", "unusable_frames_excluded", "frames_bad_players", "player_entries", "invalid_track_entries", "invalid_position_entries", "unknown_team_entries", "duplicate_track_entries", "frames_with_duplicate_track", "player_entries_inside", "player_entries_outside", "player_outside_share_pct", "frames_with_outside_player", "frames_with_outside_player_share_pct", "player_outside_low_x", "player_outside_high_x", "player_outside_low_y", "player_outside_high_y", "player_overshoot_median_m", "player_overshoot_mean_m", "player_overshoot_max_m", "player_far_outside_entries", "player_far_outside_share_of_outside_pct", "distinct_tracks", "distinct_tracks_ever_outside", "distinct_tracks_ever_outside_share_pct", "player_min_x_m", "player_max_x_m", "player_min_y_m", "player_max_y_m", "ball_samples", "frames_no_ball", "frames_bad_ball", "ball_inside", "ball_outside", "ball_outside_share_pct", "ball_outside_low_x", "ball_outside_high_x", "ball_outside_low_y", "ball_outside_high_y", "ball_overshoot_median_m", "ball_overshoot_mean_m", "ball_overshoot_max_m", "ball_far_outside_samples", "ball_far_outside_share_of_outside_pct", "pitch_w_m", "pitch_h_m", "far_outside_m", "small_sample"])
        writer.writerow(["pitch_bounds_audit",
                         bounds_audit.get("frames_total", ""),
                         bounds_audit.get("usable_frames", ""),
                         bounds_audit.get("unusable_frames_excluded", ""),
                         bounds_audit.get("frames_bad_players", ""),
                         bounds_audit.get("player_entries", ""),
                         bounds_audit.get("invalid_track_entries", ""),
                         bounds_audit.get("invalid_position_entries", ""),
                         bounds_audit.get("unknown_team_entries", ""),
                         bounds_audit.get("duplicate_track_entries", ""),
                         bounds_audit.get("frames_with_duplicate_track", ""),
                         bounds_audit.get("player_entries_inside", ""),
                         bounds_audit.get("player_entries_outside", ""),
                         bounds_audit.get("player_outside_share_pct", ""),
                         bounds_audit.get("frames_with_outside_player", ""),
                         bounds_audit.get("frames_with_outside_player_share_pct", ""),
                         bounds_audit.get("player_outside_low_x", ""),
                         bounds_audit.get("player_outside_high_x", ""),
                         bounds_audit.get("player_outside_low_y", ""),
                         bounds_audit.get("player_outside_high_y", ""),
                         bounds_audit.get("player_overshoot_median_m", ""),
                         bounds_audit.get("player_overshoot_mean_m", ""),
                         bounds_audit.get("player_overshoot_max_m", ""),
                         bounds_audit.get("player_far_outside_entries", ""),
                         bounds_audit.get("player_far_outside_share_of_outside_pct", ""),
                         bounds_audit.get("distinct_tracks", ""),
                         bounds_audit.get("distinct_tracks_ever_outside", ""),
                         bounds_audit.get("distinct_tracks_ever_outside_share_pct", ""),
                         bounds_audit.get("player_min_x_m", ""),
                         bounds_audit.get("player_max_x_m", ""),
                         bounds_audit.get("player_min_y_m", ""),
                         bounds_audit.get("player_max_y_m", ""),
                         bounds_audit.get("ball_samples", ""),
                         bounds_audit.get("frames_no_ball", ""),
                         bounds_audit.get("frames_bad_ball", ""),
                         bounds_audit.get("ball_inside", ""),
                         bounds_audit.get("ball_outside", ""),
                         bounds_audit.get("ball_outside_share_pct", ""),
                         bounds_audit.get("ball_outside_low_x", ""),
                         bounds_audit.get("ball_outside_high_x", ""),
                         bounds_audit.get("ball_outside_low_y", ""),
                         bounds_audit.get("ball_outside_high_y", ""),
                         bounds_audit.get("ball_overshoot_median_m", ""),
                         bounds_audit.get("ball_overshoot_mean_m", ""),
                         bounds_audit.get("ball_overshoot_max_m", ""),
                         bounds_audit.get("ball_far_outside_samples", ""),
                         bounds_audit.get("ball_far_outside_share_of_outside_pct", ""),
                         bounds_audit.get("pitch_w_m", ""),
                         bounds_audit.get("pitch_h_m", ""),
                         bounds_audit.get("far_outside_m", ""),
                         bounds_audit.get("small_sample", "")])
    motion_audit = result.get("player_motion_audit") or {}
    if motion_audit:
        writer.writerow([]); writer.writerow(["player_motion_audit", "jump_speed_mps", "max_pair_gap_s", "frames_total", "usable_frames", "unusable_frames_excluded", "frames_bad_players", "frames_bad_time", "player_entries", "invalid_track_entries", "invalid_position_entries", "unknown_team_entries", "duplicate_track_entries", "frames_with_duplicate_track", "distinct_tracks", "appearances", "tracks_with_speed_pairs", "appearance_pairs", "speed_pairs", "pairs_excluded_long_gap", "pairs_excluded_nonpositive_dt", "median_implied_speed_mps", "mean_implied_speed_mps", "max_implied_speed_mps", "median_step_distance_m", "mean_step_distance_m", "max_step_distance_m", "total_step_distance_m", "flagged_jump_pairs", "flagged_jump_share_pct", "flagged_distance_m", "flagged_distance_share_pct", "tracks_with_flagged_pair", "tracks_with_flagged_share_pct", "max_flagged_pairs_per_track", "small_sample"])
        writer.writerow(["player_motion_audit",
                         motion_audit.get("jump_speed_mps", ""),
                         motion_audit.get("max_pair_gap_s", ""),
                         motion_audit.get("frames_total", ""),
                         motion_audit.get("usable_frames", ""),
                         motion_audit.get("unusable_frames_excluded", ""),
                         motion_audit.get("frames_bad_players", ""),
                         motion_audit.get("frames_bad_time", ""),
                         motion_audit.get("player_entries", ""),
                         motion_audit.get("invalid_track_entries", ""),
                         motion_audit.get("invalid_position_entries", ""),
                         motion_audit.get("unknown_team_entries", ""),
                         motion_audit.get("duplicate_track_entries", ""),
                         motion_audit.get("frames_with_duplicate_track", ""),
                         motion_audit.get("distinct_tracks", ""),
                         motion_audit.get("appearances", ""),
                         motion_audit.get("tracks_with_speed_pairs", ""),
                         motion_audit.get("appearance_pairs", ""),
                         motion_audit.get("speed_pairs", ""),
                         motion_audit.get("pairs_excluded_long_gap", ""),
                         motion_audit.get("pairs_excluded_nonpositive_dt", ""),
                         motion_audit.get("median_implied_speed_mps", ""),
                         motion_audit.get("mean_implied_speed_mps", ""),
                         motion_audit.get("max_implied_speed_mps", ""),
                         motion_audit.get("median_step_distance_m", ""),
                         motion_audit.get("mean_step_distance_m", ""),
                         motion_audit.get("max_step_distance_m", ""),
                         motion_audit.get("total_step_distance_m", ""),
                         motion_audit.get("flagged_jump_pairs", ""),
                         motion_audit.get("flagged_jump_share_pct", ""),
                         motion_audit.get("flagged_distance_m", ""),
                         motion_audit.get("flagged_distance_share_pct", ""),
                         motion_audit.get("tracks_with_flagged_pair", ""),
                         motion_audit.get("tracks_with_flagged_share_pct", ""),
                         motion_audit.get("max_flagged_pairs_per_track", ""),
                         motion_audit.get("small_sample", "")])
    coincident_audit = result.get("coincident_track_audit") or {}
    if coincident_audit:
        writer.writerow([]); writer.writerow(["coincident_track_audit", "close_m", "near_identical_m", "frames_total", "usable_frames", "unusable_frames_excluded", "frames_bad_players", "frames_bad_time", "player_entries", "invalid_track_entries", "invalid_position_entries", "unknown_team_entries", "duplicate_track_entries", "frames_with_duplicate_track", "distinct_tracks", "appearances", "pair_frames", "frames_without_pair", "pair_instances", "median_closest_pair_distance_m", "mean_closest_pair_distance_m", "min_closest_pair_distance_m", "close_pair_instances", "close_share_of_pair_instances_pct", "frames_with_close_pair", "frames_with_close_pair_share_pct", "near_identical_pair_instances", "frames_with_near_identical_pair", "frames_with_near_identical_share_pct", "distinct_close_pairs", "max_close_frames_per_pair", "most_frequent_close_pair_share_pct", "tracks_ever_close", "tracks_ever_close_share_pct", "close_same_team_instances", "close_cross_team_instances", "close_unknown_team_instances", "small_sample"])
        writer.writerow(["coincident_track_audit",
                         coincident_audit.get("close_m", ""),
                         coincident_audit.get("near_identical_m", ""),
                         coincident_audit.get("frames_total", ""),
                         coincident_audit.get("usable_frames", ""),
                         coincident_audit.get("unusable_frames_excluded", ""),
                         coincident_audit.get("frames_bad_players", ""),
                         coincident_audit.get("frames_bad_time", ""),
                         coincident_audit.get("player_entries", ""),
                         coincident_audit.get("invalid_track_entries", ""),
                         coincident_audit.get("invalid_position_entries", ""),
                         coincident_audit.get("unknown_team_entries", ""),
                         coincident_audit.get("duplicate_track_entries", ""),
                         coincident_audit.get("frames_with_duplicate_track", ""),
                         coincident_audit.get("distinct_tracks", ""),
                         coincident_audit.get("appearances", ""),
                         coincident_audit.get("pair_frames", ""),
                         coincident_audit.get("frames_without_pair", ""),
                         coincident_audit.get("pair_instances", ""),
                         coincident_audit.get("median_closest_pair_distance_m", ""),
                         coincident_audit.get("mean_closest_pair_distance_m", ""),
                         coincident_audit.get("min_closest_pair_distance_m", ""),
                         coincident_audit.get("close_pair_instances", ""),
                         coincident_audit.get("close_share_of_pair_instances_pct", ""),
                         coincident_audit.get("frames_with_close_pair", ""),
                         coincident_audit.get("frames_with_close_pair_share_pct", ""),
                         coincident_audit.get("near_identical_pair_instances", ""),
                         coincident_audit.get("frames_with_near_identical_pair", ""),
                         coincident_audit.get("frames_with_near_identical_share_pct", ""),
                         coincident_audit.get("distinct_close_pairs", ""),
                         coincident_audit.get("max_close_frames_per_pair", ""),
                         coincident_audit.get("most_frequent_close_pair_share_pct", ""),
                         coincident_audit.get("tracks_ever_close", ""),
                         coincident_audit.get("tracks_ever_close_share_pct", ""),
                         coincident_audit.get("close_same_team_instances", ""),
                         coincident_audit.get("close_cross_team_instances", ""),
                         coincident_audit.get("close_unknown_team_instances", ""),
                         coincident_audit.get("small_sample", "")])
    frozen_audit = result.get("frozen_position_audit") or {}
    if frozen_audit:
        writer.writerow([]); writer.writerow(["frozen_position_audit", "frozen_step_m", "max_pair_gap_s", "long_run_s", "frames_total", "usable_frames", "unusable_frames_excluded", "frames_bad_players", "frames_bad_time", "player_entries", "invalid_track_entries", "invalid_position_entries", "unknown_team_entries", "duplicate_track_entries", "frames_with_duplicate_track", "distinct_tracks", "appearances", "tracks_with_step_pairs", "appearance_pairs", "step_pairs", "pairs_excluded_long_gap", "pairs_excluded_nonpositive_dt", "frozen_step_pairs", "frozen_share_of_step_pairs_pct", "exact_zero_step_pairs", "exact_zero_share_of_step_pairs_pct", "exact_zero_share_of_frozen_pct", "frozen_time_s", "step_time_s", "frozen_time_share_pct", "frozen_runs", "median_run_duration_s", "mean_run_duration_s", "max_run_duration_s", "max_run_steps", "long_runs", "long_run_share_of_runs_pct", "tracks_with_frozen_step", "tracks_with_frozen_share_pct", "tracks_with_long_run", "tracks_with_long_run_share_pct", "max_frozen_steps_per_track", "small_sample"])
        writer.writerow(["frozen_position_audit",
                         frozen_audit.get("frozen_step_m", ""),
                         frozen_audit.get("max_pair_gap_s", ""),
                         frozen_audit.get("long_run_s", ""),
                         frozen_audit.get("frames_total", ""),
                         frozen_audit.get("usable_frames", ""),
                         frozen_audit.get("unusable_frames_excluded", ""),
                         frozen_audit.get("frames_bad_players", ""),
                         frozen_audit.get("frames_bad_time", ""),
                         frozen_audit.get("player_entries", ""),
                         frozen_audit.get("invalid_track_entries", ""),
                         frozen_audit.get("invalid_position_entries", ""),
                         frozen_audit.get("unknown_team_entries", ""),
                         frozen_audit.get("duplicate_track_entries", ""),
                         frozen_audit.get("frames_with_duplicate_track", ""),
                         frozen_audit.get("distinct_tracks", ""),
                         frozen_audit.get("appearances", ""),
                         frozen_audit.get("tracks_with_step_pairs", ""),
                         frozen_audit.get("appearance_pairs", ""),
                         frozen_audit.get("step_pairs", ""),
                         frozen_audit.get("pairs_excluded_long_gap", ""),
                         frozen_audit.get("pairs_excluded_nonpositive_dt", ""),
                         frozen_audit.get("frozen_step_pairs", ""),
                         frozen_audit.get("frozen_share_of_step_pairs_pct", ""),
                         frozen_audit.get("exact_zero_step_pairs", ""),
                         frozen_audit.get("exact_zero_share_of_step_pairs_pct", ""),
                         frozen_audit.get("exact_zero_share_of_frozen_pct", ""),
                         frozen_audit.get("frozen_time_s", ""),
                         frozen_audit.get("step_time_s", ""),
                         frozen_audit.get("frozen_time_share_pct", ""),
                         frozen_audit.get("frozen_runs", ""),
                         frozen_audit.get("median_run_duration_s", ""),
                         frozen_audit.get("mean_run_duration_s", ""),
                         frozen_audit.get("max_run_duration_s", ""),
                         frozen_audit.get("max_run_steps", ""),
                         frozen_audit.get("long_runs", ""),
                         frozen_audit.get("long_run_share_of_runs_pct", ""),
                         frozen_audit.get("tracks_with_frozen_step", ""),
                         frozen_audit.get("tracks_with_frozen_share_pct", ""),
                         frozen_audit.get("tracks_with_long_run", ""),
                         frozen_audit.get("tracks_with_long_run_share_pct", ""),
                         frozen_audit.get("max_frozen_steps_per_track", ""),
                         frozen_audit.get("small_sample", "")])
    reversal_audit = result.get("direction_reversal_audit") or {}
    if reversal_audit:
        writer.writerow([]); writer.writerow(["direction_reversal_audit", "reversal_angle_deg", "min_step_m", "max_pair_gap_s", "frames_total", "usable_frames", "unusable_frames_excluded", "frames_bad_players", "frames_bad_time", "player_entries", "invalid_track_entries", "invalid_position_entries", "unknown_team_entries", "duplicate_track_entries", "frames_with_duplicate_track", "distinct_tracks", "appearances", "tracks_with_step_pairs", "appearance_pairs", "step_pairs", "pairs_excluded_long_gap", "pairs_excluded_nonpositive_dt", "turn_candidates", "eligible_turns", "turns_excluded_short_step", "turns_excluded_invalid_step", "reversal_turns", "reversal_share_of_eligible_pct", "median_heading_change_deg", "mean_heading_change_deg", "max_heading_change_deg", "reversal_runs", "median_run_duration_s", "mean_run_duration_s", "max_run_duration_s", "max_run_turns", "zigzag_runs", "zigzag_share_of_runs_pct", "tracks_with_eligible_turns", "tracks_with_reversal", "tracks_with_reversal_share_pct", "tracks_with_zigzag_run", "tracks_with_zigzag_share_pct", "max_reversals_per_track", "small_sample"])
        writer.writerow(["direction_reversal_audit",
                         reversal_audit.get("reversal_angle_deg", ""),
                         reversal_audit.get("min_step_m", ""),
                         reversal_audit.get("max_pair_gap_s", ""),
                         reversal_audit.get("frames_total", ""),
                         reversal_audit.get("usable_frames", ""),
                         reversal_audit.get("unusable_frames_excluded", ""),
                         reversal_audit.get("frames_bad_players", ""),
                         reversal_audit.get("frames_bad_time", ""),
                         reversal_audit.get("player_entries", ""),
                         reversal_audit.get("invalid_track_entries", ""),
                         reversal_audit.get("invalid_position_entries", ""),
                         reversal_audit.get("unknown_team_entries", ""),
                         reversal_audit.get("duplicate_track_entries", ""),
                         reversal_audit.get("frames_with_duplicate_track", ""),
                         reversal_audit.get("distinct_tracks", ""),
                         reversal_audit.get("appearances", ""),
                         reversal_audit.get("tracks_with_step_pairs", ""),
                         reversal_audit.get("appearance_pairs", ""),
                         reversal_audit.get("step_pairs", ""),
                         reversal_audit.get("pairs_excluded_long_gap", ""),
                         reversal_audit.get("pairs_excluded_nonpositive_dt", ""),
                         reversal_audit.get("turn_candidates", ""),
                         reversal_audit.get("eligible_turns", ""),
                         reversal_audit.get("turns_excluded_short_step", ""),
                         reversal_audit.get("turns_excluded_invalid_step", ""),
                         reversal_audit.get("reversal_turns", ""),
                         reversal_audit.get("reversal_share_of_eligible_pct", ""),
                         reversal_audit.get("median_heading_change_deg", ""),
                         reversal_audit.get("mean_heading_change_deg", ""),
                         reversal_audit.get("max_heading_change_deg", ""),
                         reversal_audit.get("reversal_runs", ""),
                         reversal_audit.get("median_run_duration_s", ""),
                         reversal_audit.get("mean_run_duration_s", ""),
                         reversal_audit.get("max_run_duration_s", ""),
                         reversal_audit.get("max_run_turns", ""),
                         reversal_audit.get("zigzag_runs", ""),
                         reversal_audit.get("zigzag_share_of_runs_pct", ""),
                         reversal_audit.get("tracks_with_eligible_turns", ""),
                         reversal_audit.get("tracks_with_reversal", ""),
                         reversal_audit.get("tracks_with_reversal_share_pct", ""),
                         reversal_audit.get("tracks_with_zigzag_run", ""),
                         reversal_audit.get("tracks_with_zigzag_share_pct", ""),
                         reversal_audit.get("max_reversals_per_track", ""),
                         reversal_audit.get("small_sample", "")])
    accel_audit = result.get("player_acceleration_audit") or {}
    if accel_audit:
        writer.writerow([]); writer.writerow(["player_acceleration_audit", "accel_flag_mps2", "max_pair_gap_s", "frames_total", "usable_frames", "unusable_frames_excluded", "frames_bad_players", "frames_bad_time", "player_entries", "invalid_track_entries", "invalid_position_entries", "unknown_team_entries", "duplicate_track_entries", "frames_with_duplicate_track", "distinct_tracks", "appearances", "tracks_with_step_pairs", "appearance_pairs", "step_pairs", "pairs_excluded_long_gap", "pairs_excluded_nonpositive_dt", "accel_candidates", "eligible_candidates", "candidates_excluded_invalid_step", "flagged_candidates", "flagged_share_of_eligible_pct", "median_accel_mps2", "mean_accel_mps2", "max_accel_mps2", "median_velocity_change_mps", "mean_velocity_change_mps", "max_velocity_change_mps", "flagged_runs", "median_run_duration_s", "mean_run_duration_s", "max_run_duration_s", "max_run_candidates", "burst_runs", "burst_share_of_runs_pct", "tracks_with_eligible_candidates", "tracks_with_flag", "tracks_with_flag_share_pct", "tracks_with_burst_run", "tracks_with_burst_share_pct", "max_flags_per_track", "small_sample"])
        writer.writerow(["player_acceleration_audit",
                         accel_audit.get("accel_flag_mps2", ""),
                         accel_audit.get("max_pair_gap_s", ""),
                         accel_audit.get("frames_total", ""),
                         accel_audit.get("usable_frames", ""),
                         accel_audit.get("unusable_frames_excluded", ""),
                         accel_audit.get("frames_bad_players", ""),
                         accel_audit.get("frames_bad_time", ""),
                         accel_audit.get("player_entries", ""),
                         accel_audit.get("invalid_track_entries", ""),
                         accel_audit.get("invalid_position_entries", ""),
                         accel_audit.get("unknown_team_entries", ""),
                         accel_audit.get("duplicate_track_entries", ""),
                         accel_audit.get("frames_with_duplicate_track", ""),
                         accel_audit.get("distinct_tracks", ""),
                         accel_audit.get("appearances", ""),
                         accel_audit.get("tracks_with_step_pairs", ""),
                         accel_audit.get("appearance_pairs", ""),
                         accel_audit.get("step_pairs", ""),
                         accel_audit.get("pairs_excluded_long_gap", ""),
                         accel_audit.get("pairs_excluded_nonpositive_dt", ""),
                         accel_audit.get("accel_candidates", ""),
                         accel_audit.get("eligible_candidates", ""),
                         accel_audit.get("candidates_excluded_invalid_step", ""),
                         accel_audit.get("flagged_candidates", ""),
                         accel_audit.get("flagged_share_of_eligible_pct", ""),
                         accel_audit.get("median_accel_mps2", ""),
                         accel_audit.get("mean_accel_mps2", ""),
                         accel_audit.get("max_accel_mps2", ""),
                         accel_audit.get("median_velocity_change_mps", ""),
                         accel_audit.get("mean_velocity_change_mps", ""),
                         accel_audit.get("max_velocity_change_mps", ""),
                         accel_audit.get("flagged_runs", ""),
                         accel_audit.get("median_run_duration_s", ""),
                         accel_audit.get("mean_run_duration_s", ""),
                         accel_audit.get("max_run_duration_s", ""),
                         accel_audit.get("max_run_candidates", ""),
                         accel_audit.get("burst_runs", ""),
                         accel_audit.get("burst_share_of_runs_pct", ""),
                         accel_audit.get("tracks_with_eligible_candidates", ""),
                         accel_audit.get("tracks_with_flag", ""),
                         accel_audit.get("tracks_with_flag_share_pct", ""),
                         accel_audit.get("tracks_with_burst_run", ""),
                         accel_audit.get("tracks_with_burst_share_pct", ""),
                         accel_audit.get("max_flags_per_track", ""),
                         accel_audit.get("small_sample", "")])
    balance_audit = result.get("team_count_balance_audit") or {}
    if balance_audit:
        writer.writerow([]); writer.writerow(["team_count_balance_audit", "max_team_players", "imbalance_gap_players", "frames_total", "usable_frames", "unusable_frames_excluded", "frames_bad_players", "frames_bad_time", "player_entries", "invalid_track_entries", "invalid_position_entries", "unknown_team_entries", "duplicate_track_entries", "frames_with_duplicate_track", "distinct_tracks", "distinct_tracks_team0", "distinct_tracks_team1", "tracks_with_both_team_labels", "tracks_with_unknown_label", "appearances", "appearances_team0", "appearances_team1", "appearances_unknown_team", "appearances_team0_share_pct", "appearances_team1_share_pct", "appearances_unknown_team_share_pct", "median_count_team0", "mean_count_team0", "min_count_team0", "max_count_team0", "median_count_team1", "mean_count_team1", "min_count_team1", "max_count_team1", "median_abs_count_difference", "mean_abs_count_difference", "max_abs_count_difference", "mean_signed_count_difference", "frames_at_max_team0", "frames_at_max_team1", "frames_both_at_max", "frames_both_at_max_share_pct", "frames_overfull", "frames_overfull_share_pct", "frames_overfull_team0", "frames_overfull_team1", "frames_both_overfull", "excess_appearances", "max_frame_excess", "frames_imbalanced", "frames_imbalanced_share_pct", "frames_team0_ahead_by_gap", "frames_team1_ahead_by_gap", "frames_team0_zero", "frames_team1_zero", "frames_no_appearances", "overfull_runs", "median_run_frames", "mean_run_frames", "max_run_frames", "median_run_duration_s", "mean_run_duration_s", "max_run_duration_s", "sustained_runs", "sustained_share_of_runs_pct", "small_sample"])
        writer.writerow(["team_count_balance_audit",
                         balance_audit.get("max_team_players", ""),
                         balance_audit.get("imbalance_gap_players", ""),
                         balance_audit.get("frames_total", ""),
                         balance_audit.get("usable_frames", ""),
                         balance_audit.get("unusable_frames_excluded", ""),
                         balance_audit.get("frames_bad_players", ""),
                         balance_audit.get("frames_bad_time", ""),
                         balance_audit.get("player_entries", ""),
                         balance_audit.get("invalid_track_entries", ""),
                         balance_audit.get("invalid_position_entries", ""),
                         balance_audit.get("unknown_team_entries", ""),
                         balance_audit.get("duplicate_track_entries", ""),
                         balance_audit.get("frames_with_duplicate_track", ""),
                         balance_audit.get("distinct_tracks", ""),
                         balance_audit.get("distinct_tracks_team0", ""),
                         balance_audit.get("distinct_tracks_team1", ""),
                         balance_audit.get("tracks_with_both_team_labels", ""),
                         balance_audit.get("tracks_with_unknown_label", ""),
                         balance_audit.get("appearances", ""),
                         balance_audit.get("appearances_team0", ""),
                         balance_audit.get("appearances_team1", ""),
                         balance_audit.get("appearances_unknown_team", ""),
                         balance_audit.get("appearances_team0_share_pct", ""),
                         balance_audit.get("appearances_team1_share_pct", ""),
                         balance_audit.get("appearances_unknown_team_share_pct", ""),
                         balance_audit.get("median_count_team0", ""),
                         balance_audit.get("mean_count_team0", ""),
                         balance_audit.get("min_count_team0", ""),
                         balance_audit.get("max_count_team0", ""),
                         balance_audit.get("median_count_team1", ""),
                         balance_audit.get("mean_count_team1", ""),
                         balance_audit.get("min_count_team1", ""),
                         balance_audit.get("max_count_team1", ""),
                         balance_audit.get("median_abs_count_difference", ""),
                         balance_audit.get("mean_abs_count_difference", ""),
                         balance_audit.get("max_abs_count_difference", ""),
                         balance_audit.get("mean_signed_count_difference", ""),
                         balance_audit.get("frames_at_max_team0", ""),
                         balance_audit.get("frames_at_max_team1", ""),
                         balance_audit.get("frames_both_at_max", ""),
                         balance_audit.get("frames_both_at_max_share_pct", ""),
                         balance_audit.get("frames_overfull", ""),
                         balance_audit.get("frames_overfull_share_pct", ""),
                         balance_audit.get("frames_overfull_team0", ""),
                         balance_audit.get("frames_overfull_team1", ""),
                         balance_audit.get("frames_both_overfull", ""),
                         balance_audit.get("excess_appearances", ""),
                         balance_audit.get("max_frame_excess", ""),
                         balance_audit.get("frames_imbalanced", ""),
                         balance_audit.get("frames_imbalanced_share_pct", ""),
                         balance_audit.get("frames_team0_ahead_by_gap", ""),
                         balance_audit.get("frames_team1_ahead_by_gap", ""),
                         balance_audit.get("frames_team0_zero", ""),
                         balance_audit.get("frames_team1_zero", ""),
                         balance_audit.get("frames_no_appearances", ""),
                         balance_audit.get("overfull_runs", ""),
                         balance_audit.get("median_run_frames", ""),
                         balance_audit.get("mean_run_frames", ""),
                         balance_audit.get("max_run_frames", ""),
                         balance_audit.get("median_run_duration_s", ""),
                         balance_audit.get("mean_run_duration_s", ""),
                         balance_audit.get("max_run_duration_s", ""),
                         balance_audit.get("sustained_runs", ""),
                         balance_audit.get("sustained_share_of_runs_pct", ""),
                         balance_audit.get("small_sample", ""),])
    clamp_audit = result.get("boundary_clamp_audit") or {}
    if clamp_audit:
        writer.writerow([]); writer.writerow(["boundary_clamp_audit", "edge_tolerance_m", "near_band_m", "frames_total", "usable_frames", "unusable_frames_excluded", "frames_bad_players", "frames_bad_time", "player_entries", "invalid_track_entries", "invalid_position_entries", "unknown_team_entries", "duplicate_track_entries", "frames_with_duplicate_track", "distinct_tracks", "appearances", "on_boundary_appearances", "on_boundary_share_pct", "near_band_appearances", "near_band_share_pct", "interior_appearances", "interior_share_pct", "outside_appearances", "outside_share_pct", "on_boundary_to_near_band_ratio", "on_boundary_low_x", "on_boundary_high_x", "on_boundary_low_y", "on_boundary_high_y", "corner_appearances", "on_boundary_team0", "on_boundary_team1", "on_boundary_unknown_team", "frames_with_on_boundary", "frames_with_on_boundary_share_pct", "median_on_boundary_per_frame", "mean_on_boundary_per_frame", "max_on_boundary_per_frame", "tracks_ever_on_boundary", "tracks_ever_on_boundary_share_pct", "max_on_boundary_per_track", "pinned_runs", "median_run_frames", "mean_run_frames", "max_run_frames", "median_run_duration_s", "mean_run_duration_s", "max_run_duration_s", "sustained_runs", "sustained_share_of_runs_pct", "tracks_with_sustained_run", "small_sample"])
        writer.writerow(["boundary_clamp_audit",
                         clamp_audit.get("edge_tolerance_m", ""),
                         clamp_audit.get("near_band_m", ""),
                         clamp_audit.get("frames_total", ""),
                         clamp_audit.get("usable_frames", ""),
                         clamp_audit.get("unusable_frames_excluded", ""),
                         clamp_audit.get("frames_bad_players", ""),
                         clamp_audit.get("frames_bad_time", ""),
                         clamp_audit.get("player_entries", ""),
                         clamp_audit.get("invalid_track_entries", ""),
                         clamp_audit.get("invalid_position_entries", ""),
                         clamp_audit.get("unknown_team_entries", ""),
                         clamp_audit.get("duplicate_track_entries", ""),
                         clamp_audit.get("frames_with_duplicate_track", ""),
                         clamp_audit.get("distinct_tracks", ""),
                         clamp_audit.get("appearances", ""),
                         clamp_audit.get("on_boundary_appearances", ""),
                         clamp_audit.get("on_boundary_share_pct", ""),
                         clamp_audit.get("near_band_appearances", ""),
                         clamp_audit.get("near_band_share_pct", ""),
                         clamp_audit.get("interior_appearances", ""),
                         clamp_audit.get("interior_share_pct", ""),
                         clamp_audit.get("outside_appearances", ""),
                         clamp_audit.get("outside_share_pct", ""),
                         clamp_audit.get("on_boundary_to_near_band_ratio", ""),
                         clamp_audit.get("on_boundary_low_x", ""),
                         clamp_audit.get("on_boundary_high_x", ""),
                         clamp_audit.get("on_boundary_low_y", ""),
                         clamp_audit.get("on_boundary_high_y", ""),
                         clamp_audit.get("corner_appearances", ""),
                         clamp_audit.get("on_boundary_team0", ""),
                         clamp_audit.get("on_boundary_team1", ""),
                         clamp_audit.get("on_boundary_unknown_team", ""),
                         clamp_audit.get("frames_with_on_boundary", ""),
                         clamp_audit.get("frames_with_on_boundary_share_pct", ""),
                         clamp_audit.get("median_on_boundary_per_frame", ""),
                         clamp_audit.get("mean_on_boundary_per_frame", ""),
                         clamp_audit.get("max_on_boundary_per_frame", ""),
                         clamp_audit.get("tracks_ever_on_boundary", ""),
                         clamp_audit.get("tracks_ever_on_boundary_share_pct", ""),
                         clamp_audit.get("max_on_boundary_per_track", ""),
                         clamp_audit.get("pinned_runs", ""),
                         clamp_audit.get("median_run_frames", ""),
                         clamp_audit.get("mean_run_frames", ""),
                         clamp_audit.get("max_run_frames", ""),
                         clamp_audit.get("median_run_duration_s", ""),
                         clamp_audit.get("mean_run_duration_s", ""),
                         clamp_audit.get("max_run_duration_s", ""),
                         clamp_audit.get("sustained_runs", ""),
                         clamp_audit.get("sustained_share_of_runs_pct", ""),
                         clamp_audit.get("tracks_with_sustained_run", ""),
                         clamp_audit.get("small_sample", "")])
    ownership_audit = result.get("ball_ownership_margin_audit") or {}
    if ownership_audit:
        writer.writerow([]); writer.writerow(["ball_ownership_margin_audit", "owner_radius_m", "contested_margin_m", "frames_total", "usable_frames", "unusable_frames_excluded", "frames_bad_players", "frames_bad_time", "frames_no_ball", "frames_bad_ball", "frames_ball_no_owner", "player_entries", "invalid_track_entries", "invalid_position_entries", "unknown_team_entries", "duplicate_track_entries", "frames_with_duplicate_track", "appearances", "owned_frames", "owned_share_pct", "owned_team0", "owned_team1", "owned_unknown_team", "median_owner_distance_m", "mean_owner_distance_m", "max_owner_distance_m", "median_margin_m", "mean_margin_m", "min_margin_m", "contested_frames", "contested_share_of_owned_pct", "contested_by_opponent", "contested_by_opponent_share_of_owned_pct", "contested_by_teammate", "contested_unknown_team", "owner_frames_without_runner_up", "near_cutoff_frames", "near_cutoff_share_of_owned_pct", "distinct_owner_tracks", "max_owned_frames_per_track", "owner_changes", "ownership_spells", "median_spell_frames", "mean_spell_frames", "max_spell_frames", "median_spell_duration_s", "mean_spell_duration_s", "max_spell_duration_s", "stable_spells", "stable_share_of_spells_pct", "small_sample"])
        writer.writerow(["ball_ownership_margin_audit",
                         ownership_audit.get("owner_radius_m", ""),
                         ownership_audit.get("contested_margin_m", ""),
                         ownership_audit.get("frames_total", ""),
                         ownership_audit.get("usable_frames", ""),
                         ownership_audit.get("unusable_frames_excluded", ""),
                         ownership_audit.get("frames_bad_players", ""),
                         ownership_audit.get("frames_bad_time", ""),
                         ownership_audit.get("frames_no_ball", ""),
                         ownership_audit.get("frames_bad_ball", ""),
                         ownership_audit.get("frames_ball_no_owner", ""),
                         ownership_audit.get("player_entries", ""),
                         ownership_audit.get("invalid_track_entries", ""),
                         ownership_audit.get("invalid_position_entries", ""),
                         ownership_audit.get("unknown_team_entries", ""),
                         ownership_audit.get("duplicate_track_entries", ""),
                         ownership_audit.get("frames_with_duplicate_track", ""),
                         ownership_audit.get("appearances", ""),
                         ownership_audit.get("owned_frames", ""),
                         ownership_audit.get("owned_share_pct", ""),
                         ownership_audit.get("owned_team0", ""),
                         ownership_audit.get("owned_team1", ""),
                         ownership_audit.get("owned_unknown_team", ""),
                         ownership_audit.get("median_owner_distance_m", ""),
                         ownership_audit.get("mean_owner_distance_m", ""),
                         ownership_audit.get("max_owner_distance_m", ""),
                         ownership_audit.get("median_margin_m", ""),
                         ownership_audit.get("mean_margin_m", ""),
                         ownership_audit.get("min_margin_m", ""),
                         ownership_audit.get("contested_frames", ""),
                         ownership_audit.get("contested_share_of_owned_pct", ""),
                         ownership_audit.get("contested_by_opponent", ""),
                         ownership_audit.get("contested_by_opponent_share_of_owned_pct", ""),
                         ownership_audit.get("contested_by_teammate", ""),
                         ownership_audit.get("contested_unknown_team", ""),
                         ownership_audit.get("owner_frames_without_runner_up", ""),
                         ownership_audit.get("near_cutoff_frames", ""),
                         ownership_audit.get("near_cutoff_share_of_owned_pct", ""),
                         ownership_audit.get("distinct_owner_tracks", ""),
                         ownership_audit.get("max_owned_frames_per_track", ""),
                         ownership_audit.get("owner_changes", ""),
                         ownership_audit.get("ownership_spells", ""),
                         ownership_audit.get("median_spell_frames", ""),
                         ownership_audit.get("mean_spell_frames", ""),
                         ownership_audit.get("max_spell_frames", ""),
                         ownership_audit.get("median_spell_duration_s", ""),
                         ownership_audit.get("mean_spell_duration_s", ""),
                         ownership_audit.get("max_spell_duration_s", ""),
                         ownership_audit.get("stable_spells", ""),
                         ownership_audit.get("stable_share_of_spells_pct", ""),
                         ownership_audit.get("small_sample", "")])
    possession_audit = result.get("possession_estimate_margin_audit") or {}
    if possession_audit:
        writer.writerow([]); writer.writerow(["possession_estimate_margin_audit", "credit_radius_m", "contested_margin_m", "owner_radius_m", "frames_total", "usable_frames", "unusable_frames_excluded", "frames_bad_players", "frames_bad_time", "frames_no_ball", "frames_bad_ball", "frames_ball_no_appearance", "frames_ball_beyond_radius", "frames_blocked_unknown_team", "player_entries", "invalid_track_entries", "invalid_position_entries", "unknown_team_entries", "duplicate_track_entries", "frames_with_duplicate_track", "appearances", "credited_frames", "credited_share_pct", "credited_team0", "credited_team1", "team0_share_of_credited_pct", "team1_share_of_credited_pct", "team0_share_flip_low_pct", "team0_share_flip_high_pct", "median_credited_distance_m", "mean_credited_distance_m", "max_credited_distance_m", "median_opponent_margin_m", "mean_opponent_margin_m", "min_opponent_margin_m", "contested_frames", "contested_share_of_credited_pct", "contested_team0", "contested_team1", "credited_without_opponent", "loose_frames", "loose_share_of_credited_pct", "near_cutoff_frames", "near_cutoff_share_of_credited_pct", "both_teams_inside_frames", "both_teams_inside_share_of_credited_pct", "team_changes", "possession_spells", "median_spell_frames", "mean_spell_frames", "max_spell_frames", "median_spell_duration_s", "mean_spell_duration_s", "max_spell_duration_s", "small_sample"])
        writer.writerow(["possession_estimate_margin_audit",
                         possession_audit.get("credit_radius_m", ""),
                         possession_audit.get("contested_margin_m", ""),
                         possession_audit.get("owner_radius_m", ""),
                         possession_audit.get("frames_total", ""),
                         possession_audit.get("usable_frames", ""),
                         possession_audit.get("unusable_frames_excluded", ""),
                         possession_audit.get("frames_bad_players", ""),
                         possession_audit.get("frames_bad_time", ""),
                         possession_audit.get("frames_no_ball", ""),
                         possession_audit.get("frames_bad_ball", ""),
                         possession_audit.get("frames_ball_no_appearance", ""),
                         possession_audit.get("frames_ball_beyond_radius", ""),
                         possession_audit.get("frames_blocked_unknown_team", ""),
                         possession_audit.get("player_entries", ""),
                         possession_audit.get("invalid_track_entries", ""),
                         possession_audit.get("invalid_position_entries", ""),
                         possession_audit.get("unknown_team_entries", ""),
                         possession_audit.get("duplicate_track_entries", ""),
                         possession_audit.get("frames_with_duplicate_track", ""),
                         possession_audit.get("appearances", ""),
                         possession_audit.get("credited_frames", ""),
                         possession_audit.get("credited_share_pct", ""),
                         possession_audit.get("credited_team0", ""),
                         possession_audit.get("credited_team1", ""),
                         possession_audit.get("team0_share_of_credited_pct", ""),
                         possession_audit.get("team1_share_of_credited_pct", ""),
                         possession_audit.get("team0_share_flip_low_pct", ""),
                         possession_audit.get("team0_share_flip_high_pct", ""),
                         possession_audit.get("median_credited_distance_m", ""),
                         possession_audit.get("mean_credited_distance_m", ""),
                         possession_audit.get("max_credited_distance_m", ""),
                         possession_audit.get("median_opponent_margin_m", ""),
                         possession_audit.get("mean_opponent_margin_m", ""),
                         possession_audit.get("min_opponent_margin_m", ""),
                         possession_audit.get("contested_frames", ""),
                         possession_audit.get("contested_share_of_credited_pct", ""),
                         possession_audit.get("contested_team0", ""),
                         possession_audit.get("contested_team1", ""),
                         possession_audit.get("credited_without_opponent", ""),
                         possession_audit.get("loose_frames", ""),
                         possession_audit.get("loose_share_of_credited_pct", ""),
                         possession_audit.get("near_cutoff_frames", ""),
                         possession_audit.get("near_cutoff_share_of_credited_pct", ""),
                         possession_audit.get("both_teams_inside_frames", ""),
                         possession_audit.get("both_teams_inside_share_of_credited_pct", ""),
                         possession_audit.get("team_changes", ""),
                         possession_audit.get("possession_spells", ""),
                         possession_audit.get("median_spell_frames", ""),
                         possession_audit.get("mean_spell_frames", ""),
                         possession_audit.get("max_spell_frames", ""),
                         possession_audit.get("median_spell_duration_s", ""),
                         possession_audit.get("mean_spell_duration_s", ""),
                         possession_audit.get("max_spell_duration_s", ""),
                         possession_audit.get("small_sample", "")])
    return send_file(io.BytesIO(out.getvalue().encode()), mimetype="text/csv",
                     as_attachment=True, download_name="pitch-replay-stats.csv")



def _interp_series(series, t, max_gap=2.0, hold=0.6):
    """Interpolate (t, values) series at time t. Holds briefly at the
    ends so labels do not blink out between detections."""
    if not series:
        return None
    if t <= series[0][0]:
        return series[0][1] if series[0][0] - t <= hold else None
    if t >= series[-1][0]:
        return series[-1][1] if t - series[-1][0] <= hold else None
    import bisect
    times = [q[0] for q in series]
    i = bisect.bisect_right(times, t) - 1
    ta, va = series[i]; tb, vb = series[i + 1]
    if tb - ta > max_gap:
        return va if t - ta <= hold else (vb if tb - t <= hold else None)
    frac = 0 if tb == ta else (t - ta) / (tb - ta)
    return [va[k] + (vb[k] - va[k]) * frac for k in range(len(va))]


@app.post("/api/annotate")
def annotate_video():
    """Main output: annotate the original video with floating labels.

    Labels are interpolated onto every original video frame, not snapped
    to sampled detections, then smoothed with a Kalman style filter and
    a jump clamp so they glide above the real players. Landmarks only
    set the speed scale. Weak calibration still labels players, but the
    speed is marked as a rough estimate. Jersey numbers are manual
    entry only and are not read automatically from the video.
    """
    body = request.get_json(force=True)
    name = secure_filename(body.get("file", ""))
    result = body.get("result") or {}
    max_duration = float(body.get("max_duration") or 120)
    show_labels = body.get("labels", True); show_trails = body.get("trails", True); show_passes = body.get("passes", True); show_boxes = body.get("boxes", True)
    src = UPLOADS / name
    if not src.exists() or not result.get("frames"):
        return jsonify(error="Upload and analyse a video first, then export the annotated video."), 400
    info = video_info(src); fps = info["fps"] or 30
    scale = min(1.0, 960 / max(info["width"], 1))
    width, height = int(info["width"] * scale), int(info["height"] * scale)
    width -= width % 2; height -= height % 2
    # Boxes were measured at processing width. Convert to output width.
    proc_w = float((result.get("analysis") or {}).get("processing_width") or width)
    box_scale = width / max(proc_w, 1)
    diag = result.get("diagnostics") or {}
    weak_cal = bool(diag.get("strip_risk")) or int(diag.get("calibration_points") or 0) < 6
    players_by_id = {pl["id"]: pl for pl in result.get("players", [])}
    frames = sorted(result["frames"], key=lambda f: f["t"])
    # Per track time series in image space and pitch space.
    box_series, pos_series = {}, {}
    for fr in frames:
        for pl in fr.get("players", []):
            pos_series.setdefault(pl["track"], []).append((fr["t"], [float(pl["pos"][0]), float(pl["pos"][1])]))
            if pl.get("box"):
                box_series.setdefault(pl["track"], []).append((fr["t"], [float(v) * box_scale for v in pl["box"]]))
    ball_series = [(fr["t"], [float(fr["ball"][0]), float(fr["ball"][1])]) for fr in frames if fr.get("ball")]
    ball_px_series = [(fr["t"], [float(fr["ball_px"][0]) * box_scale, float(fr["ball_px"][1]) * box_scale])
                      for fr in frames if fr.get("ball_px")]
    # Camera homographies, frame to calibration reference frame. A point
    # seen at time ts is moved to the current frame by going through the
    # reference frame, so trails and pass paths stick to the field while
    # the camera pans and zooms with the ball instead of sliding across
    # the screen in old screen coordinates.
    cam_series = [(fr["t"], np.asarray(fr["cam_h"], dtype=np.float64))
                  for fr in frames if fr.get("cam_h")]
    def cam_at(t):
        if not cam_series:
            return None
        return min(cam_series, key=lambda q: abs(q[0] - t))[1]
    def to_current(point, ts, t_now):
        h_then, h_now = cam_at(ts), cam_at(t_now)
        if h_then is None or h_now is None:
            return [float(point[0]), float(point[1])]
        try:
            ref = transform_point(point, h_then)
            return transform_point(ref, np.linalg.inv(h_now))
        except (cv2.error, np.linalg.LinAlgError):
            return [float(point[0]), float(point[1])]
    # Pass events: owned, released, travelled, received. No line is
    # drawn when the ball is lost, so fake passes do not appear.
    pass_events = detect_pass_events(frames)
    out_name = f"pitch-replay-annotated-{uuid.uuid4().hex[:8]}.mp4"
    out_path = OUTPUT / out_name
    writer = None; codec_used = ""
    for codec in ("avc1", "H264", "mp4v"):
        w = cv2.VideoWriter(str(out_path), cv2.VideoWriter_fourcc(*codec), fps, (width, height))
        if w.isOpened():
            writer = w; codec_used = codec; break
        w.release()
    if writer is None:
        return jsonify(error="Could not create annotated MP4 on this computer. Check that the app folder is writable, then try again."), 500
    cap = cv2.VideoCapture(str(src)); frame_no = 0; written = 0
    label_state = {}   # track -> [x, y, vx, vy] Kalman style anchor
    speed_state = {}
    trail_history = {}
    max_label_jump = 0.0; boxes_drawn = 0; ball_frames = 0; compensated_frames = 0
    while True:
        t = frame_no / fps
        if max_duration and t > max_duration:
            break
        ok, raw = cap.read()
        if not ok:
            break
        frame = cv2.resize(raw, (width, height), interpolation=cv2.INTER_AREA) if scale < 1 else raw
        ball = _interp_series(ball_series, t, max_gap=1.5, hold=0.4)
        states = {}
        for track_id, series in box_series.items():
            box = _interp_series(series, t)
            if box is None:
                continue
            pos = _interp_series(pos_series.get(track_id, []), t)
            states[track_id] = {"box": box, "pos": pos}
        owner_id = None; best = 3.0
        if ball:
            for track_id, st in states.items():
                if st["pos"] and math.dist(st["pos"], ball) < best:
                    best = math.dist(st["pos"], ball); owner_id = track_id
        ball_px_now = _interp_series(ball_px_series, t, max_gap=0.8, hold=0.3)
        if ball_px_now:
            ball_frames += 1
            bx, by = int(ball_px_now[0]), int(ball_px_now[1])
            for k in range(1, 11):
                past = _interp_series(ball_px_series, t - k * 0.1, max_gap=0.8, hold=0.3)
                if past:
                    cv2.circle(frame, (int(past[0]), int(past[1])), max(2, 7 - k // 2), (0, 220, 255), -1)
            pulse = int(17 + 4 * math.sin(t * 6))
            cv2.circle(frame, (bx, by), pulse + 5, (0, 0, 0), 3)
            cv2.circle(frame, (bx, by), pulse, (0, 235, 255), 4)
            cv2.circle(frame, (bx, by), 6, (255, 255, 255), -1)
            cv2.circle(frame, (bx, by), 6, (0, 0, 0), 2)
            lx = int(min(bx + 26, width - 70)); ly = int(max(by - 34, 24))
            cv2.line(frame, (bx, by), (lx, ly + 6), (0, 235, 255), 2)
            cv2.rectangle(frame, (lx - 4, ly - 18), (lx + 58, ly + 8), (0, 0, 0), -1)
            cv2.putText(frame, "BALL", (lx, ly), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (0, 235, 255), 2, cv2.LINE_AA)
        if cam_series:
            compensated_frames += 1
        if show_passes:
            for ev in pass_events:
                if not (ev["t_start"] - 0.2 <= t <= ev["t_end"] + 1.4):
                    continue
                # Animated arrow along the real ball path. Each path
                # point is warped from its own frame into this frame,
                # so the line stays on the field during the pan.
                path_pts = []
                for q in ev["path"]:
                    if q.get("ball_px") and q["t"] <= t + 0.05:
                        px = [q["ball_px"][0] * box_scale, q["ball_px"][1] * box_scale]
                        path_pts.append(to_current(px, q["t"], t))
                if ball_px_now and ev["t_start"] <= t <= ev["t_end"] + 0.3:
                    path_pts.append(list(ball_px_now))
                if len(path_pts) >= 2:
                    for a, b in zip(path_pts, path_pts[1:]):
                        cv2.line(frame, (int(a[0]), int(a[1])), (int(b[0]), int(b[1])), (0, 215, 255), 3)
                    tip, tail = path_pts[-1], path_pts[-2]
                    ang = math.atan2(tip[1] - tail[1], tip[0] - tail[0])
                    for da in (2.6, -2.6):
                        cv2.line(frame, (int(tip[0]), int(tip[1])),
                                 (int(tip[0] + 18 * math.cos(ang + da)), int(tip[1] + 18 * math.sin(ang + da))),
                                 (0, 215, 255), 3)
                    cv2.putText(frame, "PASS", (int(tip[0]) + 10, max(20, int(tip[1]) - 14)),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.65, (0, 215, 255), 2)
        for track_id, st in states.items():
            x, y, w, h = st["box"]
            feet = (x + w / 2, y + h)
            hist = trail_history.setdefault(track_id, [])
            hist.append((t, feet)); trail_history[track_id] = [q for q in hist if t - q[0] <= 3.0]
            if show_trails and len(trail_history[track_id]) > 1:
                pts = []
                for q in trail_history[track_id]:
                    cur = to_current(q[1], q[0], t)
                    pts.append((int(cur[0]), int(cur[1])))
                for a, b in zip(pts, pts[1:]):
                    cv2.line(frame, a, b, (80, 200, 255), 2)
            meta = players_by_id.get(track_id, {})
            team = meta.get("team", 0)
            colour = (255, 255, 255) if team else (255, 170, 60)
            if show_boxes:
                cv2.rectangle(frame, (int(x), int(y)), (int(x + w), int(y + h)), colour, 2)
                boxes_drawn += 1
            # Movement direction arrow from the feet, using the recent
            # trail direction warped into the current frame. Length grows
            # with the smoothed speed below, capped so it cannot teleport.
            if show_trails and len(trail_history[track_id]) > 4:
                old_q = trail_history[track_id][0]
                old_cur = to_current(old_q[1], old_q[0], t)
                dx, dy = feet[0] - old_cur[0], feet[1] - old_cur[1]
                norm = math.hypot(dx, dy)
                if norm > 6:
                    arrow_len = min(46.0, 14.0 + norm * 0.35)
                    cv2.arrowedLine(frame, (int(feet[0]), int(feet[1])),
                                    (int(feet[0] + dx / norm * arrow_len), int(feet[1] + dy / norm * arrow_len)),
                                    colour, 2, tipLength=0.35)
            if not show_labels:
                continue
            # Speed from pitch positions half a second apart, smoothed.
            speed = speed_state.get(track_id, 0.0)
            pos_now, pos_then = st["pos"], _interp_series(pos_series.get(track_id, []), t - 0.5)
            if pos_now and pos_then:
                raw_speed = math.dist(pos_now, pos_then) / 0.5 * 3.6
                if raw_speed <= 35:  # faster than that is a tracking jump
                    speed = 0.75 * speed + 0.25 * raw_speed
                speed_state[track_id] = speed
            label = meta.get("name") or f"Track {track_id}"
            jersey = str(meta.get("jersey_number") or "").strip()
            if jersey:
                label += f" #{jersey}"
            label += f" {'White' if team else 'Blue'} {'~' if weak_cal else ''}{speed:.0f} km/h"
            if track_id == owner_id:
                label += " ON BALL"
            # Anchor above the head, Kalman style smoothing, jump clamp.
            target = (x + w / 2, max(26.0, y - 14))
            prev = label_state.get(track_id)
            if prev is None:
                anchor = target; vel = (0.0, 0.0)
            else:
                px, py, vx, vy = prev
                warped = to_current([px, py], t - 1.0 / fps, t)
                px, py = warped[0], warped[1]
                pred = (px + vx / fps, py + vy / fps)
                anchor = (pred[0] + 0.35 * (target[0] - pred[0]), pred[1] + 0.35 * (target[1] - pred[1]))
                step = math.dist(anchor, (px, py)); max_step = max(4.0, width * 0.008)
                if step > max_step:
                    anchor = (px + (anchor[0] - px) / step * max_step, py + (anchor[1] - py) / step * max_step)
                    step = max_step
                max_label_jump = max(max_label_jump, step)
                vel = ((anchor[0] - px) * fps * 0.5 + vx * 0.5, (anchor[1] - py) * fps * 0.5 + vy * 0.5)
            label_state[track_id] = [anchor[0], anchor[1], vel[0], vel[1]]
            (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.48, 2)
            lx = int(max(0, min(width - tw - 8, anchor[0] - tw / 2))); ly = int(max(th + 8, anchor[1]))
            cv2.line(frame, (int(anchor[0]), ly + 4), (int(x + w / 2), int(y)), (0, 255, 170) if track_id == owner_id else (220, 220, 220), 1)
            cv2.rectangle(frame, (lx - 4, ly - th - 6), (lx + tw + 4, ly + 4), (15, 25, 20), -1)
            cv2.putText(frame, label, (lx, ly), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (0, 255, 170) if track_id == owner_id else (255, 255, 255), 2)
        cv2.putText(frame, f"Boxes {len(states)}  Ball {'found' if ball_px_now else 'lost'}  Camera compensation {'on' if cam_series else 'off'}",
                    (12, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 2)
        if weak_cal:
            cv2.putText(frame, "Speed is a rough estimate. Landmarks set the scale.", (12, height - 14), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 215, 255), 2)
        writer.write(frame); written += 1; frame_no += 1
    cap.release(); writer.release()
    if written == 0 or not out_path.exists() or out_path.stat().st_size == 0:
        return jsonify(error="Annotated render produced no video frames. Analyse the first 2 minutes, then try again."), 500
    # Chrome plays H.264 MP4 reliably. mp4v often downloads but will not
    # preview. If ffmpeg is available and codec was not H.264, transcode.
    transcoded = False
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg and codec_used not in ("avc1", "H264"):
        tmp_path = OUTPUT / (out_path.stem + "-h264.mp4")
        try:
            proc = subprocess.run([ffmpeg, "-y", "-i", str(out_path), "-c:v", "libx264",
                                   "-pix_fmt", "yuv420p", "-movflags", "+faststart",
                                   "-an", str(tmp_path)], capture_output=True, timeout=600)
            if proc.returncode == 0 and tmp_path.exists() and tmp_path.stat().st_size > 0:
                tmp_path.replace(out_path); transcoded = True; codec_used = "h264-ffmpeg"
            else:
                tmp_path.unlink(missing_ok=True)
        except Exception:
            tmp_path.unlink(missing_ok=True)
    size = out_path.stat().st_size
    return jsonify(ok=True, file=out_name,
                   preview_url=f"/output/{out_name}",
                   download_url=f"/output/{out_name}?download=1",
                   saved_to=str(out_path), size_bytes=size,
                   size_mb=round(size / 1048576, 2), frames=written,
                   fps=fps, width=width, height=height, codec=codec_used,
                   transcoded=transcoded,
                   max_label_jump_px=round(max_label_jump, 1),
                   boxes_per_frame=round(boxes_drawn / max(written, 1), 1),
                   ball_found_pct=round(ball_frames / max(written, 1) * 100),
                   camera_compensated_pct=round(compensated_frames / max(written, 1) * 100),
                   pass_events=len(pass_events),
                   duration_seconds=round(written / fps, 1) if fps else 0,
                   note="Saved in the app output folder. Preview below, or use the direct download link.")


@app.get("/output/<path:name>")
def serve_output(name):
    safe = secure_filename(name)
    path = OUTPUT / safe
    if not path.exists():
        return jsonify(error="Annotated video not found. Render it again."), 404
    download = request.args.get("download") == "1"
    resp = send_file(path, mimetype="video/mp4", as_attachment=download,
                     download_name="pitch-replay-annotated.mp4", conditional=True)
    resp.headers["Accept-Ranges"] = "bytes"
    return resp


INDEX_HTML = r"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Pitch Replay Stats</title><style>
body{margin:0;font-family:Arial,sans-serif;background:#0d1512;color:#eef5ef}header{padding:18px 22px;background:#12241a}h1{margin:0}main{max-width:1180px;margin:auto;padding:18px}
.card{background:#16241c;border:1px solid #2b4636;border-radius:14px;padding:16px;margin:14px 0}button{background:#f5c518;border:0;border-radius:9px;padding:11px 15px;font-weight:700;cursor:pointer;margin:4px}
button.secondary{background:#284434;color:white}input,select{padding:10px;border-radius:8px;border:1px solid #466653;background:#0d1512;color:white}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:14px}@media(max-width:800px){.grid{grid-template-columns:1fr}}
video,canvas{width:100%;border-radius:10px;background:#000}.wrap{position:relative}.dot{position:absolute;width:36px;height:36px;cursor:grab;touch-action:none;border:3px solid #f5c518;border-radius:50%;transform:translate(-50%,-50%);background:rgba(17,17,17,.88);color:#fff;font-size:12px;font-weight:800;display:flex;align-items:center;justify-content:center}
table{width:100%;border-collapse:collapse}td,th{padding:8px;border-bottom:1px solid #2b4636;text-align:left}.muted{color:#b7c9bb}.stat{font-size:30px;font-weight:800}.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:10px}
.pill{display:inline-block;cursor:pointer;background:#284434;border-radius:99px;padding:5px 10px;margin:3px}.event{background:#284434;color:white}.event:hover{background:#f5c518;color:#111}
</style></head><body><header><h1>Pitch Replay Stats</h1><div class="muted">Upload a game clip. Get floating labels above the real players in your original video.</div></header><main>
<section class="card"><h2>1. Upload or try the demo</h2><input type="file" id="file" accept="video/*"><button onclick="upload()">Upload video</button>
<button class="secondary" onclick="demo()">Run demo</button> <span id="status"></span>
<p class="muted">Works with short clips and full matches up to about an hour. Long videos switch to fast mode automatically. Best results come from a fixed wide camera. Distance, speed, space control and possession are estimates.</p><div id="history"></div></section>
<section class="card" id="calCard" style="display:none"><h2>2. Calibrate using landmarks you can actually see</h2>
<p>Only click landmarks you can actually see in this frame. Pick a landmark name, then click that exact spot or line crossing. Use 6 to 8. Four is the minimum and often makes a narrow strip map. Spread them left, right, near, and far. Good choices are the center spot, penalty spots, penalty box line crossings, halfway line crossings, and goal centers. If a landmark is not visible, skip it and choose another one.</p>
<div><label>Landmark <select id="landmark"></select></label>
<label>Frame time seconds <input id="posterTime" type="number" min="0" step="1" value="0" style="width:90px"></label>
<button class="secondary" onclick="loadPosterFrame()">Load this frame</button>
<b id="landmarkCount">0 landmarks clicked, need at least 4</b></div>
<p id="stepPrompt" style="font-weight:700;color:#ffd166">Step 1: pick a landmark name. Step 2: click that exact spot, or click a green suggested dot to snap to it. Step 3: drag the big numbered dot to adjust. Repeat until you have 6 to 8.</p><div class="wrap" id="posterWrap"><img id="poster" style="width:100%;border-radius:10px"><div id="magnifier" style="display:none;position:absolute;width:170px;height:170px;border:3px solid #f5c518;border-radius:50%;pointer-events:none;background-repeat:no-repeat;box-shadow:0 4px 18px #000;z-index:5"></div></div>
<div id="calibrationList" class="muted"></div><p id="spreadWarning" style="color:#ffd166"></p><button class="secondary" onclick="suggestLandmarks()">Suggest visible line crossings</button><button class="secondary" onclick="document.querySelectorAll('.suggestDot').forEach(d=>d.remove())">Clear suggestions</button><span class="muted">Suggestions are hollow dots only. You still pick the landmark name, then click the matching crossing.</span>
<label>Analyse <select id="maxDuration"><option value="120">First 2 minutes (test)</option><option value="300">First 5 minutes</option><option value="0">Full video</option></select></label><button class="secondary" onclick="undoLandmark()">Undo last point</button><button class="secondary" onclick="deleteSelectedLandmark()">Delete selected landmark</button><button class="secondary" onclick="resetLandmarks()">Reset calibration</button><button onclick="analyse()">Analyse video</button><button class="secondary" id="cancelBtn" onclick="cancelAnalyse()" style="display:none">Cancel analysis</button><div id="progressWrap" style="display:none;margin-top:12px"><div style="background:#284434;border-radius:99px;height:18px;overflow:hidden"><div id="progressBar" style="background:#f5c518;height:100%;width:0%"></div></div><p id="progressText" class="muted"></p></div></section>
<section id="results" style="display:none">
<div class="grid"><div class="card"><h2>Game video</h2><video id="video" controls></video>
<h3>Tag events while you watch</h3><label>Team <select id="eventTeam"><option value="0">Blue</option><option value="1">White</option></select></label>
<label>Player <input id="eventPlayer" placeholder="Optional name"></label><div id="eventButtons"></div><div id="eventCounts"></div></div>
<div class="card"><h2>Annotated original video (main output)</h2><p class="muted">Floating labels and boxes above the real players in your video. Camera motion compensation warps trails and pass paths through pans and zooms so they stick to the field while the camera follows the ball. Landmarks only set the speed scale, so labels still work if calibration is weak. Speed then shows with a ~ as a rough estimate.</p><label><input type="checkbox" id="showLabels" checked> Floating labels</label>
<label><input type="checkbox" id="showTrails" checked> Route trails</label>
<label><input type="checkbox" id="showPasses" checked> Pass lines</label>
<label><input type="checkbox" id="showBoxes" checked> Player boxes</label>
<br><button id="annotateBtn" onclick="downloadAnnotated()" style="font-size:18px;padding:14px 20px">Create annotated video</button>
<p id="annotateStatus" style="font-weight:700"></p>
<video id="annotatedVideo" controls playsinline style="display:none"></video>
<p><a id="annotatedDownload" href="#" download="pitch-replay-annotated.mp4" style="display:none;font-size:18px;font-weight:800;color:#f5c518">Download annotated MP4</a> <span id="annotatedMeta" class="muted"></span></p>
<p class="muted">The annotated video is saved in the app output folder first, then previewed here. Default render is the analysed first 2 minutes so it does not try to render the full match.</p><p class="muted">Track numbers are computer track IDs, not jersey shirt numbers. Jersey numbers are not read automatically from the video. Type a jersey number in the player table if you know it, and it will show in labels.</p><details><summary style="cursor:pointer;font-weight:700">2D pitch replay v12, smoothed by track ID</summary><h3>2D pitch replay</h3><p class="muted">Dots are matched by track ID and interpolated between sampled frames. Visible area zooms to the calibrated part of the pitch so a box-only clip does not cram everyone into one corner.</p><label>View <select id="pitchView"><option value="visible" selected>Visible area</option><option value="full">Full pitch</option></select></label><canvas id="pitch" width="1050" height="680"></canvas>
<input type="range" id="scrub" min="0" max="0" value="0" style="width:100%"><button onclick="playReplay()">Play replay</button>
<label><input type="checkbox" id="heat" checked> Heatmap</label>
<span id="clock"></span></details></div></div>
<section class="card" id="diagnosticsCard"><h2>Detection quality</h2><div id="diagnostics"></div></section>
<section class="card"><h2>Team stats</h2><div class="cards" id="teamCards"></div></section>
<section class="card"><h2>Player stats</h2><p class="muted">Rename a track and tick Me for your own stats. Tracks can split when players cross or leave the frame.</p>
<div style="overflow:auto"><table><thead><tr><th>Me</th><th>Player name</th><th>Jersey number manual</th><th>Team</th><th>Distance est.</th><th>Top speed est.</th><th>Average position</th><th>Thirds L/M/R</th><th>Tracked</th></tr></thead><tbody id="players"></tbody></table></div>
<button onclick="exportCsv()">Export CSV</button></section></section></main>
<script>
let uploaded=null,clickedLandmarks=[],result=null,selected=null,playing=false,selectedLandmark=-1,suggestedPoints=[];
const $=id=>document.getElementById(id);
async function upload(){const f=$('file').files[0];if(!f)return alert('Choose a video first');$('status').textContent='Uploading...';
 const fd=new FormData();fd.append('video',f);const r=await fetch('/api/upload',{method:'POST',body:fd});uploaded=await r.json();
 if(uploaded.error)return alert(uploaded.error);$('poster').src=uploaded.poster;$('video').src=uploaded.video_url;$('calCard').style.display='block';
 $('posterTime').value=Math.round(uploaded.info.duration/2);$('status').textContent=`${uploaded.info.width}x${uploaded.info.height}, ${uploaded.info.duration}s`;resetLandmarks();}
const landmarks=[
 ['Center spot',[52.5,34]],['Halfway line, far touchline',[52.5,0]],['Halfway line, near touchline',[52.5,68]],
 ['Left penalty spot',[11,34]],['Right penalty spot',[94,34]],
 ['Left penalty box line crossing, far side',[16.5,13.84]],['Left penalty box line crossing, near side',[16.5,54.16]],
 ['Right penalty box line crossing, far side',[88.5,13.84]],['Right penalty box line crossing, near side',[88.5,54.16]],
 ['Left six yard box line crossing, far side',[5.5,24.84]],['Left six yard box line crossing, near side',[5.5,43.16]],
 ['Right six yard box line crossing, far side',[99.5,24.84]],['Right six yard box line crossing, near side',[99.5,43.16]],
 ['Left goal center',[0,34]],['Right goal center',[105,34]],
 ['Left penalty box edge on goal line, far side',[0,13.84]],['Left penalty box edge on goal line, near side',[0,54.16]],
 ['Right penalty box edge on goal line, far side',[105,13.84]],['Right penalty box edge on goal line, near side',[105,54.16]]];
$('landmark').innerHTML=landmarks.map((l,i)=>`<option value="${i}">${l[0]}</option>`).join('');
async function loadPosterFrame(){if(!uploaded)return;const t=+$('posterTime').value||0;
 const r=await fetch(`/api/poster?file=${encodeURIComponent(uploaded.file)}&t=${t}`);const data=await r.json();
 if(data.error)return alert(data.error);$('poster').src=data.poster;resetLandmarks();}
function renderCalibration(){document.querySelectorAll('.dot').forEach(d=>d.remove());
 clickedLandmarks.forEach((c,i)=>{const d=document.createElement('div');d.className='dot';d.title=c.name;
  d.textContent=i+1;d.title=c.name+' drag to adjust';d.onpointerdown=e=>startDragLandmark(e,i);d.style.left=(c.image[0]*100)+'%';d.style.top=(c.image[1]*100)+'%';$('posterWrap').appendChild(d);});
 $('landmarkCount').textContent=`${clickedLandmarks.length} landmarks clicked`+(clickedLandmarks.length>=4?', ready to analyse':`, need ${4-clickedLandmarks.length} more`);
 $('calibrationList').innerHTML=clickedLandmarks.map((c,i)=>`<span class="pill" onclick="selectedLandmark=${i};renderCalibration()" style="${i===selectedLandmark?'outline:3px solid #f5c518':''}">✓ ${i+1}. ${c.name}</span>`).join('')||'<span class="muted">No landmarks yet. Start with the center spot if you can see it.</span>';
 if(clickedLandmarks.length>=4){const xs=clickedLandmarks.map(c=>c.image[0]),ys=clickedLandmarks.map(c=>c.image[1]);
  const w=Math.max(...xs)-Math.min(...xs),h=Math.max(...ys)-Math.min(...ys);
  const zones=[];if(Math.min(...xs)>0.3)zones.push('left side');if(Math.max(...xs)<0.7)zones.push('right side');if(Math.min(...ys)>0.3)zones.push('far side');if(Math.max(...ys)<0.7)zones.push('near side');
  const pxs=clickedLandmarks.map(c=>c.pitch[0]),pys=clickedLandmarks.map(c=>c.pitch[1]);
  const pitchX=Math.max(...pxs)-Math.min(...pxs),pitchY=Math.max(...pys)-Math.min(...pys);
  let warn=zones.length?'Still add a visible landmark on the '+zones.join(' and ')+' if you can. ':'';
  if(clickedLandmarks.length<6)warn+='Add more landmarks, 6 to 8 total. ';
  if(pitchX<30)warn+='Warning: landmarks cover only '+pitchX.toFixed(0)+' m across the pitch length, so players may crush into a vertical strip. Add a visible penalty spot, box line crossing, or goal landmark far from the halfway line. ';
  if(pitchY<18)warn+='Warning: landmarks cover little pitch width. Add near and far landmarks. ';
  $('spreadWarning').textContent=warn||'Landmark spread looks good: left, right, far, and near are covered.';
 }else{$('spreadWarning').textContent='';}}

function startDragLandmark(e,i){e.preventDefault();e.stopPropagation();selectedLandmark=i;const move=ev=>{const r=$('poster').getBoundingClientRect();clickedLandmarks[i].image=[Math.min(1,Math.max(0,(ev.clientX-r.left)/r.width)),Math.min(1,Math.max(0,(ev.clientY-r.top)/r.height))];renderCalibration();};const up=()=>{removeEventListener('pointermove',move);removeEventListener('pointerup',up);};addEventListener('pointermove',move);addEventListener('pointerup',up);}
function deleteSelectedLandmark(){if(selectedLandmark>=0&&clickedLandmarks[selectedLandmark]){clickedLandmarks.splice(selectedLandmark,1);selectedLandmark=-1;renderCalibration();}else alert('Click a numbered landmark dot or checklist pill first, then delete it.');}
function addLandmarkAt(x,y){const landmark=landmarks[+$('landmark').value];if(clickedLandmarks.some(c=>c.name===landmark[0]))return alert('That landmark is already clicked. Pick a different one, drag its dot, or delete it first.');clickedLandmarks.push({name:landmark[0],image:[x,y],pitch:landmark[1]});selectedLandmark=clickedLandmarks.length-1;renderCalibration();const next=landmarks.findIndex(l=>!clickedLandmarks.some(c=>c.name===l[0]));if(next>=0)$('landmark').value=next;$('stepPrompt').textContent=clickedLandmarks.length>=6?'Good, you have '+clickedLandmarks.length+' landmarks. Drag any dot to adjust, then analyse.':'Step 2 again: pick the next visible landmark name, then click it or snap to a green dot. Aim for 6 to 8 total.';}
function resetLandmarks(){clickedLandmarks=[];renderCalibration();}
function undoLandmark(){clickedLandmarks.pop();renderCalibration();}
$('posterWrap').onclick=e=>{if(e.target.classList.contains('dot')&&!e.target.classList.contains('suggestDot'))return;const r=$('poster').getBoundingClientRect();
 let x=(e.clientX-r.left)/r.width,y=(e.clientY-r.top)/r.height;
 if(x<0||x>1||y<0||y>1)return;
 const snap=suggestedPoints.find(pt=>Math.hypot(pt.x-x,pt.y-y)<0.035);
 if(snap){x=snap.x;y=snap.y;}
 addLandmarkAt(x,y);};
$('posterWrap').onpointermove=e=>{const r=$('poster').getBoundingClientRect();const x=(e.clientX-r.left)/r.width,y=(e.clientY-r.top)/r.height;const m=$('magnifier');if(x<0||x>1||y<0||y>1){m.style.display='none';return;}m.style.display='block';m.style.left=(x*100)+'%';m.style.top=(y*100)+'%';m.style.transform='translate(-50%,-115%)';m.style.backgroundImage=`url(${$('poster').src})`;m.style.backgroundSize=(r.width*3)+'px '+(r.height*3)+'px';m.style.backgroundPosition=(-(x*r.width*3-85))+'px '+(-(y*r.height*3-85))+'px';};
$('posterWrap').onpointerleave=()=>{$('magnifier').style.display='none';};
async function suggestLandmarks(){if(!uploaded)return;
 const t=+$('posterTime').value||0;
 const data=await(await fetch(`/api/suggest-landmarks?file=${encodeURIComponent(uploaded.file)}&t=${t}`)).json();
 if(data.error)return alert(data.error);
 document.querySelectorAll('.suggestDot').forEach(d=>d.remove());
 suggestedPoints=data.points||[];suggestedPoints.forEach((pt,i)=>{const d=document.createElement('div');d.className='dot suggestDot';d.title='Click to snap selected landmark here';d.onclick=e=>{e.stopPropagation();addLandmarkAt(pt.x,pt.y);};d.textContent=i+1;
  d.style.borderColor='#7ee2a8';d.style.background='transparent';
  d.style.left=(pt.x*100)+'%';d.style.top=(pt.y*100)+'%';$('posterWrap').appendChild(d);});
 $('spreadWarning').textContent=(data.points&&data.points.length)?'Green hollow dots are possible line crossings. Pick a landmark name above, then click a green dot to snap to it.':'No clear line crossings found in this frame. Try a wider frame time.';}
let currentJob=null;
async function analyse(){if(!uploaded||clickedLandmarks.length<4)return alert('Upload and click at least four visible landmarks first');
 $('status').textContent='Analysing...';$('progressWrap').style.display='block';$('cancelBtn').style.display='inline-block';
 const r=await fetch('/api/analyse/start',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({file:uploaded.file,landmarks:clickedLandmarks,calibration_time:+$('posterTime').value||0,max_duration:+$('maxDuration').value})});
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
 renderDiagnostics();
 $('scrub').max=Math.max(0,(result.frames_2d||result.frames).length-1);$('scrub').step='0.01';renderTeams();renderPlayers();renderEvents();drawFrame(0);loadHistory();}
function renderDiagnostics(){const d=result.diagnostics;
 if(!d){$('diagnostics').innerHTML='<p class="muted">No diagnostics for this saved result.</p>';return;}
 $('diagnostics').innerHTML=`<div class="stat">${d.quality_score??'-'} / 100 ${d.quality_grade||''}</div>
 <p>Average ${d.average_players_per_frame} players per sampled frame. Players found in ${d.frames_with_players_pct??'-'}% of frames. Camera tracking covered ${d.camera_tracked_pct??'-'}% of frames. ${d.calibration_points} landmarks used. Track fragmentation ${d.track_fragmentation??'-'} tracks per visible player. 2D dot jump max ${d.max_jump_m??'-'} m, mean ${d.mean_jump_m??'-'} m per frame. Player count is detections kept per sampled frame after duplicate suppression, capped at 23.</p>
 <ul>${(d.suggestions||[]).map(x=>`<li>${x}</li>`).join('')}</ul>`;}
function renderTeams(){$('teamCards').innerHTML=result.teams.map(t=>`<div class="card"><h3>${t.name}</h3>
 <div class="stat">${t.space_control_pct}%</div><div>space control</div><p>Possession est. ${t.possession_est_pct}%<br>Width ${t.width_m} m<br>Length ${t.length_m} m<br>Line height ${t.line_height_m} m<br>Average position ${t.avg_pos.join(', ')}${tempoLine(t.team)}${boxLine(t.team)}${lengthLine(t.team)}${directionLine(t.team)}${thirdLine(t.team)}${channelLine(t.team)}${phaseLine(t.team)}${streakLine(t.team)}${speedLine(t.team)}${compactnessLine(t.team)}${stretchLine(t.team)}${centroidLine(t.team)}${pressureLine(t.team)}${supportLine(t.team)}${occupancyLine(t.team)}${pitchThirdLine(t.team)}${lineGapLine(t.team)}${centroidSeparationLine(t.team)}${hullAreaLine(t.team)}${coreSpreadLine(t.team)}${pairwiseSpacingLine(t.team)}${ballProximityLine(t.team)}${ballAuditLine(t.team)}${playerAuditLine(t.team)}${samplingAuditLine(t.team)}${detectionCountLine(t.team)}${pitchBoundsLine(t.team)}${playerMotionLine(t.team)}${coincidentTrackLine(t.team)}${frozenPositionLine(t.team)}${directionReversalLine(t.team)}${playerAccelerationLine(t.team)}${teamCountBalanceLine(t.team)}</p></div>`).join('');}
function boxLine(team){const q=result.penalty_box_entries&&result.penalty_box_entries.teams?result.penalty_box_entries.teams[team]:null;if(!q||!q.completed)return '';return '<br>Penalty box entries by pass: '+q.entries+' of '+q.completed+' completed passes ('+q.entry_share_pct+'%, low x box '+q.low_x_entries+', high x box '+q.high_x_entries+')';}
function lengthLine(team){const q=result.pass_completion_by_length&&result.pass_completion_by_length.teams?result.pass_completion_by_length.teams[team]:null;if(!q||!q.attempted||q.short_completion_pct===null||q.long_plus_completion_pct===null)return '';return '<br>Completion by length: short '+q.short_completion_pct+'% ('+q.short_attempted+' tried), long 20 m plus '+q.long_plus_completion_pct+'% ('+q.long_plus_attempted+' tried), drop off '+q.drop_off_pct_points+' points';}
function directionLine(team){const q=result.pass_completion_by_direction&&result.pass_completion_by_direction.teams?result.pass_completion_by_direction.teams[team]:null;if(!q||!q.attempted)return '';const part=(label,att,pct)=>att===null||att===undefined||pct===null?'':label+' '+pct+'% ('+att+' tried)';const bits=[part('toward high x',q.toward_high_x_attempted,q.toward_high_x_completion_pct),part('lateral',q.lateral_attempted,q.lateral_completion_pct),part('toward low x',q.toward_low_x_attempted,q.toward_low_x_completion_pct)].filter(Boolean);return bits.length?'<br>Completion by direction: '+bits.join(', '):'';}
function thirdLine(team){const q=result.pass_completion_by_third&&result.pass_completion_by_third.teams?result.pass_completion_by_third.teams[team]:null;if(!q||!q.attempted)return '';const part=(label,att,pct)=>att===null||att===undefined||pct===null?'':label+' '+pct+'% ('+att+' tried)';const bits=[part('low x third',q.low_x_attempted,q.low_x_completion_pct),part('middle third',q.middle_attempted,q.middle_completion_pct),part('high x third',q.high_x_attempted,q.high_x_completion_pct)].filter(Boolean);return bits.length?'<br>Completion by starting third: '+bits.join(', '):'';}
function channelLine(team){const q=result.pass_completion_by_channel&&result.pass_completion_by_channel.teams?result.pass_completion_by_channel.teams[team]:null;if(!q||!q.attempted)return '';const part=(label,att,pct)=>att===null||att===undefined||pct===null?'':label+' '+pct+'% ('+att+' tried)';const bits=[part('low y wide',q.low_y_wide_attempted,q.low_y_wide_completion_pct),part('central',q.central_attempted,q.central_completion_pct),part('high y wide',q.high_y_wide_attempted,q.high_y_wide_completion_pct)].filter(Boolean);return bits.length?'<br>Completion by starting channel: '+bits.join(', '):'';}
function phaseLine(team){const q=result.pass_completion_by_phase&&result.pass_completion_by_phase.teams?result.pass_completion_by_phase.teams[team]:null;if(!q||!q.attempted)return '';const part=(label,att,pct)=>att===null||att===undefined||pct===null?'':label+' '+pct+'% ('+att+' tried)';const bits=[part('first third',q.first_attempted,q.first_completion_pct),part('middle third',q.middle_attempted,q.middle_completion_pct),part('final third',q.final_attempted,q.final_completion_pct)].filter(Boolean);return bits.length?'<br>Completion by clip phase: '+bits.join(', '):'';}
function streakLine(team){const q=result.pass_streaks&&result.pass_streaks.teams?result.pass_streaks.teams[team]:null;if(!q||!q.streak_count)return '';return '<br>Pass streaks: longest '+q.longest_streak+' completed in a row, average '+q.avg_streak_length+' over '+q.streak_count+' streaks, '+q.five_plus_share_of_completed_pct+'% of completed passes in streaks of 5 plus';}
function speedLine(team){const q=result.pass_speed_distribution&&result.pass_speed_distribution.teams?result.pass_speed_distribution.teams[team]:null;if(!q||!q.completed_with_speed)return '';return '<br>Pass speed: median '+q.median_speed_mps+' m/s estimated average ball speed, '+q.fast_plus_share_pct+'% fast plus at 10 m/s or more over '+q.completed_with_speed+' completed passes';}
function compactnessLine(team){const q=result.team_compactness&&result.team_compactness.teams?result.team_compactness.teams[team]:null;if(!q||!q.frames_used||q.median_radius_m===null)return '';const trend=q.final_minus_first_radius_m===null?'':', radius change first to final third '+(q.final_minus_first_radius_m>=0?'+':'')+q.final_minus_first_radius_m+' m';return '<br>Team compactness: median '+q.median_radius_m+' m mean distance to team centroid, nearest teammate median '+q.median_nearest_teammate_m+' m, '+q.compact_frame_share_pct+'% of frames compact at 15 m radius or less over '+q.frames_used+' frames (visible players only, avg '+q.avg_visible_players+' visible)'+trend;}
function stretchLine(team){const q=result.team_stretch&&result.team_stretch.teams?result.team_stretch.teams[team]:null;if(!q||!q.frames_used||q.median_length_m===null)return '';const trend=q.final_minus_first_length_m===null?'':', length change first to final third '+(q.final_minus_first_length_m>=0?'+':'')+q.final_minus_first_length_m+' m, width change '+(q.final_minus_first_width_m>=0?'+':'')+q.final_minus_first_width_m+' m';return '<br>Team stretch: median length '+q.median_length_m+' m, median width '+q.median_width_m+' m, '+q.either_stretched_share_pct+'% of frames stretched 40 m plus in length or width over '+q.frames_used+' frames (visible players only, avg '+q.avg_visible_players+' visible, crop makes it a floor)'+trend;}
function centroidLine(team){const q=result.team_centroid&&result.team_centroid.teams?result.team_centroid.teams[team]:null;if(!q||!q.frames_used||q.median_centroid_x_m===null)return '';const trend=q.final_minus_first_centroid_x_m===null?'':', centroid x change first to final third '+(q.final_minus_first_centroid_x_m>=0?'+':'')+q.final_minus_first_centroid_x_m+' m';return '<br>Team centroid: median x '+q.median_centroid_x_m+' m, median y '+q.median_centroid_y_m+' m, centroid in low x third '+q.low_x_third_share_pct+'% of frames, middle '+q.middle_third_share_pct+'%, high x '+q.high_x_third_share_pct+'% over '+q.frames_used+' frames (visible players only, avg '+q.avg_visible_players+' visible, crop biases it toward the visible side, attacking direction not assumed)'+trend;}
function pressureLine(team){const q=result.opponent_pressure&&result.opponent_pressure.teams?result.opponent_pressure.teams[team]:null;if(!q||!q.frames_used||q.median_nearest_opponent_m===null)return '';const trend=q.final_minus_first_nearest_opponent_m===null?'':', median change first to final third '+(q.final_minus_first_nearest_opponent_m>=0?'+':'')+q.final_minus_first_nearest_opponent_m+' m';return '<br>Opponent pressure: median nearest opponent '+q.median_nearest_opponent_m+' m, '+q.tight_share_pct+'% of player frames under 2 m (tight), '+q.free_share_pct+'% over 5 m (free) over '+q.frames_used+' frames (visible players only, avg '+q.avg_visible_players+' visible vs '+q.avg_visible_opponents+' opponents, off screen opponents make distances an upper bound, crop biases toward the ball side)'+trend;}
function supportLine(team){const q=result.teammate_support&&result.teammate_support.teams?result.teammate_support.teams[team]:null;if(!q||!q.frames_used||q.median_support_distance_m===null)return '';const trend=q.final_minus_first_support_distance_m===null?'':', median change first to final third '+(q.final_minus_first_support_distance_m>=0?'+':'')+q.final_minus_first_support_distance_m+' m';return '<br>Teammate support: median nearest teammate '+q.median_support_distance_m+' m, '+q.close_support_share_pct+'% of player frames under 5 m (close support), '+q.isolated_share_pct+'% over 15 m (isolated) over '+q.frames_used+' frames (visible players only, avg '+q.avg_visible_players+' visible, off screen teammates make distances an upper bound, support distance is not pass option quality)'+trend;}
function occupancyLine(team){const q=result.pitch_channel_occupancy&&result.pitch_channel_occupancy.teams?result.pitch_channel_occupancy.teams[team]:null;if(!q||!q.frames_used||q.low_y_share_pct===null)return '';const dom=q.dominant_channel==='tied'?'no single dominant channel (tied at '+q.dominant_share_pct+'%)':'dominant channel '+q.dominant_channel.replace('_',' ')+' at '+q.dominant_share_pct+'%';return '<br>Channel occupancy: low y '+q.low_y_share_pct+'%, central '+q.central_share_pct+'%, high y '+q.high_y_share_pct+'% of player frames, '+dom+' over '+q.frames_used+' frames (visible players only, avg '+q.avg_visible_players+' visible, shares describe visible players not whole team shape, camera framing biases who is visible, low y and high y are pitch sides not left or right flank)';}
function pitchThirdLine(team){const q=result.pitch_third_occupancy&&result.pitch_third_occupancy.teams?result.pitch_third_occupancy.teams[team]:null;if(!q||!q.frames_used||q.low_x_share_pct===null)return '';const dom=q.dominant_third==='tied'?'no single dominant third (tied at '+q.dominant_share_pct+'%)':'dominant third '+q.dominant_third.replace('_',' ')+' at '+q.dominant_share_pct+'%';const gap=(q.high_minus_low_share_pct_points>=0?'+':'')+q.high_minus_low_share_pct_points;return '<br>Pitch third occupancy: low x '+q.low_x_share_pct+'%, middle '+q.middle_share_pct+'%, high x '+q.high_x_share_pct+'% of player frames, '+dom+', high x minus low x '+gap+' points over '+q.frames_used+' frames (visible players only, avg '+q.avg_visible_players+' visible, shares describe visible players not whole team shape or territory, camera framing biases who is visible, low x and high x are pitch ends not defensive or attacking third)';}
function lineGapLine(team){const q=result.visible_line_gap&&result.visible_line_gap.teams?result.visible_line_gap.teams[team]:null;if(!q||!q.frames_used||q.median_largest_x_gap_m===null)return '';return '<br>Visible line gap: median largest x gap '+q.median_largest_x_gap_m+' m at midpoint x '+q.median_largest_gap_midpoint_x_m+' m, '+q.disconnected_share_pct+'% of frames disconnected at 15 m or more over '+q.frames_used+' frames (visible players only, avg '+q.avg_visible_players+' visible, off screen teammates make the gap an upper bound, x only projection not real lines)';}
function centroidSeparationLine(team){if(team!==0)return '';const q=result.visible_centroid_separation;if(!q||!q.frames_used||q.median_separation_m===null)return '';return '<br>Visible centroid separation (both teams): median '+q.median_separation_m+' m between visible team centroids, x split median '+q.median_x_separation_m+' m, y split median '+q.median_y_separation_m+' m, '+q.close_share_pct+'% of frames under 10 m over '+q.frames_used+' frames (visible players only, avg '+q.avg_visible_players_team0+' vs '+q.avg_visible_players_team1+' visible, camera crop biases both centroids toward the ball and play, separation is not shape quality or pressing)';}
function hullAreaLine(team){const q=result.visible_hull_area&&result.visible_hull_area.teams?result.visible_hull_area.teams[team]:null;if(!q||!q.frames_used||q.median_hull_area_m2===null)return '';return '<br>Visible hull area: median '+q.median_hull_area_m2+' sq m enclosed by outermost visible players, '+q.compact_share_pct+'% of frames under 500 sq m over '+q.frames_used+' frames (visible players only, avg '+q.avg_visible_players+' visible, off screen teammates can only grow the hull so area is a lower bound, hull area is not shape quality, control, or territory)';}
function coreSpreadLine(team){const q=result.visible_core_spread&&result.visible_core_spread.teams?result.visible_core_spread.teams[team]:null;if(!q||!q.frames_used||q.median_core_x_spread_m===null)return '';return '<br>Visible core spread: median middle half x spread '+q.median_core_x_spread_m+' m (median core x '+q.median_q1_x_m+' to '+q.median_q3_x_m+'), median middle half y spread '+q.median_core_y_spread_m+' m, '+q.stretched_core_share_pct+'% of frames core x spread at least 20 m over '+q.frames_used+' frames (visible players only, avg '+q.avg_visible_players+' visible, off screen teammates can move the quartiles either way so this is not a bound, core spread ignores the most extreme visible players and is not total depth, width, or shape quality)';}
function pairwiseSpacingLine(team){const q=result.visible_pairwise_spacing&&result.visible_pairwise_spacing.teams?result.visible_pairwise_spacing.teams[team]:null;if(!q||!q.frames_used||q.median_mean_pair_distance_m===null)return '';return '<br>Visible pairwise spacing: median mean pair distance '+q.median_mean_pair_distance_m+' m over all visible teammate pairs (median pair '+q.median_median_pair_distance_m+' m), '+q.wide_share_pct+'% of frames mean pair distance at least 20 m over '+q.frames_used+' frames (visible players only, avg '+q.avg_visible_players+' visible, '+q.avg_pairs_per_frame+' pairs per frame, off screen teammates can move the mean either way so this is not a bound, mean pair distance is not shape quality, control, or territory)';}
function ballProximityLine(team){const q=result.visible_ball_proximity&&result.visible_ball_proximity.teams?result.visible_ball_proximity.teams[team]:null;if(!q||!q.frames_used||q.median_nearest_ball_m===null)return '';return '<br>Visible ball proximity: median nearest visible player to the ball '+q.median_nearest_ball_m+' m, closest visible player in '+q.closest_share_pct+'% of frames (tied '+q.tied_share_pct+'%), '+q.close_share_pct+'% of frames nearest within 2 m over '+q.frames_used+' frames (visible players only, avg '+q.avg_visible_players+' visible, off screen players make nearest distance an upper bound and can flip which team looks closest, nearest is not possession or control)';}
function ballAuditLine(team){if(team!==0)return '';const q=result.ball_track_audit;if(!q||!q.timed_frames||q.ball_coverage_pct===null)return '';const speed=q.speed_pairs?(', median implied ball speed '+q.median_implied_speed_mps+' m/s, max '+q.max_implied_speed_mps+' m/s, '+q.flagged_jump_pairs+' of '+q.speed_pairs+' sample pairs flagged above 40 m/s'):(', no sample pairs close enough in time for an implied speed');const gap=q.max_gap_s===null?'':', longest gap between ball samples '+q.max_gap_s+' s';return '<br>Ball track audit (both teams): usable stored ball position in '+q.ball_coverage_pct+'% of '+q.timed_frames+' timed frames'+gap+speed+' (coverage counts stored positions, which can include smoothed or briefly coasted positions, a flag above 40 m/s is a prompt to check the replay not proof of a wrong detection, and other ball stats still include flagged positions)';}
function playerAuditLine(team){if(team!==0)return '';const q=result.player_track_audit;if(!q||!q.timed_frames||!q.distinct_tracks||q.within_span_coverage_pct===null)return '';const gap=q.max_return_gap_s===null?'':', longest return gap '+q.max_return_gap_s+' s';return '<br>Player track audit (both teams): '+q.distinct_tracks+' stored tracks in '+q.total_segments+' segments, '+q.multi_segment_tracks+' tracks broken into more than one segment, within span coverage '+q.within_span_coverage_pct+'% ('+q.missing_frames_in_span+' missing frames inside track spans)'+gap+', '+q.short_tracks+' short tracks under 5 appearances, '+q.duplicate_track_entries+' duplicate id entries (absence can mean off screen, substituted, occluded, or camera crop, distinct tracks are not distinct people and an id can swap player while staying present, stored frames are after stitching and cleaning so this audits the tracks the stats used not raw detections, and other stats still include fragmented and short tracks)';}
function samplingAuditLine(team){if(team!==0)return '';const q=result.frame_sampling_audit;if(!q||q.median_interval_s===null||q.median_interval_s===undefined)return '';const gap=q.long_gap_steps?(', '+q.long_gap_steps+' long gaps over twice the median, longest '+q.longest_long_gap_s+' s, about '+q.estimated_missing_sampled_frames+' missing sampled frames estimated if the median cadence was meant to run through them'):(', no long gaps over twice the median');return '<br>Frame sampling audit (both teams): '+q.timed_frames+' timed frames over a stored span of '+q.stored_span_s+' s, median interval '+q.median_interval_s+' s (about '+q.typical_sampled_fps_est+' sampled fps), '+q.intervals_within_tolerance_share_pct+'% of intervals within 10% of the median, '+q.duplicate_steps+' duplicate and '+q.backwards_steps+' backwards steps'+gap+' (stored frames are sampled frames, so this cannot see dropped source frames between samples and sampled fps is not the source video frame rate, regular timestamps do not prove positions or tracking are right, small jitter can come from timestamps rounded to hundredths, and other stats still use stored timestamps as stored)';}
function detectionCountLine(team){if(team!==0)return '';const q=result.detection_count_stability_audit;if(!q||!q.usable_frames||q.median_count===null||q.median_count===undefined)return '';const run=q.longest_low_run_frames?(', longest low count run '+q.longest_low_run_frames+' frames'+(q.longest_low_run_s===null?'':' spanning '+q.longest_low_run_s+' s from first to last low frame')):(', no low count run');const change=q.steps_total?(', count unchanged in '+q.unchanged_share_pct+'% of neighbouring steps, mean absolute change '+q.mean_abs_change+' players, largest jump '+q.max_abs_change):(', no neighbouring usable frame pair for a count change');const high=q.frames_high_count===null?'':', '+q.frames_high_count+' high count frames at least one and a half times the median';return '<br>Detection count stability audit (both teams): median '+q.median_count+' detected players per usable frame (mean '+q.mean_count+', range '+q.min_count+' to '+q.max_count+') over '+q.usable_frames+' usable frames, '+q.frames_at_median_share_pct+'% of frames exactly at the median count, '+q.frames_low_count+' low count frames at most half the median including '+q.frames_zero_detections+' with zero detections'+high+run+change+' (a stable count does not prove identities, positions, or calibration are right and the median is this clip median, not a full team target, occlusion, players out of frame, substitutions, a sending off, and camera pan or zoom legitimately change the visible count, a low count can be correct at clip edges or in a close up, stored frames are after stitching and cleaning so this audits the counts the stats used not raw detections, and other stats still use stored frames as stored)';}
function pitchBoundsLine(team){if(team!==0)return '';const q=result.pitch_bounds_audit;if(!q||!q.usable_frames||!q.player_entries)return '';const over=q.player_entries_outside?(', median overshoot '+q.player_overshoot_median_m+' m, largest '+q.player_overshoot_max_m+' m, '+q.player_far_outside_entries+' far outside entries more than '+q.far_outside_m+' m past a line, sides low x '+q.player_outside_low_x+', high x '+q.player_outside_high_x+', low y '+q.player_outside_low_y+', high y '+q.player_outside_high_y):(', no player overshoot observed');const ball=q.ball_samples?(', ball outside in '+q.ball_outside+' of '+q.ball_samples+' ball samples ('+q.ball_outside_share_pct+'%)'+(q.ball_outside?', largest ball overshoot '+q.ball_overshoot_max_m+' m':'')):(', no usable ball sample');return '<br>Pitch bounds audit (both teams): '+q.player_entries_outside+' of '+q.player_entries+' stored player entries outside the '+q.pitch_w_m+' by '+q.pitch_h_m+' m pitch ('+q.player_outside_share_pct+'%), in '+q.frames_with_outside_player+' of '+q.usable_frames+' usable frames, '+q.distinct_tracks_ever_outside+' of '+q.distinct_tracks+' distinct tracks ever outside, observed player x '+q.player_min_x_m+' to '+q.player_max_x_m+' m and y '+q.player_min_y_m+' to '+q.player_max_y_m+' m'+over+ball+' (an outside position does not prove calibration or detection failed, players step off for a throw in or a corner and the ball is out of play for throw ins, goal kicks, and corners, so a small outside share near a line can be exactly right, many entries far outside or one side carrying almost all of the overshoot points at extrapolation beyond the landmarks, every position inside does not prove calibration is right, stored frames are after stitching and cleaning so this audits the positions the stats used not raw detections, and other stats still use stored positions as stored, including outside ones)';}
function playerMotionLine(team){if(team!==0)return '';const q=result.player_motion_audit;if(!q||!q.usable_frames||!q.speed_pairs)return '';const flagged=q.flagged_jump_pairs?(', '+q.flagged_jump_pairs+' flagged steps carrying '+q.flagged_distance_m+' m of step distance ('+q.flagged_distance_share_pct+'% of all step distance) on '+q.tracks_with_flagged_pair+' of '+q.tracks_with_speed_pairs+' tracks, most on one track '+q.max_flagged_pairs_per_track):(', no flagged step observed');const excluded=(q.pairs_excluded_long_gap+q.pairs_excluded_nonpositive_dt)?(', '+q.pairs_excluded_long_gap+' pairs over a longer gap and '+q.pairs_excluded_nonpositive_dt+' pairs with a nonpositive time step given no speed'):'';return '<br>Player motion audit (both teams): median implied speed '+q.median_implied_speed_mps+' m/s, mean '+q.mean_implied_speed_mps+' m/s, largest '+q.max_implied_speed_mps+' m/s over '+q.speed_pairs+' same track sample pairs no more than '+q.max_pair_gap_s+' s apart, '+q.flagged_jump_share_pct+'% flagged strictly above '+q.jump_speed_mps+' m/s, the gate distance and top speed apply'+flagged+excluded+' (a flagged step does not prove a wrong detection or an id swap, a genuine sprint can approach the gate and a small time step turns mapping noise into a large implied speed, many flagged steps on one track points at that track swapping identity while flagged steps on many tracks points at camera or calibration movement, no flagged step does not prove positions or identities are right because smoothing shrinks jumps, stored frames are after stitching and cleaning so this audits the positions the stats used not raw detections, and other stats still use stored positions as stored, including flagged ones)';}
function coincidentTrackLine(team){if(team!==0)return '';const q=result.coincident_track_audit;if(!q||!q.pair_frames||q.median_closest_pair_distance_m===null)return '';const close=q.close_pair_instances?(', '+q.close_pair_instances+' close pair instances at most '+q.close_m+' m apart in '+q.frames_with_close_pair+' of '+q.pair_frames+' pair frames ('+q.frames_with_close_pair_share_pct+'%), '+q.near_identical_pair_instances+' near identical at most '+q.near_identical_m+' m, '+q.distinct_close_pairs+' distinct close pairs with the most persistent pair close in '+q.max_close_frames_per_pair+' frames ('+q.most_frequent_close_pair_share_pct+'% of close instances), '+q.tracks_ever_close+' of '+q.distinct_tracks+' tracks ever close, same team '+q.close_same_team_instances+', cross team '+q.close_cross_team_instances+', unknown team '+q.close_unknown_team_instances):(', no close pair observed');return '<br>Coincident track audit (both teams): median closest pair distance '+q.median_closest_pair_distance_m+' m, mean '+q.mean_closest_pair_distance_m+' m, smallest '+q.min_closest_pair_distance_m+' m over '+q.pair_frames+' frames with at least two stored tracks'+close+' (a close pair does not prove a duplicate detection, two real players shoulder to shoulder in a duel, a wall, or a corner crowd can have mapped centres within half a metre and mapping noise can pull nearby players together, one pair close in most frames points at a duplicated or merged track while brief close pairs across many pairings look like ordinary contests, no close pair does not prove every track is a different player, stored frames are after stitching and cleaning so this audits the positions the stats used not raw detections, and other stats still use stored positions as stored, including close pairs)';}
function frozenPositionLine(team){if(team!==0)return '';const q=result.frozen_position_audit;if(!q||!q.step_pairs||q.frozen_share_of_step_pairs_pct===null)return '';const runs=q.frozen_runs?(', '+q.frozen_runs+' frozen runs, median '+q.median_run_duration_s+' s, longest '+q.max_run_duration_s+' s over '+q.max_run_steps+' steps, '+q.long_runs+' long runs at '+q.long_run_s+' s or more, '+q.tracks_with_long_run+' of '+q.tracks_with_step_pairs+' tracks with a long run, most frozen steps on one track '+q.max_frozen_steps_per_track):(', no frozen run observed');return '<br>Frozen position audit (both teams): '+q.frozen_step_pairs+' of '+q.step_pairs+' step pairs frozen at most '+q.frozen_step_m+' m ('+q.frozen_share_of_step_pairs_pct+'%), '+q.exact_zero_step_pairs+' exact zero, frozen time '+q.frozen_time_s+' s of '+q.step_time_s+' s step time ('+q.frozen_time_share_pct+'%)'+runs+' (a frozen step does not prove a stale detection, a goalkeeper set for a shot, a player in a wall, or anyone standing still at a stoppage can honestly stay within a centimetre of mapped centre for seconds, a brief frozen step or two is ordinary centimetre rounding while one track frozen for many seconds while play moves points at a stale or coasted detection or a position clamped at a pitch boundary, no frozen step does not prove every position is fresh, stored frames are after stitching and cleaning so this audits the positions the stats used not raw detections, and other stats still use stored positions as stored, including frozen ones)';}
function directionReversalLine(team){if(team!==0)return '';const q=result.direction_reversal_audit;if(!q||!q.eligible_turns||q.reversal_share_of_eligible_pct===null)return '';const runs=q.reversal_runs?(', '+q.reversal_runs+' reversal runs, median '+q.median_run_duration_s+' s, longest '+q.max_run_duration_s+' s over '+q.max_run_turns+' turns, '+q.zigzag_runs+' zigzag runs at 3 or more consecutive reversals, '+q.tracks_with_zigzag_run+' of '+q.tracks_with_eligible_turns+' tracks with a zigzag run, most reversals on one track '+q.max_reversals_per_track):(', no reversal run observed');const excluded=(q.turns_excluded_short_step+q.turns_excluded_invalid_step)?(', '+q.turns_excluded_short_step+' turn candidates excluded for a short step and '+q.turns_excluded_invalid_step+' touching a longer gap or nonpositive time step given no angle'):'';return '<br>Direction reversal audit (both teams): '+q.reversal_turns+' of '+q.eligible_turns+' eligible turns reversing strictly above '+q.reversal_angle_deg+' degrees ('+q.reversal_share_of_eligible_pct+'%), median heading change '+q.median_heading_change_deg+' degrees, mean '+q.mean_heading_change_deg+', largest '+q.max_heading_change_deg+', both steps at least '+q.min_step_m+' m'+runs+excluded+' (a reversal does not prove an identity swap, a real sharp turn, a cut back inside a defender, or a player checking back to the ball can honestly reverse heading between samples and at a slow sample rate a curved run can look like a reversal, one reversal can be a real cut back while one track reversing sample after sample points at an identity swap at a crossing, a detection bouncing between two nearby players, or mapping jitter, no reversal does not prove identities are right because a swap onto a player running the same way changes no heading and a swap between close players can hide in short steps, stored frames are after stitching and cleaning so this audits the positions the stats used not raw detections, and other stats still use stored positions as stored, including reversing ones)';}
function playerAccelerationLine(team){if(team!==0)return '';const q=result.player_acceleration_audit;if(!q||!q.eligible_candidates||q.flagged_share_of_eligible_pct===null)return '';const runs=q.flagged_runs?(', '+q.flagged_runs+' flagged runs, median '+q.median_run_duration_s+' s, longest '+q.max_run_duration_s+' s over '+q.max_run_candidates+' candidates, '+q.burst_runs+' burst runs at 3 or more consecutive flags, '+q.tracks_with_burst_run+' of '+q.tracks_with_eligible_candidates+' tracks with a burst run, most flags on one track '+q.max_flags_per_track):(', no flagged run observed');const excluded=q.candidates_excluded_invalid_step?(', '+q.candidates_excluded_invalid_step+' candidates touching a longer gap or nonpositive time step given no acceleration'):'';return '<br>Player acceleration audit (both teams): '+q.flagged_candidates+' of '+q.eligible_candidates+' eligible candidates flagged strictly above '+q.accel_flag_mps2+' m/s squared ('+q.flagged_share_of_eligible_pct+'%), median implied acceleration '+q.median_accel_mps2+' m/s squared, mean '+q.mean_accel_mps2+', largest '+q.max_accel_mps2+', median velocity change '+q.median_velocity_change_mps+' m/s'+runs+excluded+' (a flag does not prove a wrong detection or an identity swap, a real explosive first step, a hard deceleration into a tackle or a turn, or a goalkeeper diving can honestly change velocity fast and this average over step midpoints is not a peak acceleration, shorter time steps turn the same mapping noise into larger implied acceleration so flag shares are not comparable across sample rates, one flag can be a real burst while one track flagging sample after sample points at an identity swap, a detection bouncing between nearby players, or mapping jitter, no flag does not prove positions or identities are right, stored frames are after stitching and cleaning so this audits the positions the stats used not raw detections, and other stats still use stored positions as stored, including flagged ones)';}
function teamCountBalanceLine(team){if(team!==0)return '';const q=result.team_count_balance_audit;if(!q||!q.usable_frames||q.median_count_team0===null||q.median_count_team0===undefined)return '';const runs=q.overfull_runs?(', '+q.overfull_runs+' overfull runs, median '+q.median_run_frames+' frames, longest '+q.max_run_frames+' frames over '+q.max_run_duration_s+' s, '+q.sustained_runs+' sustained runs at 3 or more consecutive overfull frames'):(', no overfull run observed');const unknown=q.appearances_unknown_team?(', '+q.appearances_unknown_team+' unknown team appearances in neither count'):'';return '<br>Team count balance audit (both teams): median visible count '+q.median_count_team0+' team 0 and '+q.median_count_team1+' team 1 per usable frame (largest '+q.max_count_team0+' and '+q.max_count_team1+'), median absolute difference '+q.median_abs_count_difference+' players, '+q.frames_both_at_max+' of '+q.usable_frames+' frames both teams full at '+q.max_team_players+' ('+q.frames_both_at_max_share_pct+'%), '+q.frames_overfull+' overfull frames strictly above '+q.max_team_players+' for a team ('+q.frames_overfull_share_pct+'%, '+q.frames_overfull_team0+' team 0, '+q.frames_overfull_team1+' team 1, '+q.excess_appearances+' excess appearances, largest frame excess '+q.max_frame_excess+'), '+q.frames_imbalanced+' imbalanced frames at a difference of at least '+q.imbalance_gap_players+' ('+q.frames_imbalanced_share_pct+'%)'+runs+unknown+' (an overfull frame does not prove a duplicate detection because team grouping forces every track, including the referee, into one of two colour clusters so a tracked referee alone makes one team show 12 beside 11, and substitutes or other non players inside the pitch rectangle can do the same, the cap assumes an 11 a side match and a sending off honestly lowers the real count, no overfull frame does not prove the split is right because a missing player and a duplicate track can cancel out and swapped team labels leave both counts unchanged, an imbalanced frame is not an error flag because camera crop and occlusion legitimately show far more of one team, stored frames are after stitching and cleaning and the stored team label is one label per track from colour clustering so this audits the counts and labels the stats used not raw detections or per frame jersey reads, and other stats still use stored frames as stored, including overfull ones)';}
function tempoLine(team){const q=result.pass_tempo&&result.pass_tempo.teams?result.pass_tempo.teams[team]:null;if(!q||q.median_gap_s===null)return '';return '<br>Pass tempo: median '+q.median_gap_s+' s between completed passes ('+q.median_tempo_passes_per_min+' per min at that spacing, '+q.completed_timed+' timed passes)';}
function renderPlayers(){if(!result.players.length){$('players').innerHTML='<tr><td colspan="9">No tracks passed detection. The 2D pitch and team cards still show, but player stats need visible players and a good calibration.</td></tr>';return;}
 $('players').innerHTML=result.players.map((p,i)=>`<tr>
 <td><input type="checkbox" ${selected===p.id?'checked':''} onchange="selectPlayer(${p.id})"></td>
 <td><input value="${p.name}" onchange="result.players[${i}].name=this.value;drawFrame(+$('scrub').value)"></td><td><input value="${p.jersey_number||''}" placeholder="manual" style="width:70px" onchange="result.players[${i}].jersey_number=this.value;drawFrame(+$('scrub').value)"></td><td>${p.team?'White':'Blue'}</td>
 <td>${p.distance_m} m</td><td>${p.top_speed_kmh} km/h</td><td>${p.avg_pos.join(', ')}</td><td>${p.thirds_pct.join('% / ')}%</td><td>${p.tracked_s}s</td></tr>`).join('');}
function selectPlayer(id){selected=id;renderPlayers();drawFrame(+$('scrub').value);}
const eventTypes=['Shot','Goal','Assist','Pass','Tackle','Interception','Foul','Corner'];
$('eventButtons').innerHTML=eventTypes.map(e=>`<button class="event" onclick="tagEvent('${e}')">${e}</button>`).join('');
function tagEvent(type){result.events.push({type,team:+$('eventTeam').value,player:$('eventPlayer').value,t:Math.round(($('video').currentTime||0)*10)/10});renderEvents();}
function renderEvents(){const counts={};(result.events||[]).forEach(e=>{const k=`${e.team?'White':'Blue'} ${e.type}`;counts[k]=(counts[k]||0)+1});
 $('eventCounts').innerHTML=Object.entries(counts).map(([k,v])=>`<span class="pill">${k}: ${v}</span>`).join('')||'<span class="muted">No events tagged yet.</span>';}
function pitchBounds(){return ($('pitchView')&&$('pitchView').value==='visible'&&result&&result.visible_bounds)?result.visible_bounds:[0,0,105,68];}
function pitchXY(pos){const b=pitchBounds();return [(pos[0]-b[0])/(b[2]-b[0])*1050,(pos[1]-b[1])/(b[3]-b[1])*680];}
function drawPitch(ctx){const b=pitchBounds();ctx.fillStyle='#256b3a';ctx.fillRect(0,0,1050,680);ctx.strokeStyle='white';ctx.lineWidth=3;ctx.save();ctx.beginPath();ctx.rect(0,0,1050,680);ctx.clip();
 const rect=(x,y,w,h)=>{const a=pitchXY([x,y]),c=pitchXY([x+w,y+h]);ctx.strokeRect(a[0],a[1],c[0]-a[0],c[1]-a[1]);};
 const line=(x1,y1,x2,y2)=>{const a=pitchXY([x1,y1]),c=pitchXY([x2,y2]);ctx.beginPath();ctx.moveTo(a[0],a[1]);ctx.lineTo(c[0],c[1]);ctx.stroke();};
 rect(0,0,105,68);line(52.5,0,52.5,68);const cc=pitchXY([52.5,34]);ctx.beginPath();ctx.ellipse(cc[0],cc[1],9.15/(b[2]-b[0])*1050,9.15/(b[3]-b[1])*680,0,0,7);ctx.stroke();
 rect(0,13.84,16.5,40.32);rect(88.5,13.84,16.5,40.32);rect(0,24.84,5.5,18.32);rect(99.5,24.84,5.5,18.32);ctx.restore();}
function interpolatedFrame(fi){const frames=(result.frames_2d&&result.frames_2d.length)?result.frames_2d:result.frames;
 const i=Math.max(0,Math.min(frames.length-1,Math.floor(fi))),j=Math.min(frames.length-1,i+1),frac=Math.max(0,Math.min(1,fi-i));
 const a=frames[i],b=frames[j],byId={};b.players.forEach(q=>byId[q.track]=q);
 const players=a.players.map(p=>{const q=byId[p.track];if(!q)return p;return {...p,pos:[p.pos[0]+(q.pos[0]-p.pos[0])*frac,p.pos[1]+(q.pos[1]-p.pos[1])*frac],alpha:(p.alpha??1)+((q.alpha??1)-(p.alpha??1))*frac};});
 const ball=(a.ball&&b.ball)?[a.ball[0]+(b.ball[0]-a.ball[0])*frac,a.ball[1]+(b.ball[1]-a.ball[1])*frac]:(frac<0.5?a.ball:b.ball);
 return {t:a.t+(b.t-a.t)*frac,players,ball,index:i};}
function drawFrame(fi){if(!result||!result.frames.length)return;const f=interpolatedFrame(+fi);$('scrub').value=fi;$('clock').textContent=f.t.toFixed(1)+'s';
 const frames=(result.frames_2d&&result.frames_2d.length)?result.frames_2d:result.frames;
 const c=$('pitch'),ctx=c.getContext('2d');drawPitch(ctx);
 if($('heat').checked){const p=result.players.find(p=>p.id===selected)||result.players[0];
  if(p){const max=Math.max(...p.heatmap.flat(),1);p.heatmap.forEach((row,y)=>row.forEach((v,x)=>{if(v){const a=pitchXY([x*105/26,y*68/17]),d=pitchXY([(x+1)*105/26,(y+1)*68/17]);ctx.fillStyle=`rgba(255,60,0,${0.15+0.65*v/max})`;ctx.fillRect(a[0],a[1],d[0]-a[0],d[1]-a[1])}}));}}
 const prev=frames[Math.max(0,f.index-1)];const prevPos={};(prev?prev.players:[]).forEach(q=>prevPos[q.track]=q.pos);
 let owner=null,best=3;if(f.ball)f.players.forEach(p=>{const d=Math.hypot(p.pos[0]-f.ball[0],p.pos[1]-f.ball[1]);if(d<best){best=d;owner=p.track;}});
 if($('showTrails').checked){f.players.forEach(p=>{ctx.save();ctx.globalAlpha=p.alpha??1;ctx.strokeStyle=p.team?'rgba(255,255,255,.75)':'rgba(77,178,255,.85)';ctx.lineWidth=3;ctx.beginPath();let started=false;frames.slice(Math.max(0,f.index-25),f.index+1).forEach(old=>{const q=old.players.find(z=>z.track===p.track);if(q){const xy=pitchXY(q.pos);started?ctx.lineTo(xy[0],xy[1]):ctx.moveTo(xy[0],xy[1]);started=true;}});const xy=pitchXY(p.pos);if(started)ctx.lineTo(xy[0],xy[1]);ctx.stroke();ctx.restore();});}
 if($('showPasses').checked&&owner!==null){let lastOwner=null,lastPos=null;frames.slice(0,f.index+1).forEach(old=>{if(!old.ball)return;let o=null,b=3;old.players.forEach(p=>{const d=Math.hypot(p.pos[0]-old.ball[0],p.pos[1]-old.ball[1]);if(d<b){b=d;o=p;}});if(o&&lastOwner&&o.track!==lastOwner&&f.t-old.t<=2){const a=pitchXY(lastPos),d=pitchXY(o.pos);ctx.strokeStyle='#ffd700';ctx.lineWidth=4;ctx.beginPath();ctx.moveTo(a[0],a[1]);ctx.lineTo(d[0],d[1]);ctx.stroke();ctx.fillStyle='#ffd700';ctx.font='bold 20px Arial';ctx.fillText('PASS',d[0]+12,d[1]-18);}if(o){lastOwner=o.track;lastPos=o.pos;}});}
 f.players.forEach(p=>{const xy=pitchXY(p.pos),x=xy[0],y=xy[1];ctx.save();ctx.globalAlpha=p.alpha??1;ctx.beginPath();ctx.arc(x,y,p.track===selected?15:10,0,7);
  ctx.fillStyle=p.team?'white':'#4db2ff';ctx.fill();ctx.strokeStyle=p.track===selected?'#f5c518':'#111';ctx.lineWidth=p.track===selected?5:2;ctx.stroke();
  if($('showLabels').checked){const meta=result.players.find(z=>z.id===p.track)||{};const dt=Math.max(.05,f.t-(prev?prev.t:f.t-.2));const speed=prevPos[p.track]?Math.min(36,Math.hypot(p.pos[0]-prevPos[p.track][0],p.pos[1]-prevPos[p.track][1])/dt*3.6):0;
   let label=(meta.name||('Track '+p.track))+(meta.jersey_number?' #'+meta.jersey_number:'')+' '+(p.team?'White':'Blue')+' '+speed.toFixed(0)+' km/h'+(p.track===owner?' ON BALL':'');
   ctx.font='bold 17px Arial';const tw=ctx.measureText(label).width;ctx.fillStyle='rgba(10,20,15,.88)';ctx.fillRect(x-tw/2-6,y-48,tw+12,26);ctx.fillStyle=p.track===owner?'#00ffaa':'white';ctx.fillText(label,x-tw/2,y-29);}ctx.restore();});
 if(f.ball){const xy=pitchXY(f.ball);ctx.beginPath();ctx.arc(xy[0],xy[1],8,0,7);ctx.fillStyle='#f5c518';ctx.fill();}}
$('scrub').oninput=e=>drawFrame(+e.target.value);['heat','showLabels','showTrails','showPasses','pitchView'].forEach(id=>{const el=$(id);if(el)el.onchange=()=>drawFrame(+$('scrub').value);});
function playReplay(){playing=!playing;if(!playing)return;const frames=(result.frames_2d&&result.frames_2d.length)?result.frames_2d:result.frames;
 let startFi=+$('scrub').value;if(startFi>=frames.length-1)startFi=0;const startT=performance.now(),startVideoT=frames[Math.floor(startFi)].t;
 const tick=now=>{if(!playing)return;const vt=startVideoT+(now-startT)/1000;let fi=frames.findIndex(fr=>fr.t>=vt);
  if(fi<0){drawFrame(frames.length-1);playing=false;return;}
  if(fi>0){const a=frames[fi-1],b=frames[fi];fi=fi-1+(vt-a.t)/Math.max(0.01,b.t-a.t);}
  drawFrame(fi);requestAnimationFrame(tick);};requestAnimationFrame(tick);}
async function downloadAnnotated(){const st=$('annotateStatus'),btn=$('annotateBtn');if(!uploaded||!result){st.textContent='Analyse a video first, then create the annotated video.';return;}btn.disabled=true;st.textContent='Rendering annotated video, please wait. First 2 minutes by default...';try{const r=await fetch('/api/annotate',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({file:uploaded.file,result:result,max_duration:Math.min(+$('maxDuration').value||120,120),labels:$('showLabels').checked,trails:$('showTrails').checked,passes:$('showPasses').checked,boxes:$('showBoxes').checked})});const data=await r.json().catch(()=>({}));if(!r.ok||!data.preview_url)throw new Error(data.error||('Render failed, server said '+r.status));const v=$('annotatedVideo');v.src=data.preview_url;v.style.display='block';v.load();const a=$('annotatedDownload');a.href=data.download_url;a.style.display='inline';$('annotatedMeta').textContent=data.size_mb+' MB, '+data.frames+' frames, '+data.duration_seconds+' seconds, boxes per frame '+(data.boxes_per_frame??'-')+', ball found '+(data.ball_found_pct??'-')+'%, camera compensation '+(data.camera_compensated_pct??'-')+'%, passes '+(data.pass_events??'-')+', saved to '+data.saved_to;st.textContent='Done. Watch the preview below or click Download annotated MP4.';}catch(e){st.textContent='Annotated render failed: '+e.message+' Try First 2 minutes, keep this tab open, and check the black app window for errors.';}finally{btn.disabled=false;}}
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
