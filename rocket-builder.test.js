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
const { PRESETS, estimateFlight, estimateApogee, derive, propellantFractionVerdict, peakGLoadVerdict, speedOfSound, ambientTempK, stagnationTempC, heatingVerdict, stabilityMarginVerdict } =
  eval(html.slice(start, end) +
    "\n;({ PRESETS, estimateFlight, estimateApogee, derive, propellantFractionVerdict, peakGLoadVerdict, speedOfSound, ambientTempK, stagnationTempC, heatingVerdict, stabilityMarginVerdict })");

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

// Peak g at burnout: burn time was already displayed, so this adds what
// the end of the burn feels like. Same thrust, dry mass only.
for (const name of ["Balanced", "Speed demon", "Heavy lifter", "Solid chaos"]) {
  const d = derive(preset(name));
  assert(d.peakG > d.twr, name + " peak g exceeds liftoff thrust to weight");
  assert(Math.abs(d.peakG - d.eng.thrust / (d.dry * 9.81)) < 1e-9,
    name + " peak g is thrust over dry weight");
  assert.strictEqual(d.burnoutTwr, d.peakG);
  const est = estimateFlight(preset(name));
  assert.strictEqual(est.peakG, d.peakG);
  assert.strictEqual(est.burnTime, d.burnTime);
}
const dBalanced = derive(preset("Balanced"));
assert(dBalanced.peakG > 3 && dBalanced.peakG < 4,
  "balanced peak g in crewed range, got " + dBalanced.peakG);
assert(derive(preset("Speed demon")).peakG > 5, "speed demon peaks hard");
assert(derive(preset("Solid chaos")).peakG > derive(preset("Speed demon")).peakG,
  "solid chaos peaks hardest and cannot throttle down");
assert(derive(preset("Heavy lifter")).peakG < dBalanced.peakG,
  "gentle hydrolox heavy lifter peaks lower");
// Less fuel does not change peak g, it only arrives sooner, because
// burnout mass is the dry rocket either way. Burn time does change.
const lessFuel = preset("Balanced"); lessFuel.fuel = 30;
assert(Math.abs(derive(lessFuel).peakG - dBalanced.peakG) < 1e-9);
assert(derive(lessFuel).burnTime < dBalanced.burnTime);
assert(peakGLoadVerdict(1.5).startsWith("gentle"));
assert(peakGLoadVerdict(3.2).startsWith("firm"));
assert(peakGLoadVerdict(4.2).startsWith("heavy"));
assert(peakGLoadVerdict(7).startsWith("crushing"));

console.log("rocket-builder peak g at burnout tests passed",
  { balancedG: Number(dBalanced.peakG.toFixed(1)),
    solidG: Number(derive(preset("Solid chaos")).peakG.toFixed(1)) });

// Burnout state estimate: speed and altitude when fuel runs out, plus
// how much of apogee is coast after that. Straight line estimate.
for (const name of ["Balanced", "Speed demon", "Heavy lifter", "Solid chaos"]) {
  const est = estimateFlight(preset(name));
  assert(est.burnoutSpeed > 0, name + " burnout speed positive");
  assert(est.burnoutAlt > 0 && est.burnoutAlt < est.apogee,
    name + " burnout below apogee");
  assert(Math.abs(est.burnoutAlt + est.coastGain - est.apogee) < 1,
    name + " burnout altitude plus coast gain equals apogee");
  assert(Math.abs(est.burnoutTime - est.burnTime) < 1,
    name + " burnout time matches burn time, got " + est.burnoutTime +
    " vs " + est.burnTime);
}
assert(balanced.burnoutSpeed > 500 && balanced.burnoutSpeed < 750,
  "balanced burnout speed sane, got " + balanced.burnoutSpeed);
assert(speed.burnoutSpeed > balanced.burnoutSpeed,
  "speed demon burns out faster than balanced");
assert(heavy.burnoutSpeed < balanced.burnoutSpeed &&
  heavy.burnoutAlt > balanced.burnoutAlt,
  "gentle heavy lifter burns long and slow, so burnout is higher but slower");
assert(speed.coastGain > balanced.coastGain,
  "speed demon coasts further after burnout");
// Less fuel burns out sooner, lower and slower.
const lowFuelEst = estimateFlight(lowFuel);
assert(lowFuelEst.burnoutSpeed < balanced.burnoutSpeed &&
  lowFuelEst.burnoutAlt < balanced.burnoutAlt &&
  lowFuelEst.burnoutTime < balanced.burnoutTime,
  "less fuel means an earlier, lower, slower burnout");
// A rocket that cannot lift off has no burnout state, not fake numbers.
assert.strictEqual(ionEst.burnoutSpeed, null);
assert.strictEqual(ionEst.burnoutAlt, null);
assert.strictEqual(ionEst.coastGain, null);

console.log("rocket-builder burnout state tests passed",
  { balancedBurnoutMs: Math.round(balanced.burnoutSpeed),
    balancedBurnoutKm: Number((balanced.burnoutAlt / 1000).toFixed(1)),
    balancedCoastKm: Number((balanced.coastGain / 1000).toFixed(1)),
    speedBurnoutMs: Math.round(speed.burnoutSpeed) });

// Peak Mach prediction: speed of sound drops with altitude, so Mach
// is not just top speed divided by 340.
assert(speedOfSound(0) > 338 && speedOfSound(0) < 342, "sea level sound speed sane");
assert(speedOfSound(11000) > 292 && speedOfSound(11000) < 298,
  "sound speed at 11 km near 295 m/s, got " + speedOfSound(11000));
