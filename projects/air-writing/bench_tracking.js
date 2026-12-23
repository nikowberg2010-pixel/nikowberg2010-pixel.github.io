// Tracking benchmark: simulated fingertip frame streams through the
// version 1 pipeline (replicated faithfully from the old portfolio code)
// and the version 2 Session, under dropped frames, jitter, brief hand
// loss, fast strokes, gesture misreads, and landmark jump outliers.
//
// Metrics per scenario:
//   words     exact word reads after tracking (same v2 recognizer for both,
//             so this isolates tracking, not recognition)
//   strokes   captured stroke count vs true stroke count (fragmentation)
//   coverage  percent of ground truth drawn points within 18 px of ink
//   spurious  percent of captured ink farther than 30 px from any true ink
// Run: node bench_tracking.js
const AW = require('./static/airwriting.js');

// ---------- version 1 pipeline replica ----------
function OldPenController() { this.state = 'up'; this.fistFrames = 0; this.pointFrames = 0; }
OldPenController.prototype.update = function (name) {
  let changed = false;
  if (name === 'fist') {
    this.pointFrames = 0; this.fistFrames++;
    if (this.state === 'down' && this.fistFrames >= 2) { this.state = 'up'; changed = true; }
    else if (this.state === 'down') return { pen: 'pending-up', changed: false };
  } else if (name === 'point') {
    this.fistFrames = 0; this.pointFrames++;
    if (this.state === 'up' && this.pointFrames >= 2) { this.state = 'down'; changed = true; }
    else if (this.state === 'up') return { pen: 'pending-down', changed: false };
  } else {
    this.fistFrames = 0; this.pointFrames = 0;
    if (this.state === 'down') return { pen: 'pending-up', changed: false };
  }
  return { pen: this.state, changed };
};
OldPenController.prototype.lost = function () {
  const changed = this.state === 'down';
  this.state = 'up'; this.fistFrames = 0; this.pointFrames = 0;
  return { pen: 'up', changed };
};
function OldSmoother() { this.p = null; }
OldSmoother.prototype.reset = function (p) { this.p = p ? { x: p.x, y: p.y } : null; return this.p; };
OldSmoother.prototype.push = function (p) {
  if (!this.p) { this.p = { x: p.x, y: p.y }; return { x: p.x, y: p.y }; }
  const dist = Math.hypot(p.x - this.p.x, p.y - this.p.y);
  const alpha = Math.min(0.9, 0.38 + dist / 90);
  this.p = { x: this.p.x + (p.x - this.p.x) * alpha, y: this.p.y + (p.y - this.p.y) * alpha };
  return { x: this.p.x, y: this.p.y };
};
function runV1(frames) {
  const controller = new OldPenController(), smoother = new OldSmoother();
  let strokes = [], current = null, lastRaw = null;
  const addPoint = p => {
    if (!current) { current = [{ x: p.x, y: p.y }]; return; }
    const last = current[current.length - 1];
    AW.interpolate(last, p, 7).forEach(pt => current.push(pt));
  };
  const finalize = () => {
    if (current && current.length > 1) strokes.push(current);
    current = null; smoother.reset(null); lastRaw = null;
  };
  for (const f of frames) {
    if (!f.point) { controller.lost(); finalize(); continue; }
    const pt = f.point;
    const res = controller.update(f.gesture);
    if (res.pen === 'down') {
      if (res.changed) { smoother.reset(pt); lastRaw = pt; addPoint(pt); continue; }
      if (lastRaw && Math.hypot(pt.x - lastRaw.x, pt.y - lastRaw.y) > 300) continue; // frozen reference bug
      lastRaw = pt; addPoint(smoother.push(pt));
    } else if (res.pen === 'pending-up') {
      smoother.reset(null);
    } else if (res.pen === 'pending-down') {
      smoother.reset(pt);
    } else {
      if (res.changed || current) finalize();
    }
  }
  finalize();
  return strokes;
}
function runV2(frames) {
  const session = new AW.Session({ width: 960 });
  frames.forEach((f, i) => session.frame(f.point, f.gesture, i * 33.3));
  session.frame(null, 'none', frames.length * 33.3 + 1000);
  return session.allStrokes();
}

