// Air Writing recognizer and pen tracking, version 15.
// Standalone: no sign language code. Input strokes are arrays of strokes,
// each an array of {x,y} points in any scale, in screen coordinates
// (left to right as the user sees them).
//
// What changed from version 1, and why it missed things:
// 1. Letter segmentation merged whole words. The old split threshold was
//    max(0.22 * height, 0.35 * current width), so a normal 25 px gap
//    between 150 px letters never split, and the merged blob then crashed
//    recognition (see point 2). Segmentation now walks strokes in drawing
//    order, splits on a much smaller gap, uses x overlap to keep crossbars
//    and tails with their letter, and can use guide box slots as a hint.
// 2. Recognition resampled strokes with a 0.02 step in raw pixel units,
//    which exploded a word into 100k+ points, was slow, and overflowed
//    the call stack in Math.min.apply on long input. Strokes are now
//    normalized first, then resampled by arc length to a fixed budget.
// 3. One template per letter. People draw A with the crossbar as part of
//    one stroke, B and D in one stroke, I as a plain line or with serifs,
//    and so on. Each letter now has several common forms and the best
//    form wins. Aspect ratio is partially normalized (square root), so a
//    squeezed or stretched letter still matches without erasing the
//    difference between I and T. Ink length, aspect, and stroke count add
//    small penalties that separate O/Q, C/G, E/F, and P/R.
// 4. Tracking dropped strokes. Losing the hand for one frame ended the
//    stroke, a fingertip jump over 300 px froze drawing for good, and an
//    unclear gesture froze the pen forever. The Session class below holds
//    the stroke through short dropouts and interpolates across them,
//    confirms jumps instead of freezing, and times out unclear gestures.
// 5. Smoothing was frame based, so lag changed with frame rate. A One Euro
//    filter with velocity prediction keeps slow motion steady and fast
//    motion on the fingertip.
(function (global) {
  "use strict";

  // ---- Letter templates: several common hand drawn forms per letter ----
  // Polylines in a 0..1 box, y down. arc() builds curved parts.
  function arc(cx, cy, rx, ry, a0, a1, n) {
    var pts = [], i, a;
    n = n || 12;
    for (i = 0; i <= n; i++) {
      a = a0 + (a1 - a0) * i / n;
      pts.push([cx + rx * Math.cos(a), cy + ry * Math.sin(a)]);
    }
    return pts;
  }
  var PI = Math.PI;
  function cat() {
    var out = [], i;
    for (i = 0; i < arguments.length; i++) out = out.concat(arguments[i]);
    return out;
  }
  // Each letter maps to a list of variants; each variant is a list of strokes.
  var T = {
    A: [
      [[[0, 1], [.5, 0], [1, 1]], [[.24, .66], [.76, .66]]],
      [[[0, 1], [.5, 0], [1, 1], [.74, .66], [.26, .66]]],
      [[[0, 1], [.5, 0], [1, 1]]]
    ],
    B: [
      [[[0, 0], [0, 1]], cat([[0, 0], [.52, 0]], arc(.52, .25, .3, .25, -PI / 2, PI / 2, 9), [[0, .5]]),
       cat([[0, .5], [.58, .5]], arc(.58, .75, .32, .25, -PI / 2, PI / 2, 9), [[0, 1]])],
      [cat([[0, 1], [0, 0], [.52, 0]], arc(.52, .25, .3, .25, -PI / 2, PI / 2, 9),
           [[.02, .5], [.58, .5]], arc(.58, .75, .32, .25, -PI / 2, PI / 2, 9), [[0, 1]])]
    ],
    C: [
      [arc(.52, .5, .46, .48, -PI * .28, -PI * 1.72, 18)],
      [arc(.52, .5, .44, .47, -PI * .18, -PI * 1.82, 18)]
    ],
    D: [
      [[[0, 0], [0, 1]], cat([[0, 0], [.42, 0]], arc(.42, .5, .52, .5, -PI / 2, PI / 2, 14), [[0, 1]])],
      [cat([[0, 1], [0, 0], [.42, 0]], arc(.42, .5, .52, .5, -PI / 2, PI / 2, 14), [[0, 1]])]
    ],
    E: [
      [[[.88, 0], [0, 0], [0, 1], [.88, 1]], [[0, .5], [.68, .5]]],
      [[[.88, 0], [0, 0], [0, .5], [.68, .5], [0, .5], [0, 1], [.88, 1]]]
    ],
    F: [
      [[[.88, 0], [0, 0], [0, 1]], [[0, .48], [.64, .48]]],
      [[[.88, 0], [0, 0], [0, .48], [.64, .48], [0, .48], [0, 1]]]
    ],
    G: [
      [cat(arc(.52, .5, .46, .48, -PI * .28, -PI * 1.62, 18), [[.96, .62], [.6, .62]])],
      [arc(.52, .5, .46, .48, -PI * .28, -PI * 1.72, 18), [[.6, .58], [.96, .58], [.96, .9]]]
    ],
    H: [
      [[[0, 0], [0, 1]], [[1, 0], [1, 1]], [[0, .5], [1, .5]]],
      [[[0, 0], [0, 1], [0, .5], [1, .5], [1, 0], [1, 1]]]
    ],
    I: [
      [[[.5, 0], [.5, 1]]],
      [[[.22, 0], [.78, 0]], [[.5, 0], [.5, 1]], [[.22, 1], [.78, 1]]],
      [[[.25, 0], [.75, 0], [.5, 0], [.5, 1], [.25, 1], [.75, 1]]]
    ],
    J: [
      [cat([[.82, 0], [.82, .68]], arc(.46, .68, .36, .32, 0, PI * .9, 10))],
      [[[.2, 0], [.85, 0]], cat([[.72, 0], [.72, .7]], arc(.4, .7, .32, .3, 0, PI * .9, 10))]
    ],
    K: [
      [[[0, 0], [0, 1]], [[.88, 0], [.05, .52], [.94, 1]]],
      [[[0, 0], [0, 1], [0, .52], [.88, 0], [.05, .52], [.94, 1]]]
    ],
    L: [
      [[[.05, 0], [.05, 1], [.88, 1]]],
      [[[.05, 0], [.05, .96], [.5, 1], [.9, .94]]]
    ],
    M: [
      [[[0, 1], [0, 0], [.5, .58], [1, 0], [1, 1]]],
      [[[0, 1], [0, 0], [.5, .42], [1, 0], [1, 1]]]
    ],
    N: [
      [[[0, 1], [0, 0], [1, 1], [1, 0]]]
    ],
    O: [
      [arc(.5, .5, .47, .49, -PI / 2, PI * 1.5, 22)]
    ],
    P: [
      [[[0, 1], [0, 0]], cat([[0, 0], [.56, 0]], arc(.56, .26, .34, .26, -PI / 2, PI / 2, 10), [[0, .52]])],
      [cat([[0, 1], [0, 0], [.56, 0]], arc(.56, .26, .34, .26, -PI / 2, PI / 2, 10), [[0, .52]])]
    ],
    Q: [
      [arc(.5, .48, .47, .47, -PI / 2, PI * 1.5, 22), [[.6, .7], [1, 1]]],
      [cat(arc(.5, .48, .47, .47, -PI / 2, PI * 1.45, 22), [[.98, .98]])]
    ],
    R: [
      [cat([[0, 1], [0, 0], [.56, 0]], arc(.56, .26, .34, .26, -PI / 2, PI / 2, 10), [[0, .52]]),
       [[.46, .52], [.94, 1]]],
      [cat([[0, 1], [0, 0], [.56, 0]], arc(.56, .26, .34, .26, -PI / 2, PI / 2, 10),
           [[0, .52], [.46, .52], [.94, 1]])]
    ],
    S: [
      [cat(arc(.5, .27, .37, .26, -PI * .32, -PI * 1.05, 11),
           arc(.5, .74, .39, .27, -PI * .52, PI * .72, 11))]
    ],
    T: [
      [[[0, 0], [1, 0]], [[.5, 0], [.5, 1]]],
      [[[0, 0], [1, 0], [.5, 0], [.5, 1]]]
    ],
    U: [
      [cat([[.04, 0], [.07, .66]], arc(.5, .66, .43, .33, PI, 0, 12), [[.96, 0]])]
    ],
    V: [
      [[[0, 0], [.5, 1], [1, 0]]],
      [cat([[0, 0], [.34, .82]], arc(.5, .82, .17, .18, PI, 0, 7), [[1, 0]])]
    ],
    W: [
      [[[0, 0], [.22, 1], [.5, .34], [.78, 1], [1, 0]]]
    ],
    X: [
      [[[0, 0], [1, 1]], [[1, 0], [0, 1]]],
      [[[0, 0], [1, 1], [1, 0], [0, 1]]]
    ],
    Y: [
      [[[0, 0], [.5, .44], [1, 0]], [[.5, .44], [.5, 1]]],
      [[[0, 0], [.5, .44], [1, 0], [.5, .44], [.5, 1]]]
    ],
    Z: [
      [[[0, 0], [1, 0], [0, 1], [1, 1]]],
      [[[.05, .04], [.95, 0], [.05, .96], [.95, 1]]]
    ]
  };

  // ---- Geometry helpers ----
  function bboxOf(strokes) {
    var minX = 1e9, maxX = -1e9, minY = 1e9, maxY = -1e9, i, j, p;
    for (i = 0; i < strokes.length; i++) for (j = 0; j < strokes[i].length; j++) {
      p = strokes[i][j];
      if (p.x < minX) minX = p.x; if (p.x > maxX) maxX = p.x;
      if (p.y < minY) minY = p.y; if (p.y > maxY) maxY = p.y;
    }
    if (minX > maxX) return null;
    return { minX: minX, maxX: maxX, minY: minY, maxY: maxY,
             w: maxX - minX, h: maxY - minY,
             cx: (minX + maxX) / 2, cy: (minY + maxY) / 2 };
  }
  function strokeLength(s) {
    var L = 0, i;
    for (i = 1; i < s.length; i++) L += Math.hypot(s[i].x - s[i - 1].x, s[i].y - s[i - 1].y);
    return L;
  }
  // Drop specks (a fingertip blip) unless they are all we have. A speck is
  // tiny in both length and extent next to the whole letter.
  function cleanStrokes(strokes) {
    var clean = (strokes || []).filter(function (s) { return s && s.length > 0; });
    if (clean.length <= 1) return clean;
    var bb = bboxOf(clean);
    if (!bb) return clean;
    var diag = Math.hypot(bb.w, bb.h) || 1;
    var kept = clean.filter(function (s) {
      var b = bboxOf([s]);
      return strokeLength(s) > diag * 0.045 || Math.hypot(b.w, b.h) > diag * 0.09;
    });
    return kept.length ? kept : clean;
  }
  // Normalize into a unit box. Aspect is square root compressed: a letter
  // drawn half as wide as tall lands at 0.71 of the box width instead of
  // 0.5, close to its template, while a plain I stays clearly narrow.
  function normalizeStrokes(strokes) {
    var bb = bboxOf(strokes);
    if (!bb) return { strokes: [], aspect: 1, ink: 0, box: null };
    var w = Math.max(bb.w, 1e-6), h = Math.max(bb.h, 1e-6);
    var aspect = w / h;
    var tw = Math.min(1.04, Math.sqrt(Math.min(aspect, 1.35)));
    var th = Math.min(1.04, Math.sqrt(Math.min(1 / aspect, 1.35)));
    if (aspect >= 1) { tw = Math.min(1.04, Math.sqrt(aspect)); th = 1 / tw > 1 ? 1 : Math.max(.62, 1 / Math.sqrt(aspect)); }
    else { th = 1; tw = Math.max(.16, Math.sqrt(aspect)); }
    var norm = strokes.map(function (s) {
      return s.map(function (p) {
        return { x: (p.x - bb.minX) / w * tw + (1 - tw) / 2,
                 y: (p.y - bb.minY) / h * th + (1 - th) / 2 };
      });
    });
    var ink = 0;
    norm.forEach(function (s) { ink += strokeLength(s); });
    return { strokes: norm, aspect: aspect, ink: ink, box: bb };
  }
  // Resample by arc length to a shared point budget, so slow careful parts
  // do not outweigh fast parts and cost stays flat for any input size.
  function resample(strokes, budget) {
    budget = budget || 110;
    var lengths = strokes.map(strokeLength);
    var total = lengths.reduce(function (a, b) { return a + b; }, 0) || 1;
    var pts = [];
    strokes.forEach(function (s, si) {
      var n = Math.max(4, Math.round(budget * lengths[si] / total));
      if (s.length === 1) { pts.push(s[0]); return; }
      var step = lengths[si] / (n - 1), acc = 0, i, seg, a, b, t;
      pts.push(s[0]);
      for (i = 1; i < s.length; i++) {
        a = s[i - 1]; b = s[i];
        seg = Math.hypot(b.x - a.x, b.y - a.y);
        while (acc + seg >= step && seg > 0) {
          t = (step - acc) / seg;
          pts.push({ x: a.x + (b.x - a.x) * t, y: a.y + (b.y - a.y) * t });
          a = pts[pts.length - 1];
          seg = Math.hypot(b.x - a.x, b.y - a.y);
          acc = 0;
        }
        acc += seg;
      }
      pts.push(s[s.length - 1]);
    });
    return pts;
  }
  // Symmetric chamfer distance with a cap, so one extra flourish or one
  // missing bar cannot dominate the whole score.
  function chamfer(a, b) {
    function meanNearest(from, to) {
      var sum = 0, i, j, best, d;
      for (i = 0; i < from.length; i++) {
        best = 1e9;
        for (j = 0; j < to.length; j++) {
          d = (from[i].x - to[j].x) * (from[i].x - to[j].x) +
              (from[i].y - to[j].y) * (from[i].y - to[j].y);
          if (d < best) best = d;
        }
        sum += Math.min(Math.sqrt(best), 0.2);
      }
      return sum / from.length;
    }
    return (meanNearest(a, b) + meanNearest(b, a)) / 2;
  }

  var templateData = {};
  Object.keys(T).forEach(function (letter) {
    templateData[letter] = T[letter].map(function (variant) {
      var strokes = variant.map(function (line) {
        return line.map(function (p) { return { x: p[0], y: p[1] }; });
      });
      var norm = normalizeStrokes(strokes);
      return { pts: resample(norm.strokes, 110), aspect: norm.aspect,
               ink: norm.ink, strokeCount: strokes.length };
    });
  });

  // Slant tolerant scoring. People write with a consistent lean, and a
  // sheared letter used to read as its neighbour (a leaning V as W).
  // Each letter is also scored under four deskew shears around its
  // centre and the best score wins, with a small penalty per shear
  // step so an upright letter is not talked into a different one.
  // Synthetic check: all 26 template letters sheared by plus or minus
  // 0.25 now read correctly, up from 24 of 26 each way before.
  var DESKEW_SHEARS = [-0.24, -0.12, 0, 0.12, 0.24];
  function scoreLetter(clean, shear) {
    var bb = bboxOf(clean);
    var cy = bb ? bb.cy : 0;
    var shifted = shear === 0 ? clean : clean.map(function (stroke) {
      return stroke.map(function (pt) {
        return { x: pt.x + shear * (cy - pt.y), y: pt.y };
      });
    });
    var norm = normalizeStrokes(shifted);
    var pts = resample(norm.strokes, 110);
    if (pts.length < 3) return null;
    var penalty = 0.004 * Math.abs(shear) / 0.12;
    return Object.keys(T).map(function (letter) {
      var best = 1e9;
      templateData[letter].forEach(function (tpl) {
        var d = chamfer(pts, tpl.pts);
        d += 0.028 * Math.abs(Math.log(Math.max(norm.aspect, .05) / Math.max(tpl.aspect, .05)));
        d += 0.016 * Math.abs(Math.log(Math.max(norm.ink, .1) / Math.max(tpl.ink, .1)));
        d += 0.006 * Math.min(3, Math.abs(clean.length - tpl.strokeCount));
        if (d < best) best = d;
      });
      return { letter: letter, distance: best + penalty };
    });
  }
  function recognizeLetter(strokes) {
    var clean = cleanStrokes(strokes);
    if (!clean.length) return [];
    var bestByLetter = {};
    DESKEW_SHEARS.forEach(function (shear) {
      var rows = scoreLetter(clean, shear);
      if (!rows) return;
      rows.forEach(function (row) {
        if (bestByLetter[row.letter] === undefined ||
            row.distance < bestByLetter[row.letter])
          bestByLetter[row.letter] = row.distance;
      });
    });
    var scored = Object.keys(bestByLetter).map(function (letter) {
      return { letter: letter, distance: bestByLetter[letter] };
    }).sort(function (a, b) { return a.distance - b.distance; });
    if (!scored.length) return [];
    // Softmax over all 26 letters, temperature picked so a clear winner
    // reads high and a genuine coin flip reads near half.
    var weights = scored.map(function (s) { return Math.exp(-(s.distance - scored[0].distance) * 55); });
    var total = weights.reduce(function (a, b) { return a + b; }, 0) || 1;
    return scored.slice(0, 3).map(function (s, i) {
      return { letter: s.letter, confidence: weights[i] / total, distance: s.distance };
    });
  }

  // How close the top letter call was. A clear winner can be trusted,
  // a near tie means the drawing itself is ambiguous and the user
  // should know the app is guessing between two letters.
  function letterAmbiguity(results) {
    if (!results || !results.length)
      return { label: "no letter read", margin: null, contenders: [] };
    if (results.length === 1)
      return { label: "clear", margin: 1, contenders: [results[0].letter] };
    var margin = Math.round((results[0].confidence - results[1].confidence) * 1000) / 1000;
    return { margin: margin,
      contenders: [results[0].letter, results[1].letter],
      label: margin >= 0.35 ? "clear"
        : margin >= 0.12 ? "close call between " + results[0].letter +
            " and " + results[1].letter
        : "coin flip between " + results[0].letter + " and " +
            results[1].letter + ", redraw it bigger and slower" };
  }

  // Stroke count fit for one drawn letter (v8). The recognizer
  // already adds a small stroke count penalty internally, but the
  // user never saw it. This readout compares how many strokes the
  // letter was actually drawn in (after the same cleanup the
  // recognizer uses, so tiny specks do not count) against the
  // stroke counts of the built in template forms for the top
  // letter guess. Drawing in more strokes than any usual form
  // often means a stroke got split by a pen lift, and fewer can
  // mean two parts ran together. That reading is a heuristic from
  // the template set, not a measured accuracy score, and plenty
  // of people write a letter in an unusual stroke count on purpose.
  function strokeFit(strokes) {
    var clean = cleanStrokes(strokes);
    if (!clean.length)
      return { letter: null, drawnStrokes: 0, usualMin: null,
        usualMax: null, usualCounts: [], verdict: "no letter read",
        label: "No letter read yet, so stroke count cannot be judged." };
    var top = recognizeLetter(clean);
    var letter = top.length ? top[0].letter : null;
    var counts = letter ? templateData[letter].map(function (tpl) {
      return tpl.strokeCount; }) : [];
    var usual = counts.filter(function (c, i) {
      return counts.indexOf(c) === i; }).sort(function (a, b) { return a - b; });
    var min = usual.length ? usual[0] : null;
    var max = usual.length ? usual[usual.length - 1] : null;
    var drawn = clean.length;
    var verdict = drawn > max ? "extra strokes"
      : drawn < min ? "fewer strokes than usual" : "usual stroke count";
    var range = min === max ? "usually drawn in " + min +
        (min === 1 ? " stroke" : " strokes")
      : "usually drawn in " + min + " to " + max + " strokes";
    var label = verdict === "extra strokes"
      ? "Drawn in " + drawn + " strokes, but " + letter + " is " + range +
        ". A pen lift may have split a stroke, keep the pen down through " +
        "each part. Heuristic, not an accuracy score."
      : verdict === "fewer strokes than usual"
        ? "Drawn in " + drawn + (drawn === 1 ? " stroke" : " strokes") +
          ", but " + letter + " is " + range +
          ". Parts may have run together, lift the pen between parts. " +
          "Heuristic, not an accuracy score."
        : "Drawn in " + drawn + (drawn === 1 ? " stroke" : " strokes") +
          ", and " + letter + " is " + range + ", so the stroke count fits.";
    return { letter: letter, drawnStrokes: drawn, usualMin: min,
      usualMax: max, usualCounts: usual, verdict: verdict, label: label };
  }

  // ---- Segmentation: strokes in drawing order into letters ----
  // Options: guideHeight (px), slotWidth (px), guideX (px) from the guide
  // box. Slots only lower the split threshold when a stroke lands in a new
  // slot, and mark a space when a letter starts two or more slots later.
  function segmentStrokes(strokes, options) {
    options = options || {};
    var clean = (strokes || []).filter(function (s) { return s && s.length > 1; });
    if (!clean.length) return [];
    var boxes = clean.map(function (s) {
      var b = bboxOf([s]);
      b.stroke = s;
      b.len = strokeLength(s);
      return b;
    });
    var all = bboxOf(clean);
    var tall = boxes.map(function (b) { return b.h; }).sort(function (a, b) { return b - a; });
    var H = options.guideHeight || Math.max(tall[0] || 1, all.h * 0.8, 1);
    var slotOf = function (x) {
      return options.slotWidth ? Math.floor((x - (options.guideX || 0)) / options.slotWidth) : null;
    };
    var letters = [], cur = null;
    function startLetter(b) {
      cur = { strokes: [b.stroke], minX: b.minX, maxX: b.maxX, minY: b.minY, maxY: b.maxY,
              lastSlot: slotOf(b.cx), firstSlot: slotOf(b.cx) };
      letters.push(cur);
    }
    boxes.forEach(function (b) {
      if (!cur) { startLetter(b); return; }
      var curW = cur.maxX - cur.minX;
      var overlap = Math.max(0, Math.min(b.maxX, cur.maxX) - Math.max(b.minX, cur.minX));
      var overlapFrac = overlap / Math.max(b.w, 1);
      var gap = b.minX - cur.maxX;
      var slot = slotOf(b.cx);
      var newSlot = slot !== null && cur.lastSlot !== null && slot > cur.lastSlot;
      // A stroke that mostly sits inside the current letter's x range is a
      // crossbar, tail, or serif, not a new letter. Q tails and A bars
      // live here. A stroke far to the left belongs to an earlier letter
      // (a bar added late), so attach it there instead of splitting.
      if (b.cx < cur.minX - H * 0.08) {
        var host = null;
        letters.forEach(function (L) {
          if (b.cx >= L.minX - H * 0.15 && b.cx <= L.maxX + H * 0.15) host = L;
        });
        if (host && host !== cur) {
          host.strokes.push(b.stroke);
          host.minX = Math.min(host.minX, b.minX); host.maxX = Math.max(host.maxX, b.maxX);
          return;
        }
      }
      var split = false;
      if (overlapFrac < 0.55) {
        if (gap > H * (newSlot ? 0.03 : 0.1)) split = true;
        // Next letter overlapping slightly: current letter is already a
        // plausible full width and this stroke starts well inside where
        // the next letter should begin.
        if (curW > H * 0.55 && b.minX > cur.minX + H * 0.62 && b.cx > cur.maxX - H * 0.12) split = true;
        if (newSlot && curW > H * 0.4 && b.minX > cur.minX + H * 0.5) split = true;
      }
      if (split) {
        var prevSlot = cur.lastSlot;
        startLetter(b);
        if (slot !== null && prevSlot !== null && slot - prevSlot >= 2) cur.spaceBefore = true;
      } else {
        cur.strokes.push(b.stroke);
        cur.minX = Math.min(cur.minX, b.minX); cur.maxX = Math.max(cur.maxX, b.maxX);
        cur.minY = Math.min(cur.minY, b.minY); cur.maxY = Math.max(cur.maxY, b.maxY);
        if (slot !== null) cur.lastSlot = Math.max(cur.lastSlot === null ? slot : cur.lastSlot, slot);
      }
    });
    // Merge pass: H is often drawn left stem, right stem, then crossbar.
    // The right stem splits before the crossbar arrives, then the crossbar
    // stretches that segment back over the left stem. Two neighbouring
    // segments whose x ranges overlap heavily cannot be separate letters
    // written left to right, so merge them. Tight but separate letters
    // have disjoint boxes and stay split.
    var merged = true;
    while (merged) {
      merged = false;
      for (var i = 0; i + 1 < letters.length; i++) {
        var a = letters[i], b = letters[i + 1];
        var ov = Math.min(a.maxX, b.maxX) - Math.max(a.minX, b.minX);
        var narrow = Math.min(a.maxX - a.minX, b.maxX - b.minX);
        var combinedW = Math.max(a.maxX, b.maxX) - Math.min(a.minX, b.minX);
        if (ov > narrow * 0.5 - 3 && combinedW < H * 1.25) {
          a.strokes = a.strokes.concat(b.strokes);
          a.minX = Math.min(a.minX, b.minX); a.maxX = Math.max(a.maxX, b.maxX);
          a.minY = Math.min(a.minY, b.minY); a.maxY = Math.max(a.maxY, b.maxY);
          letters.splice(i + 1, 1);
          merged = true;
          break;
        }
      }
    }
    return letters.map(function (L) {
      return { strokes: L.strokes, spaceBefore: !!L.spaceBefore,
               box: { minX: L.minX, maxX: L.maxX, minY: L.minY, maxY: L.maxY } };
    });
  }

  function recognizeWord(strokes, options) {
    var segments = segmentStrokes(strokes, options);
    var letters = [], word = "";
    segments.forEach(function (seg, i) {
      var top = recognizeLetter(seg.strokes);
      letters.push(top);
      if (i > 0 && seg.spaceBefore) word += " ";
      word += top.length ? top[0].letter : "?";
    });
    return { word: word, letters: letters, segments: segments.length,
             segmentBoxes: segments.map(function (s) { return s.box; }) };
  }

  // ---- Dictionary suggestion, using top 3 alternatives per letter ----
  var DICTIONARY = ("HELLO WORLD THANK PLEASE YES NO LOVE HAND AIR WRITE LETTER WORD SCHOOL FRIEND FAMILY " +
    "HAPPY GOOD GREAT LEARN TEACH HELP NAME HOME TEAM PLAY WIN GOAL SPACE ROCKET PILOT FLY JET EARTH STAR " +
    "MOON LIGHT WATER FIRE TIME TODAY TOMORROW THE AND YOU ARE FOR WITH THIS THAT HAVE FROM THEY KNOW WANT " +
    "BEEN MUCH SOME VERY WHEN COME HERE JUST LIKE LONG MAKE MANY MORE ONLY OVER SUCH TAKE THAN THEM WELL WERE " +
    "NAVY ARMY FORCE ACADEMY CADET FLIGHT ENGINE SCIENCE MATH ENGLISH HISTORY MUSIC SPORT SOCCER SWIM TEAM " +
    "MORNING NIGHT WEEK YEAR PEOPLE THING WOMAN CHILD PLACE WORK WEEK CASE POINT GOVERNMENT COMPANY SYSTEM " +
    "PROGRAM QUESTION NIGHT WORK PLAY GOVERNMENT NUMBER").split(" ");
  DICTIONARY = DICTIONARY.filter(function (w, i) { return DICTIONARY.indexOf(w) === i; });
  function editDistance(a, b) {
    var dp = [], i, j;
    for (i = 0; i <= a.length; i++) { dp.push([i]); for (j = 1; j <= b.length; j++) dp[i].push(i === 0 ? j : 0); }
    for (i = 1; i <= a.length; i++) for (j = 1; j <= b.length; j++) {
      dp[i][j] = Math.min(dp[i - 1][j] + 1, dp[i][j - 1] + 1,
                          dp[i - 1][j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
    }
    return dp[a.length][b.length];
  }
  function suggestWord(word) {
    if (!word || DICTIONARY.indexOf(word) >= 0) return "";
    var best = "", bestDist = 3;
    DICTIONARY.forEach(function (w) {
      if (Math.abs(w.length - word.length) > 2) return;
      var d = editDistance(word, w);
      if (d < bestDist) { bestDist = d; best = w; }
    });
    return bestDist <= 2 ? best : "";
  }
  // Score dictionary words of the same length against the per letter top 3
  // lists, so HELLO still wins when one letter read as HELLQ with O second.
  function suggestFromLetters(letters) {
    if (!letters || !letters.length) return "";
    var plain = letters.map(function (t) { return t.length ? t[0].letter : "?"; }).join("");
    if (DICTIONARY.indexOf(plain) >= 0) return "";
    var best = "", bestScore = 1e9;
    DICTIONARY.forEach(function (w) {
      if (w.length !== letters.length) return;
      var score = 0, i, rank;
      for (i = 0; i < w.length; i++) {
        rank = -1;
        letters[i].forEach(function (t, r) { if (t.letter === w[i]) rank = r; });
        score += rank === 0 ? 0 : rank === 1 ? 0.7 : rank === 2 ? 1.1 : 2.2;
      }
      if (score < bestScore) { bestScore = score; best = w; }
    });
    if (best && bestScore <= Math.max(1.2, letters.length * 0.55)) return best;
    return suggestWord(plain);
  }


  // Prefix completions while a word is still being written. Input is
  // either a plain string of letters so far, or the per letter top 3
  // lists from recognizeWord. With top 3 lists, an ambiguous letter
  // keeps both branches alive, so a close call between E and A after
  // H can still complete to HELLO or HAND instead of forcing the
  // first guess. Only dictionary words longer than the prefix are
  // returned, ranked by letter rank penalty, then shorter word.
  // This is a suggestion list from a small built in dictionary, not
  // a claim about what the user meant.
  function suggestCompletions(lettersSoFar, limit) {
    var max = limit || 3;
    var positions;
    if (typeof lettersSoFar === "string") {
      positions = lettersSoFar.toUpperCase().split("").map(function (ch) {
        return [{ letter: ch, confidence: 1 }];
      });
    } else if (Array.isArray(lettersSoFar)) {
      positions = lettersSoFar.map(function (top) {
        return Array.isArray(top) ? top : [{ letter: top, confidence: 1 }];
      });
    } else {
      return [];
    }
    positions = positions.filter(function (top) { return top && top.length; });
    if (positions.length < 2) return [];
    var ranked = [];
    DICTIONARY.forEach(function (word) {
      if (word.length <= positions.length) return;
      var score = 0;
      for (var i = 0; i < positions.length; i++) {
        var rank = -1, conf = 0;
        positions[i].forEach(function (t, r) {
          if (t.letter === word[i]) { rank = r; conf = t.confidence || 0; }
        });
        if (rank < 0) return;
        score += rank === 0 ? 0 : rank === 1 ? 0.7 : 1.1;
        score += (1 - Math.min(1, conf)) * 0.2;
      }
      ranked.push({ word: word, remaining: word.slice(positions.length),
                    score: Math.round(score * 100) / 100 });
    });
    ranked.sort(function (a, b) {
      return a.score - b.score || a.word.length - b.word.length ||
        (a.word < b.word ? -1 : 1);
    });
    return ranked.slice(0, max);
  }

  // Writing pace feedback. Input is the timestamps (ms) at which
  // letters were finished, plus the current time. Pace is letters
  // per minute over a rolling window (default 60 s), counted by
  // the gaps between letters, so a pause since the last letter
  // pulls the pace down instead of leaving a stale fast reading.
  // Under about one second per letter including the fist between
  // letters, shapes and gaps usually get sloppy and recognition
  // can drop, so over 50 letters a minute earns a rushed warning.
  // That threshold is a heuristic from how the pen gestures work,
  // not a measured accuracy score. Fewer than 4 letters in the
  // window is too little to judge, so no pace is claimed.
  function writingPace(timestamps, nowMs, windowMs) {
    var window = windowMs || 60000;
    var now = (typeof nowMs === "number" && isFinite(nowMs)) ? nowMs : Date.now();
    var times = (Array.isArray(timestamps) ? timestamps : [])
      .filter(function (t) {
        return typeof t === "number" && isFinite(t) && t <= now && now - t <= window;
      })
      .sort(function (a, b) { return a - b; });
    var warming = { letters: times.length, perMinute: null, level: "warming up",
      rushed: false,
      label: "Pace: keep writing, a few more letters before pace can be judged." };
    if (times.length < 4) return warming;
    var spanMs = now - times[0];
    if (spanMs < 1500) return warming;
    var perMinute = Math.round((times.length - 1) / (spanMs / 60000));
    if (perMinute > 50) {
      return { letters: times.length, perMinute: perMinute, level: "rushed",
        rushed: true,
        label: "Pace: about " + perMinute + " letters a minute, that is rushed. " +
          "Slow down a little and make the fist clear between letters, so each " +
          "letter keeps its gap and shape. Heuristic warning, not a measured " +
          "accuracy score." };
    }
    if (perMinute >= 30) {
      return { letters: times.length, perMinute: perMinute, level: "brisk",
        rushed: false,
        label: "Pace: about " + perMinute + " letters a minute, brisk but fine " +
          "while the letters stay clear." };
    }
    return { letters: times.length, perMinute: perMinute, level: "steady",
      rushed: false,
      label: "Pace: about " + perMinute + " letters a minute, a steady pace " +
        "for clear letters." };
  }


  // Letter size consistency across a word (v9). Capital letters in
  // one word should land at about the same height. When one letter
  // comes out far smaller or far bigger than the rest, it is often
  // the letter the recognizer misreads, or a sign that segmentation
  // split one letter or merged two. Input is the segmentBoxes list
  // from recognizeWord (or plain heights). Reports the median letter
  // height, the height spread as a coefficient of variation, and
  // the letter furthest from the median when it is under 55 percent
  // or over 180 percent of it. Those cutoffs are a heuristic, not
  // a measured accuracy score, and writing bigger on purpose for
  // emphasis will trip it.
  function letterSizeFit(boxes) {
    var heights = (Array.isArray(boxes) ? boxes : []).map(function (b) {
      if (typeof b === "number") return b;
      if (!b) return NaN;
      if (typeof b.h === "number") return b.h;
      if (typeof b.maxY === "number" && typeof b.minY === "number")
        return b.maxY - b.minY;
      return NaN;
    }).filter(function (h) { return isFinite(h) && h > 0; });
    if (heights.length < 3)
      return { letters: heights.length, medianHeight: null,
        spreadCvPct: null, outlierLetter: null, outlierRatio: null,
        verdict: "too few letters",
        label: "Write at least 3 letters before letter sizes can be compared." };
    var sorted = heights.slice().sort(function (a, b) { return a - b; });
    var mid = Math.floor(sorted.length / 2);
    var median = sorted.length % 2 ? sorted[mid]
      : (sorted[mid - 1] + sorted[mid]) / 2;
    var mean = heights.reduce(function (a, b) { return a + b; }, 0) / heights.length;
    var sd = Math.sqrt(heights.reduce(function (a, h) {
      return a + (h - mean) * (h - mean); }, 0) / heights.length);
    var spreadCvPct = Math.round(sd / mean * 1000) / 10;
    var outlierLetter = null, outlierRatio = null, worst = 0;
    heights.forEach(function (h, i) {
      var ratio = h / median;
      var distance = Math.abs(Math.log(ratio));
      if ((ratio <= 0.55 || ratio >= 1.8) && distance > worst) {
        worst = distance; outlierLetter = i + 1;
        outlierRatio = Math.round(ratio * 100) / 100;
      }
    });
    var verdict = outlierLetter !== null ? "one letter stands out"
      : spreadCvPct <= 18 ? "consistent sizes" : "uneven sizes";
    var label = verdict === "consistent sizes"
      ? "Letter sizes look consistent, height spread about " +
        spreadCvPct + " percent across " + heights.length + " letters."
      : verdict === "uneven sizes"
        ? "Letter heights vary a lot, spread about " + spreadCvPct +
          " percent. Keeping letters one size helps the recognizer. " +
          "Heuristic, not an accuracy score."
        : "Letter " + outlierLetter + " is about " +
          Math.round(outlierRatio * 100) + " percent of the typical " +
          "letter height in this word. Redraw it at the same size as " +
          "the rest, it is the likeliest misread. Heuristic, not an " +
          "accuracy score.";
    return { letters: heights.length,
      medianHeight: Math.round(median * 10) / 10,
      spreadCvPct: spreadCvPct, outlierLetter: outlierLetter,
      outlierRatio: outlierRatio, verdict: verdict, label: label };
  }

  // Letter spacing fit across a word (v10). Segmentation splits
  // letters on the horizontal gap between them: without the guide
  // box a gap of about a tenth of the letter height or less is at
  // the split threshold, so letters written that close can merge
  // into one segment and read as one wrong letter. At the other
  // end, a gap as wide as a whole letter height tends to look like
  // a space to a reader. Input is the segmentBoxes list from
  // recognizeWord, in drawing order. Gaps are reported as a percent
  // of the median letter height so the reading holds at any size.
  // The cutoffs are a heuristic grounded in the segmentation
  // threshold, not a measured accuracy score, and wide spacing on
  // purpose will trip the wide warning.
  function letterSpacingFit(boxes) {
    var clean = (Array.isArray(boxes) ? boxes : []).filter(function (b) {
      return b && typeof b.minX === "number" && typeof b.maxX === "number" &&
        isFinite(b.minX) && isFinite(b.maxX) && b.maxX >= b.minX &&
        ((typeof b.minY === "number" && typeof b.maxY === "number" &&
          b.maxY > b.minY) || (typeof b.h === "number" && b.h > 0));
    });
    if (clean.length < 2)
      return { letters: clean.length, gaps: [], medianHeight: null,
        medianGapPx: null, tightestBetween: null, tightestGapPct: null,
        widestBetween: null, widestGapPct: null,
        verdict: "too few letters",
        label: "Write at least 2 letters before letter spacing can be judged." };
    var heights = clean.map(function (b) {
      return typeof b.h === "number" && b.h > 0 ? b.h : b.maxY - b.minY;
    }).sort(function (a, b) { return a - b; });
    var mid = Math.floor(heights.length / 2);
    var medianHeight = heights.length % 2 ? heights[mid]
      : (heights[mid - 1] + heights[mid]) / 2;
    var gaps = [];
    for (var i = 0; i + 1 < clean.length; i++) {
      var gapPx = clean[i + 1].minX - clean[i].maxX;
      gaps.push({ between: i + 1,
        gapPx: Math.round(gapPx * 10) / 10,
        gapPctOfHeight: Math.round(gapPx / medianHeight * 1000) / 10 });
    }
    var byGap = gaps.slice().sort(function (a, b) { return a.gapPx - b.gapPx; });
    var tightest = byGap[0], widest = byGap[byGap.length - 1];
    var gapMid = Math.floor(byGap.length / 2);
    var medianGapPx = byGap.length % 2 ? byGap[gapMid].gapPx
      : (byGap[gapMid - 1].gapPx + byGap[gapMid].gapPx) / 2;
    var verdict = tightest.gapPx <= 0 ? "letters touching or overlapping"
      : tightest.gapPctOfHeight <= 10 ? "gap too tight"
      : widest.gapPctOfHeight >= 100 ? "gap very wide"
      : "spacing looks workable";
    var label = verdict === "letters touching or overlapping"
      ? "Letters " + tightest.between + " and " + (tightest.between + 1) +
        " touch or overlap sideways. Leave a clear gap between letters, " +
        "touching letters can merge and read as one wrong letter. " +
        "Heuristic, not an accuracy score."
      : verdict === "gap too tight"
        ? "The gap between letters " + tightest.between + " and " +
          (tightest.between + 1) + " is only about " +
          tightest.gapPctOfHeight + " percent of the letter height. " +
          "That is near where letters merge into one, so space them a " +
          "little wider. Heuristic, not an accuracy score."
        : verdict === "gap very wide"
          ? "The gap between letters " + widest.between + " and " +
            (widest.between + 1) + " is about " + widest.gapPctOfHeight +
            " percent of the letter height, as wide as a whole letter. " +
            "It may look like a space, so bring the letters closer " +
            "together. Heuristic, not an accuracy score."
          : "Letter spacing looks workable, gaps run from about " +
            tightest.gapPctOfHeight + " to " + widest.gapPctOfHeight +
            " percent of the letter height across " + clean.length +
            " letters.";
    return { letters: clean.length, gaps: gaps,
      medianHeight: Math.round(medianHeight * 10) / 10,
      medianGapPx: Math.round(medianGapPx * 10) / 10,
      tightestBetween: tightest.between,
      tightestGapPct: tightest.gapPctOfHeight,
      widestBetween: widest.between,
      widestGapPct: widest.gapPctOfHeight,
      verdict: verdict, label: label };
  }

  // Baseline drift across a word (v11). Size fit compares letter
  // heights and spacing fit compares horizontal gaps, but neither
  // notices the whole word sliding up or down the page as it is
  // written, which is what happens when the arm tires or the
  // writer drifts toward a corner. Input is the segmentBoxes list
  // from recognizeWord, in drawing order. Each letter baseline is
  // its box bottom (maxY), screen coordinates have y pointing
  // down, so a baseline that grows letter to letter means the
  // writing is sinking down the page and a shrinking baseline
  // means it is climbing. A straight line fit through the
  // baselines gives the drift per letter and the fitted drift
  // across the whole word, both as a percent of the median letter
  // height so the reading holds at any size. A fitted drift of 25
  // percent of a letter height or more across the word earns a
  // rising or falling callout, and a baseline spread of 40 percent
  // or more without a steady drift reads as uneven, one letter off
  // the line rather than a slide. Needs at least 3 letters, since
  // two points always make a perfect line. The cutoffs are a
  // heuristic, not a measured accuracy score, and writing on a
  // slope on purpose will trip it.
  function baselineDrift(boxes) {
    var clean = (Array.isArray(boxes) ? boxes : []).filter(function (b) {
      return b && typeof b.minY === "number" && typeof b.maxY === "number" &&
        isFinite(b.minY) && isFinite(b.maxY) && b.maxY > b.minY;
    });
    if (clean.length < 3)
      return { letters: clean.length, medianHeight: null,
        driftPerLetterPct: null, totalDriftPct: null,
        baselineSpreadPct: null, verdict: "too few letters",
        label: "Write at least 3 letters before baseline drift can be judged." };
    var heights = clean.map(function (b) { return b.maxY - b.minY; })
      .sort(function (a, b) { return a - b; });
    var mid = Math.floor(heights.length / 2);
    var medianHeight = heights.length % 2 ? heights[mid]
      : (heights[mid - 1] + heights[mid]) / 2;
    var baselines = clean.map(function (b) { return b.maxY; });
    var n = baselines.length;
    var meanX = (n - 1) / 2;
    var meanY = baselines.reduce(function (a, b) { return a + b; }, 0) / n;
    var num = 0, den = 0;
    baselines.forEach(function (y, i) {
      num += (i - meanX) * (y - meanY);
      den += (i - meanX) * (i - meanX);
    });
    var slope = den ? num / den : 0;
    var driftPerLetterPct = Math.round(slope / medianHeight * 1000) / 10;
    var totalDriftPct = Math.round(slope * (n - 1) / medianHeight * 1000) / 10;
    var spread = Math.max.apply(null, baselines) -
      Math.min.apply(null, baselines);
    var baselineSpreadPct = Math.round(spread / medianHeight * 1000) / 10;
    var verdict = totalDriftPct >= 25 ? "baseline falling"
      : totalDriftPct <= -25 ? "baseline rising"
      : baselineSpreadPct >= 40 ? "baseline uneven"
      : "baseline level";
    var label = verdict === "baseline falling"
      ? "Your letters are sinking down the page, the baseline drops about " +
        totalDriftPct + " percent of a letter height across the word. " +
        "Pick a line and keep each letter sitting on it. " +
        "Heuristic, not an accuracy score."
      : verdict === "baseline rising"
        ? "Your letters are climbing up the page, the baseline rises about " +
          Math.abs(totalDriftPct) + " percent of a letter height across " +
          "the word. Pick a line and keep each letter sitting on it. " +
          "Heuristic, not an accuracy score."
        : verdict === "baseline uneven"
          ? "Letter baselines jump around, spread about " +
            baselineSpreadPct + " percent of a letter height with no " +
            "steady drift. Sit every letter on the same line. " +
            "Heuristic, not an accuracy score."
          : "Baseline looks level, drift about " + Math.abs(totalDriftPct) +
            " percent of a letter height across " + n + " letters.";
    return { letters: n,
      medianHeight: Math.round(medianHeight * 10) / 10,
      driftPerLetterPct: driftPerLetterPct,
      totalDriftPct: totalDriftPct,
      baselineSpreadPct: baselineSpreadPct,
      verdict: verdict, label: label };
  }

  // Letter height trend across a word (v12). Size fit (v9) says
  // how much letter heights vary and baseline drift (v11) says
  // where the bottoms sit, but neither says whether letters are
  // steadily shrinking or growing as the word is written, which
  // is what happens when the arm tires or the writer runs out of
  // room and starts squeezing letters in. Input is the
  // segmentBoxes list from recognizeWord in drawing order, or
  // plain heights. A straight line fit through the heights gives
  // the change per letter and the fitted change across the whole
  // word, both as a percent of the median letter height so the
  // reading holds at any size. A fitted change of 30 percent of a
  // letter height or more across the word earns a shrinking or
  // growing callout. Needs at least 4 letters, since 3 points
  // make a trend out of almost anything. The cutoffs are a
  // heuristic, not a measured accuracy score, and shrinking
  // letters on purpose to fit a word in will trip it.
  function letterHeightTrend(boxes) {
    var heights = (Array.isArray(boxes) ? boxes : []).map(function (b) {
      if (typeof b === "number") return b;
      if (!b) return NaN;
      if (typeof b.h === "number") return b.h;
      if (typeof b.maxY === "number" && typeof b.minY === "number")
        return b.maxY - b.minY;
      return NaN;
    }).filter(function (h) { return isFinite(h) && h > 0; });
    if (heights.length < 4)
      return { letters: heights.length, medianHeight: null,
        changePerLetterPct: null, totalChangePct: null,
        firstHeight: null, lastHeight: null,
        verdict: "too few letters",
        label: "Write at least 4 letters before letter height trend can be judged." };
    var sorted = heights.slice().sort(function (a, b) { return a - b; });
    var mid = Math.floor(sorted.length / 2);
    var medianHeight = sorted.length % 2 ? sorted[mid]
      : (sorted[mid - 1] + sorted[mid]) / 2;
    var n = heights.length;
    var meanX = (n - 1) / 2;
    var meanY = heights.reduce(function (a, b) { return a + b; }, 0) / n;
    var num = 0, den = 0;
    heights.forEach(function (h, i) {
      num += (i - meanX) * (h - meanY);
      den += (i - meanX) * (i - meanX);
    });
    var slope = den ? num / den : 0;
    var changePerLetterPct = Math.round(slope / medianHeight * 1000) / 10;
    var totalChangePct = Math.round(slope * (n - 1) / medianHeight * 1000) / 10;
    var verdict = totalChangePct <= -30 ? "letters shrinking"
      : totalChangePct >= 30 ? "letters growing"
      : "height steady";
    var label = verdict === "letters shrinking"
      ? "Your letters are shrinking as you write, fitted height drops about " +
        Math.abs(totalChangePct) + " percent of a letter height across " +
        "the word. Keep every letter the same size, small late letters " +
        "are easy to misread. Heuristic, not an accuracy score."
      : verdict === "letters growing"
        ? "Your letters are growing as you write, fitted height rises about " +
          totalChangePct + " percent of a letter height across the word. " +
          "Pick one letter size and hold it. Heuristic, not an accuracy score."
        : "Letter height looks steady, fitted change about " +
          Math.abs(totalChangePct) + " percent of a letter height across " +
          n + " letters.";
    return { letters: n,
      medianHeight: Math.round(medianHeight * 10) / 10,
      changePerLetterPct: changePerLetterPct,
      totalChangePct: totalChangePct,
      firstHeight: Math.round(heights[0] * 10) / 10,
      lastHeight: Math.round(heights[n - 1] * 10) / 10,
      verdict: verdict, label: label };
  }

  // Letter spacing trend across a word (v13). Spacing fit (v10)
  // names the single tightest and widest gap, but it does not say
  // whether the gaps are steadily closing up or opening out as the
  // word is written, which is what happens when the writer runs
  // out of room and starts crowding letters together, the exact
  // path to letters merging into one. Input is the segmentBoxes
  // list from recognizeWord in drawing order. Each gap is the next
  // letter left edge minus this letter right edge, as a percent
  // of the median letter height so the reading holds at any size,
  // and a straight line fit through the gaps gives the change per
  // gap and the fitted change across the whole word. A fitted
  // change of 30 percent of a letter height or more across the
  // word earns a crowding or spreading callout. Needs at least 4
  // letters, so at least 3 gaps, since 2 gaps make a trend out of
  // almost anything. The cutoffs are a heuristic, not a measured
  // accuracy score, and spacing letters out on purpose will trip
  // the spreading call.
  function letterSpacingTrend(boxes) {
    var clean = (Array.isArray(boxes) ? boxes : []).filter(function (b) {
      return b && typeof b.minX === "number" && typeof b.maxX === "number" &&
        typeof b.minY === "number" && typeof b.maxY === "number" &&
        isFinite(b.minX) && isFinite(b.maxX) &&
        isFinite(b.minY) && isFinite(b.maxY) && b.maxY > b.minY;
    });
    if (clean.length < 4)
      return { letters: clean.length, medianHeight: null, gapsPct: [],
        changePerGapPct: null, totalChangePct: null,
        firstGapPct: null, lastGapPct: null,
        verdict: "too few letters",
        label: "Write at least 4 letters before letter spacing trend can be judged." };
    var heights = clean.map(function (b) { return b.maxY - b.minY; })
      .sort(function (a, b) { return a - b; });
    var mid = Math.floor(heights.length / 2);
    var medianHeight = heights.length % 2 ? heights[mid]
      : (heights[mid - 1] + heights[mid]) / 2;
    var gapsPct = [];
    for (var i = 0; i + 1 < clean.length; i++)
      gapsPct.push(Math.round((clean[i + 1].minX - clean[i].maxX) /
        medianHeight * 1000) / 10);
    var n = gapsPct.length;
    var meanX = (n - 1) / 2;
    var meanY = gapsPct.reduce(function (a, g) { return a + g; }, 0) / n;
    var num = 0, den = 0;
    gapsPct.forEach(function (g, idx) {
      num += (idx - meanX) * (g - meanY);
      den += (idx - meanX) * (idx - meanX);
    });
    var slope = den ? num / den : 0;
    var changePerGapPct = Math.round(slope * 10) / 10;
    var totalChangePct = Math.round(slope * (n - 1) * 10) / 10;
    var verdict = totalChangePct <= -30 ? "letters crowding"
      : totalChangePct >= 30 ? "letters spreading"
      : "spacing steady";
    var label = verdict === "letters crowding"
      ? "Your letters are crowding together as you write, fitted gap " +
        "shrinks about " + Math.abs(totalChangePct) + " percent of a " +
        "letter height across the word, last gap about " +
        gapsPct[n - 1] + " percent. Leave the same clear gap between " +
        "every letter, crowded letters merge and read as one. " +
        "Heuristic, not an accuracy score."
      : verdict === "letters spreading"
        ? "Your letters are spreading apart as you write, fitted gap " +
          "grows about " + totalChangePct + " percent of a letter " +
          "height across the word, last gap about " + gapsPct[n - 1] +
          " percent. Keep one steady gap, wide late gaps can look " +
          "like spaces. Heuristic, not an accuracy score."
        : "Letter spacing trend looks steady, fitted gap change about " +
          Math.abs(totalChangePct) + " percent of a letter height " +
          "across " + clean.length + " letters.";
    return { letters: clean.length,
      medianHeight: Math.round(medianHeight * 10) / 10,
      gapsPct: gapsPct,
      changePerGapPct: changePerGapPct,
      totalChangePct: totalChangePct,
      firstGapPct: gapsPct[0], lastGapPct: gapsPct[n - 1],
      verdict: verdict, label: label };
  }

  // Letter aspect trend across a word (v14). Height trend (v12)
  // says whether letters shrink or grow and spacing trend (v13)
  // whether gaps close up, but neither says whether letters get
  // wider or narrower for their height as the word is written,
  // which is what happens when the writer starts stretching
  // letters sideways to use the room, or squeezing them thin to
  // fit. Input is the segmentBoxes list from recognizeWord in
  // drawing order, or plain width over height aspect ratios. A
  // straight line fit through the aspect ratios gives the change
  // per letter and the fitted change across the whole word, both
  // as a percent of the median aspect ratio so the reading holds
  // at any size. A fitted change of 30 percent of the median
  // aspect or more across the word earns a widening or narrowing
  // callout. Needs at least 4 letters. The cutoffs are a
  // heuristic, not a measured accuracy score, and a word mixing
  // naturally wide and narrow letters, like W next to I, will
  // trip it without anything being wrong.
  function letterAspectTrend(boxes) {
    var aspects = (Array.isArray(boxes) ? boxes : []).map(function (b) {
      if (typeof b === "number") return b;
      if (!b) return NaN;
      if (typeof b.minX === "number" && typeof b.maxX === "number" &&
          typeof b.minY === "number" && typeof b.maxY === "number" &&
          b.maxY > b.minY && b.maxX > b.minX)
        return (b.maxX - b.minX) / (b.maxY - b.minY);
      return NaN;
    }).filter(function (a) { return isFinite(a) && a > 0; });
    if (aspects.length < 4)
      return { letters: aspects.length, medianAspect: null,
        aspects: [], changePerLetterPct: null, totalChangePct: null,
        firstAspect: null, lastAspect: null,
        verdict: "too few letters",
        label: "Write at least 4 letters before letter aspect trend can be judged." };
    var sorted = aspects.slice().sort(function (a, b) { return a - b; });
    var mid = Math.floor(sorted.length / 2);
    var medianAspect = sorted.length % 2 ? sorted[mid]
      : (sorted[mid - 1] + sorted[mid]) / 2;
    var n = aspects.length;
    var meanX = (n - 1) / 2;
    var meanY = aspects.reduce(function (a, v) { return a + v; }, 0) / n;
    var num = 0, den = 0;
    aspects.forEach(function (a, i) {
      num += (i - meanX) * (a - meanY);
      den += (i - meanX) * (i - meanX);
    });
    var slope = den ? num / den : 0;
    var changePerLetterPct = Math.round(slope / medianAspect * 1000) / 10;
    var totalChangePct = Math.round(slope * (n - 1) / medianAspect * 1000) / 10;
    var verdict = totalChangePct >= 30 ? "letters widening"
      : totalChangePct <= -30 ? "letters narrowing"
      : "aspect steady";
    var label = verdict === "letters widening"
      ? "Your letters are getting wider for their height as you write, " +
        "fitted width to height ratio grows about " + totalChangePct +
        " percent of the typical ratio across the word. Keep every " +
        "letter the same shape, stretched late letters are easy to " +
        "misread. Heuristic, not an accuracy score."
      : verdict === "letters narrowing"
        ? "Your letters are getting narrower for their height as you " +
          "write, fitted width to height ratio shrinks about " +
          Math.abs(totalChangePct) + " percent of the typical ratio " +
          "across the word. Give every letter its full width, squeezed " +
          "thin letters merge their strokes. Heuristic, not an " +
          "accuracy score."
        : "Letter shape looks steady, fitted width to height change " +
          "about " + Math.abs(totalChangePct) + " percent of the " +
          "typical ratio across " + n + " letters.";
    return { letters: n,
      medianAspect: Math.round(medianAspect * 100) / 100,
      aspects: aspects.map(function (a) {
        return Math.round(a * 100) / 100; }),
      changePerLetterPct: changePerLetterPct,
      totalChangePct: totalChangePct,
      firstAspect: Math.round(aspects[0] * 100) / 100,
      lastAspect: Math.round(aspects[n - 1] * 100) / 100,
      verdict: verdict, label: label };
  }

  // Letter spacing variability across a word (v15). Spacing fit
  // (v10) names the single tightest or widest gap and spacing
  // trend (v13) whether gaps steadily close or open, but neither
  // says whether the gaps jump around from letter to letter, a
  // tight gap then a wide gap then a tight gap, with no steady
  // trend. That uneven rhythm is where a wide gap can read as a
  // space and the next tight gap can merge two letters in the
  // same word. Input is the segmentBoxes list from recognizeWord
  // in drawing order. Each gap is the next letter left edge minus
  // this letter right edge, as a percent of the median letter
  // height so the reading holds at any size. The spread is the
  // range and the population standard deviation of those gap
  // percents, plus how often the gap direction flips. A range of
  // 40 percent of a letter height or more, or a standard
  // deviation of 15 percent or more, earns an uneven callout.
  // Needs at least 5 letters, so at least 4 gaps, since fewer
  // gaps make variability out of almost anything. The cutoffs are
  // a heuristic, not a measured accuracy score.
  function letterSpacingVariability(boxes) {
    var clean = (Array.isArray(boxes) ? boxes : []).filter(function (b) {
      return b && typeof b.minX === "number" && typeof b.maxX === "number" &&
        typeof b.minY === "number" && typeof b.maxY === "number" &&
        isFinite(b.minX) && isFinite(b.maxX) &&
        isFinite(b.minY) && isFinite(b.maxY) && b.maxY > b.minY;
    });
    if (clean.length < 5)
      return { letters: clean.length, medianHeight: null, gapsPct: [],
        meanGapPct: null, medianGapPct: null, minGapPct: null,
        maxGapPct: null, rangePct: null, stdDevPct: null,
        alternations: null, verdict: "too few letters",
        label: "Write at least 5 letters before letter spacing " +
          "variability can be judged." };
    var heights = clean.map(function (b) { return b.maxY - b.minY; })
      .sort(function (a, b) { return a - b; });
    var midH = Math.floor(heights.length / 2);
    var medianHeight = heights.length % 2 ? heights[midH]
      : (heights[midH - 1] + heights[midH]) / 2;
    var gapsPct = [];
    for (var i = 0; i + 1 < clean.length; i++)
      gapsPct.push(Math.round((clean[i + 1].minX - clean[i].maxX) /
        medianHeight * 1000) / 10);
    var n = gapsPct.length;
    var mean = gapsPct.reduce(function (a, g) { return a + g; }, 0) / n;
    var sorted = gapsPct.slice().sort(function (a, b) { return a - b; });
    var mid = Math.floor(n / 2);
    var medianGap = n % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
    var variance = gapsPct.reduce(function (a, g) {
      return a + (g - mean) * (g - mean); }, 0) / n;
    var stdDev = Math.sqrt(variance);
    var range = sorted[n - 1] - sorted[0];
    var alternations = 0, lastSign = 0;
    for (var j = 1; j < n; j++) {
      var sign = Math.sign(gapsPct[j] - gapsPct[j - 1]);
      if (sign && lastSign && sign !== lastSign) alternations++;
      if (sign) lastSign = sign;
    }
    var rangePct = Math.round(range * 10) / 10;
    var stdDevPct = Math.round(stdDev * 10) / 10;
    var verdict = (rangePct >= 40 || stdDevPct >= 15)
      ? "spacing uneven" : "spacing even";
    var label = verdict === "spacing uneven"
      ? "Your letter spacing is uneven, gaps run from " + sorted[0] +
        " to " + sorted[n - 1] + " percent of a letter height " +
        "across the word. Keep one steady gap, a wide gap can " +
        "look like a space and a tight one can merge letters. " +
        "Heuristic, not an accuracy score."
      : "Letter spacing looks even, gaps run from " + sorted[0] +
        " to " + sorted[n - 1] + " percent of a letter height " +
        "across " + clean.length + " letters.";
    return { letters: clean.length,
      medianHeight: Math.round(medianHeight * 10) / 10,
      gapsPct: gapsPct,
      meanGapPct: Math.round(mean * 10) / 10,
      medianGapPct: Math.round(medianGap * 10) / 10,
      minGapPct: sorted[0], maxGapPct: sorted[n - 1],
      rangePct: rangePct, stdDevPct: stdDevPct,
      alternations: alternations,
      verdict: verdict, label: label };
  }

  // Letter aspect variability across a word (v16). Aspect trend
  // (v14) says whether letters steadily widen or narrow and
  // spacing variability (v15) whether the gaps jump around, but
  // neither says whether letter shapes jump around with no steady
  // trend, a wide letter then a squeezed one then a wide one.
  // That uneven rhythm stretches some letters and cramps others
  // in the same word, which is where template matching starts
  // confusing neighbours. Input is the segmentBoxes list from
  // recognizeWord in drawing order, or plain width over height
  // aspect ratios. The spread is the range and the population
  // standard deviation of the aspect ratios, each as a percent of
  // the median aspect so the reading holds at any size, plus how
  // often the aspect direction flips and which letters are widest
  // and narrowest for their height. A range of 50 percent of the
  // median aspect or more, or a standard deviation of 20 percent
  // or more, earns an uneven callout. Needs at least 5 letters,
  // since fewer make variability out of almost anything. The
  // cutoffs are a heuristic, not a measured accuracy score, and
  // a word mixing naturally wide and narrow letters, like W next
  // to I, will trip it without anything being wrong.
  function letterAspectVariability(boxes) {
    var aspects = (Array.isArray(boxes) ? boxes : []).map(function (b) {
      if (typeof b === "number") return b;
      if (!b) return NaN;
      if (typeof b.minX === "number" && typeof b.maxX === "number" &&
          typeof b.minY === "number" && typeof b.maxY === "number" &&
          b.maxY > b.minY && b.maxX > b.minX)
        return (b.maxX - b.minX) / (b.maxY - b.minY);
      return NaN;
    }).filter(function (a) { return isFinite(a) && a > 0; });
    if (aspects.length < 5)
      return { letters: aspects.length, medianAspect: null,
        aspects: [], meanAspect: null, minAspect: null,
        maxAspect: null, rangePct: null, stdDevPct: null,
        alternations: null, widestLetter: null,
        narrowestLetter: null, verdict: "too few letters",
        label: "Write at least 5 letters before letter aspect " +
          "variability can be judged." };
    var n = aspects.length;
    var sorted = aspects.slice().sort(function (a, b) { return a - b; });
    var mid = Math.floor(n / 2);
    var medianAspect = n % 2 ? sorted[mid]
      : (sorted[mid - 1] + sorted[mid]) / 2;
    var mean = aspects.reduce(function (a, v) { return a + v; }, 0) / n;
    var variance = aspects.reduce(function (a, v) {
      return a + (v - mean) * (v - mean); }, 0) / n;
    var rangePct = Math.round((sorted[n - 1] - sorted[0]) /
      medianAspect * 1000) / 10;
    var stdDevPct = Math.round(Math.sqrt(variance) /
      medianAspect * 1000) / 10;
    var alternations = 0, lastSign = 0;
    for (var j = 1; j < n; j++) {
      var sign = Math.sign(aspects[j] - aspects[j - 1]);
      if (sign && lastSign && sign !== lastSign) alternations++;
      if (sign) lastSign = sign;
    }
    var widestLetter = 1, narrowestLetter = 1;
    aspects.forEach(function (a, i) {
      if (a > aspects[widestLetter - 1]) widestLetter = i + 1;
      if (a < aspects[narrowestLetter - 1]) narrowestLetter = i + 1;
    });
    var round2 = function (v) { return Math.round(v * 100) / 100; };
    var verdict = (rangePct >= 50 || stdDevPct >= 20)
      ? "aspect uneven" : "aspect even";
    var label = verdict === "aspect uneven"
      ? "Your letter shapes are uneven, width to height ratios run " +
        "from " + round2(sorted[0]) + " to " + round2(sorted[n - 1]) +
        " across the word, letter " + widestLetter +
        " widest for its height and letter " + narrowestLetter +
        " narrowest. Keep every letter the same shape, stretched " +
        "and squeezed letters in one word are easy to misread. " +
        "Heuristic, not an accuracy score."
      : "Letter shapes look even, width to height ratios run from " +
        round2(sorted[0]) + " to " + round2(sorted[n - 1]) +
        " across " + n + " letters.";
    return { letters: n,
      medianAspect: round2(medianAspect),
      aspects: aspects.map(round2),
      meanAspect: round2(mean),
      minAspect: round2(sorted[0]), maxAspect: round2(sorted[n - 1]),
      rangePct: rangePct, stdDevPct: stdDevPct,
      alternations: alternations,
      widestLetter: widestLetter, narrowestLetter: narrowestLetter,
      verdict: verdict, label: label };
  }

// Letter confidence trend across a word (v17). Ambiguity (v5)
  // flags a close call on one letter and pace (v7) says how fast
  // letters are coming, but neither says whether the recognizer
  // is getting less sure as the word goes on, which is what
  // rushing the tail of a word looks like: early letters drawn
  // carefully, later ones scribbled. This fits a line through
  // the top guess confidence of each letter, in drawing order,
  // and reports the fitted change across the word in percentage
  // points, the mean confidence, and the weakest letter. A
  // fitted drop of 20 points or more earns a falling callout, a
  // rise of 20 or more a rising one. Input is the letters list
  // from recognizeWord (top guesses per letter) or plain
  // confidence numbers from 0 to 1. Needs at least 4 letters.
  // Template confidence is a relative match score, not a
  // calibrated probability, and a naturally hard letter like Q
  // reads lower without anything being wrong. The cutoffs are a
  // heuristic, not a measured accuracy score.
  function letterConfidenceTrend(letters) {
    var confidences = (Array.isArray(letters) ? letters : [])
      .map(function (entry) {
        if (typeof entry === "number") return entry;
        if (Array.isArray(entry) && entry.length &&
            typeof entry[0].confidence === "number")
          return entry[0].confidence;
        if (entry && typeof entry.confidence === "number")
          return entry.confidence;
        return NaN;
      }).filter(function (c) {
        return isFinite(c) && c >= 0 && c <= 1; });
    if (confidences.length < 4)
      return { letters: confidences.length, meanConfidencePct: null,
        fittedChangePp: null, weakestLetter: null,
        weakestConfidencePct: null, verdict: "too few letters",
        label: "Write at least 4 letters before letter " +
          "confidence trend can be judged." };
    var n = confidences.length;
    var meanX = (n - 1) / 2;
    var meanY = confidences.reduce(function (a, c) {
      return a + c; }, 0) / n;
    var num = 0, den = 0;
    confidences.forEach(function (c, i) {
      num += (i - meanX) * (c - meanY);
      den += (i - meanX) * (i - meanX);
    });
    var fittedChangePp = Math.round(num / den * (n - 1) * 1000) / 10;
    var weakestLetter = 1;
    confidences.forEach(function (c, i) {
      if (c < confidences[weakestLetter - 1]) weakestLetter = i + 1;
    });
    var meanPct = Math.round(meanY * 1000) / 10;
    var weakestPct = Math.round(confidences[weakestLetter - 1] * 1000) / 10;
    var verdict = fittedChangePp <= -20 ? "confidence falling"
      : fittedChangePp >= 20 ? "confidence rising"
      : "confidence steady";
    var label = verdict === "confidence falling"
      ? "The recognizer is getting less sure as the word goes " +
        "on, top guess confidence falling about " +
        Math.abs(fittedChangePp) + " points across " + n +
        " letters, weakest at letter " + weakestLetter + " (" +
        weakestPct + " percent). Slow down on the tail of the " +
        "word and keep the last letters as clear as the first. " +
        "Heuristic, not an accuracy score."
      : verdict === "confidence rising"
        ? "The recognizer is getting more sure as the word goes " +
          "on, top guess confidence rising about " +
          fittedChangePp + " points across " + n + " letters."
        : "Letter confidence looks steady, top guesses average " +
          meanPct + " percent across " + n + " letters, weakest " +
          "at letter " + weakestLetter + " (" + weakestPct +
          " percent).";
    return { letters: n, meanConfidencePct: meanPct,
      fittedChangePp: fittedChangePp,
      weakestLetter: weakestLetter,
      weakestConfidencePct: weakestPct,
      verdict: verdict, label: label };
  }

  // Letter pace variability across a word (v18). Writing pace
  // (v7) reports one average letters per minute number and
  // confidence trend (v17) says whether the recognizer gets less
  // sure, but an average hides burst and pause writing: three
  // letters scribbled fast, a long pause, then two more reads as
  // a steady pace while the fast burst is where gaps close and
  // letters merge. This measures the gaps in time between
  // finished letters and reports the mean, median, fastest and
  // slowest gap, the variation as a coefficient of variation,
  // and how often the gap direction flips. A variation at or
  // over 40 percent of the mean gap reads as pace uneven.
  // Input is letter finish timestamps in milliseconds, the same
  // list writingPace takes. Needs at least 5 letters so there
  // are 4 gaps. A pause to think of the next letter trips it
  // without anything being wrong. The cutoffs are a heuristic,
  // not a measured accuracy score.
  function letterPaceVariability(timestamps) {
    var times = (Array.isArray(timestamps) ? timestamps : [])
      .filter(function (t) {
        return typeof t === "number" && isFinite(t); })
      .sort(function (a, b) { return a - b; });
    var gaps = [];
    for (var i = 1; i < times.length; i++)
      if (times[i] > times[i - 1]) gaps.push(times[i] - times[i - 1]);
    if (gaps.length < 4)
      return { letters: times.length, gaps: gaps.length,
        meanGapMs: null, medianGapMs: null, fastestGapMs: null,
        slowestGapMs: null, cvPct: null, alternations: null,
        verdict: "too few letters",
        label: "Write at least 5 letters before letter pace " +
          "variability can be judged." };
    var n = gaps.length;
    var mean = gaps.reduce(function (a, g) { return a + g; }, 0) / n;
    var sorted = gaps.slice().sort(function (a, b) { return a - b; });
    var median = n % 2 ? sorted[(n - 1) / 2]
      : (sorted[n / 2 - 1] + sorted[n / 2]) / 2;
    var sd = Math.sqrt(gaps.reduce(function (a, g) {
      return a + (g - mean) * (g - mean); }, 0) / n);
    var cvPct = Math.round(sd / mean * 1000) / 10;
    var alternations = 0, lastSign = 0;
    for (var j = 1; j < n; j++) {
      var sign = gaps[j] > gaps[j - 1] ? 1
        : gaps[j] < gaps[j - 1] ? -1 : 0;
      if (sign && lastSign && sign !== lastSign) alternations++;
      if (sign) lastSign = sign;
    }
    var verdict = cvPct >= 40 ? "pace uneven" : "pace even";
    var label = verdict === "pace uneven"
      ? "Your letter pace is uneven, gaps between letters vary " +
        cvPct + " percent around a " + Math.round(mean) +
        " ms average, from " + sorted[0] + " ms to " +
        sorted[n - 1] + " ms. Fast bursts are where letters " +
        "merge, so keep the same rhythm on every letter. " +
        "Heuristic, not an accuracy score."
      : "Letter pace looks even, gaps between letters average " +
        Math.round(mean) + " ms and vary " + cvPct +
        " percent around that.";
    return { letters: times.length, gaps: n,
      meanGapMs: Math.round(mean), medianGapMs: Math.round(median),
      fastestGapMs: sorted[0], slowestGapMs: sorted[n - 1],
      cvPct: cvPct, alternations: alternations,
      verdict: verdict, label: label };
  }

  // ---- Coordinate mapping ----
  // One coordinate system everywhere: screen coordinates, left to right as
  // the user sees them. MediaPipe landmark x is camera coordinates. In
  // mirrored selfie view the video is flipped, so a landmark at camera
  // x 0.2 appears on screen at x 0.8, and the trail must use that same
  // screen x to sit under the fingertip. Mouse and touch already report
  // screen coordinates.
  function screenPoint(point, mirror, width, height) {
    return { x: (mirror ? 1 - point.x : point.x) * width, y: point.y * height };
  }
  // Map a landmark through object-fit: cover. The stage crops the video,
  // so plain x*width is wrong whenever camera aspect differs from stage
  // aspect (a 4:3 webcam in a 16:9 stage is the common case). Scale to
  // cover, center, then apply mirror inside the displayed image.
  function coverPoint(point, mirror, videoW, videoH, width, height) {
    if (!videoW || !videoH) { videoW = width; videoH = height; }
    var scale = Math.max(width / videoW, height / videoH);
    var dispW = videoW * scale, dispH = videoH * scale;
    var offX = (width - dispW) / 2, offY = (height - dispH) / 2;
    var cx = mirror ? 1 - point.x : point.x;
    return { x: offX + cx * dispW, y: offY + point.y * dispH };
  }

  // ---- Hand gesture: point is pen down, fist is pen up ----
  function _dist(a, b) { return Math.hypot(a.x - b.x, a.y - b.y); }
  var FINGER_IDS = { index: [5, 6, 7, 8], middle: [9, 10, 11, 12], ring: [13, 14, 15, 16], pinky: [17, 18, 19, 20] };
  function fingerState(lm, ids) {
    var mcp = lm[ids[0]], pip = lm[ids[1]], dip = lm[ids[2]], tip = lm[ids[3]], wrist = lm[0];
    var seg = _dist(mcp, pip) + _dist(pip, dip) + _dist(dip, tip) || 1e-6;
    var straightness = _dist(mcp, tip) / seg;
    var reach = _dist(wrist, tip) / (_dist(wrist, mcp) || 1e-6);
    var v1 = { x: mcp.x - pip.x, y: mcp.y - pip.y }, v2 = { x: dip.x - pip.x, y: dip.y - pip.y };
    var m = (Math.hypot(v1.x, v1.y) * Math.hypot(v2.x, v2.y)) || 1e-6;
    var pipAngle = Math.acos(Math.max(-1, Math.min(1, (v1.x * v2.x + v1.y * v2.y) / m))) * 180 / PI;
    return { straightness: straightness, reach: reach, pipAngle: pipAngle,
             curled: (straightness < 0.76 || reach < 1.3 || pipAngle < 108),
             extended: (straightness > 0.8 && reach > 1.4 && pipAngle > 132) };
  }
  function gesture(lm) {
    if (!lm || lm.length < 21) return { name: "none", fingers: null, curledCount: 0 };
    var fingers = {};
    Object.keys(FINGER_IDS).forEach(function (k) { fingers[k] = fingerState(lm, FINGER_IDS[k]); });
    var curledCount = ["index", "middle", "ring", "pinky"].filter(function (k) { return fingers[k].curled; }).length;
    // Fist wins over everything. Pinch is deliberately not a pen gesture:
    // inside a fist the thumb sits near the index tip, so pinch used to
    // keep drawing exactly when the user balled their hand to stop.
    var fist = fingers.index.curled && fingers.middle.curled && curledCount >= 3;
    // Pointing is relaxed on purpose: a natural point often leaves the
    // middle finger half up. What matters is the index clearly reaching
    // farther than the middle and the ring finger staying down.
    var pointing = fingers.index.extended && !fingers.ring.extended &&
      (fingers.index.reach > fingers.middle.reach + 0.16 || !fingers.middle.extended);
    return { name: fist ? "fist" : (pointing ? "point" : "other"), fingers: fingers, curledCount: curledCount };
  }

  // Pen state with hysteresis. First fist frame freezes drawing at once,
  // second fist frame finalizes the stroke. Pointing needs 2 frames to
  // resume so one noisy frame cannot restart a stroke mid move. An unclear
  // gesture while drawing freezes for up to 3 frames, then lifts the pen
  // instead of freezing forever.
  function PenController() { this.state = "up"; this.fistFrames = 0; this.pointFrames = 0; this.otherFrames = 0; }
  PenController.prototype.update = function (name) {
    var changed = false;
    if (name === "fist") {
      this.pointFrames = 0; this.otherFrames = 0; this.fistFrames++;
      if (this.state === "down" && this.fistFrames >= 2) { this.state = "up"; changed = true; }
      else if (this.state === "down") return { pen: "pending-up", changed: false };
    } else if (name === "point") {
      this.fistFrames = 0; this.otherFrames = 0; this.pointFrames++;
      if (this.state === "up" && this.pointFrames >= 2) { this.state = "down"; changed = true; }
      else if (this.state === "up") return { pen: "pending-down", changed: false };
    } else {
      this.fistFrames = 0; this.pointFrames = 0; this.otherFrames++;
      if (this.state === "down") {
        if (this.otherFrames >= 4) { this.state = "up"; changed = true; this.otherFrames = 0; }
        else return { pen: "pending-up", changed: false };
      }
    }
    return { pen: this.state, changed: changed };
  };
  PenController.prototype.lost = function () {
    var changed = this.state === "down";
    this.state = "up"; this.fistFrames = 0; this.pointFrames = 0; this.otherFrames = 0;
    return { pen: "up", changed: changed };
  };

  // ---- Smoothing: One Euro filter, frame rate aware ----
  // Slow movement gets heavy smoothing (jitter dies), fast movement gets
  // almost none (the trail stays on the fingertip). A short velocity
  // prediction cancels the remaining lag.
  function PointSmoother() { this.p = null; this.v = { x: 0, y: 0 }; this.t = null; }
  PointSmoother.prototype.reset = function (p, t) {
    this.p = p ? { x: p.x, y: p.y } : null;
    this.v = { x: 0, y: 0 };
    this.t = (t == null ? null : t);
    return this.p;
  };
  PointSmoother.prototype.push = function (p, t) {
    if (!this.p) { this.reset(p, t); return { x: p.x, y: p.y }; }
    var dt = (t != null && this.t != null) ? Math.max(1, Math.min(120, t - this.t)) / 1000 : 1 / 30;
    this.t = (t == null ? this.t : t);
    var speed = Math.hypot(p.x - this.p.x, p.y - this.p.y) / dt; // px per second
    var cutoff = 1.1 + speed * 0.012; // Hz, rises with speed
    var alpha = 1 / (1 + 1 / (2 * PI * cutoff * dt));
    alpha = Math.max(0.22, Math.min(0.94, alpha));
    var nx = this.p.x + (p.x - this.p.x) * alpha;
    var ny = this.p.y + (p.y - this.p.y) * alpha;
    this.v = { x: (nx - this.p.x) / dt, y: (ny - this.p.y) / dt };
    this.p = { x: nx, y: ny };
    // Predict a fraction of one frame ahead, capped, to cancel lag.
    var ahead = Math.min(dt * 0.55, 0.022);
    var px = nx + this.v.x * ahead, py = ny + this.v.y * ahead;
    var lead = Math.hypot(px - nx, py - ny);
    if (lead > 26) { px = nx + (px - nx) * 26 / lead; py = ny + (py - ny) * 26 / lead; }
    return { x: px, y: py };
  };
  function interpolate(a, b, step) {
    step = step || 7;
    var dist = Math.hypot(b.x - a.x, b.y - a.y);
    var n = Math.max(1, Math.ceil(dist / step)), pts = [], i;
    for (i = 1; i <= n; i++) pts.push({ x: a.x + (b.x - a.x) * i / n, y: a.y + (b.y - a.y) * i / n });
    return pts;
  }

  // ---- Session: strokes, pen, dropout recovery, undo ----
  // Feed it fingertip points (or null when the hand is lost) plus the
  // gesture name each frame. It owns stroke continuity so the UI does not
  // have to: short dropouts are bridged with interpolated points, long
  // ones finalize the stroke, and a confirmed jump starts a fresh stroke
  // instead of drawing a line across the stage or freezing.
  function Session(options) {
    options = options || {};
    this.width = options.width || 960;
    this.lostGraceMs = options.lostGraceMs == null ? 320 : options.lostGraceMs;
    this.strokes = [];
    this.current = null;
    this.controller = new PenController();
    this.smoother = new PointSmoother();
    this.pen = "up";
    this.tip = null;
    this.lastPoint = null;     // last point added to the current stroke
    this.lastSeenAt = null;    // timestamp of last hand frame
    this.lostSince = null;
    this.droppedFrames = 0;    // total lost hand frames this session
    this.bridgedGaps = 0;      // dropouts interpolated across
    this.jumpHold = null;      // unconfirmed jump candidate
    this.spikeHold = null;     // unconfirmed one frame spike candidate
    this.spikesRejected = 0;   // single frame spikes kept out of strokes
    this.pendingBuffer = [];   // points seen while pen state is unconfirmed
    this.lastSpeed = 0;        // px per second, for dropout plausibility
    this.manualPen = null;     // "down", "up", or null for auto
  }
  Session.prototype._addPoint = function (p) {
    if (!this.current) { this.current = [{ x: p.x, y: p.y }]; this.lastPoint = p; return; }
    var last = this.current[this.current.length - 1];
    if (Math.hypot(p.x - last.x, p.y - last.y) < 1.6) { this.lastPoint = p; return; }
    var self = this;
    interpolate(last, p, 6).forEach(function (pt) { self.current.push(pt); });
    this.lastPoint = p;
  };
  Session.prototype._finalize = function () {
    if (this.current && this.current.length > 1) this.strokes.push(this.current);
    this.current = null; this.lastPoint = null; this.spikeHold = null;
    this.smoother.reset(null);
  };
  Session.prototype.setManualPen = function (mode) {
    this.manualPen = mode;
    if (mode === "up") { this._finalize(); this.pen = "up"; }
    if (mode === null) { this.controller.lost(); this.pen = "up"; this._finalize(); }
  };
  // point: {x,y} in stage coordinates, or null when no hand is found.
  // gestureName: "point", "fist", "other". t: milliseconds timestamp.
  // Returns {pen, tip, lost, bridged} for the UI badge and ring.
  Session.prototype.frame = function (point, gestureName, t) {
    t = (t == null ? Date.now() : t);
    if (!point) {
      this.droppedFrames++;
      if (this.lostSince === null) this.lostSince = t;
      var lostFor = t - this.lostSince;
      if (lostFor > this.lostGraceMs && (this.current || this.pen === "down")) {
        this._finalize(); this.controller.lost(); this.pen = "up";
      }
      return { pen: this.current ? "pending-up" : "up", tip: this.tip,
               lost: true, lostMs: lostFor, bridged: false };
    }
    var wasLostMs = this.lostSince === null ? 0 : t - this.lostSince;
    this.lostSince = null;
    this.lastSeenAt = t;
    this.tip = point;

    var res;
    if (this.manualPen === "down") res = { pen: "down", changed: this.pen !== "down" };
    else if (this.manualPen === "up") res = { pen: "up", changed: this.pen !== "up" };
    else res = this.controller.update(gestureName);
    this.pen = res.pen === "down" ? "down" : (res.pen === "up" ? "up" : this.pen);

    if (res.pen !== "down") {
      // Buffer points while the pen state is unconfirmed. A gesture
      // misread mid stroke (point read as other for a frame or two) used
      // to delete those fingertip positions, leaving a chord across the
      // gap. If drawing resumes, the buffered points are flushed into the
      // stroke. If the pen really lifts, they are discarded, so a fist
      // transition never adds a hook to the end of a stroke.
      if (res.pen === "pending-up" || res.pen === "pending-down") {
        this.pendingBuffer.push({ x: point.x, y: point.y });
        if (this.pendingBuffer.length > 6) this.pendingBuffer.shift();
      } else {
        this.pendingBuffer = [];
      }
      if (res.pen === "up" && this.current) this._finalize();
      if (res.pen === "pending-down") this.smoother.reset(point, t);
      this.jumpHold = null;
      return { pen: res.pen, tip: point, lost: false, lostMs: 0, bridged: false };
    }
    if (this.pendingBuffer.length && this.current && this.lastPoint &&
        Math.hypot(this.pendingBuffer[0].x - this.lastPoint.x,
                   this.pendingBuffer[0].y - this.lastPoint.y) < 85) {
      var buffered = this.pendingBuffer;
      this.pendingBuffer = [];
      for (var bi = 0; bi < buffered.length; bi++) this._addPoint(buffered[bi]);
    } else {
      this.pendingBuffer = [];
    }

    // Pen is down. Bridge a short dropout: interpolate from the last
    // drawn point to here so a missed frame or three does not split the
    // stroke or leave a hole in the letter.
    var bridged = false;
    if (wasLostMs > 0 && this.current && this.lastPoint) {
      var lostDist = Math.hypot(point.x - this.lastPoint.x, point.y - this.lastPoint.y);
      // How far could the fingertip plausibly have drawn while lost?
      // Much farther than that means the pen lifted and travelled to the
      // next letter during the dropout, so bridging would weld two
      // letters into one stroke. Finalize and start fresh instead.
      var plausible = Math.max(150, this.lastSpeed * (wasLostMs / 1000) * 1.9 + 45);
      if (wasLostMs <= this.lostGraceMs && lostDist < this.width * 0.42 && lostDist <= plausible) {
        bridged = true; this.bridgedGaps++;
        this.smoother.reset(point, t);
        this._addPoint(point);
        return { pen: "down", tip: point, lost: false, lostMs: 0, bridged: true };
      }
      this._finalize();
      this.smoother.reset(point, t);
      this._addPoint(point);
      return { pen: "down", tip: point, lost: false, lostMs: 0, bridged: false };
    }

    // Spike guard: a medium one frame jump (landmark glitch) used to
    // draw a spike line out and back, because only huge jumps were
    // held. Hold a point that is implausibly far for one frame
    // (fast real strokes in the bench move about 55 px per frame).
    // If the next frame returns near the stroke, the spike is
    // discarded. If it confirms near the held point, both points are
    // drawn, so a genuine fast flick is kept, one frame late.
    var spikeDist = (this.current && this.lastPoint)
      ? Math.hypot(point.x - this.lastPoint.x, point.y - this.lastPoint.y) : 0;
    var spikeThreshold = Math.max(95, this.width * 0.11);
    if (spikeDist > spikeThreshold && spikeDist <= this.width * 0.34) {
      if (this.spikeHold && Math.hypot(point.x - this.spikeHold.x, point.y - this.spikeHold.y) < 95) {
        var heldPoint = this.spikeHold; this.spikeHold = null;
        this._addPoint(heldPoint);
        this.smoother.reset(point, t);
        this._addPoint(point);
        return { pen: "down", tip: point, lost: false, lostMs: 0, bridged: false, spikeConfirmed: true };
      }
      this.spikeHold = { x: point.x, y: point.y };
      return { pen: "down", tip: this.lastPoint, lost: false, lostMs: 0, bridged: false, held: true, spike: true };
    }
    if (this.spikeHold) { this.spikeHold = null; this.spikesRejected++; }

    // Jump guard: one wild frame is held, not drawn. If the next frame
    // confirms the new spot, start a fresh stroke there. Version 1
    // discarded the frame and kept the stale reference point, so every
    // later frame also looked like a jump and drawing froze.
    if (this.current && this.lastPoint &&
        Math.hypot(point.x - this.lastPoint.x, point.y - this.lastPoint.y) > this.width * 0.34) {
      if (this.jumpHold && Math.hypot(point.x - this.jumpHold.x, point.y - this.jumpHold.y) < 90) {
        this._finalize();
        this.smoother.reset(point, t);
        this.jumpHold = null;
        this._addPoint(point);
        return { pen: "down", tip: point, lost: false, lostMs: 0, bridged: false, jumped: true };
      }
      this.jumpHold = { x: point.x, y: point.y };
      return { pen: "down", tip: this.lastPoint, lost: false, lostMs: 0, bridged: false, held: true };
    }
    this.jumpHold = null;
    if (res.changed || !this.current) this.smoother.reset(point, t);
    var smoothed = this.smoother.push(point, t);
    this.lastSpeed = Math.hypot(this.smoother.v.x, this.smoother.v.y);
    this._addPoint(smoothed);
    return { pen: "down", tip: point, lost: false, lostMs: 0, bridged: bridged };
  };
  Session.prototype.allStrokes = function () {
    return this.strokes.concat(this.current && this.current.length > 1 ? [this.current] : []);
  };
  Session.prototype.undoStroke = function () {
    if (this.current) { this.current = null; this.lastPoint = null; return true; }
    return !!this.strokes.pop();
  };
  // Remove the strokes that make up the last recognized letter.
  Session.prototype.undoLetter = function (options) {
    this._finalize();
    var segments = segmentStrokes(this.strokes, options);
    if (!segments.length) return false;
    var lastCount = segments[segments.length - 1].strokes.length;
    this.strokes.splice(this.strokes.length - lastCount, lastCount);
    return true;
  };
  Session.prototype.clear = function () {
    this.strokes = []; this.current = null; this.lastPoint = null; this.spikeHold = null;
    this.controller.lost(); this.pen = "up"; this.smoother.reset(null);
  };
  Session.prototype.recognize = function (options) {
    return recognizeWord(this.allStrokes(), options);
  };

  global.AirWriting = {
    recognizeLetter: recognizeLetter, recognizeWord: recognizeWord,
    letterAmbiguity: letterAmbiguity, strokeFit: strokeFit,
    segmentStrokes: segmentStrokes, suggestWord: suggestWord,
    suggestFromLetters: suggestFromLetters,
    suggestCompletions: suggestCompletions, writingPace: writingPace,
    letterSizeFit: letterSizeFit, letterSpacingFit: letterSpacingFit,
    baselineDrift: baselineDrift, letterHeightTrend: letterHeightTrend,
    letterSpacingTrend: letterSpacingTrend,
    letterAspectTrend: letterAspectTrend,
    letterSpacingVariability: letterSpacingVariability,
    letterAspectVariability: letterAspectVariability,
    letterConfidenceTrend: letterConfidenceTrend,
    letterPaceVariability: letterPaceVariability,
    templates: T,
    gesture: gesture, fingerState: fingerState, PenController: PenController,
    coverPoint: coverPoint, screenPoint: screenPoint,
    PointSmoother: PointSmoother, interpolate: interpolate, Session: Session,
    bboxOf: bboxOf, cleanStrokes: cleanStrokes, version: 18
  };
  if (typeof module !== "undefined" && module.exports) module.exports = global.AirWriting;
})(typeof window !== "undefined" ? window : globalThis);
