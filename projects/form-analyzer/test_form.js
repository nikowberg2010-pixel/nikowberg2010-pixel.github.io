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
// Squat partials are flagged, not counted, same as push-ups.
const sqPartial = runCycles("squat", 3, 0.4);
check("squat partials not counted", sqPartial.reps.length === 0 && sqPartial.partials >= 1,
      "reps " + sqPartial.reps.length + " partials " + sqPartial.partials);
// Depth progress: 0 at top, 1 at or past full depth, clamped outside.
check("depth progress top", F.depthProgress({primary: 170}, "pushup") === 0);
check("depth progress bottom", F.depthProgress({primary: 90}, "pushup") === 1);
const midDepth = F.depthProgress({primary: 125}, "pushup");
check("depth progress mid", midDepth > 0.4 && midDepth < 0.6, midDepth.toFixed(2));
check("depth progress null safe", F.depthProgress(null, "squat") === 0);
// Smoother damps a one-frame spike but still follows a real move, and resets.
const smooth = F.createSmoother(0.5);
const base = {primary: 160, elbow: 160, knee: 160, hipAngle: 160, backDeviation: 5, torsoLean: 10, symmetry: 4};
smooth(base);
const spiked = smooth(Object.assign({}, base, {primary: 80}));
check("smoother damps spike", spiked.primary === 120, "got " + spiked.primary);
const settled = smooth(Object.assign({}, base, {primary: 80}));
check("smoother follows real move", settled.primary === 100, "got " + settled.primary);
smooth.reset();
check("smoother reset passes through", smooth(Object.assign({}, base, {primary: 80})).primary === 80);
check("smoother null safe", smooth(null) === null);
// Camera error mapping: every mocked failure gets its own actionable message.
const errCases = [
  ["NotAllowedError", "permission-denied"],
  ["NotFoundError", "no-camera"],
  ["NotReadableError", "camera-busy"],
  ["OverconstrainedError", "unsupported-settings"],
  ["AbortError", "aborted"],
  ["SecurityError", "insecure-context"],
  ["InsecureContextError", "insecure-context"],
  ["PoseLoadError", "pose-load-failed"],
  ["PoseRunError", "pose-run-failed"],
  ["SomethingElse", "unknown"]
];
errCases.forEach(function (pair) {
  const out = F.cameraErrorMessage({name: pair[0], message: "mock"});
  check("camera error " + pair[0], out.code === pair[1] && out.message.length > 20, out.code);
});
check("camera error null safe", F.cameraErrorMessage(null).code === "unknown");
check("connections exported", Array.isArray(F.CONNECTIONS) && F.CONNECTIONS.length === 12);

// Tempo split and set summary with fatigue trend.
check("rep tempo split recorded", typeof pu.reps[0].descentSec === "number" && typeof pu.reps[0].ascentSec === "number",
      pu.reps[0].descentSec + "s down, " + pu.reps[0].ascentSec + "s up");
const fading = F.summarizeSet([
  {score:95, depthAngle:80, tempoSec:2, descentSec:1, ascentSec:1},
  {score:93, depthAngle:82, tempoSec:2, descentSec:1, ascentSec:1},
  {score:70, depthAngle:100, tempoSec:1.4, descentSec:0.6, ascentSec:0.8},
  {score:66, depthAngle:104, tempoSec:1.3, descentSec:0.5, ascentSec:0.8}], 2);
check("set summary counts", fading.reps === 4 && fading.partials === 2 && fading.partialRatePct === 33);
check("fatigue trend flags fading form", fading.fatigue.scoreDrop > 20 && fading.fatigue.depthDriftDeg > 15 &&
      /fading/.test(fading.fatigue.label), fading.fatigue.label);
check("short set has no fake trend", F.summarizeSet([{score:90, depthAngle:80, tempoSec:2}], 0).fatigue === null);
check("empty set summary safe", F.summarizeSet([], 0).avgScore === null);
check("dropped descent penalized",
  F.scoreRep({depthAngle:80, backDeviation:5, symmetry:4, torsoLean:10, tempoSec:1.2, descentSec:0.2}, "pushup") <
  F.scoreRep({depthAngle:80, backDeviation:5, symmetry:4, torsoLean:10, tempoSec:1.2, descentSec:0.8}, "pushup"));

// Left/right asymmetry: signed gap, named side, set level bias.
check("symmetry signed even on synthetic", Math.abs(puTop.symmetrySigned) < 8,
      puTop.symmetrySigned.toFixed(1));
(function () {
  // Feed metric frames directly: left elbow bends far more than right.
  const c = new F.RepCounter("pushup");
  let t = 0;
  const frame = function (primary, signed) {
    return { primary: primary, backDeviation: 5, symmetry: Math.abs(signed),
             symmetrySigned: signed, torsoLean: 10 };
  };
  [170, 140, 110, 80, 110, 140, 165].forEach(function (p) { c.update(frame(p, -30), t += 300); });
  check("rep records left side", c.reps.length === 1 && c.reps[0].symmetrySide === "left",
        c.reps.length ? c.reps[0].symmetrySide + " " + c.reps[0].symmetrySigned : "no rep");
  check("feedback names the side",
        c.reps[0].feedback.some(function (tip) { return /left elbow bends more/.test(tip); }),
        c.reps[0].feedback.join("; "));
})();
const biased = F.summarizeSet([
  {score:90, depthAngle:80, tempoSec:2, symmetrySide:"left"},
  {score:88, depthAngle:82, tempoSec:2, symmetrySide:"left"},
  {score:87, depthAngle:81, tempoSec:2, symmetrySide:"left"},
  {score:86, depthAngle:83, tempoSec:2, symmetrySide:"right"}], 0);
check("set summary flags dominant side", biased.asymmetry.dominantSide === "left" &&
      /left side bends more/.test(biased.asymmetry.label), biased.asymmetry.label);
