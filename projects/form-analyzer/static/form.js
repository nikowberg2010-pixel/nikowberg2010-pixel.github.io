// Push-Up and Squat Form Analyzer core logic.
// Input: 33 MediaPipe Pose landmarks {x,y,z,visibility} in image coords (y down).
// MediaPipe supplies pretrained pose detection. This analysis logic is original.
// Works in browser (window.FormAnalyzer) and Node (module.exports) for tests.
(function (global) {
"use strict";
var L = { nose:0, lShoulder:11, rShoulder:12, lElbow:13, rElbow:14, lWrist:15, rWrist:16,
          lHip:23, rHip:24, lKnee:25, rKnee:26, lAnkle:27, rAnkle:28 };

function angle(a, b, c) { // angle at b, degrees 0..180
  var v1 = { x: a.x - b.x, y: a.y - b.y }, v2 = { x: c.x - b.x, y: c.y - b.y };
  var m = Math.hypot(v1.x, v1.y) * Math.hypot(v2.x, v2.y) || 1;
  return Math.acos(Math.max(-1, Math.min(1, (v1.x * v2.x + v1.y * v2.y) / m))) * 180 / Math.PI;
}
function mid(a, b) { return { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 }; }
function clamp(v, lo, hi) { return Math.max(lo, Math.min(hi, v)); }
function vis(lm, i) { var v = lm[i] && lm[i].visibility; return v === undefined ? 1 : v; }

// Signed distance of hip from shoulder-ankle line, normalized by body length.
// Positive (in image coords, y down) roughly means hips sagging below the line
// for a side-view push-up facing left or right; magnitude is what we score.
function hipDeviation(lm) {
  var s = mid(lm[L.lShoulder], lm[L.rShoulder]);
  var h = mid(lm[L.lHip], lm[L.rHip]);
  var a = mid(lm[L.lAnkle], lm[L.rAnkle]);
  var len = Math.hypot(a.x - s.x, a.y - s.y) || 1;
  var cross = (a.x - s.x) * (h.y - s.y) - (a.y - s.y) * (h.x - s.x);
  return cross / len; // in normalized image units
}

function analyzePose(lm, exercise) {
  if (!lm || lm.length < 29) return null;
  var shoulder = mid(lm[L.lShoulder], lm[L.rShoulder]);
  var hip = mid(lm[L.lHip], lm[L.rHip]);
  var ankle = mid(lm[L.lAnkle], lm[L.rAnkle]);
  var elbowL = angle(lm[L.lShoulder], lm[L.lElbow], lm[L.lWrist]);
  var elbowR = angle(lm[L.rShoulder], lm[L.rElbow], lm[L.rWrist]);
  var kneeL = angle(lm[L.lHip], lm[L.lKnee], lm[L.lAnkle]);
  var kneeR = angle(lm[L.rHip], lm[L.rKnee], lm[L.rAnkle]);
  var hipAngL = angle(lm[L.lShoulder], lm[L.lHip], lm[L.lKnee]);
  var hipAngR = angle(lm[L.rShoulder], lm[L.rHip], lm[L.rKnee]);
  var bodyLine = angle(shoulder, hip, ankle); // 180 = perfectly straight
  var torsoLean = angle({ x: hip.x, y: hip.y - 1 }, hip, shoulder); // 0 = upright torso
  var confidence = [11,12,13,14,15,16,23,24,25,26,27,28]
    .reduce(function (s, i) { return s + vis(lm, i); }, 0) / 12;
  var m = {
    exercise: exercise,
    elbow: (elbowL + elbowR) / 2, elbowL: elbowL, elbowR: elbowR,
    knee: (kneeL + kneeR) / 2, kneeL: kneeL, kneeR: kneeR,
    hipAngle: (hipAngL + hipAngR) / 2,
    bodyLine: bodyLine, backDeviation: 180 - bodyLine,
    hipSag: hipDeviation(lm),
    torsoLean: torsoLean,
    hipHeight: hip.y, shoulderHeight: shoulder.y,
    kneeHeight: mid(lm[L.lKnee], lm[L.rKnee]).y,
    symmetry: exercise === "squat" ? Math.abs(kneeL - kneeR) : Math.abs(elbowL - elbowR),
    // Signed gap, left minus right. Negative means the left joint is more
    // bent (smaller angle) than the right at this instant.
    symmetrySigned: exercise === "squat" ? kneeL - kneeR : elbowL - elbowR,
    confidence: confidence
  };
  // Primary joint drives the rep state machine.
  m.primary = exercise === "squat" ? m.knee : m.elbow;
  return m;
}

var THRESH = {
  pushup: { up: 150, down: 100, partial: 135 },
  squat:  { up: 158, down: 105, partial: 140 }
};

// Rep state machine with hysteresis. Feed metrics + timestamp ms.
// Returns events: {type:"rep", rep:{...}} or {type:"partial"} or null.
function RepCounter(exercise) {
  this.exercise = exercise;
  this.reset();
}
RepCounter.prototype.reset = function () {
  this.state = "up"; this.reps = []; this.partials = 0;
  this.minPrimary = 999; this.maxPrimary = 0;
  this.worstBack = 0; this.worstSymmetry = 0; this.worstSymmetrySigned = 0; this.maxLean = 0;
  this.repStart = null; this.downAt = null; this.lastRepAt = null;
};
RepCounter.prototype.update = function (m, now) {
  if (!m) return null;
  var t = THRESH[this.exercise];
  var p = m.primary;
  if (this.state === "up") {
    if (p < t.up - 8) { // started descending
      this.state = "descending"; this.repStart = now;
      this.minPrimary = p; this.maxPrimary = p;
      this.worstBack = m.backDeviation; this.worstSymmetry = m.symmetry;
      this.worstSymmetrySigned = m.symmetrySigned || 0; this.maxLean = m.torsoLean;
    }
    return null;
  }
  this.minPrimary = Math.min(this.minPrimary, p);
  this.maxPrimary = Math.max(this.maxPrimary, p);
  this.worstBack = Math.max(this.worstBack, m.backDeviation);
  if (m.symmetry > this.worstSymmetry) {
    this.worstSymmetry = m.symmetry;
    this.worstSymmetrySigned = m.symmetrySigned || 0;
  }
  this.maxLean = Math.max(this.maxLean, m.torsoLean);
  if (this.state === "descending" && p <= t.down) {
    this.state = "down"; this.downAt = now;
  }
  if (p >= t.up) {
    var wasDown = this.state === "down";
    var rep = null;
    if (wasDown) {
      var tempo = this.lastRepAt ? (now - this.lastRepAt) / 1000 : (now - this.repStart) / 1000;
      rep = {
        n: this.reps.length + 1, exercise: this.exercise,
        depthAngle: Math.round(this.minPrimary),
        rangeOfMotion: Math.round(this.maxPrimary - this.minPrimary),
        backDeviation: Math.round(this.worstBack),
        symmetry: Math.round(this.worstSymmetry),
        symmetrySigned: Math.round(this.worstSymmetrySigned),
        // Which side bent more at the worst symmetry moment, so the cue
        // can name a side instead of just saying even out. Under 8
        // degrees either way reads as even, inside landmark noise.
        symmetrySide: this.worstSymmetrySigned <= -8 ? "left"
          : this.worstSymmetrySigned >= 8 ? "right" : "even",
        torsoLean: Math.round(this.maxLean),
        tempoSec: Math.round(tempo * 10) / 10,
        descentSec: this.downAt ? Math.round((this.downAt - this.repStart) / 100) / 10 : null,
        ascentSec: this.downAt ? Math.round((now - this.downAt) / 100) / 10 : null,
        at: now
      };
      rep.score = scoreRep(rep, this.exercise);
      rep.feedback = feedback(rep, this.exercise);
      this.reps.push(rep); this.lastRepAt = now;
    } else if (this.minPrimary <= t.partial) {
      this.partials++;
    }
    this.state = "up"; this.repStart = null; this.downAt = null;
    return rep ? { type: "rep", rep: rep } : (this.minPrimary <= t.partial ? { type: "partial" } : null);
  }
  return null;
};

function scoreRep(rep, exercise) {
  var s = 100;
  var t = THRESH[exercise];
  // Depth: full credit at or below down threshold, lose points above it.
  if (rep.depthAngle > t.down) s -= Math.min(35, (rep.depthAngle - t.down) * 1.2);
  if (exercise === "pushup") {
    if (rep.backDeviation > 12) s -= Math.min(30, (rep.backDeviation - 12) * 1.5);
  } else {
    if (rep.torsoLean > 45) s -= Math.min(25, (rep.torsoLean - 45) * 0.9);
  }
  if (rep.symmetry > 14) s -= Math.min(20, (rep.symmetry - 14) * 0.8);
  if (rep.tempoSec > 0 && rep.tempoSec < 0.9) s -= 12; // bouncing reps
  if (typeof rep.descentSec === "number" && rep.descentSec > 0 && rep.descentSec < 0.35) s -= 8; // dropped into depth
  return Math.round(clamp(s, 5, 100));
}

function feedback(rep, exercise) {
  var tips = [];
  var t = THRESH[exercise];
  if (rep.depthAngle > t.down + 8)
    tips.push(exercise === "squat" ? "Go deeper, thighs toward parallel" : "Go lower, chest closer to the floor");
  if (exercise === "pushup" && rep.backDeviation > 18)
    tips.push("Straighten your back, squeeze glutes, no sagging hips");
  if (exercise === "squat" && rep.torsoLean > 50)
    tips.push("Chest up, torso leaning too far forward");
  if (rep.symmetry > 20) {
    var joint = exercise === "squat" ? "knee" : "elbow";
    if (rep.symmetrySide === "left" || rep.symmetrySide === "right")
      tips.push("Even out both sides, your " + rep.symmetrySide + " " + joint +
                " bends more than the other");
    else
      tips.push(exercise === "squat" ? "Even out both legs, one side is doing more" : "Even out both arms, one side is doing more");
  }
  if (rep.tempoSec > 0 && rep.tempoSec < 0.9) tips.push("Slow down, control the tempo");
  if (typeof rep.descentSec === "number" && rep.descentSec > 0 && rep.descentSec < 0.35)
    tips.push("Lower under control instead of dropping into the bottom");
  if (!tips.length) tips.push("Clean rep, keep that form");
  return tips;
}


// Depth trend across a set (v7). Compares the first half of the set
// with the second half on depth angle (smaller is deeper) and range
// of motion (larger is a fuller rep), so reps quietly getting
// shallower late in a set show up as a number, not just a feeling.
// The percent drop is the range of motion drop from first half to
// second half. Needs at least 4 reps, same as the fatigue trend,
// and the middle rep of an odd set sits out both halves. When range
// data is missing the verdict falls back to depth angle drift.
function depthTrend(reps) {
  reps = reps || [];
  function avg(rows, key) {
    var vals = rows.map(function (r) { return r[key]; })
      .filter(function (v) { return typeof v === "number"; });
    return vals.length ? Math.round(vals.reduce(function (a, b) { return a + b; }, 0) / vals.length * 10) / 10 : null;
  }
  if (reps.length < 4)
    return { firstHalfDepthAngle: null, secondHalfDepthAngle: null,
      depthDriftDeg: null, firstHalfRangeDeg: null, secondHalfRangeDeg: null,
      rangeDropPct: null, verdict: "too-few-reps",
      label: "Too few reps to judge depth trend, need at least 4 reps" };
  var half = Math.floor(reps.length / 2);
  var first = reps.slice(0, half), last = reps.slice(reps.length - half);
  var firstDepth = avg(first, "depthAngle"), lastDepth = avg(last, "depthAngle");
  var firstRange = avg(first, "rangeOfMotion"), lastRange = avg(last, "rangeOfMotion");
  var drift = firstDepth !== null && lastDepth !== null
    ? Math.round((lastDepth - firstDepth) * 10) / 10 : null;
  var rangeDropPct = firstRange !== null && lastRange !== null && firstRange > 0
    ? Math.round((firstRange - lastRange) / firstRange * 1000) / 10 : null;
  var shallowing = (rangeDropPct !== null && rangeDropPct >= 15) ||
                   (drift !== null && drift >= 12);
  var deepening = !shallowing &&
    ((rangeDropPct !== null && rangeDropPct <= -10) ||
     (drift !== null && drift <= -8));
  var verdict = shallowing ? "shallowing" : deepening ? "deepening" : "holding";
  var detail = rangeDropPct !== null
    ? "second half range of motion is " +
      (rangeDropPct >= 0 ? "down " + rangeDropPct + " percent"
                         : "up " + Math.abs(rangeDropPct) + " percent") +
      " on the first half"
    : drift !== null
      ? "second half depth angle drifted " + drift + " degrees"
      : "no depth data recorded";
  var label = verdict === "shallowing"
    ? "Depth fading late in the set, " + detail + ", rest or end the set"
    : verdict === "deepening"
      ? "Depth improving as the set goes on, " + detail
      : "Depth holding through the set, " + detail;
  return { firstHalfDepthAngle: firstDepth, secondHalfDepthAngle: lastDepth,
    depthDriftDeg: drift, firstHalfRangeDeg: firstRange,
    secondHalfRangeDeg: lastRange, rangeDropPct: rangeDropPct,
    verdict: verdict, label: label };
}

// Rep tempo trend across a set (v8). Consistency (v5) says how much
// rep times vary, this says which way they drift: first half tempo
// against second half tempo, plus the ascent (pushing up) time when
// recorded, since the ascent usually slows first as a set gets hard.
// A second half at least 15 percent slower reads as slowing, at
// least 10 percent faster reads as speeding up. Needs at least 4
// reps with tempo data, middle rep of an odd set sits out both
// halves. The thresholds are a plain heuristic, not coaching or
// medical advice, and 2D video timing is an estimate.
function tempoTrend(reps) {
  reps = reps || [];
  function avg(rows, key) {
    var vals = rows.map(function (r) { return r[key]; })
      .filter(function (v) { return typeof v === "number" && v > 0; });
    return vals.length ? Math.round(vals.reduce(function (a, b) { return a + b; }, 0) / vals.length * 100) / 100 : null;
  }
  var timed = reps.filter(function (r) {
    return typeof r.tempoSec === "number" && r.tempoSec > 0; });
  if (timed.length < 4)
    return { firstHalfTempoSec: null, secondHalfTempoSec: null,
      tempoChangePct: null, firstHalfAscentSec: null,
      secondHalfAscentSec: null, ascentChangePct: null,
      verdict: "too-few-reps",
      label: "Too few timed reps to judge tempo trend, need at least 4 reps" };
  var half = Math.floor(timed.length / 2);
  var first = timed.slice(0, half), last = timed.slice(timed.length - half);
  var firstTempo = avg(first, "tempoSec"), lastTempo = avg(last, "tempoSec");
  var firstAscent = avg(first, "ascentSec"), lastAscent = avg(last, "ascentSec");
  function pctChange(before, after) {
    return before !== null && after !== null && before > 0
      ? Math.round((after - before) / before * 1000) / 10 : null;
  }
  var tempoChangePct = pctChange(firstTempo, lastTempo);
  var ascentChangePct = pctChange(firstAscent, lastAscent);
  var verdict = tempoChangePct >= 15 ? "slowing"
    : tempoChangePct <= -10 ? "speeding-up" : "holding";
  var detail = "second half reps average " + lastTempo + " seconds against " +
    firstTempo + " seconds in the first half (" +
    (tempoChangePct >= 0 ? tempoChangePct + " percent slower"
                         : Math.abs(tempoChangePct) + " percent faster") + ")" +
    (ascentChangePct !== null
      ? ", ascent time " + (ascentChangePct >= 0
          ? "up " + ascentChangePct + " percent"
          : "down " + Math.abs(ascentChangePct) + " percent")
      : "");
  var label = verdict === "slowing"
    ? "Reps slowing as the set goes on, " + detail +
      ", that is the set getting hard, rest before the next set"
    : verdict === "speeding-up"
      ? "Reps getting faster as the set goes on, " + detail +
        ", check depth is not shrinking to buy speed"
      : "Rep tempo holding through the set, " + detail;
  return { firstHalfTempoSec: firstTempo, secondHalfTempoSec: lastTempo,
    tempoChangePct: tempoChangePct, firstHalfAscentSec: firstAscent,
    secondHalfAscentSec: lastAscent, ascentChangePct: ascentChangePct,
    verdict: verdict, label: label };
}


// Clean rep streak across a set (v9). Averages hide where form
// actually broke: a set can average 88 while the last four reps
// fell apart. A clean rep here means a form score of at least 85
// and a break rep means under 70, both plain heuristic cutoffs on
// the 2D video score, not a CFA judge and not medical advice.
// Reports clean rep count and rate, the longest clean streak, the
// streak still running at the end of the set, and the first break
// rep, which is roughly where the set stopped being repeatable.
function cleanStreak(reps) {
  reps = reps || [];
  var scored = reps.filter(function (r) {
    return typeof r.score === "number"; });
  if (!scored.length)
    return { cleanReps: 0, cleanRatePct: null, longestStreak: 0,
      currentStreak: 0, firstBreakRep: null, cleanThreshold: 85,
      breakThreshold: 70, verdict: "no-reps",
      label: "No scored reps yet, so no clean streak to judge" };
  var clean = 0, longest = 0, run = 0, firstBreak = null;
  scored.forEach(function (r, i) {
    if (r.score >= 85) { clean++; run++; longest = Math.max(longest, run); }
    else run = 0;
    if (firstBreak === null && r.score < 70)
      firstBreak = typeof r.n === "number" ? r.n : i + 1;
  });
  var rate = Math.round(clean / scored.length * 100);
  var verdict = firstBreak === null && rate >= 80 ? "clean-throughout"
    : firstBreak !== null && firstBreak <= Math.ceil(scored.length / 2)
      ? "broke-early"
      : firstBreak !== null ? "broke-late" : "mixed";
  var detail = clean + " of " + scored.length + " reps scored 85 or better (" +
    rate + " percent), longest clean streak " + longest +
    (run && run !== longest ? ", still on a streak of " + run : "") +
    (firstBreak !== null ? ", first rep under 70 was rep " + firstBreak : "");
  var label = verdict === "clean-throughout"
    ? "Clean throughout, " + detail
    : verdict === "broke-early"
      ? "Form broke early, " + detail +
        ", the set was too hard or too long for clean reps"
      : verdict === "broke-late"
        ? "Clean until late, " + detail +
          ", that break point is a good place to end the next set"
        : "Mixed set, " + detail +
          ", no rep fell under 70 but clean reps were not repeatable";
  return { cleanReps: clean, cleanRatePct: rate,
    longestStreak: longest, currentStreak: run,
    firstBreakRep: firstBreak, cleanThreshold: 85,
    breakThreshold: 70, verdict: verdict, label: label };
}

// Fault profile across a set (v10). Per rep feedback says what went
// wrong once, this says what keeps going wrong: every rep is checked
// against the same fault cutoffs the feedback cues use, and the
// faults are counted across the set so the main limiter is named
// with a count, for example shallow depth on 4 of 6 reps. A fault
// is only called dominant when it flags on at least 2 reps, at
// least 30 percent of the set, and strictly more reps than any
// other fault, so a tie reads as spread instead of a fake winner.
// One rep can carry several faults, so fault shares can add past
// 100 percent. Depth, back, and lean faults need the exercise,
// taken from the argument or the first rep that records one. When
// the exercise is unknown those three are not judged at all rather
// than guessed, because a push-up torso lean and a squat torso
// lean mean opposite things. The cutoffs are a plain heuristic on
// 2D video angles, not a CFA judge and not medical advice.
function faultProfile(reps, exercise) {
  reps = reps || [];
  if (exercise !== "pushup" && exercise !== "squat") {
    exercise = null;
    for (var i = 0; i < reps.length; i++) {
      if (reps[i].exercise === "pushup" || reps[i].exercise === "squat") {
        exercise = reps[i].exercise; break;
      }
    }
  }
  var defs = [];
  if (exercise)
    defs.push({ key: "shallow-depth", label: "shallow depth",
      test: function (r) { return typeof r.depthAngle === "number" &&
        r.depthAngle > THRESH[exercise].down + 8; } });
  if (exercise === "pushup")
    defs.push({ key: "back-deviation", label: "back not straight",
      test: function (r) { return typeof r.backDeviation === "number" &&
        r.backDeviation > 18; } });
  if (exercise === "squat")
    defs.push({ key: "torso-lean", label: "torso leaning too far forward",
      test: function (r) { return typeof r.torsoLean === "number" &&
        r.torsoLean > 50; } });
  defs.push({ key: "asymmetry", label: "one side bending more",
    test: function (r) { return typeof r.symmetry === "number" &&
      r.symmetry > 20; } });
  defs.push({ key: "fast-tempo", label: "tempo too fast",
    test: function (r) { return typeof r.tempoSec === "number" &&
      r.tempoSec > 0 && r.tempoSec < 0.9; } });
  defs.push({ key: "dropped-descent", label: "dropping into the bottom",
    test: function (r) { return typeof r.descentSec === "number" &&
      r.descentSec > 0 && r.descentSec < 0.35; } });
  if (!reps.length)
    return { exercise: exercise, reps: 0, faults: [],
      repsWithAnyFault: 0, faultFreeReps: 0, dominantFault: null,
      verdict: "no-reps",
      label: "No reps yet, so no fault profile to judge",
      note: "One rep can carry several faults, so fault shares " +
        "can add past 100 percent." };
  var counts = defs.map(function () { return 0; });
  var withFault = 0;
  reps.forEach(function (r) {
    var flagged = false;
    defs.forEach(function (d, j) {
      if (d.test(r)) { counts[j]++; flagged = true; }
    });
    if (flagged) withFault++;
  });
  var faults = defs.map(function (d, j) {
    return { key: d.key, label: d.label, count: counts[j],
      sharePct: Math.round(counts[j] / reps.length * 100), order: j };
  }).sort(function (a, b) { return b.count - a.count || a.order - b.order; })
    .map(function (f) { delete f.order; return f; });
  var top = faults[0], second = faults[1];
  var dominant = top && top.count >= 2 && top.sharePct >= 30 &&
    (!second || top.count > second.count) ? top : null;
  var verdict = withFault === 0 ? "no-faults"
    : dominant ? "dominant-fault" : "spread";
  var unknownNote = exercise ? "" :
    " Exercise was not supplied, so depth, back, and lean were not judged.";
  var label = verdict === "no-faults"
    ? "No form fault flagged, all " + reps.length +
      " reps clear of every checked fault." + unknownNote
    : verdict === "dominant-fault"
      ? "Main limiter is " + dominant.label + ", flagged on " +
        dominant.count + " of " + reps.length + " reps (" +
        dominant.sharePct + " percent), fix that before adding reps." +
        unknownNote
      : "Faults are spread across the set, " + withFault + " of " +
        reps.length + " reps flagged and no single fault dominates, " +
        "clean up the whole rep." + unknownNote;
  return { exercise: exercise, reps: reps.length, faults: faults,
    repsWithAnyFault: withFault, faultFreeReps: reps.length - withFault,
    dominantFault: dominant, verdict: verdict, label: label,
    note: "One rep can carry several faults, so fault shares " +
      "can add past 100 percent." };
}

// Range of motion consistency across a set (v11). Depth trend says
// whether range drifts from the first half to the second half, and
// consistency covers tempo and score variation, but neither says
// whether every rep actually travelled the same distance. A set
// alternating full reps with short reps can hold its average depth
// and tempo while no two reps match, which is exactly the habit
// that costs counted reps in a CFA test. This reports the average
// range, the shortest and longest rep range, the spread between
// them, and the variation as a coefficient of variation, and names
// the shortest rep when its range falls under 75 percent of the
// average. Variation at or under 8 percent reads as consistent, at
// or under 15 percent as fairly consistent, above that as variable.
// Needs at least 3 reps with range data. The cutoffs are a plain
// heuristic on 2D video angles, not a CFA judge and not medical
// advice.
function rangeConsistency(reps) {
  reps = reps || [];
  var rows = reps.filter(function (r) {
    return typeof r.rangeOfMotion === "number" && r.rangeOfMotion > 0; });
  if (rows.length < 3)
    return { reps: rows.length, avgRangeDeg: null, minRangeDeg: null,
      maxRangeDeg: null, spreadDeg: null, rangeCvPct: null,
      shortestRep: null, shortestRatioPct: null, verdict: "too-few-reps",
      label: "Too few reps with range data to judge range of motion " +
        "consistency, need at least 3 reps" };
  var vals = rows.map(function (r) { return r.rangeOfMotion; });
  var mean = vals.reduce(function (a, b) { return a + b; }, 0) / vals.length;
  var sd = Math.sqrt(vals.reduce(function (a, b) {
    return a + (b - mean) * (b - mean); }, 0) / vals.length);
  var cvPct = Math.round(sd / mean * 1000) / 10;
  var min = Math.min.apply(null, vals), max = Math.max.apply(null, vals);
  var shortestIdx = vals.indexOf(min);
  var shortestRep = typeof rows[shortestIdx].n === "number"
    ? rows[shortestIdx].n : reps.indexOf(rows[shortestIdx]) + 1;
  var shortestRatioPct = Math.round(min / mean * 100);
  var verdict = cvPct <= 8 ? "consistent"
    : cvPct <= 15 ? "fairly-consistent" : "variable";
  var detail = "rep range averages " + Math.round(mean) +
    " degrees, shortest " + min + " degrees on rep " + shortestRep +
    " (" + shortestRatioPct + " percent of average), longest " + max +
    " degrees, variation " + cvPct + " percent";
  var label = verdict === "consistent"
    ? "Range of motion consistent, " + detail +
      ", every rep travels about the same distance"
    : verdict === "fairly-consistent"
      ? "Range of motion fairly consistent, " + detail +
        (shortestRatioPct < 75
          ? ", rep " + shortestRep + " came up short, hit the same depth every rep"
          : "")
      : "Range of motion variable, " + detail +
        ", short reps mixed in with full reps do not count, " +
        "make every rep travel the same distance";
  return { reps: rows.length, avgRangeDeg: Math.round(mean * 10) / 10,
    minRangeDeg: min, maxRangeDeg: max, spreadDeg: max - min,
    rangeCvPct: cvPct, shortestRep: shortestRep,
    shortestRatioPct: shortestRatioPct, verdict: verdict, label: label };
}

// Symmetry trend across a set (v12). The asymmetry summary says
// which side bent more on most reps, and the fault profile counts
// reps where one side bent more, but neither says whether the
// left to right gap is growing as the set goes on. A gap that
// widens late usually means the stronger side is taking over as
// the weaker side tires, which is worth catching before it becomes
// the habit. This compares the average symmetry gap (degrees
// between the left and right joint angles at the bottom) in the
// first half of the set with the second half, names the worst
// rep, and counts reps over the 20 degree fault cutoff. A change
// of 8 degrees or more either way earns a worsening or improving
// call, smaller moves read as holding. Needs at least 4 reps with
// symmetry data, middle rep of an odd set sits out both halves.
// The cutoffs are a plain heuristic on 2D video angles, not a CFA
// judge and not medical advice.
function symmetryTrend(reps) {
  reps = reps || [];
  var rows = reps.filter(function (r) {
    return typeof r.symmetry === "number" && r.symmetry >= 0; });
  if (rows.length < 4)
    return { reps: rows.length, firstHalfGapDeg: null,
      secondHalfGapDeg: null, gapChangeDeg: null, worstRep: null,
      worstGapDeg: null, repsOverFaultCutoff: null,
      faultCutoffDeg: 20, verdict: "too-few-reps",
      label: "Too few reps with symmetry data to judge symmetry " +
        "trend, need at least 4 reps" };
  function avg(list) {
    return Math.round(list.reduce(function (a, r) {
      return a + r.symmetry; }, 0) / list.length * 10) / 10;
  }
  var half = Math.floor(rows.length / 2);
  var firstGap = avg(rows.slice(0, half));
  var secondGap = avg(rows.slice(rows.length - half));
  var change = Math.round((secondGap - firstGap) * 10) / 10;
  var worst = rows[0];
  rows.forEach(function (r) {
    if (r.symmetry > worst.symmetry) worst = r; });
  var worstRep = typeof worst.n === "number"
    ? worst.n : reps.indexOf(worst) + 1;
  var over = rows.filter(function (r) { return r.symmetry > 20; }).length;
  var verdict = change >= 8 ? "worsening"
    : change <= -8 ? "improving" : "holding";
  var detail = "average left to right gap goes from " + firstGap +
    " degrees in the first half to " + secondGap +
    " degrees in the second half, worst rep " + worstRep + " at " +
    worst.symmetry + " degrees, " + over + " of " + rows.length +
    " reps over the 20 degree fault cutoff";
  var label = verdict === "worsening"
    ? "Symmetry worsening as the set goes on, " + detail +
      ", one side is taking over, rest or end the set"
    : verdict === "improving"
      ? "Symmetry improving as the set goes on, " + detail +
        ", both sides are sharing the work better"
      : "Symmetry holding through the set, " + detail;
  return { reps: rows.length, firstHalfGapDeg: firstGap,
    secondHalfGapDeg: secondGap, gapChangeDeg: change,
    worstRep: worstRep, worstGapDeg: worst.symmetry,
    repsOverFaultCutoff: over, faultCutoffDeg: 20,
    verdict: verdict, label: label };
}

// Posture trend across a set (v13). The fault profile counts reps
// where posture broke, but neither it nor the depth and symmetry
// trends say whether posture is steadily getting worse as the set
// goes on, which is the classic tired push-up pattern: hips sag a
// little more every rep while depth still looks fine. For push-ups
// the posture metric is backDeviation (degrees off a straight
// shoulder to hip to ankle line, fault cutoff 18), for squats it is
// torsoLean (degrees from upright, fault cutoff 50). The exercise
// comes from the caller, or from the reps themselves when every
// rep carries the same one, and when it is unknown posture is not
// judged instead of guessed, since the two metrics mean different
// things. Compares the average in the first half of the set with
// the second half, names the worst rep, and counts reps over the
// fault cutoff. A change of 6 degrees or more either way earns a
// worsening or improving call. Needs at least 4 reps with posture
// data, middle rep of an odd set sits out both halves. The cutoffs
// are a plain heuristic on 2D video angles, not a CFA judge and
// not medical advice.
function postureTrend(reps, exercise) {
  reps = reps || [];
  if (exercise !== "pushup" && exercise !== "squat") {
    var tagged = reps.map(function (r) { return r.exercise; })
      .filter(function (e) { return e === "pushup" || e === "squat"; });
    exercise = tagged.length && tagged.every(function (e) {
      return e === tagged[0]; }) ? tagged[0] : null;
  }
  if (!exercise)
    return { reps: 0, exercise: null, metric: null,
      firstHalfDeg: null, secondHalfDeg: null, changeDeg: null,
      worstRep: null, worstDeg: null, repsOverFaultCutoff: null,
      faultCutoffDeg: null, verdict: "exercise-unknown",
      label: "Exercise not supplied, so posture trend was not judged" };
  var key = exercise === "squat" ? "torsoLean" : "backDeviation";
  var cutoff = exercise === "squat" ? 50 : 18;
  var metricName = exercise === "squat" ? "torso lean" : "back deviation";
  var rows = reps.filter(function (r) {
    return typeof r[key] === "number" && r[key] >= 0; });
  if (rows.length < 4)
    return { reps: rows.length, exercise: exercise, metric: key,
      firstHalfDeg: null, secondHalfDeg: null, changeDeg: null,
      worstRep: null, worstDeg: null, repsOverFaultCutoff: null,
      faultCutoffDeg: cutoff, verdict: "too-few-reps",
      label: "Too few reps with " + metricName + " data to judge " +
        "posture trend, need at least 4 reps" };
  function avg(list) {
    return Math.round(list.reduce(function (a, r) {
      return a + r[key]; }, 0) / list.length * 10) / 10;
  }
  var half = Math.floor(rows.length / 2);
  var first = avg(rows.slice(0, half));
  var second = avg(rows.slice(rows.length - half));
  var change = Math.round((second - first) * 10) / 10;
  var worst = rows[0];
  rows.forEach(function (r) { if (r[key] > worst[key]) worst = r; });
  var worstRep = typeof worst.n === "number"
    ? worst.n : reps.indexOf(worst) + 1;
  var over = rows.filter(function (r) { return r[key] > cutoff; }).length;
  var verdict = change >= 6 ? "worsening"
    : change <= -6 ? "improving" : "holding";
  var detail = "average " + metricName + " goes from " + first +
    " degrees in the first half to " + second +
    " degrees in the second half, worst rep " + worstRep + " at " +
    worst[key] + " degrees, " + over + " of " + rows.length +
    " reps over the " + cutoff + " degree fault cutoff";
  var cue = exercise === "squat"
    ? "chest up, or end the set before lean takes over"
    : "squeeze glutes and brace, or end the set before hips sag";
  var label = verdict === "worsening"
    ? "Posture worsening as the set goes on, " + detail + ", " + cue
    : verdict === "improving"
      ? "Posture improving as the set goes on, " + detail +
        ", you are settling into a straighter line"
      : "Posture holding through the set, " + detail;
  return { reps: rows.length, exercise: exercise, metric: key,
    firstHalfDeg: first, secondHalfDeg: second, changeDeg: change,
    worstRep: worstRep, worstDeg: worst[key],
    repsOverFaultCutoff: over, faultCutoffDeg: cutoff,
    verdict: verdict, label: label };
}


// Descent trend across a set (v14). Tempo trend (v8) already covers
// seconds per rep and ascent time, but not the way down: as a set
// gets hard, reps often start dropping into the bottom instead of
// lowering under control, while total tempo can look unchanged
// because the ascent slows at the same time. This compares average
// descent time in the first half of a set with the second half,
// names the fastest rep, and counts reps under the same 0.35 second
// dropped descent cutoff the per rep scoring uses. A second half
// descent at least 25 percent faster reads as dropping faster, at
// least 25 percent slower as more controlled. Needs at least 4 reps
// with descent data, middle rep of an odd set sits out both halves.
// The cutoffs are a plain heuristic on 2D video timing, not a CFA
// judge and not medical advice.
function descentTrend(reps) {
  reps = reps || [];
  var rows = reps.filter(function (r) {
    return typeof r.descentSec === "number" && r.descentSec > 0; });
  if (rows.length < 4)
    return { reps: rows.length, firstHalfDescentSec: null,
      secondHalfDescentSec: null, descentChangePct: null,
      fastestRep: null, fastestDescentSec: null,
      repsUnderCutoff: null, cutoffSec: 0.35,
      verdict: "too-few-reps",
      label: "Too few reps with descent data to judge descent trend, " +
        "need at least 4 reps" };
  function avg(list) {
    return Math.round(list.reduce(function (a, r) {
      return a + r.descentSec; }, 0) / list.length * 100) / 100;
  }
  var half = Math.floor(rows.length / 2);
  var first = avg(rows.slice(0, half));
  var second = avg(rows.slice(rows.length - half));
  var changePct = Math.round((second - first) / first * 1000) / 10;
  var fastest = rows[0];
  rows.forEach(function (r) {
    if (r.descentSec < fastest.descentSec) fastest = r; });
  var fastestRep = typeof fastest.n === "number"
    ? fastest.n : reps.indexOf(fastest) + 1;
  var under = rows.filter(function (r) {
    return r.descentSec < 0.35; }).length;
  var verdict = changePct <= -25 ? "dropping-faster"
    : changePct >= 25 ? "more-controlled" : "holding";
  var detail = "second half reps average " + second +
    " seconds down against " + first + " seconds in the first half (" +
    (changePct <= 0 ? Math.abs(changePct) + " percent faster"
                    : changePct + " percent slower") +
    "), fastest rep " + fastestRep + " at " + fastest.descentSec +
    " seconds, " + under + " of " + rows.length +
    " reps under the 0.35 second dropped descent cutoff";
  var label = verdict === "dropping-faster"
    ? "Descent getting faster as the set goes on, " + detail +
      ", lower under control instead of dropping, or end the set"
    : verdict === "more-controlled"
      ? "Descent getting more controlled as the set goes on, " + detail +
        ", you are owning the way down"
      : "Descent holding through the set, " + detail;
  return { reps: rows.length, firstHalfDescentSec: first,
    secondHalfDescentSec: second, descentChangePct: changePct,
    fastestRep: fastestRep, fastestDescentSec: fastest.descentSec,
    repsUnderCutoff: under, cutoffSec: 0.35,
    verdict: verdict, label: label };
}

// Rep duration variability trend across a set (v15). Consistency
// (v5) gives one variation number for the whole set and tempo trend
// (v8) says whether reps drift slower or faster, but neither says
// whether timing gets erratic late: a set can hold the same average
// tempo while the last reps swing between rushed and grinding. This
// compares the coefficient of variation of rep duration (tempoSec)
// in the first half with the second half, and names the rep furthest
// from the set average. A second half variation at least 10
// percentage points higher reads as more variable, at least 10
// points lower as steadier. Needs at least 6 reps with tempo data
// so each half has 3, middle rep of an odd set sits out both
// halves. The cutoffs are a plain heuristic on 2D video timing, not
// a CFA judge and not medical advice.
function durationVariabilityTrend(reps) {
  reps = reps || [];
  var rows = reps.filter(function (r) {
    return typeof r.tempoSec === "number" && r.tempoSec > 0; });
  if (rows.length < 6)
    return { reps: rows.length, firstHalfTempoSec: null,
      secondHalfTempoSec: null, firstHalfCvPct: null,
      secondHalfCvPct: null, cvChangePp: null,
      outlierRep: null, outlierTempoSec: null,
      verdict: "too-few-reps",
      label: "Too few reps with tempo data to judge duration " +
        "variability trend, need at least 6 reps" };
  function stats(list) {
    var mean = list.reduce(function (a, r) {
      return a + r.tempoSec; }, 0) / list.length;
    var sd = Math.sqrt(list.reduce(function (a, r) {
      return a + (r.tempoSec - mean) * (r.tempoSec - mean);
    }, 0) / list.length);
    return { mean: Math.round(mean * 100) / 100,
             cvPct: Math.round(sd / mean * 1000) / 10 };
  }
  var half = Math.floor(rows.length / 2);
  var first = stats(rows.slice(0, half));
  var second = stats(rows.slice(rows.length - half));
  var changePp = Math.round((second.cvPct - first.cvPct) * 10) / 10;
  var overallMean = rows.reduce(function (a, r) {
    return a + r.tempoSec; }, 0) / rows.length;
  var outlier = rows[0];
  rows.forEach(function (r) {
    if (Math.abs(r.tempoSec - overallMean) >
        Math.abs(outlier.tempoSec - overallMean)) outlier = r; });
  var outlierRep = typeof outlier.n === "number"
    ? outlier.n : reps.indexOf(outlier) + 1;
  var verdict = changePp >= 10 ? "more-variable"
    : changePp <= -10 ? "steadier" : "holding";
  var detail = "second half rep times vary " + second.cvPct +
    " percent around their average against " + first.cvPct +
    " percent in the first half (" +
    (changePp >= 0 ? "up " + changePp : "down " + Math.abs(changePp)) +
    " percentage points), average tempo " + first.mean +
    " seconds in the first half and " + second.mean +
    " in the second, rep " + outlierRep +
    " furthest from the set average at " + outlier.tempoSec +
    " seconds";
  var label = verdict === "more-variable"
    ? "Rep timing getting more variable as the set goes on, " +
      detail + ", rushed and grinding reps mixed together usually " +
      "means the set is past repeatable, rest or end it"
    : verdict === "steadier"
      ? "Rep timing getting steadier as the set goes on, " + detail +
        ", you settled into a rhythm"
      : "Rep timing variability holding through the set, " + detail;
  return { reps: rows.length, firstHalfTempoSec: first.mean,
    secondHalfTempoSec: second.mean, firstHalfCvPct: first.cvPct,
    secondHalfCvPct: second.cvPct, cvChangePp: changePp,
    outlierRep: outlierRep, outlierTempoSec: outlier.tempoSec,
    verdict: verdict, label: label };
}

// Phase balance trend across a set (v16). Descent trend (v14)
// tracks descent seconds on their own and tempo trend (v8) tracks
// total seconds per rep, but neither tracks the split between the
// way down and the way up. That split is where a tiring set often
// shows first: reps start dropping into the bottom and grinding
// back up, so the descent takes a shrinking share of each rep even
// when total tempo barely moves, because the faster drop and the
// slower ascent cancel out. This compares the average descent
// share of rep time (descent over descent plus ascent) in the
// first half of the set with the second half, reports the average
// descent and ascent seconds behind each share, and names the rep
// with the smallest descent share. A share change of 10
// percentage points or more either way earns a call: falling
// means dropping down and grinding up, rising means lowering for
// longer and pressing up quicker. Needs at least 4 reps with both
// descent and ascent data, middle rep of an odd set sits out both
// halves. The cutoffs are a plain heuristic on 2D video timing,
// not a CFA judge and not medical advice.
function phaseBalanceTrend(reps) {
  reps = reps || [];
  var rows = reps.filter(function (r) {
    return typeof r.descentSec === "number" && r.descentSec > 0 &&
      typeof r.ascentSec === "number" && r.ascentSec > 0; });
  if (rows.length < 4)
    return { reps: rows.length, firstHalfDescentSharePct: null,
      secondHalfDescentSharePct: null, shareChangePp: null,
      firstHalfDescentSec: null, firstHalfAscentSec: null,
      secondHalfDescentSec: null, secondHalfAscentSec: null,
      lowestShareRep: null, lowestSharePct: null,
      verdict: "too-few-reps",
      label: "Too few reps with descent and ascent data to judge " +
        "phase balance trend, need at least 4 reps" };
  function share(r) {
    return r.descentSec / (r.descentSec + r.ascentSec) * 100;
  }
  function stats(list) {
    function avg(key) {
      return Math.round(list.reduce(function (a, r) {
        return a + r[key]; }, 0) / list.length * 100) / 100;
    }
    return { sharePct: Math.round(list.reduce(function (a, r) {
               return a + share(r); }, 0) / list.length * 10) / 10,
             descentSec: avg("descentSec"),
             ascentSec: avg("ascentSec") };
  }
  var half = Math.floor(rows.length / 2);
  var first = stats(rows.slice(0, half));
  var second = stats(rows.slice(rows.length - half));
  var changePp = Math.round((second.sharePct - first.sharePct) * 10) / 10;
  var lowest = rows[0];
  rows.forEach(function (r) {
    if (share(r) < share(lowest)) lowest = r; });
  var lowestRep = typeof lowest.n === "number"
    ? lowest.n : reps.indexOf(lowest) + 1;
  var lowestPct = Math.round(share(lowest) * 10) / 10;
  var verdict = changePp <= -10 ? "dropping-and-grinding"
    : changePp >= 10 ? "lowering-longer" : "holding";
  var detail = "the descent takes " + second.sharePct +
    " percent of each rep in the second half against " +
    first.sharePct + " percent in the first half (" +
    (changePp <= 0 ? "down " + Math.abs(changePp)
                   : "up " + changePp) +
    " percentage points), averaging " + second.descentSec +
    " seconds down and " + second.ascentSec + " up late against " +
    first.descentSec + " down and " + first.ascentSec +
    " up early, rep " + lowestRep +
    " lowest at " + lowestPct + " percent down";
  var label = verdict === "dropping-and-grinding"
    ? "Phase balance shifting late in the set, " + detail +
      ", you are dropping into the bottom and grinding back up, " +
      "lower under control or end the set"
    : verdict === "lowering-longer"
      ? "Phase balance shifting late in the set, " + detail +
        ", you are spending longer on the way down and pressing " +
        "up quicker"
      : "Phase balance holding through the set, " + detail;
  return { reps: rows.length,
    firstHalfDescentSharePct: first.sharePct,
    secondHalfDescentSharePct: second.sharePct,
    shareChangePp: changePp,
    firstHalfDescentSec: first.descentSec,
    firstHalfAscentSec: first.ascentSec,
    secondHalfDescentSec: second.descentSec,
    secondHalfAscentSec: second.ascentSec,
    lowestShareRep: lowestRep, lowestSharePct: lowestPct,
    verdict: verdict, label: label };
}

// Score variability trend across a set (v17). Consistency (v5)
// gives one score variation number for the whole set and the
// fatigue trend compares average score early against late, but
// neither says whether form quality gets erratic late: a set can
// hold nearly the same average while the last reps swing between
// clean and sloppy, which is exactly where a CFA style test
// starts losing reps. This compares the coefficient of variation
// of rep score in the first half with the second half, reports
// the average score behind each half, and names the lowest
// scoring rep. A second half variation at least 10 percentage
// points higher reads as more variable, at least 10 points lower
// as steadier. Needs at least 6 scored reps so each half has 3,
// middle rep of an odd set sits out both halves. The cutoffs are
// a plain heuristic on the 2D video score, not a CFA judge and
// not medical advice.
function scoreVariabilityTrend(reps) {
  reps = reps || [];
  var rows = reps.filter(function (r) {
    return typeof r.score === "number" && r.score > 0; });
  if (rows.length < 6)
    return { reps: rows.length, firstHalfAvgScore: null,
      secondHalfAvgScore: null, firstHalfCvPct: null,
      secondHalfCvPct: null, cvChangePp: null,
      lowestRep: null, lowestScore: null,
      verdict: "too-few-reps",
      label: "Too few scored reps to judge score variability " +
        "trend, need at least 6 reps" };
  function stats(list) {
    var mean = list.reduce(function (a, r) {
      return a + r.score; }, 0) / list.length;
    var sd = Math.sqrt(list.reduce(function (a, r) {
      return a + (r.score - mean) * (r.score - mean);
    }, 0) / list.length);
    return { mean: Math.round(mean * 10) / 10,
             cvPct: Math.round(sd / mean * 1000) / 10 };
  }
  var half = Math.floor(rows.length / 2);
  var first = stats(rows.slice(0, half));
  var second = stats(rows.slice(rows.length - half));
  var changePp = Math.round((second.cvPct - first.cvPct) * 10) / 10;
  var lowest = rows[0];
  rows.forEach(function (r) {
    if (r.score < lowest.score) lowest = r; });
  var lowestRep = typeof lowest.n === "number"
    ? lowest.n : reps.indexOf(lowest) + 1;
  var verdict = changePp >= 10 ? "more-variable"
    : changePp <= -10 ? "steadier" : "holding";
  var detail = "second half scores vary " + second.cvPct +
    " percent around their average against " + first.cvPct +
    " percent in the first half (" +
    (changePp >= 0 ? "up " + changePp : "down " + Math.abs(changePp)) +
    " percentage points), average score " + first.mean +
    " in the first half and " + second.mean +
    " in the second, rep " + lowestRep +
    " lowest at " + lowest.score;
  var label = verdict === "more-variable"
    ? "Form quality getting more variable as the set goes on, " +
      detail + ", clean and sloppy reps mixed together usually " +
      "means the set is past repeatable, rest or end it"
    : verdict === "steadier"
      ? "Form quality getting steadier as the set goes on, " +
        detail + ", you settled into clean reps"
      : "Form quality variability holding through the set, " + detail;
  return { reps: rows.length, firstHalfAvgScore: first.mean,
    secondHalfAvgScore: second.mean, firstHalfCvPct: first.cvPct,
    secondHalfCvPct: second.cvPct, cvChangePp: changePp,
    lowestRep: lowestRep, lowestScore: lowest.score,
    verdict: verdict, label: label };
}

// Depth variability trend across a set (v18). Depth trend (v7)
// compares average depth early against late and range consistency
// (v11) gives one range variation number for the whole set, but
// neither says whether depth gets erratic late: a set can hold
// nearly the same average depth angle while the last reps swing
// between deep and shallow, and shallow reps are the ones a CFA
// style test does not count. This compares the coefficient of
// variation of depth angle (smaller is deeper) in the first half
// with the second half, reports the average depth angle behind
// each half, and names the shallowest rep. A second half
// variation at least 10 percentage points higher reads as more
// variable, at least 10 points lower as steadier. Needs at least
// 6 reps with depth data so each half has 3, middle rep of an
// odd set sits out both halves. The cutoffs are a plain heuristic
// on the 2D video angles, not a CFA judge and not medical advice.
function depthVariabilityTrend(reps) {
  reps = reps || [];
  var rows = reps.filter(function (r) {
    return typeof r.depthAngle === "number" && r.depthAngle > 0; });
  if (rows.length < 6)
    return { reps: rows.length, firstHalfAvgDepthAngle: null,
      secondHalfAvgDepthAngle: null, firstHalfCvPct: null,
      secondHalfCvPct: null, cvChangePp: null,
      shallowestRep: null, shallowestDepthAngle: null,
      verdict: "too-few-reps",
      label: "Too few reps with depth data to judge depth " +
        "variability trend, need at least 6 reps" };
  function stats(list) {
    var mean = list.reduce(function (a, r) {
      return a + r.depthAngle; }, 0) / list.length;
    var sd = Math.sqrt(list.reduce(function (a, r) {
      return a + (r.depthAngle - mean) * (r.depthAngle - mean);
    }, 0) / list.length);
    return { mean: Math.round(mean * 10) / 10,
             cvPct: Math.round(sd / mean * 1000) / 10 };
  }
  var half = Math.floor(rows.length / 2);
  var first = stats(rows.slice(0, half));
  var second = stats(rows.slice(rows.length - half));
  var changePp = Math.round((second.cvPct - first.cvPct) * 10) / 10;
  var shallowest = rows[0];
  rows.forEach(function (r) {
    if (r.depthAngle > shallowest.depthAngle) shallowest = r; });
  var shallowestRep = typeof shallowest.n === "number"
    ? shallowest.n : reps.indexOf(shallowest) + 1;
  var verdict = changePp >= 10 ? "more-variable"
    : changePp <= -10 ? "steadier" : "holding";
  var detail = "second half depth angles vary " + second.cvPct +
    " percent around their average against " + first.cvPct +
    " percent in the first half (" +
    (changePp >= 0 ? "up " + changePp : "down " + Math.abs(changePp)) +
    " percentage points), average depth angle " + first.mean +
    " degrees in the first half and " + second.mean +
    " in the second, rep " + shallowestRep +
    " shallowest at " + shallowest.depthAngle + " degrees";
  var label = verdict === "more-variable"
    ? "Depth getting more variable as the set goes on, " +
      detail + ", deep and shallow reps mixed together usually " +
      "means the set is past repeatable, rest or end it"
    : verdict === "steadier"
      ? "Depth getting steadier as the set goes on, " +
        detail + ", you settled into the same depth every rep"
      : "Depth variability holding through the set, " + detail;
  return { reps: rows.length,
    firstHalfAvgDepthAngle: first.mean,
    secondHalfAvgDepthAngle: second.mean,
    firstHalfCvPct: first.cvPct,
    secondHalfCvPct: second.cvPct, cvChangePp: changePp,
    shallowestRep: shallowestRep,
    shallowestDepthAngle: shallowest.depthAngle,
    verdict: verdict, label: label };
}

// Set summary with fatigue trend. Compares the first half of the set
// with the second half, so a late set form drop is visible instead of
// being hidden inside one average. Needs at least 4 reps for a trend.
function summarizeSet(reps, partials, exercise) {
  reps = reps || [];
  if (!reps.length) return { reps: 0, partials: partials || 0, avgScore: null,
    bestScore: null, avgDepthAngle: null, avgTempoSec: null, fatigue: null,
    consistency: { tempoCvPct: null, scoreCvPct: null,
      label: "Too few reps to judge consistency" },
    asymmetry: { leftReps: 0, rightReps: 0, dominantSide: null,
      label: "No clear left or right bias recorded" },
    depthTrend: depthTrend([]), tempoTrend: tempoTrend([]),
    cleanStreak: cleanStreak([]), faultProfile: faultProfile([], exercise),
    rangeConsistency: rangeConsistency([]),
    symmetryTrend: symmetryTrend([]),
    postureTrend: postureTrend([], exercise),
    descentTrend: descentTrend([]),
    durationVariabilityTrend: durationVariabilityTrend([]),
    phaseBalanceTrend: phaseBalanceTrend([]),
    scoreVariabilityTrend: scoreVariabilityTrend([]),
    depthVariabilityTrend: depthVariabilityTrend([]),
    nextSet: recommendNextSet({ reps: 0 }) };
  function avg(rows, key) {
    var vals = rows.map(function (r) { return r[key]; })
      .filter(function (v) { return typeof v === "number"; });
    return vals.length ? Math.round(vals.reduce(function (a, b) { return a + b; }, 0) / vals.length * 10) / 10 : null;
  }
  var fatigue = null;
  if (reps.length >= 4) {
    var half = Math.floor(reps.length / 2);
    var first = reps.slice(0, half), last = reps.slice(reps.length - half);
    var scoreDrop = Math.round((avg(first, "score") - avg(last, "score")) * 10) / 10;
    var depthDrift = Math.round((avg(last, "depthAngle") - avg(first, "depthAngle")) * 10) / 10;
    fatigue = { scoreDrop: scoreDrop, depthDriftDeg: depthDrift,
      label: scoreDrop >= 10 || depthDrift >= 12 ? "Form fading late in the set, rest or stop the set"
        : scoreDrop <= -5 ? "Form improving as the set goes on"
        : "Form holding steady through the set" };
  }
  // Consistent one sided reps point at a habit, not one bad rep. Only
  // reps with a clear side count, and a dominant side needs at least 3
  // sided reps and a 2 to 1 split before it is called out.
  var leftReps = reps.filter(function (r) { return r.symmetrySide === "left"; }).length;
  var rightReps = reps.filter(function (r) { return r.symmetrySide === "right"; }).length;
  var sided = leftReps + rightReps;
  var asymmetry = { leftReps: leftReps, rightReps: rightReps,
    dominantSide: sided >= 3 && leftReps >= 2 * Math.max(rightReps, 1) ? "left"
      : sided >= 3 && rightReps >= 2 * Math.max(leftReps, 1) ? "right" : null };
  asymmetry.label = asymmetry.dominantSide
    ? "Your " + asymmetry.dominantSide + " side bends more on most reps, " +
      "check that side is not taking over"
    : sided ? "No consistent one sided pattern in this set"
    : "No clear left or right bias recorded";
  // Consistency: how repeatable the reps are. Coefficient of
  // variation of tempo and score, so a set where every rep takes the
  // same time and scores the same reads steadier than one good rep
  // carrying nine sloppy ones, even at the same average.
  function cv(key) {
    var vals = reps.map(function (r) { return r[key]; })
      .filter(function (v) { return typeof v === "number" && v > 0; });
    if (vals.length < 3) return null;
    var mean = vals.reduce(function (a, b) { return a + b; }, 0) / vals.length;
    var sd = Math.sqrt(vals.reduce(function (a, b) {
      return a + (b - mean) * (b - mean); }, 0) / vals.length);
    return Math.round(sd / mean * 1000) / 10;
  }
  var tempoCv = cv("tempoSec"), scoreCv = cv("score");
  var consistency = { tempoCvPct: tempoCv, scoreCvPct: scoreCv,
    label: tempoCv === null ? "Too few reps to judge consistency"
      : tempoCv <= 10 ? "Very repeatable tempo, every rep looks the same"
      : tempoCv <= 20 ? "Fairly repeatable tempo"
      : "Tempo varies a lot rep to rep, slow down and own each rep" };
  var summary = { reps: reps.length, partials: partials || 0, asymmetry: asymmetry,
    consistency: consistency,
    partialRatePct: Math.round((partials || 0) / (reps.length + (partials || 0)) * 100),
    avgScore: avg(reps, "score"),
    bestScore: Math.max.apply(null, reps.map(function (r) { return r.score; })),
    avgDepthAngle: avg(reps, "depthAngle"), avgTempoSec: avg(reps, "tempoSec"),
    avgDescentSec: avg(reps, "descentSec"), avgAscentSec: avg(reps, "ascentSec"),
    depthTrend: depthTrend(reps), tempoTrend: tempoTrend(reps),
    cleanStreak: cleanStreak(reps), faultProfile: faultProfile(reps, exercise),
    rangeConsistency: rangeConsistency(reps),
    symmetryTrend: symmetryTrend(reps),
    postureTrend: postureTrend(reps, exercise),
    descentTrend: descentTrend(reps),
    durationVariabilityTrend: durationVariabilityTrend(reps),
    phaseBalanceTrend: phaseBalanceTrend(reps),
    scoreVariabilityTrend: scoreVariabilityTrend(reps),
    depthVariabilityTrend: depthVariabilityTrend(reps),
    fatigue: fatigue };
  summary.nextSet = recommendNextSet(summary);
  return summary;
}


// Next set recommendation from the set summary. A plain heuristic,
// not coaching or medical advice: clean, repeatable sets earn a
// small rep increase, messy or partial heavy sets back off, and a
// set that faded late or leaned on one side holds steady first.
// Suggested change is in reps against this set count, so the caller
// can show a target without inventing a program.
function recommendNextSet(summary) {
  summary = summary || {};
  var reps = summary.reps || 0;
  if (!reps)
    return { action: "start", suggestedRepChange: 0, targetReps: null,
      label: "No reps yet, build a clean baseline set first" };
  var avg = summary.avgScore, partialRate = summary.partialRatePct || 0;
  var fading = summary.fatigue && summary.fatigue.scoreDrop >= 10;
  var dominant = summary.asymmetry && summary.asymmetry.dominantSide;
  var tempoCv = summary.consistency ? summary.consistency.tempoCvPct : null;
  function out(action, change, label) {
    return { action: action, suggestedRepChange: change,
      targetReps: Math.max(1, reps + change), label: label };
  }
  if (partialRate >= 30 || (typeof avg === "number" && avg < 65))
    return out("back-off", -2,
      "Back off next set, fewer reps or an easier variation until " +
      "full depth reps are clean");
  if (fading)
    return out("hold", 0,
      "Hold the same reps next set and rest longer, form faded " +
      "late in this set");
  if (dominant)
    return out("hold", 0,
      "Hold the same reps next set and even out both sides, your " +
      dominant + " side is taking over");
  if (reps >= 5 && typeof avg === "number" && avg >= 85 &&
      partialRate <= 10 && (tempoCv === null || tempoCv <= 20))
    return out("progress", avg >= 90 && partialRate === 0 ? 2 : 1,
      "Clean and repeatable set, add a rep or two next set");
  if (typeof avg === "number" && avg >= 75)
    return out("repeat", 0,
      "Repeat the same reps next set and clean up the weakest reps");
  return out("repeat", 0,
    "Repeat the same reps next set, quality before more reps");
}

// Synthetic side-view skeleton for demo mode and tests.
// phase 0 = top, 1 = bottom. Returns 33 landmarks.
function syntheticPose(exercise, phase) {
  var lm = [];
  for (var i = 0; i < 33; i++) lm.push({ x: 0.5, y: 0.5, z: 0, visibility: 1 });
  function set(i, x, y) { lm[i] = { x: x, y: y, z: 0, visibility: 1 }; }
  if (exercise === "pushup") {
    // Plank: wrists fixed on floor, body lowers as elbows bend.
    var drop = phase * 0.16;
    var shoulder = { x: 0.34, y: 0.42 + drop };
    var hip = { x: 0.58, y: 0.46 + drop * 0.97 };
    var ankle = { x: 0.84, y: 0.52 + drop * 0.62 };
    var wrist = { x: 0.32, y: 0.78 };
    // Elbow swings back as it bends.
    var elbow = { x: 0.34 + phase * 0.13, y: (shoulder.y + wrist.y) / 2 + phase * 0.02 };
    set(L.nose, 0.27, shoulder.y - 0.03);
    set(L.lShoulder, shoulder.x, shoulder.y); set(L.rShoulder, shoulder.x + 0.012, shoulder.y + 0.008);
    set(L.lElbow, elbow.x, elbow.y); set(L.rElbow, elbow.x + 0.012, elbow.y + 0.008);
    set(L.lWrist, wrist.x, wrist.y); set(L.rWrist, wrist.x + 0.012, wrist.y);
    set(L.lHip, hip.x, hip.y); set(L.rHip, hip.x + 0.012, hip.y + 0.008);
    set(L.lKnee, (hip.x + ankle.x) / 2, (hip.y + ankle.y) / 2);
    set(L.rKnee, (hip.x + ankle.x) / 2 + 0.012, (hip.y + ankle.y) / 2 + 0.008);
    set(L.lAnkle, ankle.x, ankle.y); set(L.rAnkle, ankle.x + 0.012, ankle.y);
  } else {
    // Squat side view: hips drop and go back, knees bend, torso leans a little.
    var hipY = 0.48 + phase * 0.20, hipX = 0.50 - phase * 0.10;
    var kneeX = 0.52 + phase * 0.07, kneeY = 0.68 + phase * 0.02;
    var ankleX = 0.50, ankleY = 0.90;
    var shoulderX = hipX + 0.02 + phase * 0.10, shoulderY = hipY - 0.26 + phase * 0.05;
    set(L.nose, shoulderX + 0.04, shoulderY - 0.07);
    set(L.lShoulder, shoulderX, shoulderY); set(L.rShoulder, shoulderX + 0.012, shoulderY + 0.006);
    set(L.lElbow, shoulderX + 0.10, shoulderY + 0.10); set(L.rElbow, shoulderX + 0.112, shoulderY + 0.106);
    set(L.lWrist, shoulderX + 0.19, shoulderY + 0.06); set(L.rWrist, shoulderX + 0.202, shoulderY + 0.066);
    set(L.lHip, hipX, hipY); set(L.rHip, hipX + 0.012, hipY + 0.006);
    set(L.lKnee, kneeX, kneeY); set(L.rKnee, kneeX + 0.012, kneeY + 0.006);
    set(L.lAnkle, ankleX, ankleY); set(L.rAnkle, ankleX + 0.012, ankleY);
  }
  return lm;
}

// Skeleton segments drawn over video or the demo canvas (landmark index pairs).
var CONNECTIONS = [[11,12],[11,13],[13,15],[12,14],[14,16],[11,23],[12,24],
                   [23,24],[23,25],[25,27],[24,26],[26,28]];

// How far into a rep the primary joint is: 0 at the top, 1 at full depth.
function depthProgress(m, exercise) {
  if (!m) return 0;
  var t = THRESH[exercise];
  return clamp((t.up - m.primary) / (t.up - t.down), 0, 1);
}

// Light exponential smoothing for live pose jitter. Raw landmarks flicker a
// few degrees frame to frame, which can trip the rep thresholds early.
// Smoothing only the scored angles keeps the state machine honest without
// hiding real movement. Call reset() when switching exercise or source.
function createSmoother(alpha) {
  var a = clamp(alpha === undefined ? 0.55 : alpha, 0.05, 1);
  var prev = null;
  var keys = ["primary", "elbow", "knee", "hipAngle", "backDeviation",
              "torsoLean", "symmetry", "symmetrySigned"];
  function smooth(m) {
    if (!m) return null;
    var out = {};
    for (var k in m) out[k] = m[k];
    if (prev) {
      keys.forEach(function (key) {
        if (typeof m[key] === "number" && typeof prev[key] === "number")
          out[key] = prev[key] + a * (m[key] - prev[key]);
      });
    }
    prev = {};
    for (var k2 in out) prev[k2] = out[k2];
    return out;
  }
  smooth.reset = function () { prev = null; };
  return smooth;
}

// Turn a getUserMedia or pose-model failure into a plain, actionable message.
// Returns {code, message}. The UI adds the demo fallback note.
function cameraErrorMessage(err) {
  var name = (err && err.name) || "";
  var detail = (err && err.message) || "";
  switch (name) {
    case "NotAllowedError":
    case "PermissionDeniedError":
      return { code: "permission-denied",
        message: "Camera permission was blocked. Allow camera access in your browser site settings, then press Start webcam again." };
    case "NotFoundError":
    case "DevicesNotFoundError":
      return { code: "no-camera",
        message: "No camera was found on this device. Plug one in or pick a different device, then try again." };
    case "NotReadableError":
    case "TrackStartError":
      return { code: "camera-busy",
        message: "The camera could not be read. It may be in use by another app or tab. Close that app, then try again." };
    case "OverconstrainedError":
    case "ConstraintNotSatisfiedError":
      return { code: "unsupported-settings",
        message: "The camera does not support the requested video settings. Try again, or use a different camera." };
    case "AbortError":
      return { code: "aborted",
        message: "Camera start was interrupted. Press Start webcam to try again." };
    case "SecurityError":
    case "InsecureContextError":
      return { code: "insecure-context",
        message: "Webcam access needs a secure page (HTTPS or localhost). Open this page over HTTPS, then try again." };
    case "PoseLoadError":
      return { code: "pose-load-failed",
        message: "The MediaPipe Pose model did not load from its CDN. Check your internet connection, then press Start webcam again." };
    case "PoseRunError":
      return { code: "pose-run-failed",
        message: "The pose model stopped while analyzing video. Press Start webcam to restart it." };
    default:
      return { code: "unknown",
        message: "The camera could not start" + (detail ? " (" + detail + ")" : "") + ". Check the camera and browser permissions, then try again." };
  }
}

var api = { angle: angle, analyzePose: analyzePose, RepCounter: RepCounter,
            scoreRep: scoreRep, feedback: feedback, summarizeSet: summarizeSet,
            recommendNextSet: recommendNextSet, depthTrend: depthTrend,
            tempoTrend: tempoTrend, cleanStreak: cleanStreak,
            faultProfile: faultProfile, rangeConsistency: rangeConsistency,
            symmetryTrend: symmetryTrend, postureTrend: postureTrend,
            descentTrend: descentTrend,
            durationVariabilityTrend: durationVariabilityTrend,
            phaseBalanceTrend: phaseBalanceTrend,
            scoreVariabilityTrend: scoreVariabilityTrend,
            depthVariabilityTrend: depthVariabilityTrend,
            syntheticPose: syntheticPose,
            depthProgress: depthProgress, createSmoother: createSmoother,
            cameraErrorMessage: cameraErrorMessage,
            THRESH: THRESH, LANDMARKS: L, CONNECTIONS: CONNECTIONS, version: 18 };
if (typeof module !== "undefined" && module.exports) module.exports = api;
global.FormAnalyzer = api;
})(typeof window !== "undefined" ? window : globalThis);
