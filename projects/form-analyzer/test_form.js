// Tests for form analyzer core: angle math, rep counting, scoring.
"use strict";
const F = require("./static/form.js");
let failures = 0;
function check(name, cond, extra) {
  console.log((cond ? "PASS" : "FAIL") + " " + name + (extra ? " " + extra : ""));
  if (!cond) failures++;
}
// Angle math: right angle, straight line, 45 degrees.
check("right angle", Math.abs(F.angle({x:0,y:1},{x:0,y:0},{x:1,y:0}) - 90) < 0.01);
check("straight", Math.abs(F.angle({x:0,y:0},{x:1,y:0},{x:2,y:0}) - 180) < 0.01);
check("45 deg", Math.abs(F.angle({x:0,y:1},{x:0,y:0},{x:1,y:1}) - 45) < 0.01);
// Synthetic pose angles move the right way.
const puTop = F.analyzePose(F.syntheticPose("pushup", 0), "pushup");
const puBot = F.analyzePose(F.syntheticPose("pushup", 1), "pushup");
check("pushup elbow bends", puTop.elbow > 160 && puBot.elbow < 85, Math.round(puTop.elbow) + "->" + Math.round(puBot.elbow));
check("pushup back stays straight", puBot.backDeviation < 15, Math.round(puBot.backDeviation));
const sqTop = F.analyzePose(F.syntheticPose("squat", 0), "squat");
const sqBot = F.analyzePose(F.syntheticPose("squat", 1), "squat");
check("squat knee bends", sqTop.knee > 155 && sqBot.knee < 90, Math.round(sqTop.knee) + "->" + Math.round(sqBot.knee));
check("squat torso lean grows", sqBot.torsoLean > sqTop.torsoLean + 10);
// Rep counting: 5 full cycles each, partials not counted.
function runCycles(exercise, cycles, depth) {
  const c = new F.RepCounter(exercise); let t = 0;
  for (let r = 0; r < cycles; r++)
    for (let i = 0; i <= 24; i++) {
      const phase = Math.sin(i / 24 * Math.PI) * depth;
      c.update(F.analyzePose(F.syntheticPose(exercise, phase), exercise), t += 100);
    }
  return c;
}
const pu = runCycles("pushup", 5, 1);
check("pushup reps counted", pu.reps.length === 5, "got " + pu.reps.length);
check("pushup scores sane", pu.reps.every(r => r.score >= 70 && r.score <= 100), pu.reps.map(r => r.score).join(","));
const sq = runCycles("squat", 5, 1);
check("squat reps counted", sq.reps.length === 5, "got " + sq.reps.length);
check("squat scores sane", sq.reps.every(r => r.score >= 70 && r.score <= 100), sq.reps.map(r => r.score).join(","));
const partial = runCycles("pushup", 3, 0.45);
check("partials not counted as reps", partial.reps.length === 0 && partial.partials >= 1,
      "reps " + partial.reps.length + " partials " + partial.partials);
// Scoring penalizes bad form.
const clean = F.scoreRep({depthAngle:80, backDeviation:5, symmetry:4, torsoLean:10, tempoSec:2}, "pushup");
const sloppy = F.scoreRep({depthAngle:115, backDeviation:35, symmetry:35, torsoLean:10, tempoSec:0.6}, "pushup");
check("clean beats sloppy", clean > sloppy + 30, clean + " vs " + sloppy);
check("feedback specific", F.feedback({depthAngle:115, backDeviation:35, symmetry:35, torsoLean:10, tempoSec:0.6}, "pushup").length >= 3);
console.log(failures ? failures + " FAILURES" : "ALL TESTS PASS");
process.exit(failures ? 1 : 0);