assert(speedOfSound(5000) < speedOfSound(0), "colder air up high, slower sound");
assert.strictEqual(speedOfSound(30000), speedOfSound(11000),
  "approximation holds temperature flat above 11 km, as documented");
for (const name of ["Balanced", "Speed demon", "Heavy lifter", "Solid chaos"]) {
  const est = estimateFlight(preset(name));
  assert(est.peakMach > 1, name + " goes supersonic in the estimate");
  assert(est.machOneAlt !== null && est.machOneAlt > 0 &&
    est.machOneAlt < est.peakMachAlt,
    name + " crosses Mach 1 below its peak Mach altitude");
  assert(est.peakMachAlt <= est.apogee, name + " peak Mach at or below apogee");
}
assert(balanced.peakMach > 1.9 && balanced.peakMach < 2.3,
  "balanced peaks near Mach 2.1, got " + balanced.peakMach);
assert(speed.peakMach > balanced.peakMach, "speed demon peaks at higher Mach");
assert(heavy.peakMach < balanced.peakMach, "gentle heavy lifter peaks lower");
// Heavy lifter burnout speed would be barely supersonic at sea level
// sound speed, but up at burnout altitude it is clearly supersonic,
// which is the altitude effect this readout exists to show.
assert(heavy.burnoutSpeed / speedOfSound(0) < heavy.peakMach,
  "altitude raises Mach for the same speed");
// Little fuel stays subsonic and never crosses Mach 1.
const lowFuelMach = estimateFlight(lowFuel);
assert(lowFuelMach.peakMach < 1 && lowFuelMach.machOneAlt === null,
  "low fuel build stays subsonic, got Mach " + lowFuelMach.peakMach);
// A rocket that cannot lift off has no Mach number to report.
assert.strictEqual(ionEst.peakMach, 0);
assert.strictEqual(ionEst.machOneAlt, null);

console.log("rocket-builder peak Mach tests passed",
  { balancedMach: Number(balanced.peakMach.toFixed(2)),
    balancedMachOneKm: Number((balanced.machOneAlt / 1000).toFixed(1)),
    speedMach: Number(speed.peakMach.toFixed(2)),
    heavyMach: Number(heavy.peakMach.toFixed(2)) });

// Aerodynamic heating: peak supersonic nose stagnation temperature.
// Stagnation temperature is ambient times (1 + 0.2 * Mach squared).
assert(Math.abs(stagnationTempC(0, 0) - 15) < 0.1, "still air at sea level is just ambient");
assert(Math.abs(stagnationTempC(1, 0) - 72.6) < 0.5, "Mach 1 at sea level heats the nose");
assert(Math.abs(stagnationTempC(2, 0) - 245.5) < 1, "Mach 2 at sea level is properly hot");
assert(stagnationTempC(2, 11000) < stagnationTempC(2, 0),
  "same Mach up high starts from freezing air, so the nose stays cooler");
assert(Math.abs(ambientTempK(11000) - 216.65) < 0.1, "standard atmosphere at 11 km");
for (const name of ["Balanced", "Speed demon", "Heavy lifter", "Solid chaos"]) {
  const est = estimateFlight(preset(name));
  assert(est.peakHeatC !== null, name + " goes supersonic, so heating is tracked");
  assert(est.peakHeatAlt >= est.machOneAlt, name + " peak heating is in supersonic flight");
  assert(est.heatingVerdict === heatingVerdict(est.peakHeatC), name + " verdict matches");
}
assert(balanced.peakHeatC > 110 && balanced.peakHeatC < 170,
  "balanced peak nose heat near 137 C, got " + balanced.peakHeatC);
assert(speed.peakHeatC > 300, "speed demon trips the nose heating warning, got " + speed.peakHeatC);
assert(speed.peakHeatC > balanced.peakHeatC, "higher Mach, hotter nose");
// Heavy lifter goes supersonic only in freezing air, so its nose peak
// stays near room temperature despite Mach 1.27. That contrast is the
// point of tracking heating separately from Mach.
assert(heavy.peakMach > 1 && heavy.peakHeatC < 40,
  "heavy lifter supersonic but cold, got " + heavy.peakHeatC + " C");
// Subsonic and no liftoff builds report no supersonic heating.
assert.strictEqual(lowFuelMach.peakHeatC, null);
assert.strictEqual(ionEst.peakHeatC, null);
assert(heatingVerdict(30).startsWith("mild"));
assert(heatingVerdict(100).startsWith("warm"));
assert(heatingVerdict(200).startsWith("hot"));
assert(heatingVerdict(400).startsWith("extreme"));

console.log("rocket-builder aerodynamic heating tests passed",
  { balancedHeatC: Math.round(balanced.peakHeatC),
    balancedHeatKm: Number((balanced.peakHeatAlt / 1000).toFixed(1)),
    speedHeatC: Math.round(speed.peakHeatC),
    heavyHeatC: Math.round(heavy.peakHeatC) });