const mixed = F.summarizeSet([
  {score:90, depthAngle:80, tempoSec:2, symmetrySide:"left"},
  {score:90, depthAngle:80, tempoSec:2, symmetrySide:"right"},
  {score:90, depthAngle:80, tempoSec:2, symmetrySide:"left"},
  {score:90, depthAngle:80, tempoSec:2, symmetrySide:"right"}], 0);
check("mixed sides not flagged", mixed.asymmetry.dominantSide === null);
check("empty set asymmetry safe", F.summarizeSet([], 0).asymmetry.dominantSide === null);
var steady = F.summarizeSet([1,2,3,4,5].map(function(){return {score:90,tempoSec:2,depthAngle:90};}),0);
check("steady set consistency", steady.consistency.tempoCvPct === 0 && /repeatable/.test(steady.consistency.label));
var ragged = F.summarizeSet([{score:90,tempoSec:1},{score:60,tempoSec:3},{score:80,tempoSec:1.2},{score:50,tempoSec:3.4}],0);
check("ragged set consistency", ragged.consistency.tempoCvPct > 20);
check("empty consistency safe", F.summarizeSet([],0).consistency.tempoCvPct === null);
// Next set recommendation: progress, repeat, hold, and back off paths.
var cleanSet = F.summarizeSet([1,2,3,4,5,6].map(function(){return {score:92,tempoSec:2,depthAngle:85};}),0);
check("clean set earns progress", cleanSet.nextSet.action === "progress" &&
      cleanSet.nextSet.suggestedRepChange === 2 && cleanSet.nextSet.targetReps === 8,
      cleanSet.nextSet.label);
var messySet = F.summarizeSet([{score:80,tempoSec:2,depthAngle:90},{score:78,tempoSec:2,depthAngle:92},
  {score:76,tempoSec:2,depthAngle:94},{score:74,tempoSec:2,depthAngle:96}], 3);
check("partial heavy set backs off", messySet.nextSet.action === "back-off" &&
      messySet.nextSet.targetReps === 2, messySet.nextSet.label);
// The fading fixture also has many partials, so back off wins there.
// A fading set without partials holds instead of progressing.
check("partial heavy fading set backs off first", fading.nextSet.action === "back-off");
var fadingClean = F.summarizeSet([
  {score:95, depthAngle:80, tempoSec:2},{score:93, depthAngle:82, tempoSec:2},
  {score:78, depthAngle:98, tempoSec:1.8},{score:74, depthAngle:102, tempoSec:1.8}], 0);
check("fading set holds", fadingClean.nextSet.action === "hold" && /faded/.test(fadingClean.nextSet.label),
      fadingClean.nextSet.label);
check("one sided set holds", biased.nextSet.action === "hold" && /left side/.test(biased.nextSet.label),
      biased.nextSet.label);
var midSet = F.summarizeSet([1,2,3,4].map(function(){return {score:80,tempoSec:2,depthAngle:90};}),0);
check("mid set repeats", midSet.nextSet.action === "repeat" && midSet.nextSet.targetReps === 4);
check("empty set starts baseline", F.summarizeSet([],0).nextSet.action === "start");
check("recommendation exported", F.recommendNextSet({reps:10,avgScore:95,partialRatePct:0}).action === "progress");

// Depth trend: first half vs second half depth and range.
var shallowing = F.summarizeSet([
  {score:92,tempoSec:2,depthAngle:80,rangeOfMotion:80},
  {score:90,tempoSec:2,depthAngle:82,rangeOfMotion:78},
  {score:84,tempoSec:2,depthAngle:98,rangeOfMotion:60},
  {score:82,tempoSec:2,depthAngle:102,rangeOfMotion:55}], 0);
check("depth trend flags shallowing set", shallowing.depthTrend.verdict === "shallowing" &&
      shallowing.depthTrend.firstHalfDepthAngle === 81 &&
      shallowing.depthTrend.secondHalfDepthAngle === 100 &&
      shallowing.depthTrend.depthDriftDeg === 19 &&
      shallowing.depthTrend.rangeDropPct === 27.2 &&
      /Depth fading/.test(shallowing.depthTrend.label), shallowing.depthTrend.label);
var holding = F.summarizeSet([1,2,3,4,5].map(function(){
  return {score:90,tempoSec:2,depthAngle:85,rangeOfMotion:75};}), 0);
check("depth trend holding set", holding.depthTrend.verdict === "holding" &&
      holding.depthTrend.rangeDropPct === 0 && holding.depthTrend.depthDriftDeg === 0);
var deepening = F.depthTrend([
  {depthAngle:100,rangeOfMotion:55},{depthAngle:98,rangeOfMotion:58},
  {depthAngle:84,rangeOfMotion:74},{depthAngle:82,rangeOfMotion:76}]);
check("depth trend deepening set", deepening.verdict === "deepening" &&
      deepening.rangeDropPct < -10, deepening.label);
check("depth trend too few reps", F.depthTrend([{depthAngle:80},{depthAngle:82}]).verdict === "too-few-reps" &&
      F.summarizeSet([],0).depthTrend.rangeDropPct === null);
var noRange = F.depthTrend([
  {depthAngle:80},{depthAngle:82},{depthAngle:96},{depthAngle:98}]);
check("depth trend falls back to depth drift without range",
      noRange.rangeDropPct === null && noRange.verdict === "shallowing" &&
      /drifted 16 degrees/.test(noRange.label), noRange.label);
// Tempo trend: first half vs second half rep time and ascent time.
var slowingSet = F.summarizeSet([
  {score:92,tempoSec:2,ascentSec:0.9,depthAngle:85},
  {score:90,tempoSec:2,ascentSec:0.9,depthAngle:85},
  {score:86,tempoSec:2.6,ascentSec:1.4,depthAngle:88},
  {score:84,tempoSec:2.8,ascentSec:1.6,depthAngle:90}], 0);
