#!/usr/bin/env python3
"""Build the standalone Air Writing page and the portfolio snippet.

One source of truth: static/airwriting.js (recognizer and tracking) and
static/ui.js (demo UI). This script writes:

  index.html                            standalone local app page
  ../air-writing-snippet.html           self contained section for the
                                        portfolio page, everything inlined

Run: python3 build_snippet.py
"""
import os

BASE = os.path.dirname(os.path.abspath(__file__))
SNIPPET_PATH = os.path.join(BASE, "..", "air-writing-snippet.html")

STYLE = """
.aw2{max-width:1100px;margin:40px auto;padding:24px;border:1px solid #263b5c;border-radius:18px;background:#0b1626;color:#eef4ff;font-family:system-ui,sans-serif}
.aw2 h2{margin:6px 0 10px}
.aw2 .aw2-kicker{color:#37d67a;font-weight:800;letter-spacing:.08em;margin:0}
.aw2 button{font-size:1rem;padding:10px 14px;border-radius:10px;border:1px solid #35507a;background:#173057;color:#fff;cursor:pointer}
.aw2 button:hover{background:#1f4070}
.aw2 .aw2-row{display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin:12px 0}
.aw2 .aw2-stage{position:relative;background:#000;border-radius:14px;overflow:hidden;aspect-ratio:16/9;max-width:860px}
.aw2 video{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;transform:scaleX(-1)}
.aw2 canvas{position:absolute;inset:0;width:100%;height:100%;touch-action:none;cursor:crosshair}
.aw2 .aw2-badge{position:absolute;top:12px;left:12px;z-index:5;padding:10px 16px;border-radius:12px;border:3px solid #ef4444;background:#7f1d1d;color:#fca5a5;font-size:1.25rem;font-weight:900;pointer-events:none}
.aw2 .aw2-word{font-size:2.2rem;font-weight:900;min-height:2.6rem;letter-spacing:.04em}
.aw2 .aw2-sentence{font-size:1.4rem;min-height:2rem;background:#081120;border:1px solid #263b5c;border-radius:12px;padding:12px;word-wrap:break-word}
.aw2 .aw2-muted{color:#a9bdd8}
.aw2 .aw2-chip{padding:5px 10px;font-size:.95rem;margin:2px}
.aw2 .aw2-chip-on{background:#14532d;border-color:#37d67a}
.aw2 .aw2-guess-row{margin:4px 0}
.aw2 label{cursor:pointer}
""".strip()