// Payload fraction: nose section mass as a share of liftoff mass.
// Real orbital payloads are only a few percent of liftoff mass.
{
  const { payloadFractionVerdict: verdict } =
    eval(html.slice(start, end) + "\n;({ payloadFractionVerdict })");
  for (const name of ["Balanced", "Speed demon", "Heavy lifter", "Solid chaos"]) {
    const d = derive(preset(name));
    assert(Math.abs(d.payloadFraction - d.payloadKg / d.wet) < 1e-12,
      name + " payload fraction is payload over wet mass");
    assert(d.payloadFraction > 0.02 && d.payloadFraction <= 0.06,
      name + " payload share in the few percent band, got " + d.payloadFraction);
    assert(d.payloadVerdict.startsWith("in the few percent"), name + " verdict");
    const est = estimateFlight(preset(name));
    assert.strictEqual(est.payloadFraction, d.payloadFraction);
    assert.strictEqual(est.payloadKg, d.payloadKg);
  }
  assert(Math.abs(dBalanced.payloadKg - 120) < 1e-9, "balanced pointed nose is 120 kg");
  // A crew capsule is a much bigger payload share than a pointed nose.
  const capsule = preset("Balanced"); capsule.nose = "capsule";
  const dCapsule = derive(capsule);
  assert(dCapsule.payloadKg > dBalanced.payloadKg, "capsule payload heavier");
  assert(dCapsule.payloadFraction > 0.09 && dCapsule.payloadFraction <= 0.12,
    "capsule share generous, got " + dCapsule.payloadFraction);
  // Material scales payload like the rest of the structure, and
  // burning off the fuel choice (less fuel loaded) raises the share.
  const carbon = preset("Balanced"); carbon.material = "carbon";
  assert(derive(carbon).payloadKg < dBalanced.payloadKg, "carbon payload lighter");
  assert(derive(lowFuel).payloadFraction > dBalanced.payloadFraction,
    "less fuel loaded, payload is a bigger share of liftoff mass");
  // Steel capsule with no fuel trips the payload heavy band.
  const heavyPayload = preset("Balanced");
  heavyPayload.nose = "capsule"; heavyPayload.material = "steel"; heavyPayload.fuel = 0;
  assert(derive(heavyPayload).payloadVerdict.startsWith("payload heavy"));
  assert(verdict(0.01).startsWith("tiny"));
  assert(verdict(0.04).startsWith("in the few percent"));
  assert(verdict(0.09).startsWith("generous"));
  assert(verdict(0.2).startsWith("payload heavy"));
  console.log("rocket-builder payload fraction tests passed",
    { balancedPct: Number((dBalanced.payloadFraction * 100).toFixed(1)),
      capsulePct: Number((dCapsule.payloadFraction * 100).toFixed(1)) });
}

// Static stability margin in calibers: center of pressure behind
// center of gravity, measured in body diameters. Game scale
// component estimate, not a Barrowman calculation.
{
  // Three presets sit in the 1 to 2 caliber band model rockets aim
  // for. Solid chaos has no fins, so its pressure center is far ahead
  // of its gravity center and the margin is deeply negative.
  for (const name of ["Balanced", "Speed demon", "Heavy lifter"]) {
    const d = derive(preset(name));
    assert(d.stabilityMarginCal >= 1 && d.stabilityMarginCal <= 2,
      name + " margin in the stable band, got " + d.stabilityMarginCal);
    assert(d.cpFromNosePct > d.cgFromNosePct,
      name + " pressure center behind gravity center");
    assert(d.stabilityMarginVerdict.startsWith("stable"), name + " verdict stable");
    const est = estimateFlight(preset(name));
    assert.strictEqual(est.stabilityMarginCal, d.stabilityMarginCal);
    assert.strictEqual(est.stabilityMarginBurnoutCal, d.stabilityMarginBurnoutCal);
  }
  assert(Math.abs(dBalanced.stabilityMarginCal - 1.18) < 0.02,
    "balanced margin near 1.18 calibers, got " + dBalanced.stabilityMarginCal);
  const chaos = derive(preset("Solid chaos"));
  assert(chaos.stabilityMarginCal < -2, "finless margin deeply negative");
  assert(chaos.cpFromNosePct < chaos.cgFromNosePct,
    "finless pressure center ahead of gravity center");
  assert(chaos.stabilityMarginVerdict.startsWith("unstable"));
  // Fins are what pull the pressure center aft: removing them from
  // Balanced flips the margin negative, delta fins raise it.
  const noFins = preset("Balanced"); noFins.fins = "none";
  assert(derive(noFins).stabilityMarginCal < 0, "no fins, negative margin");
  const delta = preset("Balanced"); delta.fins = "delta";
  assert(derive(delta).stabilityMarginCal > dBalanced.stabilityMarginCal,
    "bigger fins, bigger margin");
  assert(derive(delta).cpFromNosePct > dBalanced.cpFromNosePct,
    "bigger fins pull pressure center aft");
  // A wide body measures the same physical gap in bigger calibers,
  // so the margin number drops into the marginal band even though
  // nothing about the fins changed.
  const wide = preset("Balanced"); wide.body = "wide";
  const dWide = derive(wide);
  assert(dWide.stabilityMarginCal < 1 && dWide.stabilityMarginCal > 0,
    "wide body margin marginal, got " + dWide.stabilityMarginCal);
  assert(dWide.stabilityMarginVerdict.startsWith("marginal"));
  // Burning fuel moves the gravity center, so liftoff and burnout
  // margins differ, and with no fuel loaded they must agree.
  assert(Math.abs(dBalanced.stabilityMarginCal -
    dBalanced.stabilityMarginBurnoutCal) > 0.01,
    "fuel burn shifts the margin");
  const dryTank = preset("Balanced"); dryTank.fuel = 0;
  const dDryTank = derive(dryTank);
  assert(Math.abs(dDryTank.stabilityMarginCal -
    dDryTank.stabilityMarginBurnoutCal) < 1e-9,
    "no fuel, liftoff margin equals burnout margin");
  // A long body with delta fins overshoots into overstable.
  const longDelta = preset("Balanced");
  longDelta.body = "long"; longDelta.fins = "delta";
  assert(derive(longDelta).stabilityMarginCal > 2, "long delta overstable");
  assert(derive(longDelta).stabilityMarginVerdict.startsWith("overstable"));
  assert(stabilityMarginVerdict(-0.5).startsWith("unstable"));
  assert(stabilityMarginVerdict(0.5).startsWith("marginal"));
  assert(stabilityMarginVerdict(1.5).startsWith("stable"));
  assert(stabilityMarginVerdict(2.5).startsWith("overstable"));
  console.log("rocket-builder stability margin tests passed",
    { balancedCal: Number(dBalanced.stabilityMarginCal.toFixed(2)),
      balancedBurnoutCal: Number(dBalanced.stabilityMarginBurnoutCal.toFixed(2)),
      chaosCal: Number(chaos.stabilityMarginCal.toFixed(2)),
      heavyCal: Number(derive(preset("Heavy lifter")).stabilityMarginCal.toFixed(2)) });
}