check("tempo trend flags slowing set", slowingSet.tempoTrend.verdict === "slowing" &&
      slowingSet.tempoTrend.firstHalfTempoSec === 2 &&
      slowingSet.tempoTrend.secondHalfTempoSec === 2.7 &&
      slowingSet.tempoTrend.tempoChangePct === 35 &&
      slowingSet.tempoTrend.ascentChangePct === 66.7 &&
      /Reps slowing/.test(slowingSet.tempoTrend.label), slowingSet.tempoTrend.label);
var steadyTempo = F.tempoTrend([1,2,3,4,5].map(function(){ return {tempoSec:2}; }));
check("tempo trend holding set", steadyTempo.verdict === "holding" &&
      steadyTempo.tempoChangePct === 0 && steadyTempo.ascentChangePct === null);
var speeding = F.tempoTrend([
  {tempoSec:2.4},{tempoSec:2.4},{tempoSec:1.9},{tempoSec:1.9}]);
check("tempo trend speeding up set", speeding.verdict === "speeding-up" &&
      speeding.tempoChangePct === -20.8 &&
      /check depth/.test(speeding.label), speeding.label);
// Exactly 15 percent slower is the slowing boundary.
check("tempo trend boundary", F.tempoTrend([
  {tempoSec:2},{tempoSec:2},{tempoSec:2.3},{tempoSec:2.3}]).verdict === "slowing" &&
  F.tempoTrend([{tempoSec:2},{tempoSec:2},{tempoSec:2.2},{tempoSec:2.2}]).verdict === "holding");
check("tempo trend too few reps", F.tempoTrend([{tempoSec:2},{tempoSec:3}]).verdict === "too-few-reps" &&
      F.summarizeSet([],0).tempoTrend.tempoChangePct === null &&
      F.tempoTrend([{score:90},{score:90},{score:90},{score:90}]).verdict === "too-few-reps");

// Clean rep streak: clean count, longest run, first break rep.
var cleanSet = F.cleanStreak([95, 92, 90, 88, 91].map(function (score, i) {
  return { n: i + 1, score: score }; }));
check("clean streak throughout", cleanSet.verdict === "clean-throughout" &&
      cleanSet.cleanReps === 5 && cleanSet.cleanRatePct === 100 &&
      cleanSet.longestStreak === 5 && cleanSet.currentStreak === 5 &&
      cleanSet.firstBreakRep === null, cleanSet.label);
var brokeLate = F.summarizeSet([95, 93, 90, 88, 84, 72, 64].map(
  function (score, i) { return { n: i + 1, score: score, tempoSec: 2,
    depthAngle: 85 }; }), 0).cleanStreak;
check("clean streak broke late", brokeLate.verdict === "broke-late" &&
      brokeLate.cleanReps === 4 && brokeLate.longestStreak === 4 &&
      brokeLate.currentStreak === 0 && brokeLate.firstBreakRep === 7 &&
      /first rep under 70 was rep 7/.test(brokeLate.label), brokeLate.label);
var brokeEarly = F.cleanStreak([{score:90},{score:62},{score:88},{score:91}]);
check("clean streak broke early and recovered",
      brokeEarly.verdict === "broke-early" && brokeEarly.firstBreakRep === 2 &&
      brokeEarly.longestStreak === 2 && brokeEarly.currentStreak === 2,
      brokeEarly.label);
var mixedSet = F.cleanStreak([{score:84},{score:82},{score:80},{score:78}]);
check("clean streak mixed no break", mixedSet.verdict === "mixed" &&
      mixedSet.cleanReps === 0 && mixedSet.firstBreakRep === null &&
      mixedSet.cleanRatePct === 0, mixedSet.label);
// Boundary scores: 85 is clean, 70 is not a break, 69 is.
check("clean streak boundaries",
      F.cleanStreak([{score:85},{score:70}]).cleanReps === 1 &&
      F.cleanStreak([{score:85},{score:70}]).firstBreakRep === null &&
      F.cleanStreak([{score:69}]).firstBreakRep === 1);
check("clean streak empty safe", F.cleanStreak([]).verdict === "no-reps" &&
      F.cleanStreak(null).cleanRatePct === null &&
      F.summarizeSet([], 0).cleanStreak.longestStreak === 0 &&
      F.cleanStreak([{tempoSec:2}]).verdict === "no-reps");

// Fault profile: main limiter across the set, same cutoffs as feedback.
var faultSet = F.summarizeSet([
  {score:78,tempoSec:2,depthAngle:118,backDeviation:8,symmetry:6,descentSec:0.9},
  {score:76,tempoSec:2,depthAngle:120,backDeviation:24,symmetry:6,descentSec:0.9},
  {score:80,tempoSec:2,depthAngle:116,backDeviation:10,symmetry:6,descentSec:0.9},
  {score:82,tempoSec:2,depthAngle:114,backDeviation:9,symmetry:26,descentSec:0.9},
  {score:92,tempoSec:2,depthAngle:84,backDeviation:6,symmetry:5,descentSec:0.9},
  {score:90,tempoSec:2,depthAngle:86,backDeviation:7,symmetry:5,descentSec:0.9}], 0, "pushup").faultProfile;
check("fault profile names main limiter", faultSet.verdict === "dominant-fault" &&
      faultSet.dominantFault.key === "shallow-depth" &&
      faultSet.dominantFault.count === 4 && faultSet.dominantFault.sharePct === 67 &&
      faultSet.repsWithAnyFault === 4 && faultSet.faultFreeReps === 2 &&
      /Main limiter is shallow depth, flagged on 4 of 6 reps/.test(faultSet.label),
      faultSet.label);
check("fault profile counts every fault", faultSet.faults[1].key === "back-deviation" &&
      faultSet.faults[1].count === 1 &&
      faultSet.faults.filter(function (f) { return f.key === "asymmetry"; })[0].count === 1 &&
      /add past 100 percent/.test(faultSet.note));
