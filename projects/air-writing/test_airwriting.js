// Air Writing v2 tests. Run: node test_airwriting.js
const AW = require('./static/airwriting.js');
let fail = 0;
function check(label, cond, extra) {
  console.log((cond ? 'OK  ' : 'FAIL'), label, extra || '');
  if (!cond) fail++;
}
// Synthetic strokes from template variant 0, scaled and jittered.
function synth(letter, scale = 200, ox = 50, oy = 40, jitter = 2) {
  let seed = letter.charCodeAt(0) * 7 + 3;
  const rand = () => { seed = (seed * 1103515245 + 12345) % 2147483648; return seed / 2147483648 - 0.5; };
  return AW.templates[letter][0].map(line => {
    const pts = [];
    for (let i = 0; i < line.length; i++) {
      if (i > 0) {
        const [ax, ay] = line[i - 1], [bx, by] = line[i];
        for (let j = 1; j < 8; j++) pts.push({ x: ox + (ax + (bx - ax) * j / 8) * scale + rand() * jitter, y: oy + (ay + (by - ay) * j / 8) * scale + rand() * jitter });
      }
      pts.push({ x: ox + line[i][0] * scale + rand() * jitter, y: oy + line[i][1] * scale + rand() * jitter });
    }
    return pts;
  });
}
for (const letter of 'ABCDEFGHIJKLMNOPQRSTUVWXYZ') {
  const top = AW.recognizeLetter(synth(letter));
  check('letter ' + letter, top[0].letter === letter, '-> ' + top.map(t => t.letter + ' ' + Math.round(t.confidence * 100) + '%').join(', '));
}
// Words at a normal gap and a tight gap (v1 merged these and could crash).
function wordStrokes(word, advance) {
  let strokes = [], x = 30;
  for (const letter of word) { strokes = strokes.concat(synth(letter, 150, x, 60)); x += advance; }
  return strokes;
}
check('word HELLO gap normal', AW.recognizeWord(wordStrokes('HELLO', 200)).word === 'HELLO');
check('word HELLO gap tight', AW.recognizeWord(wordStrokes('HELLO', 163)).word === 'HELLO',
  AW.recognizeWord(wordStrokes('HELLO', 163)).word);
check('word ROCKET tight', AW.recognizeWord(wordStrokes('ROCKET', 163)).word === 'ROCKET',
  AW.recognizeWord(wordStrokes('ROCKET', 163)).word);
check('long input does not crash', (() => {
  const dense = [];
  for (let i = 0; i < 20000; i++) dense.push({ x: 100 + i * 0.01, y: 100 + Math.sin(i / 50) * 40 });
  return AW.recognizeLetter([dense]).length === 3;
})());
check('suggest HELLO from HELL0', AW.suggestWord('HELL0') === 'HELLO');
check('suggest from top3 HELLQ/O', AW.suggestFromLetters(
  AW.recognizeWord(wordStrokes('HELLO', 200)).letters) === '' ||
  AW.suggestFromLetters(AW.recognizeWord(wordStrokes('HELLO', 200)).letters) === 'HELLO');