// Orbital speed share: peak speed against circular orbit speed at
// apogee altitude. Getting high is not staying up, because orbit is
// mostly sideways speed near 7.9 km/s at these altitudes.
{
  const api = eval(html.slice(start, end) +
    "\n;({ circularOrbitSpeed, orbitalShareVerdict })");
  // Circular orbit speed barely falls across game altitudes, and at
  // ISS altitude near 420 km it is about 7.66 km/s.
  assert(Math.abs(api.circularOrbitSpeed(0) - 7910) < 5);
  assert(Math.abs(api.circularOrbitSpeed(420000) - 7661) < 5);
  assert(api.circularOrbitSpeed(100000) < api.circularOrbitSpeed(0),
    "orbit speed falls slowly with altitude");
  for (const name of ["Balanced", "Speed demon", "Heavy lifter", "Solid chaos"]) {
    const est = estimateFlight(preset(name));
    assert(est.peakSpeed > 0 && est.peakSpeedAlt <= est.apogee,
      name + " peak speed on the way up");
    assert(Math.abs(est.orbitSpeedAtApogee -
      api.circularOrbitSpeed(est.apogee)) < 1e-9,
      name + " orbit speed taken at apogee altitude");
    assert(Math.abs(est.orbitalShare -
      est.peakSpeed / est.orbitSpeedAtApogee) < 1e-12,
      name + " share is peak over orbit speed");
    // Every preset is a sounding rocket flight on speed, even the
    // one named Speed demon. That gap is the lesson of the readout.
    assert(est.orbitalShare < 0.15, name + " well short of orbital speed");
    assert(est.orbitalShareVerdict.startsWith("a sounding rocket"));
  }
  // Balanced peaks near 623 m/s at burnout, about 7.9 percent of the
  // roughly 7.89 km/s orbit speed at its 32 km apogee.
  assert(Math.abs(balanced.peakSpeed - balanced.burnoutSpeed) < 1,
    "peak speed arrives at burnout for Balanced");
  assert(balanced.orbitalShare > 0.07 && balanced.orbitalShare < 0.09,
    "balanced share near 7.9 percent, got " + balanced.orbitalShare);
  assert(speed.orbitalShare > balanced.orbitalShare,
    "speed demon closes a little of the gap");
  assert(heavy.orbitalShare < balanced.orbitalShare,
    "gentle heavy lifter is farther from orbit on speed");
  // Less fuel means less peak speed and a smaller share.
  assert(lowFuelEst.orbitalShare < balanced.orbitalShare);
  // No liftoff means no share to report, not a fake zero percent.
  assert.strictEqual(ionEst.orbitalShare, null);
  assert.strictEqual(ionEst.orbitSpeedAtApogee, null);
  assert(api.orbitalShareVerdict(0.08).startsWith("a sounding rocket"));
  assert(api.orbitalShareVerdict(0.3).startsWith("fast"));
  assert(api.orbitalShareVerdict(0.6).startsWith("a large share"));
  assert(api.orbitalShareVerdict(0.95).startsWith("near orbital speed"));
  console.log("rocket-builder orbital speed share tests passed",
    { balancedSharePct: Number((balanced.orbitalShare * 100).toFixed(1)),
      balancedPeakMs: Math.round(balanced.peakSpeed),
      orbitSpeedKms: Number((balanced.orbitSpeedAtApogee / 1000).toFixed(2)),
      speedSharePct: Number((speed.orbitalShare * 100).toFixed(1)) });
}

