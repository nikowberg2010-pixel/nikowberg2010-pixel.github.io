// Athlete OS core logic. Original code, shared by the app, portfolio demo, and tests.
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.AthleteCore = factory();
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";
  function clamp(v, lo, hi) { return Math.max(lo, Math.min(hi, v)); }
  function num(v, fallback) { var n = parseFloat(v); return isFinite(n) ? n : (fallback || 0); }
  function round1(v) { return Math.round(v * 10) / 10; }

  // Explainable readiness. Each component scores 0 to 100, weights sum to 100.
  // entry: sleepHours, sleepQuality (1-10), hrv (ms), rhr (bpm), soreness (1-10, 10 worst)
  // baseline: {hrv, rhr} personal averages. load: {acute, chronic} training load units.
  function readiness(entry, baseline, load) {
    baseline = baseline || {}; load = load || {};
    var baseHrv = baseline.hrv || entry.hrv || 60;
    var baseRhr = baseline.rhr || entry.rhr || 55;
    var sleepScore = clamp((num(entry.sleepHours) / 8.5) * 100, 0, 100);
    if (num(entry.sleepHours) > 9.5) sleepScore = clamp(100 - (num(entry.sleepHours) - 9.5) * 8, 70, 100);
    var qualityScore = clamp(num(entry.sleepQuality, 7) * 10, 0, 100);
    var hrvRatio = baseHrv ? num(entry.hrv) / baseHrv : 1;
    var hrvScore = clamp(50 + (hrvRatio - 1) * 250, 0, 100);
    var rhrDiff = num(entry.rhr) - baseRhr;
    var rhrScore = clamp(100 - Math.max(0, rhrDiff) * 7 + Math.min(0, rhrDiff) * 2, 0, 100);
    var soreScore = clamp(110 - num(entry.soreness, 3) * 11, 0, 100);
    var loadRatio = load.chronic ? num(load.acute) / load.chronic : 1;
    var loadScore = loadRatio <= 1.1 ? clamp(100 - Math.abs(1 - loadRatio) * 40, 0, 100)
      : clamp(100 - (loadRatio - 1.1) * 120, 0, 100);
    var parts = [
      { key: "sleep", label: "Sleep duration", weight: 30, score: round1(sleepScore), detail: num(entry.sleepHours) + " h vs 8.5 h target" },
      { key: "quality", label: "Sleep quality", weight: 10, score: round1(qualityScore), detail: num(entry.sleepQuality, 7) + " / 10" },
      { key: "hrv", label: "HRV vs baseline", weight: 25, score: round1(hrvScore), detail: num(entry.hrv) + " ms vs " + round1(baseHrv) + " ms baseline" },
      { key: "rhr", label: "Resting heart rate", weight: 15, score: round1(rhrScore), detail: num(entry.rhr) + " bpm vs " + round1(baseRhr) + " bpm baseline" },
      { key: "soreness", label: "Soreness", weight: 10, score: round1(soreScore), detail: num(entry.soreness, 3) + " / 10" },
      { key: "load", label: "Training load balance", weight: 10, score: round1(loadScore), detail: "acute to chronic ratio " + round1(loadRatio * 100) / 100 }
    ];
    var total = parts.reduce(function (s, p) { return s + p.score * p.weight / 100; }, 0);
    var label = total >= 85 ? "Prime. Full send day." : total >= 70 ? "Ready. Train as planned."
      : total >= 55 ? "Caution. Cut volume, keep quality." : "Recover. Sleep, fuel, mobility.";
    return { score: Math.round(total), label: label, parts: parts };
  }

  function baselineOf(entries) {
    var recent = entries.slice(-14).filter(function (e) { return e.hrv || e.rhr; });
    if (!recent.length) return { hrv: 60, rhr: 55 };
    function avg(k) { var v = recent.filter(function (e) { return e[k]; }); return v.length ? v.reduce(function (s, e) { return s + num(e[k]); }, 0) / v.length : 0; }
    return { hrv: round1(avg("hrv")) || 60, rhr: round1(avg("rhr")) || 55 };
  }

  // Session load = minutes x RPE (1-10). Acute = last 7 days daily average,
  // chronic = last 28 days daily average.
  function trainingLoad(workouts, todayStr) {
    var today = todayStr ? new Date(todayStr + "T12:00:00") : new Date();
    function sum(days) {
      return workouts.reduce(function (s, w) {
        var d = new Date(w.date + "T12:00:00");
        var age = (today - d) / 86400000;
        return age >= 0 && age < days ? s + num(w.minutes) * num(w.rpe, 5) : s;
      }, 0);
    }
    var week = sum(7), month = sum(28);
    return { acute: round1(week / 7), chronic: round1(month / 28) || round1(week / 7), weekLoad: week, weekMinutes: workouts.reduce(function (s, w) {
      var age = (today - new Date(w.date + "T12:00:00")) / 86400000;
      return age >= 0 && age < 7 ? s + num(w.minutes) : s;
    }, 0) };
  }

  // Lean bulk targets for 160 to 175 lb. Protein 0.9 g per lb of target weight.
  function macroTargets(weightLb, goalLb) {
    var w = num(weightLb, 160), g = num(goalLb, 175);
    var calories = Math.round(w * 19 + 300); // maintenance estimate plus modest surplus
    var protein = Math.round(g * 0.9);
    var fat = Math.round(w * 0.4);
    var carbs = Math.max(0, Math.round((calories - protein * 4 - fat * 9) / 4));
    return { calories: calories, protein: protein, carbs: carbs, fat: fat, waterOz: Math.round(w * 0.75) };
  }

  var CFA_EVENTS = [
    { key: "throw", label: "Basketball throw", unit: "ft", target: 69, lowerBetter: false },
    { key: "pullups", label: "Pull-ups", unit: "reps", target: 18, lowerBetter: false },
    { key: "shuttle", label: "Shuttle run", unit: "sec", target: 8.7, lowerBetter: true },
    { key: "crunches", label: "Crunches 2 min", unit: "reps", target: 95, lowerBetter: false },
    { key: "pushups", label: "Push-ups 2 min", unit: "reps", target: 75, lowerBetter: false },
    { key: "mile", label: "One mile run", unit: "sec", target: 343, lowerBetter: true }
  ];
  function cfaProgress(values) {
    return CFA_EVENTS.map(function (ev) {
      var v = num(values[ev.key]);
      var pct = !v ? 0 : ev.lowerBetter ? clamp(ev.target / v * 100, 0, 100) : clamp(v / ev.target * 100, 0, 100);
      return { key: ev.key, label: ev.label, unit: ev.unit, target: ev.target, value: v, pct: Math.round(pct) };
    });
  }

  // CSV handling. Import accepts Athlete OS export headers plus Apple Health
  // style aliases (Date, Sleep, HRV, Resting Heart Rate, Weight, Calories...).
  var ALIASES = {
    date: ["date", "day", "startdate", "start date"],
    sleepHours: ["sleephours", "sleep hours", "sleep", "sleep duration", "asleep"],
    sleepQuality: ["sleepquality", "sleep quality"],
    hrv: ["hrv", "heart rate variability", "hrv ms", "sdnn"],
    rhr: ["rhr", "resting heart rate", "resting hr"],
    soreness: ["soreness"],
    weight: ["weight", "weight lb", "body mass", "bodymass"],
    calories: ["calories", "kcal", "energy"],
    protein: ["protein", "protein g"],
    carbs: ["carbs", "carbohydrates"],
    fat: ["fat", "total fat"],
    waterOz: ["wateroz", "water oz", "water"]
  };
  function splitCsvLine(line) {
    var out = [], cur = "", q = false;
    for (var i = 0; i < line.length; i++) {
      var c = line[i];
      if (q) { if (c === '"') { if (line[i + 1] === '"') { cur += '"'; i++; } else q = false; } else cur += c; }
      else if (c === '"') q = true;
      else if (c === ",") { out.push(cur.trim()); cur = ""; }
      else cur += c;
    }
    out.push(cur.trim()); return out;
  }
  function parseCsv(text) {
    var lines = String(text || "").split(/\r?\n/).filter(function (l) { return l.trim(); });
    if (lines.length < 2) return [];
    var headers = splitCsvLine(lines[0]).map(function (h) { return h.toLowerCase().replace(/[^a-z0-9 ]/g, "").trim(); });
    var colFor = {};
    Object.keys(ALIASES).forEach(function (field) {
      headers.forEach(function (h, idx) { if (ALIASES[field].indexOf(h) >= 0 && colFor[field] === undefined) colFor[field] = idx; });
    });
    if (colFor.date === undefined) return [];
    var entries = [];
    for (var i = 1; i < lines.length; i++) {
      var cells = splitCsvLine(lines[i]);
      var rawDate = cells[colFor.date] || "";
      var m = rawDate.match(/(\d{4})-(\d{2})-(\d{2})/) || rawDate.match(/(\d{1,2})\/(\d{1,2})\/(\d{4})/);
      if (!m) continue;
      var date = m[0].indexOf("-") >= 0 ? m[0] : m[3] + "-" + ("0" + m[1]).slice(-2) + "-" + ("0" + m[2]).slice(-2);
      var e = { date: date };
      Object.keys(ALIASES).forEach(function (f) {
        if (f !== "date" && colFor[f] !== undefined && cells[colFor[f]] !== "") e[f] = num(cells[colFor[f]]);
      });
      entries.push(e);
    }
    return entries;
  }
  var EXPORT_FIELDS = ["date", "sleepHours", "sleepQuality", "hrv", "rhr", "soreness", "weight", "calories", "protein", "carbs", "fat", "waterOz"];
  function toCsv(entries) {
    var rows = [EXPORT_FIELDS.join(",")];
    entries.forEach(function (e) {
      rows.push(EXPORT_FIELDS.map(function (f) { return e[f] === undefined ? "" : e[f]; }).join(","));
    });
    return rows.join("\n") + "\n";
  }

  // Deterministic synthetic demo data. Clearly labeled in the UI, never real data.
  function demoData(todayStr) {
    var today = todayStr ? new Date(todayStr + "T12:00:00") : new Date();
    var seed = 42;
    function rnd() { seed = (seed * 1103515245 + 12345) % 2147483648; return seed / 2147483648; }
    function iso(d) { return d.toISOString().slice(0, 10); }
    var entries = [], workouts = [];
    var types = [["Soccer training RB/CB", 90, 7], ["Varsity swim practice", 75, 8], ["Lift upper body", 60, 7],
      ["CFA circuit", 40, 8], ["Soccer match", 95, 9], ["Swim technique and starts", 60, 6], ["Recovery mobility", 25, 3]];
    for (var i = 27; i >= 0; i--) {
      var d = new Date(today.getTime() - i * 86400000);
      var weekend = d.getDay() === 0 || d.getDay() === 6;
      entries.push({
        date: iso(d),
        sleepHours: round1((weekend ? 8.6 : 7.9) + rnd() * 0.9 - 0.3),
        sleepQuality: Math.round(6 + rnd() * 4),
        hrv: Math.round(58 + rnd() * 22),
        rhr: Math.round(52 + rnd() * 6),
        soreness: Math.round(2 + rnd() * 5),
        weight: round1(160 + (27 - i) * 0.06 + rnd() * 0.6),
        calories: Math.round(3100 + rnd() * 500), protein: Math.round(140 + rnd() * 40),
        carbs: Math.round(380 + rnd() * 90), fat: Math.round(58 + rnd() * 18),
        waterOz: Math.round(95 + rnd() * 40)
      });
      if (i % 7 !== 6) {
        var t = types[(27 - i) % types.length];
        workouts.push({ date: iso(d), type: t[0], minutes: t[1], rpe: t[2] });
      }
    }
    return { entries: entries, workouts: workouts, cfa: { throw: 62, pullups: 13, shuttle: 9.4, crunches: 82, pushups: 61, mile: 392 } };
  }

  return { clamp: clamp, readiness: readiness, baselineOf: baselineOf, trainingLoad: trainingLoad,
    macroTargets: macroTargets, CFA_EVENTS: CFA_EVENTS, cfaProgress: cfaProgress,
    parseCsv: parseCsv, toCsv: toCsv, demoData: demoData };
});