var squatFaults = F.faultProfile([
  {exercise:"squat",depthAngle:90,torsoLean:58,symmetry:5,tempoSec:2,descentSec:0.9},
  {exercise:"squat",depthAngle:92,torsoLean:61,symmetry:5,tempoSec:2,descentSec:0.9},
  {exercise:"squat",depthAngle:88,torsoLean:55,symmetry:5,tempoSec:0.7,descentSec:0.9},
  {exercise:"squat",depthAngle:90,torsoLean:40,symmetry:5,tempoSec:2,descentSec:0.9}]);
check("fault profile infers squat and flags lean", squatFaults.exercise === "squat" &&
      squatFaults.dominantFault.key === "torso-lean" &&
      squatFaults.dominantFault.count === 3 && squatFaults.dominantFault.sharePct === 75,
      squatFaults.label);
var tiedFaults = F.faultProfile([
  {depthAngle:120,backDeviation:25,symmetry:5,tempoSec:2,descentSec:0.9},
  {depthAngle:118,backDeviation:26,symmetry:5,tempoSec:2,descentSec:0.9},
  {depthAngle:84,backDeviation:6,symmetry:5,tempoSec:2,descentSec:0.9},
  {depthAngle:85,backDeviation:7,symmetry:5,tempoSec:2,descentSec:0.9}], "pushup");
check("fault profile tie reads as spread", tiedFaults.verdict === "spread" &&
      tiedFaults.dominantFault === null && tiedFaults.repsWithAnyFault === 2,
      tiedFaults.label);
var cleanFaults = F.faultProfile([
  {depthAngle:82,backDeviation:5,symmetry:4,tempoSec:2,descentSec:0.9},
  {depthAngle:84,backDeviation:6,symmetry:5,tempoSec:2.1,descentSec:1}], "pushup");
check("fault profile clean set", cleanFaults.verdict === "no-faults" &&
      cleanFaults.faultFreeReps === 2 && cleanFaults.dominantFault === null,
      cleanFaults.label);
// Unknown exercise: depth, back, and lean are not judged, so a
// push-up style torso lean number cannot become a squat fault.
var unknownFaults = F.faultProfile([
  {depthAngle:130,backDeviation:40,torsoLean:85,symmetry:30,tempoSec:2,descentSec:0.9},
  {depthAngle:130,backDeviation:40,torsoLean:85,symmetry:28,tempoSec:2,descentSec:0.9}]);
check("fault profile unknown exercise not guessed", unknownFaults.exercise === null &&
      unknownFaults.faults.length === 3 &&
      unknownFaults.dominantFault.key === "asymmetry" &&
      /not judged/.test(unknownFaults.label), unknownFaults.label);
check("fault profile empty safe", F.faultProfile([]).verdict === "no-reps" &&
      F.faultProfile(null).dominantFault === null &&
      F.summarizeSet([], 0, "squat").faultProfile.exercise === "squat");
// Range of motion consistency: same travel distance every rep.
function rangeReps(ranges) {
  return ranges.map(function (r, i) {
    return { n: i + 1, score: 90, tempoSec: 2, depthAngle: 85,
             rangeOfMotion: r }; });
}
var evenRange = F.rangeConsistency(rangeReps([78, 80, 79, 81, 80]));
check("range consistency even set", evenRange.verdict === "consistent" &&
      evenRange.avgRangeDeg === 79.6 && evenRange.minRangeDeg === 78 &&
      evenRange.maxRangeDeg === 81 && evenRange.spreadDeg === 3 &&
      evenRange.rangeCvPct === 1.3 && evenRange.shortestRep === 1,
      evenRange.label);
var shortRange = F.summarizeSet(rangeReps([80, 82, 48, 81, 79]), 0, "pushup")
  .rangeConsistency;
check("range consistency names short rep", shortRange.verdict === "variable" &&
      shortRange.avgRangeDeg === 74 && shortRange.spreadDeg === 34 &&
      shortRange.rangeCvPct === 17.6 && shortRange.shortestRep === 3 &&
      shortRange.shortestRatioPct === 65 &&
      /shortest 48 degrees on rep 3/.test(shortRange.label), shortRange.label);
var fairlyRange = F.rangeConsistency(rangeReps([90, 90, 90, 90, 60]));
check("range consistency fairly consistent short rep",
      fairlyRange.verdict === "fairly-consistent" &&
      fairlyRange.rangeCvPct === 14.3 && fairlyRange.shortestRep === 5 &&
      /rep 5 came up short/.test(fairlyRange.label), fairlyRange.label);
// Boundaries: variation exactly 8 percent is consistent, exactly
// 15 percent is fairly consistent, past that is variable.
check("range consistency boundaries",
      F.rangeConsistency(rangeReps([92, 108, 92, 108])).verdict === "consistent" &&
      F.rangeConsistency(rangeReps([85, 115, 85, 115])).verdict === "fairly-consistent" &&
      F.rangeConsistency(rangeReps([84, 116, 84, 116])).verdict === "variable");
// Reps without range data are skipped, and the shortest rep number
// still points at the right rep in the full set.
var gappyRange = F.rangeConsistency([
  { n: 1, score: 90 }, { n: 2, rangeOfMotion: 80 },
  { n: 3, rangeOfMotion: 50 }, { n: 4, rangeOfMotion: 82 }]);
check("range consistency skips missing range", gappyRange.reps === 3 &&
      gappyRange.shortestRep === 3, gappyRange.label);
check("range consistency too few safe",
      F.rangeConsistency(rangeReps([80, 82])).verdict === "too-few-reps" &&
      F.rangeConsistency(null).avgRangeDeg === null &&
      F.summarizeSet([], 0).rangeConsistency.verdict === "too-few-reps");
// Symmetry trend: gap widening or narrowing across the set.
function symReps(gaps) {
  return gaps.map(function (g, i) {
    return { n: i + 1, score: 90, tempoSec: 2, depthAngle: 85,
             symmetry: g }; });
}
var worseningSym = F.symmetryTrend(symReps([4, 6, 5, 18, 24, 22]));
check("symmetry trend worsening named", worseningSym.verdict === "worsening" &&
      worseningSym.firstHalfGapDeg === 5 &&
      worseningSym.secondHalfGapDeg === 21.3 &&
      worseningSym.gapChangeDeg === 16.3 &&
      worseningSym.worstRep === 5 && worseningSym.worstGapDeg === 24 &&
      worseningSym.repsOverFaultCutoff === 2 &&
      /one side is taking over/.test(worseningSym.label), worseningSym.label);
