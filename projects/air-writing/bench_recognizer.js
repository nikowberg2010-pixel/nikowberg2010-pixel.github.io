// Synthetic recognizer benchmark. Run: node bench_recognizer.js [path-to-airwriting.js]
// Forms: hand-drawn style forms (not copies of either recognizer's
// templates), perturbed with jitter, shear, rotation, aspect squeeze, point
// dropout (missed frames), and stroke merging (pen lift missed).
const path = process.argv[2] || require('path').join(__dirname, 'static', 'airwriting.js');
const AW = require(path);

// Each letter: array of stroke variants a person might plausibly draw.
// Coordinates in a 0..1 box, y down. Curved letters use many points.
function arc(cx, cy, rx, ry, a0, a1, n) {
  const pts = [];
  for (let i = 0; i <= (n || 14); i++) {
    const a = a0 + (a1 - a0) * i / (n || 14);
    pts.push([cx + rx * Math.cos(a), cy + ry * Math.sin(a)]);
  }
  return pts;
}
const PI = Math.PI;
const FORMS = {
  A: [[[0,1],[.45,.05],[.95,1]], [[.2,.68],[.72,.68]]],
  B: [[[0,0],[0,1]], [[0,.02],[.55,.02],...arc(.55,.26,.3,.24,-PI/2,PI/2,10),[0,.5]], [[0,.5],[.6,.5],...arc(.6,.75,.32,.25,-PI/2,PI/2,10),[0,1]]],
  C: [arc(.52,.5,.46,.48, -PI*0.28, -PI*1.72, 18)],
  D: [[[0,0],[0,1]], [[0,.02],[.45,.02],...arc(.45,.5,.5,.48,-PI/2,PI/2,14),[0,.98]]],
  E: [[[.85,.05],[.05,.05],[.05,.95],[.85,.95]], [[.05,.5],[.65,.5]]],
  F: [[[.85,.05],[.05,.05],[.05,1]], [[.05,.48],[.62,.48]]],
  G: [[...arc(.52,.5,.46,.48,-PI*0.28,-PI*1.65,18), [.95,.6],[.62,.6]]],
  H: [[[.05,0],[.05,1]], [[.9,0],[.9,1]], [[.05,.5],[.9,.5]]],
  I: [[[.5,.05],[.5,.95]]],
  J: [[[.8,.05],[.8,.7],...arc(.45,.7,.35,.3,0,PI*0.85,10)]],
  K: [[[.05,0],[.05,1]], [[.85,.05],[.1,.52],[.9,.98]]],
  L: [[[.1,.02],[.1,.95],[.85,.95]]],
  M: [[[0,1],[0,.05],[.48,.6],[.95,.05],[.95,1]]],
  N: [[[.05,1],[.05,.05],[.9,.95],[.9,.05]]],
  O: [arc(.5,.5,.46,.48,-PI/2,PI*1.5,22)],
  P: [[[.05,1],[.05,.02],[.55,.02],...arc(.55,.27,.34,.25,-PI/2,PI/2,10),[.05,.52]]],
  Q: [arc(.5,.48,.46,.46,-PI/2,PI*1.5,22), [[.58,.68],[.98,1]]],
  R: [[[.05,1],[.05,.02],[.55,.02],...arc(.55,.27,.34,.25,-PI/2,PI/2,10),[.05,.52]], [[.45,.52],[.92,1]]],
  S: [[...arc(.5,.27,.36,.25,-PI*0.35,PI*0.95,12).reverse(), ...arc(.5,.74,.38,.26,-PI*0.55,PI*0.75,12)]],
  T: [[[.02,.05],[.95,.05]], [[.48,.05],[.48,1]]],
  U: [[[.05,.02],[.08,.68],...arc(.5,.68,.42,.3,PI,0,12),[.92,.02]]],
  V: [[[.02,.02],[.48,.98],[.95,.02]]],
  W: [[[0,.02],[.2,.98],[.48,.3],[.76,.98],[.98,.02]]],
  X: [[[.05,.05],[.92,.95]], [[.92,.05],[.05,.95]]],
  Y: [[[.02,.02],[.48,.45],[.95,.02]], [[.48,.45],[.48,1]]],
  Z: [[[.05,.05],[.92,.05],[.08,.95],[.95,.95]]],
};
// Alternate single-stroke / missing-bar forms people draw in the air.
const ALT = {
  A: [[[0,1],[.5,0],[1,1],[.72,.66],[.28,.66]]],
  B: [[[0,1],[0,0],[.55,0],...arc(.55,.25,.3,.25,-PI/2,PI/2,8),[.05,.5],[.62,.5],...arc(.62,.75,.32,.25,-PI/2,PI/2,8),[0,1]]],
  D: [[[0,1],[0,0],[.45,0],...arc(.45,.5,.5,.5,-PI/2,PI/2,12),[0,1]]],
  E: [[[.85,0],[0,0],[0,.5],[.65,.5],[0,.5],[0,1],[.85,1]]],
  F: [[[.85,0],[0,0],[0,.5],[.6,.5],[0,.5],[0,1]]],
  H: [[[0,0],[0,1],[0,.5],[1,.5],[1,0],[1,1]]],
  I: [[[.25,0],[.75,0],[.5,0],[.5,1],[.25,1],[.75,1]]],
  K: [[[0,0],[0,1],[0,.55],[.9,0],[.05,.55],[.95,1]]],
  P: [[[0,1],[0,0],[.6,0],...arc(.6,.26,.33,.26,-PI/2,PI/2,8),[0,.52]]],
  T: [[[0,0],[1,0],[.5,0],[.5,1]]],
  X: [[[0,0],[1,1],[1,0],[0,1]]],
  Y: [[[0,0],[.5,.45],[1,0],[.5,.45],[.5,1]]],
};

