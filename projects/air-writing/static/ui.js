// Air Writing demo UI. Works in two homes with the same element ids:
// the standalone local app index.html, and the self contained portfolio
// snippet (air-writing-snippet.html) where this file is inlined.
// Webcam tracking uses MediaPipe Hands from a CDN. Mouse and touch always
// work, camera or not. Video never leaves the device.
(function () {
  "use strict";
  var root = document.getElementById("aw2Root");
  if (!root || typeof AirWriting === "undefined") return;
  function el(id) { return document.getElementById(id); }
  var video = el("aw2Video"), canvas = el("aw2Canvas"), ctx = canvas.getContext("2d");
  var badge = el("aw2Badge"), statusEl = el("aw2Status"), wordEl = el("aw2Word");
  var guessEl = el("aw2Guesses"), suggestEl = el("aw2Suggest"), sentenceEl = el("aw2Sentence");
  var W = 960, H = 540;
  var session = new AirWriting.Session({ width: W });
  var mirror = true;
  var guideOn = true;
  var guideH = 240;
  try {
    var saved = parseInt(localStorage.getItem("aw2GuideH"), 10);
    if (saved >= 120 && saved <= 420) guideH = saved;
  } catch (e) { /* storage unavailable, keep default */ }
  var guideTop = function () { return Math.round((H - guideH) / 2); };
  var slotWidth = function () { return Math.round(guideH * 0.92); };
  var guideX = 36;
  var sentence = "";
  var preview = null;        // last recognizeWord result
  var previewWord = "";      // preview after top 3 chip edits
  var paceTimes = [];        // when letters were finished, for pace feedback
  var paceLetterCount = 0;   // letters counted in the current word
  var hands = null, camera = null, camOn = false;
  var lastLandmarks = null, lastFrameAt = 0, recognizeTimer = null;
  var mouseDown = false;

  function guideOptions() {
    return guideOn ? { guideHeight: guideH, slotWidth: slotWidth(), guideX: guideX }
                   : {};
  }
  function fitCanvas() {
    var r = canvas.getBoundingClientRect();
    if (!r.width || !r.height) return;
    var dpr = Math.min(window.devicePixelRatio || 1, 2);
    var w = Math.round(r.width * dpr), h = Math.round(r.height * dpr);
    if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
    redraw();
  }
  window.addEventListener("resize", fitCanvas);

  function setBadge(state, label) {
    badge.textContent = label;
    var colors = {
      down: ["#14532d", "#86efac", "#37d67a"],
      up: ["#7f1d1d", "#fca5a5", "#ef4444"],
      pending: ["#713f12", "#fde68a", "#f5c518"]
    }[state] || ["#713f12", "#fde68a", "#f5c518"];
    badge.style.background = colors[0];
    badge.style.color = colors[1];
    badge.style.borderColor = colors[2];
  }
  function redraw() {
    ctx.setTransform(canvas.width / W, 0, 0, canvas.height / H, 0, 0);
    ctx.clearRect(0, 0, W, H);
    ctx.lineCap = "round"; ctx.lineJoin = "round";
    if (guideOn) {
      var top = guideTop(), base = top + guideH, sw = slotWidth(), x;
      ctx.shadowBlur = 0;
      ctx.strokeStyle = "rgba(125,211,252,0.55)"; ctx.lineWidth = 2;
      ctx.setLineDash([10, 8]);
      ctx.beginPath(); ctx.moveTo(guideX, top); ctx.lineTo(W - 20, top); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(guideX, base); ctx.lineTo(W - 20, base); ctx.stroke();
      ctx.setLineDash([]);
      ctx.strokeStyle = "rgba(125,211,252,0.22)"; ctx.lineWidth = 1.5;
      for (x = guideX; x < W - 20; x += sw) {
        ctx.beginPath(); ctx.moveTo(x, top); ctx.lineTo(x, base); ctx.stroke();
      }
      ctx.fillStyle = "rgba(125,211,252,0.8)";
      ctx.font = "600 17px system-ui, sans-serif";
      ctx.fillText("write capital letters in the guide lane, one per slot", guideX + 6, top - 12);
    }
    // Faint hand skeleton so the user can see what the tracker sees.
    if (lastLandmarks && camOn) {
      var CONN = [[0,1],[1,2],[2,3],[3,4],[0,5],[5,6],[6,7],[7,8],[5,9],[9,10],[10,11],[11,12],
                  [9,13],[13,14],[14,15],[15,16],[13,17],[17,18],[18,19],[19,20],[0,17]];
      ctx.shadowBlur = 0;
      ctx.strokeStyle = "rgba(55,214,122,0.45)"; ctx.lineWidth = 2;
      CONN.forEach(function (c) {
        var a = AirWriting.coverPoint(lastLandmarks[c[0]], mirror, video.videoWidth, video.videoHeight, W, H);
        var b = AirWriting.coverPoint(lastLandmarks[c[1]], mirror, video.videoWidth, video.videoHeight, W, H);
        ctx.beginPath(); ctx.moveTo(a.x, a.y); ctx.lineTo(b.x, b.y); ctx.stroke();
      });
    }
    session.allStrokes().forEach(function (s) {
      if (s.length < 2) return;
      ctx.strokeStyle = "#37d67a"; ctx.lineWidth = 7;
      ctx.shadowColor = "#37d67a"; ctx.shadowBlur = 14;
      ctx.beginPath(); ctx.moveTo(s[0].x, s[0].y);
      s.forEach(function (pt) { ctx.lineTo(pt.x, pt.y); });
      ctx.stroke();
      ctx.strokeStyle = "#eafff2"; ctx.lineWidth = 2.5; ctx.shadowBlur = 0;
      ctx.stroke();
    });
    if (session.tip) {
      var down = session.pen === "down";
      ctx.shadowBlur = 0;
      ctx.strokeStyle = down ? "#37d67a" : "#ef4444"; ctx.lineWidth = 3;
      ctx.beginPath(); ctx.arc(session.tip.x, session.tip.y, 15, 0, 7); ctx.stroke();
      ctx.fillStyle = "#ffffff";
      ctx.beginPath(); ctx.arc(session.tip.x, session.tip.y, 4, 0, 7); ctx.fill();
    }
  }

  function showPreview() {
    if (!session.allStrokes().length) {
      preview = null; previewWord = ""; paceLetterCount = 0;
      wordEl.textContent = ""; guessEl.innerHTML = ""; suggestEl.innerHTML = "";
      return;
    }
    preview = session.recognize(guideOptions());
    previewWord = preview.word;
    // A rising letter count means new letters were finished. Stamp
    // them for the pace readout. Undo lowers the count without
    // erasing history, so rewriting a letter counts as writing it.
    if (preview.letters.length > paceLetterCount) {
      var paceNow = performance.now();
      for (var pi = paceLetterCount; pi < preview.letters.length; pi++)
        paceTimes.push(paceNow);
      paceTimes = paceTimes.filter(function (t) { return paceNow - t <= 60000; });
    }
    paceLetterCount = preview.letters.length;
    renderPreview();
  }
  function renderPreview() {
    wordEl.textContent = previewWord;
    guessEl.innerHTML = "";
    if (!preview) return;
    preview.letters.forEach(function (top, i) {
      var row = document.createElement("div");
      row.className = "aw2-guess-row";
      var label = document.createElement("span");
      label.textContent = "Letter " + (i + 1) + ": ";
      row.appendChild(label);
      top.forEach(function (t) {
        var chip = document.createElement("button");
        chip.type = "button";
        chip.className = "aw2-chip" + (previewWord[i] === t.letter ? " aw2-chip-on" : "");
        chip.textContent = t.letter + " " + Math.round(t.confidence * 100) + "%";
        chip.title = "Use " + t.letter + " for letter " + (i + 1);
        chip.onclick = function () {
          previewWord = previewWord.slice(0, i) + t.letter + previewWord.slice(i + 1);
          renderPreview();
        };
        row.appendChild(chip);
      });
      guessEl.appendChild(row);
    });
    var sug = AirWriting.suggestFromLetters(preview.letters);
    suggestEl.innerHTML = "";
    if (sug && sug !== previewWord) {
      var span = document.createElement("span");
      span.textContent = "Did you mean ";
      var btn = document.createElement("button");
      btn.type = "button"; btn.className = "aw2-chip"; btn.textContent = sug;
      btn.onclick = function () { previewWord = sug; renderPreview(); };
      suggestEl.appendChild(span); suggestEl.appendChild(btn);
      var q = document.createElement("span"); q.textContent = " ?";
      suggestEl.appendChild(q);
    }
    var sizeFit = AirWriting.letterSizeFit(preview.segmentBoxes);
    if (sizeFit.verdict === "one letter stands out" ||
        sizeFit.verdict === "uneven sizes") {
      var sizeEl = document.createElement("div");
      sizeEl.className = "aw2-muted";
      sizeEl.textContent = sizeFit.label;
      suggestEl.appendChild(sizeEl);
    }
    var spacingFit = AirWriting.letterSpacingFit(preview.segmentBoxes);
    if (spacingFit.verdict === "letters touching or overlapping" ||
        spacingFit.verdict === "gap too tight" ||
        spacingFit.verdict === "gap very wide") {
      var spacingEl = document.createElement("div");
      spacingEl.className = "aw2-muted";
      spacingEl.textContent = spacingFit.label;
      suggestEl.appendChild(spacingEl);
    }
    var driftFit = AirWriting.baselineDrift(preview.segmentBoxes);
    if (driftFit.verdict === "baseline falling" ||
        driftFit.verdict === "baseline rising" ||
        driftFit.verdict === "baseline uneven") {
      var driftEl = document.createElement("div");
      driftEl.className = "aw2-muted";
      driftEl.textContent = driftFit.label;
      suggestEl.appendChild(driftEl);
    }
    var heightTrend = AirWriting.letterHeightTrend(preview.segmentBoxes);
    if (heightTrend.verdict === "letters shrinking" ||
        heightTrend.verdict === "letters growing") {
      var heightEl = document.createElement("div");
      heightEl.className = "aw2-muted";
      heightEl.textContent = heightTrend.label;
      suggestEl.appendChild(heightEl);
    }
    var spacingTrend = AirWriting.letterSpacingTrend(preview.segmentBoxes);
    if (spacingTrend.verdict === "letters crowding" ||
        spacingTrend.verdict === "letters spreading") {
      var spacingTrendEl = document.createElement("div");
      spacingTrendEl.className = "aw2-muted";
      spacingTrendEl.textContent = spacingTrend.label;
      suggestEl.appendChild(spacingTrendEl);
    }
    var confidenceTrend = AirWriting.letterConfidenceTrend(preview.letters);
    if (confidenceTrend.verdict === "confidence falling") {
      var confidenceEl = document.createElement("div");
      confidenceEl.className = "aw2-muted";
      confidenceEl.textContent = confidenceTrend.label;
      suggestEl.appendChild(confidenceEl);
    }
    var paceVariability = AirWriting.letterPaceVariability(paceTimes);
    if (paceVariability.verdict === "pace uneven") {
      var paceVariabilityEl = document.createElement("div");
      paceVariabilityEl.className = "aw2-muted";
      paceVariabilityEl.textContent = paceVariability.label;
      suggestEl.appendChild(paceVariabilityEl);
    }
    var pace = AirWriting.writingPace(paceTimes, performance.now());
    if (pace.perMinute !== null) {
      var paceEl = document.createElement("div");
      paceEl.className = "aw2-muted";
      paceEl.textContent = pace.label;
      suggestEl.appendChild(paceEl);
    }
  }
  function schedulePreview() {
    if (recognizeTimer) clearTimeout(recognizeTimer);
    recognizeTimer = setTimeout(showPreview, 450);
  }

  function onHand(lm, t) {
    lastLandmarks = lm;
    if (!lm) {
      var lost = session.frame(null, "none", t);
      setBadge("up", lost.lostMs > 320 ? "PEN UP - no hand" : "PEN UP? - hand lost, holding stroke");
      statusEl.textContent = "No hand found. Good light and one hand facing the camera work best. " +
        "Short dropouts are bridged, so keep pointing and it should pick the stroke back up.";
      redraw();
      return;
    }
    var pt = AirWriting.coverPoint(lm[8], mirror, video.videoWidth, video.videoHeight, W, H);
    var g = AirWriting.gesture(lm);
    var res = session.frame(pt, g.name, t);
    if (res.pen === "down") setBadge("down", res.bridged ? "PEN DOWN - gap bridged" : "PEN DOWN - drawing");
    else if (res.pen === "pending-up") setBadge("pending", "PEN UP? - fist or unclear");
    else if (res.pen === "pending-down") setBadge("pending", "PEN DOWN? - point");
    else setBadge("up", g.name === "fist" ? "PEN UP - fist" : "PEN UP - point to draw");
    statusEl.textContent = "Tracking your index fingertip. Point to draw, ball your hand into a fist to lift the pen. " +
      "Dropped frames bridged so far: " + session.bridgedGaps + ".";
    if (res.pen === "up") schedulePreview();
    redraw();
  }

  function makeHands() {
    if (typeof Hands === "undefined") {
      statusEl.textContent = "MediaPipe did not load from the CDN, so webcam tracking is off. " +
        "Check your internet connection and refresh, or draw with mouse or touch below.";
      return null;
    }
    var h = new Hands({ locateFile: function (f) { return "https://cdn.jsdelivr.net/npm/@mediapipe/hands/" + f; } });
    // Lower confidence gates than version 1 (0.6) so the hand is caught in
    // more frames. The pen hysteresis and dropout bridging absorb the
    // extra noise that comes with that.
    h.setOptions({ maxNumHands: 1, modelComplexity: 1, minDetectionConfidence: 0.5, minTrackingConfidence: 0.5 });
    h.onResults(function (res) {
      var lm = res.multiHandLandmarks && res.multiHandLandmarks[0];
      onHand(lm || null, performance.now());
    });
    return h;
  }
  el("aw2Start").onclick = function () {
    hands = hands || makeHands();
    if (!hands) return;
    var startFallback = function () {
      navigator.mediaDevices.getUserMedia({ video: { width: { ideal: 1280 }, height: { ideal: 720 } } })
        .then(function (stream) {
          video.srcObject = stream; camOn = true;
          return video.play();
        })
        .then(function () {
          var loop = function () {
            if (!camOn) return;
            hands.send({ image: video }).then(function () { requestAnimationFrame(loop); },
                                                 function () { requestAnimationFrame(loop); });
          };
          loop();
          statusEl.textContent = "Webcam running. Point your index finger to draw.";
        })
        .catch(function () {
          statusEl.textContent = "Camera blocked or unavailable. Allow camera permission, or draw with mouse or touch.";
        });
    };
    if (typeof Camera !== "undefined") {
      camera = new Camera(video, {
        onFrame: function () { return hands.send({ image: video }); },
        width: 1280, height: 720
      });
      camera.start().then(function () {
        camOn = true;
        statusEl.textContent = "Webcam running. Point your index finger to draw.";
      }).catch(startFallback);
    } else startFallback();
  };
  el("aw2Stop").onclick = function () {
    camOn = false;
    if (camera) { try { camera.stop(); } catch (e) { /* already stopped */ } }
    if (video.srcObject) { video.srcObject.getTracks().forEach(function (t) { t.stop(); }); video.srcObject = null; }
    video.pause();
    lastLandmarks = null;
    session.frame(null, "none", performance.now() + 1000);
    setBadge("up", "PEN UP - point to draw");
    statusEl.textContent = "Webcam stopped. Mouse and touch drawing still work.";
    redraw();
  };

  // Mouse and touch fallback, always on.
  function pos(ev) {
    var r = canvas.getBoundingClientRect();
    return { x: (ev.clientX - r.left) * W / r.width, y: (ev.clientY - r.top) * H / r.height };
  }
  canvas.addEventListener("pointerdown", function (ev) {
    mouseDown = true;
    canvas.setPointerCapture(ev.pointerId);
    var p = pos(ev);
    session.setManualPen("down");
    session.frame(p, "point", performance.now());
    setBadge("down", "PEN DOWN - mouse");
    redraw();
  });
  canvas.addEventListener("pointermove", function (ev) {
    if (!mouseDown) return;
    session.frame(pos(ev), "point", performance.now());
    redraw();
  });
  function mouseUp() {
    if (!mouseDown) return;
    mouseDown = false;
    session.setManualPen(null);
    el("aw2PenBtn").textContent = "Pen: auto";
    setBadge("up", "PEN UP - point to draw");
    schedulePreview();
    redraw();
  }
  canvas.addEventListener("pointerup", mouseUp);
  canvas.addEventListener("pointercancel", mouseUp);

  el("aw2PenBtn").onclick = function () {
    var next = session.manualPen === null ? "down" : (session.manualPen === "down" ? "up" : null);
    session.setManualPen(next);
    this.textContent = "Pen: " + (next === null ? "auto" : next);
    setBadge(next === "down" ? "down" : "up",
             next === "down" ? "PEN DOWN - manual" : next === "up" ? "PEN UP - manual" : "PEN UP - point to draw");
    redraw();
  };
  el("aw2Undo").onclick = function () { session.undoStroke(); showPreview(); redraw(); };
  el("aw2UndoLetter").onclick = function () { session.undoLetter(guideOptions()); showPreview(); redraw(); };
  el("aw2Clear").onclick = function () {
    session.clear(); preview = null; previewWord = ""; paceLetterCount = 0;
    wordEl.textContent = ""; guessEl.innerHTML = ""; suggestEl.innerHTML = "";
    setBadge("up", "PEN UP - point to draw");
    redraw();
  };
  el("aw2Recognize").onclick = function () { showPreview(); redraw(); };
  el("aw2AddWord").onclick = function () {
    showPreview();
    if (!previewWord) { statusEl.textContent = "Draw a word first, then add it to the sentence."; return; }
    sentence += (sentence && !sentence.endsWith(" ") ? " " : "") + previewWord + " ";
    sentenceEl.textContent = sentence;
    session.clear(); preview = null; previewWord = ""; paceLetterCount = 0;
    wordEl.textContent = ""; guessEl.innerHTML = ""; suggestEl.innerHTML = "";
    redraw();
  };
  el("aw2Backspace").onclick = function () {
    sentence = sentence.replace(/\s*\S+\s*$/, " ");
    if (sentence.trim() === "") sentence = "";
    sentenceEl.textContent = sentence;
  };
  el("aw2Speak").onclick = function () {
    var text = (sentence + " " + previewWord).trim();
    if (text && window.speechSynthesis) speechSynthesis.speak(new SpeechSynthesisUtterance(text));
  };
  el("aw2GuideBtn").onclick = function () {
    guideOn = !guideOn;
    this.textContent = "Guide: " + (guideOn ? "on" : "off");
    showPreview(); redraw();
  };
  function setGuideH(h) {
    guideH = Math.max(120, Math.min(420, Math.round(h)));
    try { localStorage.setItem("aw2GuideH", String(guideH)); } catch (e) { /* ignore */ }
    showPreview(); redraw();
  }
  el("aw2GuideMinus").onclick = function () { setGuideH(guideH - 30); };
  el("aw2GuidePlus").onclick = function () { setGuideH(guideH + 30); };
  el("aw2FitGuide").onclick = function () {
    var bb = AirWriting.bboxOf(session.allStrokes());
    if (!bb || bb.h < 30) {
      statusEl.textContent = "Draw one letter at your natural size first, then fit the guide to it.";
      return;
    }
    setGuideH(bb.h);
    statusEl.textContent = "Guide fitted to your letter height (" + guideH + " px). It is remembered on this device.";
  };
  el("aw2Mirror").onchange = function () {
    // Applies to new strokes only. Version 1 flipped the existing drawing
    // too, which mirrored letters the user had already written correctly.
    mirror = this.checked;
    video.style.transform = mirror ? "scaleX(-1)" : "none";
    statusEl.textContent = mirror
      ? "Mirror selfie view on: letters read left to right as you draw facing the camera."
      : "Mirror off: fingertip uses raw camera coordinates. Existing strokes are unchanged.";
    redraw();
  };
  root.addEventListener("keydown", function (ev) {
    if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "z") {
      ev.preventDefault(); session.undoStroke(); showPreview(); redraw();
    }
  });

  setBadge("up", "PEN UP - point to draw");
  fitCanvas();
  setTimeout(fitCanvas, 60);
})();