var improvingSym = F.summarizeSet(symReps([24, 22, 6, 4]), 0, "pushup")
  .symmetryTrend;
check("symmetry trend improving named", improvingSym.verdict === "improving" &&
      improvingSym.firstHalfGapDeg === 23 &&
      improvingSym.secondHalfGapDeg === 5 &&
      improvingSym.gapChangeDeg === -18, improvingSym.label);
var holdingSym = F.symmetryTrend(symReps([10, 12, 11, 13]));
check("symmetry trend holding", holdingSym.verdict === "holding" &&
      holdingSym.gapChangeDeg === 1, holdingSym.label);
// Boundaries: a change of exactly 8 degrees counts as worsening,
// exactly minus 8 as improving.
check("symmetry trend boundaries",
      F.symmetryTrend(symReps([10, 10, 18, 18])).verdict === "worsening" &&
      F.symmetryTrend(symReps([18, 18, 10, 10])).verdict === "improving" &&
      F.symmetryTrend(symReps([10, 10, 17, 17])).verdict === "holding");
// Reps without symmetry data are skipped, worst rep still points
// at the right rep in the full set.
var gappySym = F.symmetryTrend([
  { n: 1, score: 90 }, { n: 2, symmetry: 5 }, { n: 3, symmetry: 6 },
  { n: 4, symmetry: 25 }, { n: 5, symmetry: 26 }]);
check("symmetry trend skips missing symmetry", gappySym.reps === 4 &&
      gappySym.worstRep === 5 && gappySym.verdict === "worsening",
      gappySym.label);
check("symmetry trend too few safe",
      F.symmetryTrend(symReps([5, 6, 25])).verdict === "too-few-reps" &&
      F.symmetryTrend(null).firstHalfGapDeg === null &&
      F.summarizeSet([], 0).symmetryTrend.verdict === "too-few-reps");

// Posture trend: back deviation (push-up) or torso lean (squat)
// worsening or improving across the set.
function postureReps(vals, key, exercise) {
  return vals.map(function (v, i) {
    var r = { n: i + 1, score: 90, tempoSec: 2, depthAngle: 85 };
    r[key] = v;
    if (exercise) r.exercise = exercise;
    return r; });
}
var sagging = F.postureTrend(
  postureReps([6, 8, 7, 16, 20, 19], "backDeviation"), "pushup");
check("posture trend pushup worsening named",
      sagging.verdict === "worsening" && sagging.metric === "backDeviation" &&
      sagging.firstHalfDeg === 7 && sagging.secondHalfDeg === 18.3 &&
      sagging.changeDeg === 11.3 && sagging.worstRep === 5 &&
      sagging.worstDeg === 20 && sagging.repsOverFaultCutoff === 2 &&
      sagging.faultCutoffDeg === 18 &&
      /hips sag/.test(sagging.label), sagging.label);
var straightening = F.summarizeSet(
  postureReps([20, 19, 8, 7], "backDeviation"), 0, "pushup").postureTrend;
check("posture trend improving named",
      straightening.verdict === "improving" &&
      straightening.firstHalfDeg === 19.5 &&
      straightening.secondHalfDeg === 7.5 &&
      straightening.changeDeg === -12, straightening.label);
var leaning = F.postureTrend(
  postureReps([30, 32, 44, 52], "torsoLean"), "squat");
check("posture trend squat uses torso lean",
      leaning.verdict === "worsening" && leaning.metric === "torsoLean" &&
      leaning.faultCutoffDeg === 50 && leaning.repsOverFaultCutoff === 1 &&
      /torso lean/.test(leaning.label), leaning.label);
var holdingPosture = F.postureTrend(
  postureReps([10, 11, 12, 12], "backDeviation"), "pushup");
check("posture trend holding",
      holdingPosture.verdict === "holding" &&
      holdingPosture.changeDeg === 1.5, holdingPosture.label);
// Boundaries: a change of exactly 6 degrees counts as worsening,
// exactly minus 6 as improving.
check("posture trend boundaries",
      F.postureTrend(postureReps([10, 10, 16, 16], "backDeviation"),
        "pushup").verdict === "worsening" &&
      F.postureTrend(postureReps([16, 16, 10, 10], "backDeviation"),
        "pushup").verdict === "improving" &&
      F.postureTrend(postureReps([10, 10, 15, 15], "backDeviation"),
        "pushup").verdict === "holding");
// Exercise can come from the reps themselves, and is not guessed
// when neither the caller nor the reps say which exercise it was.
check("posture trend exercise from reps or not judged",
      F.postureTrend(postureReps([6, 8, 16, 20], "backDeviation", "pushup"))
        .exercise === "pushup" &&
      F.postureTrend(postureReps([6, 8, 16, 20], "backDeviation"))
        .verdict === "exercise-unknown" &&
      /not judged/.test(F.postureTrend(
        postureReps([6, 8, 16, 20], "backDeviation")).label));
// Reps without posture data are skipped, worst rep still points at
// the right rep in the full set.
var gappyPosture = F.postureTrend([
  { n: 1, score: 90 }, { n: 2, backDeviation: 6 },
  { n: 3, backDeviation: 7 }, { n: 4, backDeviation: 19 },
  { n: 5, backDeviation: 20 }], "pushup");
check("posture trend skips missing posture",
      gappyPosture.reps === 4 && gappyPosture.worstRep === 5 &&
      gappyPosture.verdict === "worsening", gappyPosture.label);