function rng(seed) { let s = seed >>> 0 || 1; return () => { s = (s * 1103515245 + 12345) % 2147483648; return s / 2147483648; }; }

function render(form, opt) {
  const r = rng(opt.seed);
  const scale = opt.scale || 170, ox = opt.ox || 60, oy = opt.oy || 60;
  const shear = opt.shear || 0, rot = opt.rot || 0, squeeze = opt.squeeze || 1;
  const jitter = opt.jitter == null ? 2.5 : opt.jitter;
  const dropout = opt.dropout || 0;
  const cos = Math.cos(rot), sin = Math.sin(rot);
  return form.map(line => {
    // Densify like a real fingertip path, speed varies.
    const dense = [];
    for (let i = 0; i < line.length; i++) {
      if (i > 0) {
        const [ax, ay] = line[i - 1], [bx, by] = line[i];
        const d = Math.hypot(bx - ax, by - ay);
        const n = Math.max(1, Math.round(d * 26));
        for (let j = 1; j < n; j++) dense.push([ax + (bx - ax) * j / n, ay + (by - ay) * j / n]);
      }
      dense.push(line[i]);
    }
    let pts = dense.map(([x, y]) => {
      let px = (x - .5) * squeeze, py = y - .5;
      px += shear * py;
      const rx = px * cos - py * sin, ry = px * sin + py * cos;
      return { x: ox + (rx + .5) * scale + (r() - .5) * 2 * jitter,
               y: oy + (ry + .5) * scale + (r() - .5) * 2 * jitter };
    });
    if (dropout) pts = pts.filter((_, i) => i === 0 || i === pts.length - 1 || r() > dropout);
    return pts;
  }).filter(s => s.length > 1);
}

function trialSet(label, makeOpt, useAlt) {
  let ok = 0, top3 = 0, total = 0; const conf = {};
  for (const letter of Object.keys(FORMS)) {
    for (let k = 0; k < 6; k++) {
      const form = (useAlt && ALT[letter] && k % 2 === 1) ? ALT[letter] : FORMS[letter];
      const strokes = render(form, makeOpt(letter, k));
      const top = AW.recognizeLetter(strokes);
      total++;
      if (top[0] && top[0].letter === letter) ok++;
      else conf[letter + '>' + (top[0] ? top[0].letter : '?')] = (conf[letter + '>' + (top[0] ? top[0].letter : '?')] || 0) + 1;
      if (top.some(t => t.letter === letter)) top3++;
    }
  }
  console.log(label.padEnd(28), ok + '/' + total, Math.round(100 * ok / total) + '%', 'top3', Math.round(100 * top3 / total) + '%',
    Object.keys(conf).length ? JSON.stringify(conf) : '');
  return { ok, total };
}