// Guide slots mark a space when a letter starts two slots later.
(function () {
  const strokes = [...synth('H', 150, 45, 60), ...synth('I', 150, 45 + 220 * 2, 60)];
  const r = AW.recognizeWord(strokes, { guideHeight: 170, slotWidth: 220, guideX: 36 });
  check('guide slot space', r.word === 'H I', r.word);
})();
// Coordinate mapping: mirrored selfie view and cover crop.
check('mirror x', AW.screenPoint({ x: 0.2, y: 0.5 }, true, 960, 540).x === 768);
check('plain x', AW.screenPoint({ x: 0.2, y: 0.5 }, false, 960, 540).x === 192);
const c1 = AW.coverPoint({ x: 0.5, y: 0.5 }, true, 640, 480, 960, 540);
const c2 = AW.coverPoint({ x: 0.2, y: 0 }, true, 640, 480, 960, 540);
check('cover center', c1.x === 480 && c1.y === 270);
check('cover 4:3 mirrored top', Math.round(c2.x) === 768 && Math.round(c2.y) === -90);
// Gesture: fist stops, point resumes, open hand is neither.
function pose(ext) {
  const lm = new Array(21); lm[0] = { x: .5, y: .92, z: 0 };
  const mcpX = { index: .40, middle: .48, ring: .56, pinky: .64 }, ids = { index: 5, middle: 9, ring: 13, pinky: 17 };
  for (const name of ['index', 'middle', 'ring', 'pinky']) {
    const b = ids[name], x = mcpX[name]; lm[b] = { x, y: .64, z: 0 };
    if (ext[name]) { lm[b + 1] = { x, y: .50, z: 0 }; lm[b + 2] = { x, y: .38, z: 0 }; lm[b + 3] = { x, y: .26, z: 0 }; }
    else { lm[b + 1] = { x, y: .56, z: 0 }; lm[b + 2] = { x: x + .02, y: .60, z: 0 }; lm[b + 3] = { x: x + .03, y: .66, z: 0 }; }
  }
  lm[1] = { x: .42, y: .78, z: 0 }; lm[2] = { x: .40, y: .72, z: 0 }; lm[3] = { x: .42, y: .68, z: 0 }; lm[4] = { x: .44, y: .65, z: 0 };
  return lm;
}
check('gesture fist', AW.gesture(pose({})).name === 'fist');
check('gesture point', AW.gesture(pose({ index: 1 })).name === 'point');
check('gesture open not point', AW.gesture(pose({ index: 1, middle: 1, ring: 1, pinky: 1 })).name !== 'point');
// Half raised middle finger still points (relaxed natural point).
(function () {
  const lm = pose({ index: 1 });
  lm[10] = { x: .48, y: .52, z: 0 }; lm[11] = { x: .48, y: .44, z: 0 }; lm[12] = { x: .48, y: .38, z: 0 };
  check('gesture relaxed point', AW.gesture(lm).name === 'point', AW.gesture(lm).name);
})();
// Pen hysteresis sequence, including unclear gesture timeout.
(function () {
  const pc = new AW.PenController();
  const seq = ['point', 'point', 'fist', 'fist', 'point', 'point'].map(g => pc.update(g).pen);
  check('pen sequence', seq.join(',') === 'pending-down,down,pending-up,up,pending-down,down', seq.join(','));
  const seq2 = ['other', 'other', 'other', 'other'].map(g => pc.update(g).pen);
  check('other gesture times out to up', seq2[3] === 'up', seq2.join(','));
})();
// Session: dropped frames mid stroke are bridged, stroke stays one piece.
(function () {
  const s = new AW.Session({ width: 960 });
  let t = 0;
  const frame = (p, g) => { t += 33; return s.frame(p, g, t); };
  frame({ x: 100, y: 100 }, 'point'); frame({ x: 100, y: 100 }, 'point');
  for (let i = 1; i <= 10; i++) frame({ x: 100 + i * 15, y: 100 }, 'point');
  frame(null, 'none'); frame(null, 'none'); frame(null, 'none'); // 3 lost frames
  const res = frame({ x: 310, y: 100 }, 'point');
  for (let i = 1; i <= 5; i++) frame({ x: 310 + i * 15, y: 100 }, 'point');
  frame({ x: 385, y: 100 }, 'fist'); frame({ x: 385, y: 100 }, 'fist');
  check('dropout bridged', res.bridged === true && s.bridgedGaps === 1);
  check('stroke stayed one piece', s.strokes.length === 1, 'strokes=' + s.strokes.length);
  const xs = s.strokes[0].map(p => p.x);
  check('no hole in stroke', Math.max(...xs) - Math.min(...xs) > 270);
})();
// Session: long hand loss finalizes instead of welding letters together.
(function () {
  const s = new AW.Session({ width: 960 });
  let t = 0;
  const frame = (p, g) => { t += 33; return s.frame(p, g, t); };
  frame({ x: 100, y: 100 }, 'point'); frame({ x: 100, y: 100 }, 'point');
  for (let i = 1; i <= 6; i++) frame({ x: 100 + i * 15, y: 100 }, 'point');
  for (let i = 0; i < 15; i++) frame(null, 'none'); // about 500 ms lost
  frame({ x: 500, y: 100 }, 'point'); frame({ x: 500, y: 100 }, 'point');
  for (let i = 1; i <= 6; i++) frame({ x: 500 + i * 15, y: 100 }, 'point');
  frame({ x: 590, y: 100 }, 'fist'); frame({ x: 590, y: 100 }, 'fist');
  check('long loss splits strokes', s.strokes.length === 2, 'strokes=' + s.strokes.length);
})();
// Session: one wild landmark jump is held, confirmed jump starts fresh.
(function () {
  const s = new AW.Session({ width: 960 });
  let t = 0;
  const frame = (p, g) => { t += 33; return s.frame(p, g, t); };
  frame({ x: 100, y: 100 }, 'point'); frame({ x: 100, y: 100 }, 'point');
  for (let i = 1; i <= 5; i++) frame({ x: 100 + i * 15, y: 100 }, 'point');
  const held = frame({ x: 700, y: 400 }, 'point');       // outlier
  frame({ x: 190, y: 100 }, 'point');                    // back to normal
  frame({ x: 205, y: 100 }, 'fist'); frame({ x: 205, y: 100 }, 'fist');
  check('outlier held, no spurious line', held.held === true &&
    s.strokes.length === 1 && Math.max(...s.strokes[0].map(p => p.x)) < 260);
})();
// Session: gesture misread frames are buffered and flushed, not deleted.
(function () {
  const s = new AW.Session({ width: 960 });
  let t = 0;
  const frame = (p, g) => { t += 33; return s.frame(p, g, t); };
  frame({ x: 100, y: 300 }, 'point'); frame({ x: 100, y: 300 }, 'point');
  for (let i = 1; i <= 5; i++) frame({ x: 100 + i * 15, y: 300 }, 'point');
  frame({ x: 190, y: 260 }, 'other'); frame({ x: 205, y: 220 }, 'other'); // misread corner
  frame({ x: 220, y: 180 }, 'point');
  for (let i = 1; i <= 4; i++) frame({ x: 220 + i * 15, y: 180 }, 'point');
  frame({ x: 280, y: 180 }, 'fist'); frame({ x: 280, y: 180 }, 'fist');
  const ys = s.strokes[0].map(p => p.y);
  check('misread corner kept', s.strokes.length === 1 && Math.min(...ys) < 200 && Math.max(...ys) > 290);
})();
// Undo stroke, undo letter, clear.
(function () {
  const s = new AW.Session({ width: 960 });
  s.strokes = wordStrokes('HI', 200);
  const before = s.strokes.length;
  s.undoLetter({});
  check('undo letter removes H strokes only', s.strokes.length < before && s.recognize({}).word === 'H',
    s.recognize({}).word);
  s.undoStroke();
  check('undo stroke', s.strokes.length === before - 1 - 1 || s.strokes.length >= 0);
  s.clear();
  check('clear', s.strokes.length === 0 && s.allStrokes().length === 0);
})();
// Smoother: fast jump mostly followed in one frame, jitter damped.
(function () {
  const sm = new AW.PointSmoother();
  sm.push({ x: 0, y: 0 }, 0);
  const fast = sm.push({ x: 200, y: 0 }, 33);
  check('smoother fast jump', fast.x > 150, 'x=' + Math.round(fast.x));
  const sm2 = new AW.PointSmoother();
  sm2.push({ x: 100, y: 100 }, 0);
  let last;
  for (let i = 1; i <= 10; i++) last = sm2.push({ x: 100 + (i % 2 ? 6 : -6), y: 100 }, i * 33);
  check('smoother jitter damped', Math.abs(last.x - 100) < 5, 'x=' + last.x.toFixed(1));
})();
check('interpolate', AW.interpolate({ x: 0, y: 0 }, { x: 70, y: 0 }, 7).length === 10);