// Ballistic coefficient: mass over Cd times frontal area, at liftoff
// and burnout. Drag coefficient alone rates the shape, this rates
// how much drag matters to this rocket, since drag deceleration is
// dynamic pressure divided by ballistic coefficient.
{
  const api = eval(html.slice(start, end) +
    "\n;({ ballisticCoefficientVerdict })");
  for (const name of ["Balanced", "Speed demon", "Heavy lifter", "Solid chaos"]) {
    const d = derive(preset(name));
    assert(Math.abs(d.ballisticCoefficient - d.wet / (d.cd * d.area)) < 1e-9,
      name + " liftoff coefficient is wet mass over CdA");
    assert(Math.abs(d.ballisticCoefficientDry - d.dry / (d.cd * d.area)) < 1e-9,
      name + " burnout coefficient is dry mass over CdA");
    // Fuel burning off lowers the coefficient, so the same air
    // slows the lighter rocket more near burnout.
    assert(d.ballisticCoefficientDry < d.ballisticCoefficient,
      name + " coefficient falls as fuel burns");
    assert(Math.abs(d.ballisticCoefficientDry / d.ballisticCoefficient -
      d.dry / d.wet) < 1e-12, name + " drop tracks the mass ratio");
    const est = estimateFlight(preset(name));
    assert.strictEqual(est.ballisticCoefficient, d.ballisticCoefficient);
    assert.strictEqual(est.ballisticCoefficientDry, d.ballisticCoefficientDry);
  }
  // Preset spread is the lesson: Heavy lifter is the heaviest build
  // yet the draggiest for its mass, because its wide body pushes so
  // much air, while slim Speed demon shrugs drag off.
  const dSpeed = derive(preset("Speed demon"));
  const dHeavy = derive(preset("Heavy lifter"));
  assert(Math.abs(dBalanced.ballisticCoefficient - 7370) < 5,
    "balanced near 7370 kg/m2, got " + dBalanced.ballisticCoefficient);
  assert(Math.abs(dBalanced.ballisticCoefficientDry - 4621) < 5);
  assert(dSpeed.ballisticCoefficient > 2 * dBalanced.ballisticCoefficient,
    "speed demon more than twice as slippery for its mass");
  assert(dHeavy.wet > dBalanced.wet &&
    dHeavy.ballisticCoefficient < dBalanced.ballisticCoefficient / 2,
    "heaviest preset still has the lowest coefficient");
  assert(dBalanced.ballisticCoefficientVerdict.startsWith("balanced punch"));
  assert(dSpeed.ballisticCoefficientVerdict.startsWith("very slippery"));
  assert(dHeavy.ballisticCoefficientVerdict.startsWith("draggy"));
  // More fuel raises the liftoff coefficient but cannot change the
  // burnout one, because at burnout the fuel is gone either way.
  assert(dHigh.ballisticCoefficient > dLow.ballisticCoefficient,
    "more fuel, higher liftoff coefficient");
  assert(Math.abs(dHigh.ballisticCoefficientDry -
    dLow.ballisticCoefficientDry) < 1e-9,
    "burnout coefficient ignores fuel load");
  // A wider body on the same build drops the coefficient hard,
  // because frontal area grows with diameter squared.
  const wideCfg = preset("Balanced"); wideCfg.body = "wide";
  const wideBeta = derive(wideCfg);
  assert(wideBeta.ballisticCoefficient < dBalanced.ballisticCoefficient,
    "wide body, lower coefficient");
  assert(api.ballisticCoefficientVerdict(2000).startsWith("draggy"));
  assert(api.ballisticCoefficientVerdict(7000).startsWith("balanced punch"));
  assert(api.ballisticCoefficientVerdict(15000).startsWith("very slippery"));
  console.log("rocket-builder ballistic coefficient tests passed",
    { balancedKgM2: Math.round(dBalanced.ballisticCoefficient),
      balancedBurnoutKgM2: Math.round(dBalanced.ballisticCoefficientDry),
      speedKgM2: Math.round(dSpeed.ballisticCoefficient),
      heavyKgM2: Math.round(dHeavy.ballisticCoefficient) });
}

// Fin loading: liftoff mass per square metre of estimated fin area,
// plus fin area as a share of frontal area. Fin area is a game scale
// estimate from the drawn proportions, four fins assumed, triangular
// small and delta fins, rectangular grid fins.
{
  const api = eval(html.slice(start, end) +
    "\n;({ finLoadingVerdict })");
  for (const name of ["Balanced", "Speed demon", "Heavy lifter"]) {
    const d = derive(preset(name));
    assert(d.finArea > 0, name + " has fin area");
    assert(Math.abs(d.finLoading - d.wet / d.finArea) < 1e-9,
      name + " loading is wet mass over fin area");
    assert(Math.abs(d.finAreaShareFrontal - d.finArea / d.area) < 1e-12,
      name + " share is fin area over frontal area");
    const est = estimateFlight(preset(name));
    assert.strictEqual(est.finLoading, d.finLoading);
    assert.strictEqual(est.finArea, d.finArea);
  }
  // Balanced: about 3.52 m2 of small fin carrying 2935 kg, near
  // 834 kg/m2, fin area about 265 percent of frontal area.
  assert(Math.abs(dBalanced.finArea - 3.52) < 0.01,
    "balanced fin area near 3.52 m2, got " + dBalanced.finArea);
  assert(Math.abs(dBalanced.finLoading - 834) < 2,
    "balanced fin loading near 834 kg/m2, got " + dBalanced.finLoading);
  assert(Math.abs(dBalanced.finAreaShareFrontal - 2.65) < 0.02);
  assert(dBalanced.finLoadingVerdict.startsWith("balanced"));
  // Heavy lifter is the heaviest preset, yet its big delta fins are
  // the most lightly loaded, near 345 kg/m2 on about 11.06 m2. That
  // is the lesson: fin size only matters against the mass it carries.
  const dHeavyFin = derive(preset("Heavy lifter"));
  const dSpeedFin = derive(preset("Speed demon"));
  assert(dHeavyFin.wet > dBalanced.wet &&
    dHeavyFin.finLoading < dBalanced.finLoading / 2,
    "heaviest preset still has the lightest fin loading");
  assert(Math.abs(dHeavyFin.finLoading - 345) < 2);
  assert(dHeavyFin.finLoadingVerdict.startsWith("lightly loaded"));
  assert(Math.abs(dSpeedFin.finLoading - 816) < 2);
  // No fins means zero area and a null loading, not a fake number.
  const chaosFin = derive(preset("Solid chaos"));
  assert.strictEqual(chaosFin.finArea, 0);
  assert.strictEqual(chaosFin.finLoading, null);
  assert(chaosFin.finLoadingVerdict.startsWith("no fins"));
  assert.strictEqual(estimateFlight(preset("Solid chaos")).finLoading, null);
  // Bigger fins on the same build add area and cut the loading, even
  // though the bigger fins also add mass.
  const deltaCfg = preset("Balanced"); deltaCfg.fins = "delta";
  const dDelta = derive(deltaCfg);
  assert(dDelta.finArea > 2 * dBalanced.finArea, "delta fins more than double fin area");
  assert(dDelta.finLoading < dBalanced.finLoading / 2,
    "delta fins more than halve fin loading, got " + dDelta.finLoading);
  // More fuel on the same fins raises loading, because liftoff mass
  // rises while fin area does not.
  assert(dHigh.finLoading > dLow.finLoading,
    "more fuel, heavier fin loading");
  assert(Math.abs(dHigh.finArea - dLow.finArea) < 1e-12,
    "fuel load does not change fin area");
  // A heavy steel wide build on small fins trips the heavily loaded
  // band that drives the flight computer warning.
  const monsterCfg = {nose:"capsule", body:"wide", material:"steel",
    engine:"solid", fins:"small", control:"rcs", fuel:100, color:0, chute:true};
  const dMonster = derive(monsterCfg);
  assert(dMonster.finLoading > 900,
    "steel wide small fin build is heavily loaded, got " + dMonster.finLoading);
  assert(dMonster.finLoadingVerdict.startsWith("heavily loaded"));
  assert(api.finLoadingVerdict(null).startsWith("no fins"));
  assert(api.finLoadingVerdict(300).startsWith("lightly loaded"));
  assert(api.finLoadingVerdict(600).startsWith("balanced"));
  assert(api.finLoadingVerdict(1200).startsWith("heavily loaded"));
  console.log("rocket-builder fin loading tests passed",
    { balancedKgM2: Math.round(dBalanced.finLoading),
      balancedFinAreaM2: Number(dBalanced.finArea.toFixed(2)),
      balancedSharePct: Math.round(dBalanced.finAreaShareFrontal * 100),
      heavyKgM2: Math.round(dHeavyFin.finLoading),
      speedKgM2: Math.round(dSpeedFin.finLoading),
      deltaOnBalancedKgM2: Math.round(dDelta.finLoading) });
}