let agg = { ok: 0, total: 0 };
const add = r => { agg.ok += r.ok; agg.total += r.total; };
add(trialSet('clean-ish', (l, k) => ({ seed: l.charCodeAt(0) * 31 + k * 7, jitter: 1.5 })));
add(trialSet('jitter 5px', (l, k) => ({ seed: l.charCodeAt(0) * 17 + k * 13, jitter: 5 })));
add(trialSet('shear+rotate', (l, k) => ({ seed: l.charCodeAt(0) * 41 + k, jitter: 3, shear: (k - 2.5) * 0.09, rot: (k - 2.5) * 0.045 })));
add(trialSet('squeeze 0.62-1.35', (l, k) => ({ seed: l.charCodeAt(0) * 53 + k * 3, jitter: 3, squeeze: [0.62, 0.78, 0.9, 1.1, 1.22, 1.35][k] })));
add(trialSet('dropout 55% frames', (l, k) => ({ seed: l.charCodeAt(0) * 61 + k * 11, jitter: 3, dropout: 0.55 })));
add(trialSet('alt single-stroke forms', (l, k) => ({ seed: l.charCodeAt(0) * 71 + k * 5, jitter: 3 }), true));
add(trialSet('small 70px + jitter', (l, k) => ({ seed: l.charCodeAt(0) * 83 + k * 19, jitter: 3, scale: 70 })));
console.log('LETTER TOTAL', agg.ok + '/' + agg.total, (100 * agg.ok / agg.total).toFixed(1) + '%');

// Words: letters left to right, variable gaps (tight gaps are the hard case).
function wordTrial(word, gap, seedBase, guide) {
  let strokes = [], x = 30;
  [...word].forEach((letter, i) => {
    const s = render(FORMS[letter], { seed: seedBase + i * 97 + letter.charCodeAt(0), jitter: 3, scale: 150, ox: x, oy: 80 });
    strokes = strokes.concat(s);
    x += 150 * 0.92 + gap;
  });
  const opts = guide ? { guideHeight: 170, slotWidth: 138 + gap, guideX: 21 } : undefined;
  try { const r = AW.recognizeWord(strokes, opts); return r.word; } catch(e){ return 'CRASH:'+e.constructor.name; }
}
const WORDS = ['HELLO', 'WORLD', 'PILOT', 'ROCKET', 'THANK', 'WRITE', 'LETTER', 'GOOD', 'FAMILY', 'SCHOOL', 'AIR', 'JET', 'MOON', 'STAR', 'TIME', 'HAPPY'];
for (const [label, gap] of [['words ink-gap ~50', 70], ['words ink-gap ~25', 45], ['words ink-gap ~5 tight', 25]]) {
  let exact = 0, chars = 0, charOk = 0; const bad = [];
  WORDS.forEach((w, i) => {
    const got = wordTrial(w, gap, 1000 + i * 131);
    if (got === w) exact++; else bad.push(w + '>' + got);
    chars += w.length;
    [...w].forEach((c, j) => { if (got[j] === c) charOk++; });
  });
  console.log(label.padEnd(28), 'exact', exact + '/' + WORDS.length, 'chars', charOk + '/' + chars, bad.join(' '));
}
if (AW.recognizeWord.length >= 0) {
  let exact = 0; const bad = [];
  WORDS.forEach((w, i) => {
    const got = wordTrial(w, 25, 1000 + i * 131, true);
    if (got === w) exact++; else bad.push(w + '>' + got);
  });
  console.log('words tight + guide slots'.padEnd(28), 'exact', exact + '/' + WORDS.length, bad.join(' '));
}