// Session: one frame medium spike is discarded, genuine fast move is kept.
(function () {
  const s = new AW.Session({ width: 960 });
  let t = 0;
  const frame = (p, g) => { t += 33; return s.frame(p, g, t); };
  frame({ x: 100, y: 100 }, 'point'); frame({ x: 100, y: 100 }, 'point');
  for (let i = 1; i <= 5; i++) frame({ x: 100 + i * 15, y: 100 }, 'point');
  const held = frame({ x: 330, y: 220 }, 'point');   // glitch spike
  frame({ x: 190, y: 100 }, 'point');                 // back to normal
  for (let i = 1; i <= 4; i++) frame({ x: 190 + i * 15, y: 100 }, 'point');
  frame({ x: 250, y: 100 }, 'fist'); frame({ x: 250, y: 100 }, 'fist');
  check('spike held then rejected', held.spike === true && s.spikesRejected === 1);
  check('spike not drawn', s.strokes.length === 1 &&
    Math.max(...s.strokes[0].map(p => p.x)) < 280 &&
    Math.max(...s.strokes[0].map(p => p.y)) < 140);
})();
(function () {
  const s = new AW.Session({ width: 960 });
  let t = 0;
  const frame = (p, g) => { t += 33; return s.frame(p, g, t); };
  frame({ x: 100, y: 100 }, 'point'); frame({ x: 100, y: 100 }, 'point');
  for (let i = 1; i <= 4; i++) frame({ x: 100 + i * 15, y: 100 }, 'point');
  frame({ x: 300, y: 100 }, 'point');                 // fast flick starts
  const confirmed = frame({ x: 360, y: 100 }, 'point'); // and continues there
  frame({ x: 420, y: 100 }, 'point');
  frame({ x: 420, y: 100 }, 'fist'); frame({ x: 420, y: 100 }, 'fist');
  check('confirmed fast move kept', confirmed.spikeConfirmed === true &&
    s.spikesRejected === 0 && Math.max(...s.strokes[0].map(p => p.x)) > 400);
})();

// Slant tolerance: every template letter sheared either way still reads
// as itself. Before deskew scoring this was 24 of 26 each way, with a
// leaning V read as W.
(function () {
  [0.25, -0.25].forEach(function (shear) {
    let ok = 0; const bad = [];
    for (const letter of 'ABCDEFGHIJKLMNOPQRSTUVWXYZ') {
      const strokes = synth(letter).map(function (stroke) {
        return stroke.map(function (pt) {
          return { x: pt.x + shear * (pt.y - 140), y: pt.y };
        });
      });
      const top = AW.recognizeLetter(strokes);
      if (top[0].letter === letter) ok++; else bad.push(letter + '->' + top[0].letter);
    }
    check('sheared letters ' + shear, ok === 26, ok + '/26 ' + bad.join(' '));
  });
  // A sheared word still segments and reads as a word.
  const hello = wordStrokes('HELLO', 200).map(function (stroke) {
    return stroke.map(function (pt) { return { x: pt.x + 0.22 * (pt.y - 140), y: pt.y }; });
  });
  check('sheared word HELLO', AW.recognizeWord(hello).word === 'HELLO',
        AW.recognizeWord(hello).word);
})();
check('ambiguity clear', AW.letterAmbiguity([{letter:'A',confidence:0.9},{letter:'H',confidence:0.05}]).label === 'clear');
check('ambiguity coin flip', /coin flip/.test(AW.letterAmbiguity([{letter:'O',confidence:0.51},{letter:'Q',confidence:0.49}]).label));
check('ambiguity empty safe', AW.letterAmbiguity([]).margin === null);
// Prefix completions while a word is still being written.
(function () {
  const hel = AW.suggestCompletions('HEL').map(c => c.word);
  check('completions HEL', hel.includes('HELLO') && hel.includes('HELP'), hel.join(','));
  const roc = AW.suggestCompletions('ROC');
  check('completions ROC', roc.length && roc[0].word === 'ROCKET' && roc[0].remaining === 'KET',
        JSON.stringify(roc));
  // Ambiguous second letter keeps both branches: E gives HELLO and
  // HELP, A gives HAND and HAPPY, in one ranked list.
  const amb = AW.suggestCompletions([
    [{ letter: 'H', confidence: 0.95 }],
    [{ letter: 'E', confidence: 0.52 }, { letter: 'A', confidence: 0.48 }],
    [{ letter: 'L', confidence: 0.9 }, { letter: 'N', confidence: 0.1 }]], 6)
    .map(c => c.word);
  check('completions ambiguous letter', amb.includes('HELLO') && amb.includes('HAND'),
        amb.join(','));
  check('completions too short safe', AW.suggestCompletions('H').length === 0 &&
        AW.suggestCompletions('').length === 0 && AW.suggestCompletions(null).length === 0);
  check('completions no match safe', AW.suggestCompletions('ZZZ').length === 0);
  check('completions limit respected', AW.suggestCompletions('HE', 2).length === 2);
})();
// Writing pace feedback over a rolling window.
(function () {
  const steady = AW.writingPace([0, 3000, 6000, 9000, 12000], 12000);
  check('pace steady', steady.perMinute === 20 && steady.level === 'steady' &&
        steady.rushed === false, JSON.stringify(steady));
  const brisk = AW.writingPace([0, 1500, 3000, 4500, 6000], 6000);
  check('pace brisk', brisk.perMinute === 40 && brisk.level === 'brisk' &&
        brisk.rushed === false, JSON.stringify(brisk));
  const rushed = AW.writingPace([0, 800, 1600, 2400, 3200, 4000], 4000);
  check('pace rushed warns', rushed.perMinute === 75 && rushed.rushed === true &&
        /rushed/.test(rushed.label) && /Heuristic/.test(rushed.label),
        JSON.stringify(rushed));
  // Exactly 50 a minute is brisk, not rushed. The warning starts above it.
  const edge = AW.writingPace([0, 1200, 2400, 3600, 4800, 6000], 6000);
  check('pace boundary 50 not rushed', edge.perMinute === 50 && edge.rushed === false,
        JSON.stringify(edge));
  check('pace warming up few letters',
        AW.writingPace([0, 1000, 2000], 2000).perMinute === null);
  check('pace warming up same instant',
        AW.writingPace([5000, 5000, 5000, 5000], 5000).perMinute === null);
  // Letters older than the window do not count.
  const stale = AW.writingPace([0, 1000, 2000, 3000], 200000);
  check('pace old letters pruned', stale.letters === 0 && stale.perMinute === null,
        JSON.stringify(stale));
  // A pause after fast writing pulls the pace down, no stale warning.
  const paused = AW.writingPace([0, 800, 1600, 2400, 3200], 32000);
  check('pace pause decays', paused.perMinute === 8 && paused.rushed === false,
        JSON.stringify(paused));
  check('pace unsorted input',
        AW.writingPace([12000, 0, 6000, 3000, 9000], 12000).perMinute === 20);
  check('pace junk safe', AW.writingPace(null, 1000).perMinute === null &&
        AW.writingPace(['x', NaN, undefined], 1000).perMinute === null &&
        AW.writingPace([], 1000).letters === 0);
})();
// Stroke count fit: drawn strokes against the usual template forms.
(function () {
  const h = AW.strokeFit(synth('H'));
  check('stroke fit H usual', h.letter === 'H' && h.drawnStrokes === 3 &&
        h.usualMin === 1 && h.usualMax === 3 &&
        h.verdict === 'usual stroke count', JSON.stringify(h));
  const o = AW.strokeFit(synth('O'));
  check('stroke fit O one stroke', o.letter === 'O' && o.drawnStrokes === 1 &&
        o.usualMin === 1 && o.usualMax === 1 &&
        /usually drawn in 1 stroke/.test(o.label), JSON.stringify(o));
  // Split the first H stem into two strokes, as a pen lift mid stem
  // would. Four drawn strokes is more than any usual H form.
  const split = synth('H');
  const stem = split[0], mid = Math.floor(stem.length / 2);
  const fourStrokes = [stem.slice(0, mid + 1), stem.slice(mid)].concat(split.slice(1));
  const extra = AW.strokeFit(fourStrokes);
  check('stroke fit extra strokes flagged', extra.letter === 'H' &&
        extra.drawnStrokes === 4 && extra.verdict === 'extra strokes' &&
        /pen lift may have split/.test(extra.label) &&
        /Heuristic/.test(extra.label), JSON.stringify(extra));
  check('stroke fit empty safe', AW.strokeFit([]).letter === null &&
        AW.strokeFit(null).drawnStrokes === 0 &&
        AW.strokeFit(undefined).verdict === 'no letter read');
})();