// ---------- ground truth frame stream ----------
function rng(seed) { let s = seed >>> 0 || 1; return () => { s = (s * 1103515245 + 12345) % 2147483648; return s / 2147483648; }; }
function strokeFrames(line, speed) {
  // Points along the polyline every `speed` px, like a fingertip at 30 fps.
  const pts = [{ x: line[0][0], y: line[0][1] }];
  let carry = 0;
  for (let i = 1; i < line.length; i++) {
    let [ax, ay] = line[i - 1]; const [bx, by] = line[i];
    let seg = Math.hypot(bx - ax, by - ay);
    while (carry + seg >= speed && seg > 0) {
      const t = (speed - carry) / seg;
      ax = ax + (bx - ax) * t; ay = ay + (by - ay) * t;
      pts.push({ x: ax, y: ay });
      seg = Math.hypot(bx - ax, by - ay); carry = 0;
    }
    carry += seg;
  }
  pts.push({ x: line[line.length - 1][0], y: line[line.length - 1][1] });
  return pts;
}
function makeStream(word, opt, seed) {
  const r = rng(seed);
  const frames = [], truthInk = [];
  let trueStrokes = 0, x = 40;
  const scale = 150, oy = 120;
  for (const letter of word) {
    const variant = AW.templates[letter][0];
    for (const line of variant) {
      trueStrokes++;
      const scaled = line.map(([px, py]) => [x + px * scale, oy + py * scale]);
      const path = strokeFrames(scaled, opt.speed);
      // Pen up travel to stroke start: fist frames, then point to resume.
      const start = path[0];
      for (let i = 0; i < 3; i++) frames.push({ point: { x: start.x, y: start.y }, gesture: 'fist', drawing: false });
      for (let i = 0; i < 2; i++) frames.push({ point: { x: start.x, y: start.y }, gesture: 'point', drawing: false });
      path.forEach(p => {
        frames.push({ point: { x: p.x, y: p.y }, gesture: 'point', drawing: true });
        truthInk.push(p);
      });
    }
    x += scale * 1.18;
  }
  for (let i = 0; i < 3; i++) frames.push({ point: { x, y: oy }, gesture: 'fist', drawing: false });

  // Corruptions.
  let burstLeft = 0;
  const corrupted = frames.map((f, i) => {
    let point = f.point ? { x: f.point.x, y: f.point.y } : null;
    let gesture = f.gesture;
    if (point && opt.jitter) {
      point.x += (r() - 0.5) * 2 * opt.jitter;
      point.y += (r() - 0.5) * 2 * opt.jitter;
    }
    if (point && opt.outlier && r() < opt.outlier) {
      point = { x: point.x + (r() > 0.5 ? 420 : -420), y: point.y + (r() - 0.5) * 300 };
    }
    if (opt.gestureNoise && r() < opt.gestureNoise) gesture = 'other';
    if (opt.bursts && burstLeft === 0 && i > 20 && r() < 0.012) burstLeft = 4 + Math.floor(r() * 5);
    if (burstLeft > 0) { burstLeft--; point = null; }
    else if (opt.drop && r() < opt.drop) point = null;
    return { point, gesture };
  });
  return { frames: corrupted, truthInk, trueStrokes };
}

// ---------- metrics ----------
function inkPoints(strokes) {
  const pts = [];
  strokes.forEach(s => {
    for (let i = 0; i < s.length; i++) {
      pts.push(s[i]);
      if (i > 0) AW.interpolate(s[i - 1], s[i], 6).forEach(p => pts.push(p));
    }
  });
  return pts;
}
function coverage(truth, captured) {
  if (!captured.length) return { cov: 0, spur: 0 };
  let hit = 0;
  truth.forEach(p => {
    let best = 1e9;
    captured.forEach(q => { const d = (p.x - q.x) ** 2 + (p.y - q.y) ** 2; if (d < best) best = d; });
    if (best <= 18 * 18) hit++;
  });
  let spur = 0;
  captured.forEach(q => {
    let best = 1e9;
    truth.forEach(p => { const d = (p.x - q.x) ** 2 + (p.y - q.y) ** 2; if (d < best) best = d; });
    if (best > 30 * 30) spur++;
  });
  return { cov: hit / truth.length, spur: spur / captured.length };
}

const WORDS = ['HELLO', 'PILOT', 'ROCKET', 'WRITE', 'THANK', 'MOON'];
const SCENARIOS = [
  ['clean, normal speed', { speed: 22, jitter: 1 }],
  ['jitter 5 px', { speed: 22, jitter: 5 }],
  ['fast strokes 55 px/frame', { speed: 55, jitter: 3 }],
  ['dropped frames 15%', { speed: 22, jitter: 3, drop: 0.15 }],
  ['dropped frames 30%', { speed: 22, jitter: 3, drop: 0.30 }],
  ['hand loss bursts 4-8 frames', { speed: 22, jitter: 3, bursts: true }],
  ['gesture misreads 10% + outliers 1%', { speed: 22, jitter: 3, gestureNoise: 0.10, outlier: 0.01 }],
  ['harsh: fast+jitter+drop15+bursts', { speed: 48, jitter: 5, drop: 0.15, bursts: true, gestureNoise: 0.06 }],
];
console.log('scenario'.padEnd(38), 'pipe  words   strokes(true)  coverage  spurious');
for (const [label, opt] of SCENARIOS) {
  for (const [name, run] of [['v1', runV1], ['v2', runV2]]) {
    let exact = 0, trials = 0, strokeRatio = 0, cov = 0, spur = 0;
    WORDS.forEach((word, wi) => {
      for (let k = 0; k < 4; k++) {
        const { frames, truthInk, trueStrokes } = makeStream(word, opt, 5000 + wi * 733 + k * 97);
        const strokes = run(frames);
        trials++;
        if (AW.recognizeWord(strokes).word === word) exact++;
        strokeRatio += strokes.length / trueStrokes;
        const m = coverage(truthInk, inkPoints(strokes));
        cov += m.cov; spur += m.spur;
      }
    });
    console.log((name === 'v1' ? label : '').padEnd(38), name,
      (exact + '/' + trials).padEnd(7),
      (strokeRatio / trials).toFixed(2) + 'x'.padEnd(12),
      Math.round(100 * cov / trials) + '%'.padEnd(9),
      Math.round(100 * spur / trials) + '%');
  }
}