SECTION = """
<section class="aw2" id="air-writing" data-group-section="daily">
<div id="aw2Root" tabindex="0">
<p class="aw2-kicker">COMPUTER VISION</p>
<h2>Air Writing</h2>
<p>Write capital letters in the air and watch them turn into text. MediaPipe Hands, a pretrained landmark detector, finds 21 landmarks per hand in your browser, so video never leaves your device. Point your index finger at the camera: pen down. Ball your hand into a fist: pen up, move to the next letter. My recognizer bridges dropped tracking frames, segments letters by gaps and guide slots, and template matches each letter against several common hand drawn forms, showing the top 3 guesses with confidence. Click a guess chip to fix a letter, then add the word to your sentence. No camera? Draw with mouse or touch on the stage. Browser camera permission is required for webcam mode. Works best with one hand facing the camera in good light.</p>
<div class="aw2-row">
<button id="aw2Start" type="button">Start webcam</button>
<button id="aw2Stop" type="button">Stop</button>
<label><input id="aw2Mirror" type="checkbox" checked> Mirror selfie view</label>
<span id="aw2Status" class="aw2-muted">MediaPipe loads from a CDN, so the first run needs internet. Mouse and touch drawing work without a camera.</span>
</div>
<div class="aw2-stage" id="aw2Stage">
<video id="aw2Video" playsinline muted></video>
<div class="aw2-badge" id="aw2Badge">PEN UP - point to draw</div>
<canvas id="aw2Canvas" width="960" height="540"></canvas>
</div>
<div class="aw2-row">
<button id="aw2PenBtn" type="button">Pen: auto</button>
<button id="aw2Recognize" type="button">Recognize</button>
<button id="aw2AddWord" type="button">Add word to sentence</button>
<button id="aw2Undo" type="button">Undo stroke</button>
<button id="aw2UndoLetter" type="button">Undo letter</button>
<button id="aw2Clear" type="button">Clear</button>
</div>
<div class="aw2-row">
<button id="aw2GuideBtn" type="button">Guide: on</button>
<button id="aw2GuideMinus" type="button">Guide smaller</button>
<button id="aw2GuidePlus" type="button">Guide bigger</button>
<button id="aw2FitGuide" type="button">Fit guide to my letters</button>
</div>
<div class="aw2-word" id="aw2Word"></div>
<div id="aw2Guesses"></div>
<div id="aw2Suggest" style="margin:8px 0"></div>
<h3>Sentence</h3>
<div class="aw2-sentence" id="aw2Sentence"></div>
<div class="aw2-row">
<button id="aw2Backspace" type="button">Delete last word</button>
<button id="aw2Speak" type="button">Speak</button>
</div>
<p class="aw2-muted">Honest limits: capital letters only, one word at a time, and letters still need a small gap or their own guide slot. Similar shapes like O and Q or I and T can confuse it, which is why top 3 guesses are shown and clickable. Template matching with hand tuned tracking, not a trained neural network. If the pen never lifts between letters the strokes join into one scribble, so make the fist clear between letters.</p>
<p><a href="https://github.com/nikowberg2010-pixel/nikowberg2010-pixel.github.io/tree/main/projects/air-writing">Download Air Writing source code</a>, including the recognizer, tracking session, and synthetic tests.</p>
</div>
</section>
""".strip()

CDN = """
<script src="https://cdn.jsdelivr.net/npm/@mediapipe/hands/hands.js"></script>
<script src="https://cdn.jsdelivr.net/npm/@mediapipe/camera_utils/camera_utils.js"></script>
""".strip()


def read(rel):
    with open(os.path.join(BASE, rel), encoding="utf-8") as f:
        return f.read()


def main():
    airwriting = read("static/airwriting.js")
    ui = read("static/ui.js")
    for name, text in [("airwriting.js", airwriting), ("ui.js", ui), ("section", SECTION)]:
        assert "\u2014" not in text, f"em dash found in {name}"

    snippet = (
        "<!-- Air Writing standalone card. Splice this whole block in place of\n"
        "     the old Sign Language Translator section. Self contained: scoped\n"
        "     styles (.aw2), MediaPipe Hands CDN, recognizer and UI inlined.\n"
        "     Element ids are aw2 prefixed so nothing collides with the page.\n"
        "     Generated by projects/air-writing/build_snippet.py, do not hand edit. -->\n"
        "<style>\n" + STYLE + "\n</style>\n"
        + SECTION + "\n"
        + CDN + "\n"
        "<script>\n" + airwriting + "\n</script>\n"
        "<script>\n" + ui + "\n</script>\n"
    )
    with open(SNIPPET_PATH, "w", encoding="utf-8") as f:
        f.write(snippet)

    index = (
        "<!DOCTYPE html>\n<html lang=\"en\"><head><meta charset=\"utf-8\">"
        "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">\n"
        "<title>Air Writing</title>\n<style>\n"
        "body{font-family:system-ui,sans-serif;background:#07101f;color:#eef4ff;margin:0;padding:24px}\n"
        + STYLE + "\n</style></head><body>\n"
        + SECTION + "\n"
        + CDN + "\n"
        "<script src=\"static/airwriting.js\"></script>\n"
        "<script src=\"static/ui.js\"></script>\n"
        "</body></html>\n"
    )
    with open(os.path.join(BASE, "index.html"), "w", encoding="utf-8") as f:
        f.write(index)
    print("wrote", os.path.normpath(SNIPPET_PATH), len(snippet), "bytes")
    print("wrote", os.path.join(BASE, "index.html"), len(index), "bytes")


if __name__ == "__main__":
    main()