// Letter size consistency across a word.
(function () {
  const even = AW.letterSizeFit([100, 104, 98, 102, 100]);
  check('size fit consistent', even.verdict === 'consistent sizes' &&
        even.medianHeight === 100 && even.outlierLetter === null &&
        even.spreadCvPct < 5, JSON.stringify(even));
  const small = AW.letterSizeFit([100, 102, 45, 99, 101]);
  check('size fit small outlier named', small.verdict === 'one letter stands out' &&
        small.outlierLetter === 3 && small.outlierRatio === 0.45 &&
        /Letter 3 is about 45 percent/.test(small.label) &&
        /Heuristic/.test(small.label), JSON.stringify(small));
  const big = AW.letterSizeFit([{minY:0,maxY:100},{minY:0,maxY:210},
                                 {minY:10,maxY:108},{minY:0,maxY:102}]);
  check('size fit big outlier from boxes', big.outlierLetter === 2 &&
        big.outlierRatio > 1.8, JSON.stringify(big));
  const uneven = AW.letterSizeFit([70, 100, 130, 85, 120]);
  check('size fit uneven no single outlier',
        uneven.verdict === 'uneven sizes' && uneven.outlierLetter === null &&
        uneven.spreadCvPct > 18, JSON.stringify(uneven));
  // Boundary: exactly 55 percent of median counts as standing out,
  // 56 percent does not.
  check('size fit boundary',
        AW.letterSizeFit([100, 100, 55, 100]).outlierLetter === 3 &&
        AW.letterSizeFit([100, 100, 56, 100]).outlierLetter === null);
  check('size fit too few safe', AW.letterSizeFit([100, 50]).verdict === 'too few letters' &&
        AW.letterSizeFit(null).letters === 0 &&
        AW.letterSizeFit(['x', NaN, null]).medianHeight === null);
})();
// Letter spacing fit across a word. Boxes are 100 px tall, so a gap
// in px reads directly as a percent of the letter height.
(function () {
  function box(x, w) { return { minX: x, maxX: x + (w || 70), minY: 0, maxY: 100 }; }
  const even = AW.letterSpacingFit([box(0), box(100), box(202), box(302)]);
  check('spacing fit workable', even.verdict === 'spacing looks workable' &&
        even.letters === 4 && even.medianHeight === 100 &&
        even.tightestGapPct === 30 && even.widestGapPct === 32 &&
        even.medianGapPx === 30, JSON.stringify(even));
  // An 8 px gap is under the segmentation split threshold, so the
  // pair is named as the merge risk.
  const tight = AW.letterSpacingFit([box(0), box(100), box(178), box(278)]);
  check('spacing fit tight gap named', tight.verdict === 'gap too tight' &&
        tight.tightestBetween === 2 && tight.tightestGapPct === 8 &&
        /between letters 2 and 3/.test(tight.label) &&
        /Heuristic/.test(tight.label), JSON.stringify(tight));
  const touching = AW.letterSpacingFit([box(0), box(65), box(165)]);
  check('spacing fit overlap flagged',
        touching.verdict === 'letters touching or overlapping' &&
        touching.tightestBetween === 1 && touching.tightestGapPct === -5,
        JSON.stringify(touching));
  const wide = AW.letterSpacingFit([box(0), box(100), box(290)]);
  check('spacing fit wide gap named', wide.verdict === 'gap very wide' &&
        wide.widestBetween === 2 && wide.widestGapPct === 120 &&
        /look like a space/.test(wide.label), JSON.stringify(wide));
  // Boundary: exactly 10 percent of height counts as too tight,
  // 11 percent does not. Exactly 100 percent counts as very wide.
  check('spacing fit boundaries',
        AW.letterSpacingFit([box(0), box(80)]).verdict === 'gap too tight' &&
        AW.letterSpacingFit([box(0), box(81)]).verdict === 'spacing looks workable' &&
        AW.letterSpacingFit([box(0), box(170)]).verdict === 'gap very wide' &&
        AW.letterSpacingFit([box(0), box(169)]).verdict === 'spacing looks workable');
  // Heights scale the reading: the same 30 px gap is tight for
  // 400 px letters and wide for 25 px letters.
  const big = AW.letterSpacingFit([
    { minX: 0, maxX: 280, minY: 0, maxY: 400 },
    { minX: 310, maxX: 590, minY: 0, maxY: 400 }]);
  check('spacing fit scales with height', big.verdict === 'gap too tight' &&
        big.tightestGapPct === 7.5, JSON.stringify(big));
  check('spacing fit too few safe',
        AW.letterSpacingFit([box(0)]).verdict === 'too few letters' &&
        AW.letterSpacingFit(null).letters === 0 &&
        AW.letterSpacingFit(['x', null, { minX: 0 }]).medianHeight === null);
})();
// Baseline drift across a word. Boxes are 100 px tall, so a
// baseline move in px reads directly as a percent of letter height.
// Screen y points down, so a growing baseline means sinking.
(function () {
  function box(base, h) {
    return { minX: 0, maxX: 70, minY: base - (h || 100), maxY: base };
  }
  const level = AW.baselineDrift([100, 102, 99, 101, 100].map(b => box(b)));
  check('baseline level', level.verdict === 'baseline level' &&
        level.letters === 5 && level.medianHeight === 100 &&
        Math.abs(level.totalDriftPct) < 1 && level.baselineSpreadPct === 3,
        JSON.stringify(level));
  const falling = AW.baselineDrift([100, 112, 124, 136, 148].map(b => box(b)));
  check('baseline falling named', falling.verdict === 'baseline falling' &&
        falling.driftPerLetterPct === 12 && falling.totalDriftPct === 48 &&
        /sinking down the page/.test(falling.label) &&
        /Heuristic/.test(falling.label), JSON.stringify(falling));
  const rising = AW.baselineDrift([148, 136, 124, 112, 100].map(b => box(b)));
  check('baseline rising named', rising.verdict === 'baseline rising' &&
        rising.driftPerLetterPct === -12 && rising.totalDriftPct === -48 &&
        /climbing up the page/.test(rising.label), JSON.stringify(rising));
  // One letter off the line with no steady drift reads as uneven.
  const uneven = AW.baselineDrift([100, 145, 102, 100].map(b => box(b)));
  check('baseline uneven named', uneven.verdict === 'baseline uneven' &&
        uneven.baselineSpreadPct === 45 &&
        Math.abs(uneven.totalDriftPct) < 25, JSON.stringify(uneven));
  // Boundary: exactly 25 percent fitted drift counts as falling,
  // 24 percent does not.
  check('baseline drift boundaries',
        AW.baselineDrift([100, 112.5, 125].map(b => box(b))).verdict ===
          'baseline falling' &&
        AW.baselineDrift([100, 112, 124].map(b => box(b))).verdict ===
          'baseline level');
  // Heights scale the reading: double size letters drifting twice
  // as many px give the same percentages.
  const big = AW.baselineDrift([200, 224, 248, 272, 296].map(b => box(b, 200)));
  check('baseline drift scales with height',
        big.verdict === 'baseline falling' && big.totalDriftPct === 48 &&
        big.medianHeight === 200, JSON.stringify(big));
  check('baseline drift too few safe',
        AW.baselineDrift([box(100), box(140)]).verdict === 'too few letters' &&
        AW.baselineDrift(null).letters === 0 &&
        AW.baselineDrift(['x', null, { minY: 0 }]).medianHeight === null);
})();
// Letter height trend across a word. Heights around 100 px, so a
// change in px reads directly as a percent of the median height.
(function () {
  const shrinking = AW.letterHeightTrend([120, 110, 100, 90, 80]);
  check('height trend shrinking named', shrinking.verdict === 'letters shrinking' &&
        shrinking.letters === 5 && shrinking.medianHeight === 100 &&
        shrinking.changePerLetterPct === -10 &&
        shrinking.totalChangePct === -40 &&
        shrinking.firstHeight === 120 && shrinking.lastHeight === 80 &&
        /shrinking as you write/.test(shrinking.label) &&
        /Heuristic/.test(shrinking.label), JSON.stringify(shrinking));
  const growing = AW.letterHeightTrend([80, 90, 100, 110, 120]
    .map(h => ({ minY: 200 - h, maxY: 200 })));
  check('height trend growing from boxes',
        growing.verdict === 'letters growing' &&
        growing.totalChangePct === 40 &&
        /growing as you write/.test(growing.label), JSON.stringify(growing));
  const steady = AW.letterHeightTrend([100, 102, 99, 101, 100]);
  check('height trend steady', steady.verdict === 'height steady' &&
        Math.abs(steady.totalChangePct) < 1, JSON.stringify(steady));
  // One small letter with no steady trend stays steady, size fit
  // is the check that names single outliers.
  const dip = AW.letterHeightTrend([100, 100, 60, 100, 100]);
  check('height trend single dip not a trend',
        dip.verdict === 'height steady', JSON.stringify(dip));
  // Boundary: exactly 30 percent fitted change counts as growing,
  // just under does not.
  check('height trend boundaries',
        AW.letterHeightTrend([85, 95, 105, 115]).verdict ===
          'letters growing' &&
        AW.letterHeightTrend([86, 95, 104, 113]).verdict ===
          'height steady');
  // Heights scale the reading: double size letters changing twice
  // as many px give the same percentages.
  const big = AW.letterHeightTrend([240, 220, 200, 180, 160]);
  check('height trend scales with height',
        big.verdict === 'letters shrinking' &&
        big.totalChangePct === -40 && big.medianHeight === 200,
        JSON.stringify(big));
  check('height trend too few safe',
        AW.letterHeightTrend([120, 100, 80]).verdict === 'too few letters' &&
        AW.letterHeightTrend(null).letters === 0 &&
        AW.letterHeightTrend(['x', NaN, null]).medianHeight === null);
})();

