// Tests for Athlete OS core logic. Run: node test_core.js
"use strict";
const core = require("./static/core.js");
let failures = 0;
function check(name, cond, extra) {
  console.log((cond ? "PASS" : "FAIL") + " " + name + (extra !== undefined ? " (" + extra + ")" : ""));
  if (!cond) failures++;
}

// Readiness: great day scores high, rough day scores low, parts explain it.
const great = core.readiness(
  { sleepHours: 8.6, sleepQuality: 9, hrv: 78, rhr: 50, soreness: 2 },
  { hrv: 65, rhr: 54 }, { acute: 90, chronic: 95 });
check("great day readiness >= 85", great.score >= 85, great.score);
check("readiness parts weights sum to 100",
  great.parts.reduce((s, p) => s + p.weight, 0) === 100);
check("readiness parts all scored 0-100",
  great.parts.every(p => p.score >= 0 && p.score <= 100));
const rough = core.readiness(
  { sleepHours: 5.8, sleepQuality: 4, hrv: 42, rhr: 63, soreness: 9 },
  { hrv: 65, rhr: 54 }, { acute: 160, chronic: 90 });
check("rough day readiness < 55", rough.score < 55, rough.score);
check("more sleep raises readiness",
  core.readiness({ sleepHours: 8.5, sleepQuality: 8, hrv: 65, rhr: 54, soreness: 3 }, { hrv: 65, rhr: 54 }, {}).score >
  core.readiness({ sleepHours: 6.0, sleepQuality: 8, hrv: 65, rhr: 54, soreness: 3 }, { hrv: 65, rhr: 54 }, {}).score);

// Training load: 7 sessions of 60 min at RPE 7 in the last week.
const workouts = [];
for (let i = 0; i < 7; i++) {
  const d = new Date(Date.UTC(2026, 11, 19 - i));
  workouts.push({ date: d.toISOString().slice(0, 10), type: "Soccer", minutes: 60, rpe: 7 });
}
const load = core.trainingLoad(workouts, "2026-12-19");
check("week load = 2940", load.weekLoad === 2940, load.weekLoad);
check("week minutes = 420", load.weekMinutes === 420, load.weekMinutes);

// Macros for 160 to 175 lean bulk.
const m = core.macroTargets(160, 175);
check("protein about 158 g", m.protein === 158, m.protein);
check("calories in surplus range", m.calories > 3200 && m.calories < 3600, m.calories);
check("macro calories roughly add up",
  Math.abs(m.protein * 4 + m.carbs * 4 + m.fat * 9 - m.calories) < 12);

// CFA progress, including lower-is-better events.
const cfa = core.cfaProgress({ throw: 69, pullups: 9, shuttle: 8.7, crunches: 95, pushups: 75, mile: 686 });
check("CFA at target = 100%", cfa.find(e => e.key === "throw").pct === 100);
check("CFA half pull-ups = 50%", cfa.find(e => e.key === "pullups").pct === 50);
check("CFA mile double target time = 50%", cfa.find(e => e.key === "mile").pct === 50);

// CSV export then import round trip.
const entries = [
  { date: "2026-12-18", sleepHours: 8.2, sleepQuality: 8, hrv: 70, rhr: 53, soreness: 3, weight: 161.2, calories: 3350, protein: 160, carbs: 430, fat: 64, waterOz: 120 },
  { date: "2026-12-19", sleepHours: 7.6, sleepQuality: 7, hrv: 64, rhr: 55, soreness: 4, weight: 161.5, calories: 3200, protein: 150, carbs: 410, fat: 60, waterOz: 110 }
];
const round = core.parseCsv(core.toCsv(entries));
check("CSV round trip keeps 2 rows", round.length === 2, round.length);
check("CSV round trip keeps HRV", round[0].hrv === 70 && round[1].hrv === 64);
check("CSV round trip keeps weight", round[1].weight === 161.5);

// Apple Health style headers.
const apple = core.parseCsv(
  "Date,Sleep,Heart Rate Variability,Resting Heart Rate,Weight,Calories,Protein\n" +
  "12/18/2026,8.4,72,52,161,3400,165\n12/19/2026,7.9,66,54,161.4,3250,155\n");
check("Apple style CSV imports 2 rows", apple.length === 2, apple.length);
check("Apple style date normalized", apple[0].date === "2026-12-18", apple[0].date);
check("Apple style HRV mapped", apple[0].hrv === 72);
check("Apple style sleep mapped", apple[1].sleepHours === 7.9);
check("garbage CSV imports nothing", core.parseCsv("hello\nworld").length === 0);

// Demo data is synthetic, complete, and deterministic.
const demo = core.demoData("2026-12-19");
check("demo has 28 days", demo.entries.length === 28);
check("demo has workouts", demo.workouts.length > 15, demo.workouts.length);
check("demo weight trends up toward 175",
  demo.entries[27].weight > demo.entries[0].weight && demo.entries[27].weight < 165);
check("demo deterministic", JSON.stringify(core.demoData("2026-12-19")) === JSON.stringify(demo));

console.log(failures ? failures + " FAILURES" : "ALL TESTS PASS");
process.exit(failures ? 1 : 0);
