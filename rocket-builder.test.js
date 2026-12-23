// Headless tests for Rocket Builder flight computer math.
// Run: node rocket-builder.test.js
// Extracts the catalog, derive and estimate functions from
// rocket-builder.html so the tests always run the shipped code.
"use strict";
const fs = require("fs");
const path = require("path");
const assert = require("assert");

const html = fs.readFileSync(path.join(__dirname, "rocket-builder.html"), "utf8");
const start = html.indexOf("var NOSES");
const end = html.indexOf("function fmtAlt");
assert(start >= 0 && end > start, "could not find builder math in rocket-builder.html");
const { PRESETS, estimateFlight, estimateApogee, derive, propellantFractionVerdict } =
  eval(html.slice(start, end) +
    "\n;({ PRESETS, estimateFlight, estimateApogee, derive, propellantFractionVerdict })");

function preset(name) {
  const p = PRESETS.find((x) => x.name === name);
  assert(p && p.cfg, "missing preset " + name);
  return JSON.parse(JSON.stringify(p.cfg));
}

// Max-Q: peak dynamic pressure on ascent, with the altitude where it hits.
const balanced = estimateFlight(preset("Balanced"));
assert(balanced.apogee > 20000, "balanced apogee sane");
assert(balanced.maxQ > 20000 && balanced.maxQ < 60000,
  "balanced max-Q in the no warning band, got " + balanced.maxQ);
assert(balanced.maxQAlt > 1000 && balanced.maxQAlt < balanced.apogee,
  "max-Q happens mid ascent, not at apogee");

const speed = estimateFlight(preset("Speed demon"));
assert(speed.maxQ > 100000, "speed demon trips the extreme max-Q warning, got " + speed.maxQ);

const heavy = estimateFlight(preset("Heavy lifter"));
assert(heavy.maxQ < balanced.maxQ, "gentle hydrolox heavy lifter has lower max-Q than balanced");

// estimateApogee wrapper still agrees with estimateFlight.
assert.strictEqual(estimateApogee(preset("Balanced")), balanced.apogee);

// A rocket that cannot lift off reports no max-Q instead of fake air loads.
const ion = preset("Balanced"); ion.engine = "ion";
const ionEst = estimateFlight(ion);
assert.strictEqual(ionEst.apogee, 0);
assert.strictEqual(ionEst.maxQ, 0);

// Delta-v budget: gravity and drag losses are positive and bounded.
assert(balanced.gravityLoss > 0 && balanced.dragLoss > 0, "losses tracked");
assert(balanced.gravityLoss < 3000 && balanced.dragLoss < 3000,
  "losses sane, got " + balanced.gravityLoss + " and " + balanced.dragLoss);

console.log("rocket-builder max-Q and delta-v budget tests passed",
  { balancedKPa: Math.round(balanced.maxQ / 1000),
    speedKPa: Math.round(speed.maxQ / 1000),
    heavyKPa: Math.round(heavy.maxQ / 1000) });

// Propellant mass fraction and mass ratio: the rocket equation inputs.
for (const name of ["Balanced", "Speed demon", "Heavy lifter", "Solid chaos"]) {
  const d = derive(preset(name));
  assert(d.propellantFraction > 0.25 && d.propellantFraction < 0.45,
    name + " propellant fraction in the balanced game band, got " + d.propellantFraction);
  assert(d.propellantVerdict.startsWith("balanced"), name + " verdict balanced");
  // Mass ratio and fraction are two views of the same masses.
  assert(Math.abs(d.massRatio - 1 / (1 - d.propellantFraction)) < 1e-9,
    name + " mass ratio matches fraction");
  assert(Math.abs(d.propellantFraction - d.fuelKg / d.wet) < 1e-12,
    name + " fraction is fuel over wet mass");
  // estimateFlight carries the same numbers for the flight computer.
  const est = estimateFlight(preset(name));
  assert.strictEqual(est.propellantFraction, d.propellantFraction);
  assert.strictEqual(est.massRatio, d.massRatio);
}
// More fuel in the same build raises fraction, mass ratio and delta-v,
// but delta-v grows slower than fuel because it follows the log.
const lowFuel = preset("Balanced"); lowFuel.fuel = 20;
const highFuel = preset("Balanced"); highFuel.fuel = 100;
const dLow = derive(lowFuel), dHigh = derive(highFuel);
assert(dHigh.propellantFraction > dLow.propellantFraction, "more fuel, higher fraction");
assert(dHigh.massRatio > dLow.massRatio && dHigh.dv > dLow.dv, "more fuel, more delta-v");
assert(dLow.propellantVerdict.startsWith("fuel light"),
  "20 percent fuel in Balanced is fuel light, got " + dLow.propellantFraction);
// A wide solid build can go fuel heavy.
const tanker = preset("Balanced");
tanker.body = "wide"; tanker.material = "carbon"; tanker.engine = "solid"; tanker.fuel = 100;
assert(derive(tanker).propellantVerdict.startsWith("fuel heavy"),
  "wide solid tanker is fuel heavy, got " + derive(tanker).propellantFraction);
// Verdict bands at their edges.
assert(propellantFractionVerdict(0.1).startsWith("fuel light"));
assert(propellantFractionVerdict(0.3).startsWith("balanced"));
assert(propellantFractionVerdict(0.6).startsWith("fuel heavy"));

console.log("rocket-builder propellant fraction tests passed",
  { balancedPct: Math.round(balanced.propellantFraction * 100),
    balancedMassRatio: Number(balanced.massRatio.toFixed(2)) });