// Tower clearance: time and speed to climb one body length off the
// pad, from constant liftoff acceleration (thrust to weight minus 1)
// times gravity. Thrust to weight alone does not say this, because a
// longer rocket has farther to climb before it is clear.
{
  const api = eval(html.slice(start, end) +
    "\n;({ towerClearanceVerdict })");
  for (const name of ["Balanced", "Speed demon", "Heavy lifter", "Solid chaos"]) {
    const d = derive(preset(name));
    assert(d.towerClearTime > 0, name + " clears the tower");
    // Speed and time agree through the liftoff acceleration.
    assert(Math.abs(d.towerClearSpeed -
      (d.twr - 1) * 9.81 * d.towerClearTime) < 1e-9,
      name + " clearance speed matches acceleration times time");
    const est = estimateFlight(preset(name));
    assert.strictEqual(est.towerClearTime, d.towerClearTime);
    assert.strictEqual(est.towerClearSpeed, d.towerClearSpeed);
  }
  // Balanced: thrust to weight about 2.15, clears its 9.4 m body in
  // about 1.29 s reaching about 14.6 m/s, a healthy clearance.
  const dBalTower = derive(preset("Balanced"));
  assert(Math.abs(dBalTower.towerClearTime - 1.29) < 0.02,
    "balanced tower clearance near 1.29 s, got " + dBalTower.towerClearTime);
  assert(Math.abs(dBalTower.towerClearSpeed - 14.6) < 0.2);
  assert(dBalTower.towerClearanceVerdict.startsWith("healthy"));
  // Speed demon and Solid chaos punch clear in well under a second.
  assert(derive(preset("Speed demon")).towerClearTime < 0.8);
  assert(derive(preset("Speed demon")).towerClearanceVerdict.startsWith("brisk"));
  assert(derive(preset("Solid chaos")).towerClearTime < 0.8);
  // Heavy lifter is the lesson: thrust to weight about 1.39 still
  // lifts off, but clearance takes about 2.17 s at only about
  // 8.3 m/s, slow enough for a gust to matter, so it trips the
  // flight computer warning band.
  const dHeavyTower = derive(preset("Heavy lifter"));
  assert(Math.abs(dHeavyTower.towerClearTime - 2.17) < 0.02,
    "heavy tower clearance near 2.17 s, got " + dHeavyTower.towerClearTime);
  assert(Math.abs(dHeavyTower.towerClearSpeed - 8.3) < 0.2);
  assert(dHeavyTower.towerClearanceVerdict.startsWith("slow"));
  assert(dHeavyTower.towerClearTime > 2, "heavy lifter trips the slow warning");
  // A longer body on the same build takes longer to clear, because
  // there is more rocket to get past the tower.
  const longCfg = preset("Balanced"); longCfg.body = "long";
  assert(derive(longCfg).towerClearTime > dBalTower.towerClearTime,
    "longer body clears slower");
  // More fuel on the same build lowers thrust to weight and slows
  // the clearance.
  assert(dHigh.towerClearTime > dLow.towerClearTime,
    "more fuel, slower tower clearance");
  // A steel Heavy lifter barely lifts and wallows beside the tower.
  const steelCfg = preset("Heavy lifter"); steelCfg.material = "steel";
  const dSteel = derive(steelCfg);
  assert(dSteel.towerClearTime > 3,
    "steel heavy lifter very slow clearance, got " + dSteel.towerClearTime);
  assert(dSteel.towerClearanceVerdict.startsWith("very slow"));
  // No liftoff means nulls and a plain verdict, not a fake time.
  const ionCfg = preset("Balanced"); ionCfg.engine = "ion";
  const dIon = derive(ionCfg);
  assert.strictEqual(dIon.towerClearTime, null);
  assert.strictEqual(dIon.towerClearSpeed, null);
  assert(dIon.towerClearanceVerdict.startsWith("no liftoff"));
  assert.strictEqual(estimateFlight(ionCfg).towerClearTime, null);
  assert(api.towerClearanceVerdict(null).startsWith("no liftoff"));
  assert(api.towerClearanceVerdict(0.7).startsWith("brisk"));
  assert(api.towerClearanceVerdict(1.5).startsWith("healthy"));
  assert(api.towerClearanceVerdict(2.5).startsWith("slow"));
  assert(api.towerClearanceVerdict(4).startsWith("very slow"));
  console.log("rocket-builder tower clearance tests passed",
    { balancedS: Number(dBalTower.towerClearTime.toFixed(2)),
      balancedMs: Number(dBalTower.towerClearSpeed.toFixed(1)),
      heavyS: Number(dHeavyTower.towerClearTime.toFixed(2)),
      heavyMs: Number(dHeavyTower.towerClearSpeed.toFixed(1)),
      speedS: Number(derive(preset("Speed demon")).towerClearTime.toFixed(2)) });
}