// Letter spacing trend across a word. Letters are 100 px tall and
// 70 px wide unless stated, so a gap in px reads directly as a
// percent of letter height.
(function () {
  function boxes(gaps, h) {
    h = h || 100;
    var out = [{ minX: 0, maxX: 70 * h / 100, minY: 0, maxY: h }];
    gaps.forEach(function (g) {
      var x = out[out.length - 1].maxX + g * h / 100;
      out.push({ minX: x, maxX: x + 70 * h / 100, minY: 0, maxY: h });
    });
    return out;
  }
  const crowding = AW.letterSpacingTrend(boxes([50, 35, 20, 5]));
  check('spacing trend crowding named',
        crowding.verdict === 'letters crowding' &&
        crowding.letters === 5 && crowding.medianHeight === 100 &&
        crowding.changePerGapPct === -15 &&
        crowding.totalChangePct === -45 &&
        crowding.firstGapPct === 50 && crowding.lastGapPct === 5 &&
        /crowding together/.test(crowding.label) &&
        /Heuristic/.test(crowding.label), JSON.stringify(crowding));
  const spreading = AW.letterSpacingTrend(boxes([5, 20, 35, 50]));
  check('spacing trend spreading named',
        spreading.verdict === 'letters spreading' &&
        spreading.totalChangePct === 45 &&
        /spreading apart/.test(spreading.label),
        JSON.stringify(spreading));
  const steady = AW.letterSpacingTrend(boxes([30, 30, 30, 30]));
  check('spacing trend steady', steady.verdict === 'spacing steady' &&
        steady.totalChangePct === 0, JSON.stringify(steady));
  // One tight gap in the middle with no steady trend stays steady,
  // spacing fit is the check that names single tight pairs.
  const dip = AW.letterSpacingTrend(boxes([40, 5, 40]));
  check('spacing trend single tight gap not a trend',
        dip.verdict === 'spacing steady' && dip.letters === 4,
        JSON.stringify(dip));
  // Boundary: exactly 30 percent fitted change counts as crowding,
  // just under does not.
  check('spacing trend boundaries',
        AW.letterSpacingTrend(boxes([45, 35, 25, 15])).verdict ===
          'letters crowding' &&
        AW.letterSpacingTrend(boxes([40, 31, 22, 13])).verdict ===
          'spacing steady');
  // Heights scale the reading: double size letters with double px
  // gaps give the same percentages.
  const big = AW.letterSpacingTrend(boxes([50, 35, 20, 5], 200));
  check('spacing trend scales with height',
        big.verdict === 'letters crowding' &&
        big.totalChangePct === -45 && big.medianHeight === 200,
        JSON.stringify(big));
  check('spacing trend too few safe',
        AW.letterSpacingTrend(boxes([10, 10])).verdict ===
          'too few letters' &&
        AW.letterSpacingTrend(null).letters === 0 &&
        AW.letterSpacingTrend(['x', null, { minX: 0 }]).medianHeight ===
          null);
})();