check("posture trend too few safe",
      F.postureTrend(postureReps([6, 8, 20], "backDeviation"), "pushup")
        .verdict === "too-few-reps" &&
      F.postureTrend(null, "pushup").firstHalfDeg === null &&
      F.summarizeSet([], 0, "pushup").postureTrend.verdict === "too-few-reps" &&
      F.summarizeSet([], 0).postureTrend.verdict === "exercise-unknown");

// Descent trend: dropping into the bottom faster late in a set.
// Tempo trend (v8) already covers seconds per rep, this covers
// the way down on its own.
function descentReps(vals) {
  return vals.map(function (v, i) {
    return { n: i + 1, score: 90, tempoSec: 2, depthAngle: 85,
             descentSec: v }; });
}
var dropping = F.descentTrend(descentReps([0.8, 0.8, 0.8, 0.4, 0.3, 0.2]));
check("descent trend dropping faster named",
      dropping.verdict === "dropping-faster" &&
      dropping.firstHalfDescentSec === 0.8 &&
      dropping.secondHalfDescentSec === 0.3 &&
      dropping.descentChangePct === -62.5 &&
      dropping.fastestRep === 6 && dropping.fastestDescentSec === 0.2 &&
      dropping.repsUnderCutoff === 2 && dropping.cutoffSec === 0.35 &&
      /Descent getting faster/.test(dropping.label), dropping.label);
var controlled = F.summarizeSet(
  descentReps([0.4, 0.4, 0.8, 0.8]), 0, "pushup").descentTrend;
check("descent trend more controlled named",
      controlled.verdict === "more-controlled" &&
      controlled.firstHalfDescentSec === 0.4 &&
      controlled.secondHalfDescentSec === 0.8 &&
      controlled.descentChangePct === 100, controlled.label);
var holdingDescent = F.descentTrend(descentReps([0.8, 0.8, 0.7, 0.8]));
check("descent trend holding",
      holdingDescent.verdict === "holding" &&
      holdingDescent.descentChangePct === -6.3, holdingDescent.label);
// Boundaries: exactly 25 percent faster counts as dropping
// faster, exactly 25 percent slower as more controlled.
check("descent trend boundaries",
      F.descentTrend(descentReps([0.8, 0.8, 0.6, 0.6])).verdict ===
        "dropping-faster" &&
      F.descentTrend(descentReps([0.8, 0.8, 1, 1])).verdict ===
        "more-controlled" &&
      F.descentTrend(descentReps([1, 1, 0.76, 0.76])).verdict ===
        "holding");
// Reps without descent data are skipped, fastest rep still points
// at the right rep in the full set.
var gappyDescent = F.descentTrend([
  { n: 1, score: 90 }, { n: 2, descentSec: 0.8 },
  { n: 3, descentSec: 0.8 }, { n: 4, descentSec: 0.3 },
  { n: 5, descentSec: 0.2 }]);
check("descent trend skips missing descent",
      gappyDescent.reps === 4 && gappyDescent.fastestRep === 5 &&
      gappyDescent.verdict === "dropping-faster", gappyDescent.label);
check("descent trend too few safe",
      F.descentTrend(descentReps([0.8, 0.8, 0.2])).verdict ===
        "too-few-reps" &&
      F.descentTrend(null).firstHalfDescentSec === null &&
      F.summarizeSet([], 0).descentTrend.verdict === "too-few-reps");
// Duration variability trend: timing getting erratic late in a set
// while average tempo holds. Consistency (v5) is one whole set
// number, tempo trend (v8) is drift, this is spread by half.
function variabilityReps(vals) {
  return vals.map(function (v, i) {
    return { n: i + 1, score: 90, tempoSec: v, depthAngle: 85 }; });
}
var erratic = F.durationVariabilityTrend(
  variabilityReps([2, 2, 2, 1.6, 2.4, 2]));
check("duration variability more variable named",
      erratic.verdict === "more-variable" &&
      erratic.firstHalfCvPct === 0 &&
      erratic.secondHalfCvPct === 16.3 &&
      erratic.cvChangePp === 16.3 &&
      erratic.firstHalfTempoSec === 2 &&
      erratic.secondHalfTempoSec === 2 &&
      erratic.outlierRep === 4 && erratic.outlierTempoSec === 1.6 &&
      /more variable/.test(erratic.label), erratic.label);
var settledTiming = F.summarizeSet(
  variabilityReps([1.6, 2.4, 2, 2, 2, 2]), 0,
  "pushup").durationVariabilityTrend;
check("duration variability steadier named",
      settledTiming.verdict === "steadier" &&
      settledTiming.firstHalfCvPct === 16.3 &&
      settledTiming.secondHalfCvPct === 0 &&
      settledTiming.cvChangePp === -16.3, settledTiming.label);
var steadyTiming = F.durationVariabilityTrend(
  variabilityReps([2, 2.1, 1.9, 2, 2.1, 1.9]));
check("duration variability holding",
      steadyTiming.verdict === "holding" &&
      steadyTiming.firstHalfCvPct === 4.1 &&
      steadyTiming.secondHalfCvPct === 4.1 &&
      steadyTiming.cvChangePp === 0, steadyTiming.label);
// Boundaries: exactly 10 percentage points up counts as more
// variable, exactly 10 down as steadier. Second half times of
// 1.8 and 2.2 around a 2 second mean give a 10 percent variation.
check("duration variability boundaries",
      F.durationVariabilityTrend(
        variabilityReps([2, 2, 2, 2, 1.8, 2.2, 1.8, 2.2])).verdict ===
        "more-variable" &&
      F.durationVariabilityTrend(
        variabilityReps([1.8, 2.2, 1.8, 2.2, 2, 2, 2, 2])).verdict ===
        "steadier" &&
      F.durationVariabilityTrend(
        variabilityReps([2, 2, 2, 1.9, 2.1, 2])).verdict ===
        "holding");
// Reps without tempo data are skipped, outlier rep still points at
// the right rep in the full set.
var gappyVariability = F.durationVariabilityTrend([
  { n: 1, score: 90 }, { n: 2, tempoSec: 2 }, { n: 3, tempoSec: 2 },
  { n: 4, tempoSec: 2 }, { n: 5, tempoSec: 1.6 },
  { n: 6, tempoSec: 2.4 }, { n: 7, tempoSec: 2 }]);