// Ballistic fall speed if the parachute never opens: terminal velocity
// of the dry rocket nose first at sea level density, sqrt(2 m g /
// (rho Cd A)). Landing speed under canopy alone does not say what the
// canopy is saving the rocket from. Upper bound estimate, because
// tumbling raises drag and the constant drag coefficient is rough
// near Mach 1.
{
  const api = eval(html.slice(start, end) +
    "\n;({ ballisticFallVerdict })");
  for (const name of ["Balanced", "Speed demon", "Heavy lifter", "Solid chaos"]) {
    const d = derive(preset(name));
    // The fall speed is the terminal velocity formula on the dry
    // mass, drag coefficient and frontal area the estimate already uses.
    const expected = Math.sqrt(2 * d.dry * 9.81 / (1.225 * d.cd * d.area));
    assert(Math.abs(d.ballisticFallMs - expected) < 1e-9,
      name + " ballistic fall matches terminal velocity formula");
    assert(Math.abs(d.ballisticFallKmh - d.ballisticFallMs * 3.6) < 1e-9,
      name + " km/h conversion");
    assert(Math.abs(d.ballisticFallMultiple -
      d.ballisticFallMs / d.landingMs) < 1e-9,
      name + " multiple matches fall over landing speed");
    // Every preset arrives at least ten times faster with no canopy.
    assert(d.ballisticFallMultiple > 10,
      name + " canopy cuts fall speed by more than ten times");
    const est = estimateFlight(preset(name));
    assert.strictEqual(est.ballisticFallMs, d.ballisticFallMs);
    assert.strictEqual(est.ballisticFallMultiple, d.ballisticFallMultiple);
  }
  // Balanced: about 272 m/s nose first against 10.6 m/s under canopy,
  // roughly 26 times faster, a near sonic crash.
  const dBalFall = derive(preset("Balanced"));
  assert(Math.abs(dBalFall.ballisticFallMs - 272) < 2,
    "balanced ballistic fall near 272 m/s, got " + dBalFall.ballisticFallMs);
  assert(Math.abs(dBalFall.ballisticFallMultiple - 25.6) < 0.3);
  assert(dBalFall.ballisticFallVerdict.startsWith("near sonic"));
  // Speed demon is the lesson in the other direction: the slim, sleek
  // build that shrugs off drag on the way up also shrugs it off on the
  // way down, near 447 m/s, about 46 times its landing speed. That is
  // past Mach 1 at sea level, where the constant drag coefficient
  // estimate is only an upper bound, and the verdict says so.
  const dSpeedFall = derive(preset("Speed demon"));
  assert(Math.abs(dSpeedFall.ballisticFallMs - 447) < 3,
    "speed demon ballistic fall near 447 m/s, got " + dSpeedFall.ballisticFallMs);
  assert(dSpeedFall.ballisticFallMultiple > 40);
  assert(dSpeedFall.ballisticFallVerdict.startsWith("supersonic scale"));
  // Heavy lifter is the heaviest preset yet falls slowest, near
  // 160 m/s, because its wide draggy body pushes so much air. Mass
  // alone does not set fall speed, mass against drag area does.
  const dHeavyFall = derive(preset("Heavy lifter"));
  assert(dHeavyFall.dry > dBalFall.dry &&
    dHeavyFall.ballisticFallMs < dBalFall.ballisticFallMs,
    "heaviest preset falls slowest");
  assert(Math.abs(dHeavyFall.ballisticFallMs - 160) < 2);
  assert(dHeavyFall.ballisticFallVerdict.startsWith("high speed"));
  // Solid chaos flies with no parachute at all, so this is not a
  // hypothetical for it: about 275 m/s at touchdown.
  const dChaosFall = derive(preset("Solid chaos"));
  assert(Math.abs(dChaosFall.ballisticFallMs - 275) < 2);
  // A draggier nose on the same build slows the fall, and a heavier
  // material speeds it up, both through the same formula.
  const bluntCfg = preset("Balanced"); bluntCfg.nose = "capsule";
  assert(derive(bluntCfg).ballisticFallMs < dBalFall.ballisticFallMs,
    "blunter nose falls slower");
  const steelCfg2 = preset("Balanced"); steelCfg2.material = "steel";
  assert(derive(steelCfg2).ballisticFallMs > dBalFall.ballisticFallMs,
    "heavier material falls faster");
  // Fuel load does not change it: the fall happens on dry mass, after
  // the fuel is gone, whatever the tank started with.
  const lowCfg = preset("Balanced"); lowCfg.fuel = 10;
  const highCfg = preset("Balanced"); highCfg.fuel = 100;
  assert(Math.abs(derive(lowCfg).ballisticFallMs -
    derive(highCfg).ballisticFallMs) < 1e-9,
    "fuel load does not change ballistic fall speed");
  assert(api.ballisticFallVerdict(40).startsWith("drag limited"));
  assert(api.ballisticFallVerdict(120).startsWith("high speed"));
  assert(api.ballisticFallVerdict(300).startsWith("near sonic"));
  assert(api.ballisticFallVerdict(450).startsWith("supersonic scale"));
  console.log("rocket-builder ballistic fall tests passed",
    { balancedMs: Math.round(dBalFall.ballisticFallMs),
      balancedMultiple: Number(dBalFall.ballisticFallMultiple.toFixed(1)),
      speedMs: Math.round(dSpeedFall.ballisticFallMs),
      heavyMs: Math.round(dHeavyFall.ballisticFallMs),
      chaosMs: Math.round(dChaosFall.ballisticFallMs) });
}

