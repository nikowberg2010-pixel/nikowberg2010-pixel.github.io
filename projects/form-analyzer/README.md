# Push-Up and Squat Form Analyzer

Counts reps and scores form for push-ups and squats from live webcam or uploaded video. Built for CFA training: push-ups are a scored Candidate Fitness Assessment event, and only correct reps count.

## Run

Windows: double click `run_windows.bat`, then open http://127.0.0.1:5010

Mac or Linux: `./run_mac_linux.sh`, then open http://127.0.0.1:5010

## How it works

1. MediaPipe Pose, a pretrained landmark detector, finds 33 body landmarks in the browser. Video never leaves your device.
2. Original analysis logic in `static/form.js` computes elbow, knee, and hip angles, depth, back straightness (shoulder to hip to ankle line), torso lean, left/right symmetry, tempo, and range of motion.
3. A rep state machine with hysteresis counts a rep only when you reach full depth and return to the top. Partial reps are flagged, not counted.
4. Every rep gets a form score out of 100 with specific feedback, for example go deeper, straighten your back, even out both arms, slow down.
5. CFA mode runs a 2 minute push-up test clock and reports full reps only. Sets save to history, reps export to CSV.

Demo mode runs a synthetic skeleton through the same analyzer, so it works with no camera. MediaPipe loads from a CDN, so webcam and upload modes need internet on first run.

## Honest limits

Side view works best. Front view hides depth, loose clothing and occlusion degrade landmarks, and scores are 2D video estimates, not a coach and not medical advice. Shoulder caution: if push-ups hurt your shoulder, stop, use an easier variation, and talk to a coach or physical therapist.

## Tests

`node test_form.js` checks angle math, synthetic push-up and squat rep counting, partial rep rejection, and form scoring.