check("duration variability skips missing tempo",
      gappyVariability.reps === 6 &&
      gappyVariability.outlierRep === 5 &&
      gappyVariability.verdict === "more-variable",
      gappyVariability.label);
check("duration variability too few safe",
      F.durationVariabilityTrend(
        variabilityReps([2, 2, 2, 1.6, 2.4])).verdict ===
        "too-few-reps" &&
      F.durationVariabilityTrend(null).firstHalfCvPct === null &&
      F.summarizeSet([], 0).durationVariabilityTrend.verdict ===
        "too-few-reps");
// Phase balance trend: descent share of each rep, first half
// against second. Total tempo can hold while the split shifts,
// which tempo trend (v8) and descent seconds alone (v14) miss.
function phaseReps(pairs) {
  return pairs.map(function (p, i) {
    return { n: i + 1, score: 90, tempoSec: p[0] + p[1],
             depthAngle: 85, descentSec: p[0], ascentSec: p[1] }; });
}
var grinding = F.phaseBalanceTrend(phaseReps(
  [[0.8, 1.2], [0.8, 1.2], [0.8, 1.2],
   [0.4, 1.6], [0.4, 1.6], [0.4, 1.6]]));
check("phase balance dropping and grinding named",
      grinding.verdict === "dropping-and-grinding" &&
      grinding.firstHalfDescentSharePct === 40 &&
      grinding.secondHalfDescentSharePct === 20 &&
      grinding.shareChangePp === -20 &&
      grinding.firstHalfDescentSec === 0.8 &&
      grinding.secondHalfAscentSec === 1.6 &&
      grinding.lowestShareRep === 4 &&
      grinding.lowestSharePct === 20 &&
      /dropping into the bottom and grinding/.test(grinding.label),
      grinding.label);
check("phase balance shift hides from tempo trend",
      F.tempoTrend(phaseReps(
        [[0.8, 1.2], [0.8, 1.2], [0.8, 1.2],
         [0.4, 1.6], [0.4, 1.6], [0.4, 1.6]])).verdict === "holding");
var lowering = F.summarizeSet(phaseReps(
  [[0.4, 1.6], [0.4, 1.6], [0.8, 1.2], [0.8, 1.2]]), 0,
  "pushup").phaseBalanceTrend;
check("phase balance lowering longer named",
      lowering.verdict === "lowering-longer" &&
      lowering.shareChangePp === 20, lowering.label);
var holdingPhase = F.phaseBalanceTrend(phaseReps(
  [[0.8, 1.2], [0.8, 1.2], [0.75, 1.25], [0.75, 1.25]]));
check("phase balance holding",
      holdingPhase.verdict === "holding" &&
      holdingPhase.shareChangePp === -2.5, holdingPhase.label);
// Boundaries: exactly 10 percentage points either way earns the
// call, just under does not. A 1 and 1 split is 50 percent down,
// 0.8 down and 1.2 up is 40 percent.
check("phase balance boundaries",
      F.phaseBalanceTrend(phaseReps(
        [[1, 1], [1, 1], [0.8, 1.2], [0.8, 1.2]])).verdict ===
        "dropping-and-grinding" &&
      F.phaseBalanceTrend(phaseReps(
        [[0.8, 1.2], [0.8, 1.2], [1, 1], [1, 1]])).verdict ===
        "lowering-longer" &&
      F.phaseBalanceTrend(phaseReps(
        [[1, 1], [1, 1], [0.82, 1.18], [0.82, 1.18]])).verdict ===
        "holding");
// Reps missing either phase are skipped, lowest share rep still
// points at the right rep in the full set.
var gappyPhase = F.phaseBalanceTrend([
  { n: 1, score: 90, descentSec: 0.8 },
  { n: 2, descentSec: 0.8, ascentSec: 1.2 },
  { n: 3, descentSec: 0.8, ascentSec: 1.2 },
  { n: 4, descentSec: 0.4, ascentSec: 1.6 },
  { n: 5, descentSec: 0.3, ascentSec: 1.7 }]);
check("phase balance skips missing phase",
      gappyPhase.reps === 4 && gappyPhase.lowestShareRep === 5 &&
      gappyPhase.lowestSharePct === 15 &&
      gappyPhase.verdict === "dropping-and-grinding",
      gappyPhase.label);
check("phase balance too few safe",
      F.phaseBalanceTrend(phaseReps(
        [[0.8, 1.2], [0.8, 1.2], [0.4, 1.6]])).verdict ===
        "too-few-reps" &&
      F.phaseBalanceTrend(null).firstHalfDescentSharePct === null &&
      F.summarizeSet([], 0).phaseBalanceTrend.verdict ===
        "too-few-reps");
// Score variability trend: score variation first half against
// second. Average score can hold while quality gets erratic,
// which consistency (v5) and the fatigue average miss.
function scoreReps(scores) {
  return scores.map(function (score, i) {
    return { n: i + 1, score: score, depthAngle: 85,
             tempoSec: 2, descentSec: 0.8, ascentSec: 1.2 }; });
}
var erratic = F.scoreVariabilityTrend(
  scoreReps([90, 90, 90, 70, 100, 85]));
check("score variability more variable named",
      erratic.verdict === "more-variable" &&
      erratic.firstHalfAvgScore === 90 &&
      erratic.secondHalfAvgScore === 85 &&
      erratic.firstHalfCvPct === 0 &&
      erratic.secondHalfCvPct === 14.4 &&
      erratic.cvChangePp === 14.4 &&
      erratic.lowestRep === 4 && erratic.lowestScore === 70 &&
      /more variable/.test(erratic.label), erratic.label);
check("score variability erratic hides from fatigue average",
      F.summarizeSet(scoreReps([90, 90, 90, 70, 100, 85]), 0,
        "pushup").fatigue.label ===
        "Form holding steady through the set");