// Flight time estimate: ascent to apogee plus descent, with descent
// integrating terminal speed through thinning air. Dividing apogee
// by the sea level landing speed would more than double the descent
// time for these presets, because a canopy falls faster up high.
{
  const api = eval(html.slice(start, end) +
    "\n;({ descentTimeVerdict })");
  for (const name of ["Balanced", "Speed demon", "Heavy lifter", "Solid chaos"]) {
    const cfg = preset(name);
    const d = derive(cfg);
    const est = estimateFlight(cfg);
    const v0 = cfg.chute ? d.landingMs : d.ballisticFallMs;
    const expected = 17000 / v0 * (1 - Math.exp(-est.apogee / 17000));
    assert(Math.abs(est.descentTime - expected) < 1e-9,
      name + " descent time matches the thinning air integral");
    assert(est.ascentTime > 0 && est.ascentTime < est.descentTime + 200,
      name + " ascent time sane");
    assert(Math.abs(est.totalFlightTime -
      (est.ascentTime + est.descentTime)) < 1e-9,
      name + " total is ascent plus descent");
    // The naive division is always an overestimate, and a big one
    // from these apogees.
    assert(est.descentTime < est.apogee / v0,
      name + " descent beats the naive sea level division");
  }
  // Balanced: about 109 seconds up, about 22.6 minutes down under
  // canopy, about 24.4 minutes total. The naive division of its
  // 32.3 km apogee by 10.6 m/s would claim about 50 minutes down.
  const estBal = estimateFlight(preset("Balanced"));
  assert(Math.abs(estBal.ascentTime - 109.4) < 2,
    "balanced ascent near 109 s, got " + estBal.ascentTime);
  assert(Math.abs(estBal.descentTime / 60 - 22.6) < 0.3,
    "balanced descent near 22.6 min, got " + estBal.descentTime / 60);
  assert(Math.abs(estBal.totalFlightTime / 60 - 24.4) < 0.3);
  assert(estBal.descentTimeVerdict.startsWith("long float"));
  // Speed demon floats longest, about 26.6 minutes down, and trips
  // the very long band. Heavy lifter comes down sooner, about
  // 18.0 minutes, because it lands faster from a lower apogee.
  const estSpeed = estimateFlight(preset("Speed demon"));
  assert(Math.abs(estSpeed.descentTime / 60 - 26.6) < 0.3);
  assert(estSpeed.descentTimeVerdict.startsWith("very long float"));
  const estHeavy = estimateFlight(preset("Heavy lifter"));
  assert(Math.abs(estHeavy.descentTime / 60 - 18.0) < 0.3);
  assert(estHeavy.descentTime < estBal.descentTime);
  // Solid chaos has no parachute, so descent is ballistic: under a
  // minute down from about 8.3 km, and the verdict says why.
  const estChaos = estimateFlight(preset("Solid chaos"));
  assert(estChaos.descentTime < 60,
    "chaos ballistic descent under a minute, got " + estChaos.descentTime);
  assert(estChaos.descentTimeVerdict.startsWith("ballistic descent"));
  // More fuel means a higher apogee and a longer float down on the
  // same canopy.
  const lowCfg = preset("Balanced"); lowCfg.fuel = 30;
  assert(estimateFlight(lowCfg).descentTime < estBal.descentTime,
    "lower apogee floats down sooner");
  // No liftoff reports nulls instead of a fake flight time.
  const ionCfg = preset("Balanced"); ionCfg.engine = "ion";
  const estIon = estimateFlight(ionCfg);
  assert.strictEqual(estIon.ascentTime, null);
  assert.strictEqual(estIon.descentTime, null);
  assert.strictEqual(estIon.totalFlightTime, null);
  assert(estIon.descentTimeVerdict.startsWith("no liftoff"));
  assert(api.descentTimeVerdict(120, true).startsWith("short float"));
  assert(api.descentTimeVerdict(900, true).startsWith("long float"));
  assert(api.descentTimeVerdict(2000, true).startsWith("very long float"));
  assert(api.descentTimeVerdict(30, false).startsWith("ballistic"));
  assert(api.descentTimeVerdict(null, true).startsWith("no liftoff"));
  console.log("rocket-builder flight time tests passed",
    { balancedAscentS: Math.round(estBal.ascentTime),
      balancedDescentMin: Number((estBal.descentTime / 60).toFixed(1)),
      balancedTotalMin: Number((estBal.totalFlightTime / 60).toFixed(1)),
      speedDescentMin: Number((estSpeed.descentTime / 60).toFixed(1)),
      heavyDescentMin: Number((estHeavy.descentTime / 60).toFixed(1)),
      chaosDescentS: Math.round(estChaos.descentTime) });
}