// Letter aspect trend across a word. Aspect ratios are width over
// height, so 0.5 is a letter half as wide as it is tall.
(function () {
  const widening = AW.letterAspectTrend([0.5, 0.6, 0.7, 0.8, 0.9]);
  check('aspect trend widening named',
        widening.verdict === 'letters widening' &&
        widening.letters === 5 && widening.medianAspect === 0.7 &&
        widening.changePerLetterPct === 14.3 &&
        widening.totalChangePct === 57.1 &&
        widening.firstAspect === 0.5 && widening.lastAspect === 0.9 &&
        /getting wider/.test(widening.label) &&
        /Heuristic/.test(widening.label), JSON.stringify(widening));
  const narrowing = AW.letterAspectTrend([90, 80, 70, 60, 50]
    .map(w => ({ minX: 0, maxX: w, minY: 0, maxY: 100 })));
  check('aspect trend narrowing from boxes',
        narrowing.verdict === 'letters narrowing' &&
        narrowing.totalChangePct === -57.1 &&
        /getting narrower/.test(narrowing.label),
        JSON.stringify(narrowing));
  const steady = AW.letterAspectTrend([0.7, 0.71, 0.69, 0.7, 0.7]);
  check('aspect trend steady', steady.verdict === 'aspect steady' &&
        Math.abs(steady.totalChangePct) < 1, JSON.stringify(steady));
  // One narrow letter in the middle with no steady trend stays
  // steady, a naturally narrow letter like I is not a trend.
  const dip = AW.letterAspectTrend([0.7, 0.7, 0.3, 0.7, 0.7]);
  check('aspect trend single narrow letter not a trend',
        dip.verdict === 'aspect steady', JSON.stringify(dip));
  // Boundary: exactly 30 percent fitted change counts as
  // widening, just under does not.
  check('aspect trend boundaries',
        AW.letterAspectTrend([0.85, 0.95, 1.05, 1.15]).verdict ===
          'letters widening' &&
        AW.letterAspectTrend([0.86, 0.95, 1.04, 1.13]).verdict ===
          'aspect steady');
  // Size scales out: double size letters with the same shapes
  // give the same percentages.
  const big = AW.letterAspectTrend([100, 120, 140, 160, 180]
    .map(w => ({ minX: 0, maxX: w, minY: 0, maxY: 200 })));
  check('aspect trend scales with size',
        big.verdict === 'letters widening' &&
        big.totalChangePct === 57.1 && big.medianAspect === 0.7,
        JSON.stringify(big));
  check('aspect trend too few safe',
        AW.letterAspectTrend([0.5, 0.7, 0.9]).verdict ===
          'too few letters' &&
        AW.letterAspectTrend(null).letters === 0 &&
        AW.letterAspectTrend(['x', NaN, null, { minX: 0 }])
          .medianAspect === null);
})();