var steadierScores = F.summarizeSet(
  scoreReps([70, 100, 85, 90, 90, 90]), 0,
  "pushup").scoreVariabilityTrend;
check("score variability steadier named",
      steadierScores.verdict === "steadier" &&
      steadierScores.cvChangePp === -14.4, steadierScores.label);
var holdingScores = F.scoreVariabilityTrend(
  scoreReps([88, 90, 92, 89, 90, 91]));
check("score variability holding",
      holdingScores.verdict === "holding" &&
      holdingScores.cvChangePp === -0.9, holdingScores.label);
// Boundaries: exactly 10 percentage points of variation change
// earns the call, just under does not. Scores of 70.2, 80, and
// 89.8 vary exactly 10 percent around their 80 average.
check("score variability boundaries",
      F.scoreVariabilityTrend(scoreReps(
        [100, 100, 100, 70.2, 80, 89.8])).verdict ===
        "more-variable" &&
      F.scoreVariabilityTrend(scoreReps(
        [70.2, 80, 89.8, 100, 100, 100])).verdict ===
        "steadier" &&
      F.scoreVariabilityTrend(scoreReps(
        [100, 100, 100, 70.3, 80, 89.7])).verdict ===
        "holding");
// Reps missing a score are skipped, lowest rep still points at
// the right rep in the full set.
var gappyScores = F.scoreVariabilityTrend([
  { n: 1, depthAngle: 85 },
  { n: 2, score: 90 }, { n: 3, score: 90 }, { n: 4, score: 90 },
  { n: 5, score: 70 }, { n: 6, score: 100 }, { n: 7, score: 85 }]);
check("score variability skips missing score",
      gappyScores.reps === 6 && gappyScores.lowestRep === 5 &&
      gappyScores.lowestScore === 70 &&
      gappyScores.verdict === "more-variable", gappyScores.label);
check("score variability too few safe",
      F.scoreVariabilityTrend(scoreReps(
        [90, 90, 90, 70, 100])).verdict === "too-few-reps" &&
      F.scoreVariabilityTrend(null).firstHalfCvPct === null &&
      F.summarizeSet([], 0).scoreVariabilityTrend.verdict ===
        "too-few-reps");

// Depth variability trend: depth angle variation first half
// against second. Average depth can hold while depth gets
// erratic, which depth trend (v7) misses.
function depthReps(depths) {
  return depths.map(function (depthAngle, i) {
    return { n: i + 1, score: 90, depthAngle: depthAngle,
             rangeOfMotion: 80, tempoSec: 2,
             descentSec: 0.8, ascentSec: 1.2 }; });
}
var erraticDepth = F.depthVariabilityTrend(
  depthReps([80, 80, 80, 60, 100, 85]));
check("depth variability more variable named",
      erraticDepth.verdict === "more-variable" &&
      erraticDepth.firstHalfAvgDepthAngle === 80 &&
      erraticDepth.secondHalfAvgDepthAngle === 81.7 &&
      erraticDepth.firstHalfCvPct === 0 &&
      erraticDepth.secondHalfCvPct === 20.2 &&
      erraticDepth.cvChangePp === 20.2 &&
      erraticDepth.shallowestRep === 5 &&
      erraticDepth.shallowestDepthAngle === 100 &&
      /more variable/.test(erraticDepth.label),
      erraticDepth.label);
check("depth variability erratic hides from depth average",
      F.summarizeSet(depthReps([80, 80, 80, 60, 100, 85]), 0,
        "pushup").depthTrend.verdict === "holding");
var steadierDepth = F.summarizeSet(
  depthReps([60, 100, 85, 80, 80, 80]), 0,
  "pushup").depthVariabilityTrend;
check("depth variability steadier named",
      steadierDepth.verdict === "steadier" &&
      steadierDepth.cvChangePp === -20.2, steadierDepth.label);
var holdingDepth = F.depthVariabilityTrend(
  depthReps([78, 80, 82, 79, 80, 81]));
check("depth variability holding",
      holdingDepth.verdict === "holding" &&
      holdingDepth.cvChangePp === -1, holdingDepth.label);
// Boundaries: exactly 10 percentage points of variation change
// earns the call, just under does not. Depth angles of 87.75,
// 100, and 112.25 vary exactly 10 percent around their average.
check("depth variability boundaries",
      F.depthVariabilityTrend(depthReps(
        [100, 100, 100, 87.75, 100, 112.25])).verdict ===
        "more-variable" &&
      F.depthVariabilityTrend(depthReps(
        [87.75, 100, 112.25, 100, 100, 100])).verdict ===
        "steadier" &&
      F.depthVariabilityTrend(depthReps(
        [100, 100, 100, 87.85, 100, 112.15])).verdict ===
        "holding");
// Reps missing depth are skipped, shallowest rep still points
// at the right rep in the full set.
var gappyDepth = F.depthVariabilityTrend([
  { n: 1, score: 90 },
  { n: 2, depthAngle: 80 }, { n: 3, depthAngle: 80 },
  { n: 4, depthAngle: 80 }, { n: 5, depthAngle: 60 },
  { n: 6, depthAngle: 100 }, { n: 7, depthAngle: 85 }]);
check("depth variability skips missing depth",
      gappyDepth.reps === 6 && gappyDepth.shallowestRep === 6 &&
      gappyDepth.shallowestDepthAngle === 100 &&
      gappyDepth.verdict === "more-variable", gappyDepth.label);
check("depth variability too few safe",
      F.depthVariabilityTrend(depthReps(
        [80, 80, 80, 60, 100])).verdict === "too-few-reps" &&
      F.depthVariabilityTrend(null).firstHalfCvPct === null &&
      F.summarizeSet([], 0).depthVariabilityTrend.verdict ===
        "too-few-reps");
check("form version bumped", F.version === 18);
console.log(failures ? failures + " FAILURES" : "ALL TESTS PASS");
process.exit(failures ? 1 : 0);