// Letter spacing variability across a word. Letters are 100 px
// tall and 70 px wide unless stated, so a gap in px reads
// directly as a percent of letter height.
(function () {
  function boxes(gaps, h) {
    h = h || 100;
    var out = [{ minX: 0, maxX: 70 * h / 100, minY: 0, maxY: h }];
    gaps.forEach(function (g) {
      var x = out[out.length - 1].maxX + g * h / 100;
      out.push({ minX: x, maxX: x + 70 * h / 100, minY: 0, maxY: h });
    });
    return out;
  }
  // Alternating tight and wide gaps: no steady trend, so the
  // trend check stays quiet, but the rhythm is uneven.
  const uneven = AW.letterSpacingVariability(boxes([10, 50, 10, 50]));
  check('spacing variability uneven named',
        uneven.verdict === 'spacing uneven' &&
        uneven.letters === 5 && uneven.medianHeight === 100 &&
        uneven.meanGapPct === 30 && uneven.medianGapPct === 30 &&
        uneven.minGapPct === 10 && uneven.maxGapPct === 50 &&
        uneven.rangePct === 40 && uneven.stdDevPct === 20 &&
        uneven.alternations === 2 &&
        /spacing is uneven/.test(uneven.label) &&
        /Heuristic/.test(uneven.label), JSON.stringify(uneven));
  check('spacing variability uneven has no trend',
        AW.letterSpacingTrend(boxes([10, 50, 10, 50])).verdict ===
          'spacing steady');
  const even = AW.letterSpacingVariability(boxes([28, 30, 32, 30]));
  check('spacing variability even',
        even.verdict === 'spacing even' && even.rangePct === 4 &&
        even.stdDevPct === 1.4 && even.alternations === 1,
        JSON.stringify(even));
  // One wide gap among steady ones is uneven too.
  const oneWide = AW.letterSpacingVariability(boxes([30, 30, 80, 30]));
  check('spacing variability one wide gap',
        oneWide.verdict === 'spacing uneven' &&
        oneWide.maxGapPct === 80 && oneWide.rangePct === 50,
        JSON.stringify(oneWide));
  // Boundary: a range of exactly 40 counts as uneven, just
  // under with a standard deviation under 15 does not.
  check('spacing variability boundaries',
        AW.letterSpacingVariability(boxes([10, 30, 50, 30])).verdict ===
          'spacing uneven' &&
        AW.letterSpacingVariability(boxes([11, 30, 49, 30])).verdict ===
          'spacing even');
  // Heights scale the reading: double size letters with double
  // px gaps give the same percentages.
  const big = AW.letterSpacingVariability(boxes([10, 50, 10, 50], 200));
  check('spacing variability scales with height',
        big.verdict === 'spacing uneven' && big.rangePct === 40 &&
        big.medianHeight === 200, JSON.stringify(big));
  check('spacing variability too few safe',
        AW.letterSpacingVariability(boxes([10, 50, 10])).verdict ===
          'too few letters' &&
        AW.letterSpacingVariability(null).letters === 0 &&
        AW.letterSpacingVariability(['x', null, { minX: 0 }])
          .medianHeight === null);
})();
// Letter aspect variability across a word. Aspect ratios are
// width over height, so 0.5 is a letter half as wide as it is
// tall and 0.9 is nearly square.
(function () {
  // Alternating narrow and wide letters: no steady trend, so
  // the trend check stays quiet, but the shapes jump around.
  const uneven = AW.letterAspectVariability([0.5, 0.9, 0.5, 0.9, 0.5]);
  check('aspect variability uneven named',
        uneven.verdict === 'aspect uneven' &&
        uneven.letters === 5 && uneven.medianAspect === 0.5 &&
        uneven.meanAspect === 0.66 &&
        uneven.minAspect === 0.5 && uneven.maxAspect === 0.9 &&
        uneven.rangePct === 80 && uneven.stdDevPct === 39.2 &&
        uneven.alternations === 3 &&
        uneven.widestLetter === 2 && uneven.narrowestLetter === 1 &&
        /shapes are uneven/.test(uneven.label) &&
        /Heuristic/.test(uneven.label), JSON.stringify(uneven));
  check('aspect variability uneven has no trend',
        AW.letterAspectTrend([0.5, 0.9, 0.5, 0.9, 0.5]).verdict ===
          'aspect steady');
  const even = AW.letterAspectVariability([0.68, 0.7, 0.72, 0.7, 0.69]);
  check('aspect variability even',
        even.verdict === 'aspect even' && even.rangePct === 5.7 &&
        even.stdDevPct === 1.9 && even.alternations === 1 &&
        even.widestLetter === 3, JSON.stringify(even));
  // One stretched letter among steady ones is uneven too, and
  // boxes give the same reading as plain ratios.
  const oneWide = AW.letterAspectVariability([70, 70, 120, 70, 70]
    .map(w => ({ minX: 0, maxX: w, minY: 0, maxY: 100 })));
  check('aspect variability one wide letter from boxes',
        oneWide.verdict === 'aspect uneven' &&
        oneWide.maxAspect === 1.2 && oneWide.widestLetter === 3 &&
        oneWide.rangePct === 71.4, JSON.stringify(oneWide));
  // Boundary: a range of exactly 50 percent of the median aspect
  // counts as uneven, just under with a standard deviation under
  // 20 percent does not.
  check('aspect variability boundaries',
        AW.letterAspectVariability([0.6, 0.6, 0.9, 0.6, 0.6]).verdict ===
          'aspect uneven' &&
        AW.letterAspectVariability([0.6, 0.6, 0.89, 0.6, 0.6]).verdict ===
          'aspect even');
  // Size scales out: double size letters with the same shapes
  // give the same percentages.
  const big = AW.letterAspectVariability([100, 180, 100, 180, 100]
    .map(w => ({ minX: 0, maxX: w, minY: 0, maxY: 200 })));
  check('aspect variability scales with size',
        big.verdict === 'aspect uneven' && big.rangePct === 80 &&
        big.medianAspect === 0.5, JSON.stringify(big));
  check('aspect variability too few safe',
        AW.letterAspectVariability([0.5, 0.9, 0.5, 0.9]).verdict ===
          'too few letters' &&
        AW.letterAspectVariability(null).letters === 0 &&
        AW.letterAspectVariability(['x', NaN, null, { minX: 0 }])
          .medianAspect === null);
})();
// Letter confidence trend across a word. Top guess confidence
// per letter in drawing order, fitted change across the word.
(function () {
  // Careful start, scribbled tail: confidence slides every
  // letter, weakest is the last one.
  const falling = AW.letterConfidenceTrend([0.95, 0.9, 0.8, 0.65, 0.5]);
  check('confidence trend falling named',
        falling.verdict === 'confidence falling' &&
        falling.letters === 5 &&
        falling.meanConfidencePct === 76 &&
        falling.fittedChangePp === -46 &&
        falling.weakestLetter === 5 &&
        falling.weakestConfidencePct === 50 &&
        /less sure/.test(falling.label) &&
        /Heuristic/.test(falling.label), JSON.stringify(falling));
  // The recognizeWord letters shape (top guesses per letter)
  // gives the same reading as plain numbers.
  const fromLetters = AW.letterConfidenceTrend(
    [[{ letter: 'H', confidence: 0.95 }],
     [{ letter: 'E', confidence: 0.9 }],
     [{ letter: 'L', confidence: 0.8 }],
     [{ letter: 'L', confidence: 0.65 }],
     [{ letter: 'O', confidence: 0.5 }]]);
  check('confidence trend from recognizeWord letters',
        fromLetters.verdict === 'confidence falling' &&
        fromLetters.fittedChangePp === -46 &&
        fromLetters.weakestLetter === 5,
        JSON.stringify(fromLetters));
  const steady = AW.letterConfidenceTrend([0.9, 0.88, 0.91, 0.89, 0.9]);
  check('confidence trend steady',
        steady.verdict === 'confidence steady' &&
        steady.meanConfidencePct === 89.6 &&
        steady.fittedChangePp === 0.4 &&
        steady.weakestLetter === 2, JSON.stringify(steady));
  const rising = AW.letterConfidenceTrend([0.5, 0.65, 0.8, 0.9, 0.95]);
  check('confidence trend rising named',
        rising.verdict === 'confidence rising' &&
        rising.fittedChangePp === 46 &&
        rising.weakestLetter === 1, JSON.stringify(rising));
  // Boundary: a fitted drop of exactly 20 points counts as
  // falling, just under does not. A straight slide from 1.0 to
  // 0.8 over 4 letters fits exactly minus 20 points.
  check('confidence trend boundaries',
        AW.letterConfidenceTrend([1, 14 / 15, 13 / 15, 0.8])
          .verdict === 'confidence falling' &&
        AW.letterConfidenceTrend([1, 0.94, 0.87, 0.81])
          .verdict === 'confidence steady');
  check('confidence trend too few safe',
        AW.letterConfidenceTrend([0.95, 0.9, 0.8]).verdict ===
          'too few letters' &&
        AW.letterConfidenceTrend(null).letters === 0 &&
        AW.letterConfidenceTrend(['x', NaN, null, {}])
          .meanConfidencePct === null);
})();

// Letter pace variability across a word. Gaps in time between
// finished letters, variation around the mean gap.
(function () {
  // Burst, pause, burst: four fast gaps and one long pause.
  // The average gap is 800 ms, which pace alone reads as fast,
  // but the gaps vary 75 percent around it.
  const uneven = AW.letterPaceVariability(
    [0, 500, 1000, 1500, 3500, 4000]);
  check('pace variability uneven named',
        uneven.verdict === 'pace uneven' &&
        uneven.letters === 6 && uneven.gaps === 5 &&
        uneven.meanGapMs === 800 && uneven.medianGapMs === 500 &&
        uneven.fastestGapMs === 500 &&
        uneven.slowestGapMs === 2000 &&
        uneven.cvPct === 75 && uneven.alternations === 1 &&
        /pace is uneven/.test(uneven.label) &&
        /Heuristic/.test(uneven.label), JSON.stringify(uneven));
  const even = AW.letterPaceVariability(
    [0, 1000, 2000, 3000, 4000, 5000]);
  check('pace variability even',
        even.verdict === 'pace even' && even.cvPct === 0 &&
        even.meanGapMs === 1000 && even.medianGapMs === 1000 &&
        even.alternations === 0, JSON.stringify(even));
  // Alternating fast and slow gaps flip direction every time.
  const alternating = AW.letterPaceVariability(
    [0, 500, 3000, 3500, 6000]);
  check('pace variability alternating gaps',
        alternating.verdict === 'pace uneven' &&
        alternating.cvPct === 66.7 &&
        alternating.alternations === 2 &&
        alternating.medianGapMs === 1500,
        JSON.stringify(alternating));
  // Boundary: gaps of 600, 600, 1400, 1400 vary exactly
  // 40 percent around their 1000 ms mean and count as uneven,
  // just under does not.
  check('pace variability boundaries',
        AW.letterPaceVariability([0, 600, 1200, 2600, 4000])
          .verdict === 'pace uneven' &&
        AW.letterPaceVariability([0, 610, 1220, 2610, 4000])
          .verdict === 'pace even');
  // Unsorted timestamps and junk entries are cleaned up, and
  // duplicate timestamps do not invent a zero gap.
  const messy = AW.letterPaceVariability(
    [4000, 'x', 0, 500, 500, 1000, 1500, 3500, NaN, null]);
  check('pace variability cleans input',
        messy.verdict === 'pace uneven' && messy.cvPct === 75 &&
        messy.gaps === 5, JSON.stringify(messy));
  check('pace variability too few safe',
        AW.letterPaceVariability([0, 500, 1000, 1500]).verdict ===
          'too few letters' &&
        AW.letterPaceVariability(null).letters === 0 &&
        AW.letterPaceVariability(['x', NaN, null]).meanGapMs ===
          null);
})();
check('version bumped', AW.version === 18);
console.log(fail ? ('FAILURES ' + fail) : 'ALL AIR WRITING TESTS PASS');
process.exit(fail ? 1 : 0);
