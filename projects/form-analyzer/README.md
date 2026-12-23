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

Demo mode runs a synthetic skeleton through the same analyzer, so it works with no camera, and it is also the fallback when the camera is blocked, missing, busy, or the pose model CDN fails to load. Each failure shows a plain message saying what to fix. MediaPipe loads from a CDN only when you press Start webcam or upload a video, so webcam and upload modes need internet on first run. Live angles get light smoothing so landmark jitter does not trip the rep thresholds, and frames with unclear landmarks are shown but not counted. A depth bar and live cue line show how close you are to full depth.

## Honest limits

Side view works best. Front view hides depth, loose clothing and occlusion degrade landmarks, and scores are 2D video estimates, not a coach and not medical advice. Shoulder caution: if push-ups hurt your shoulder, stop, use an easier variation, and talk to a coach or physical therapist.

## Tests

`node test_form.js` checks angle math, synthetic push-up and squat rep counting, partial rep rejection, form scoring, depth progress, angle smoothing, and camera error messages for mocked permission, missing camera, busy camera, insecure page, and CDN failure cases.

## Version 3, 2026-12-23

Webcam mode verified present in the page (Start webcam, getUserMedia,
demo fallback on failure). Each rep now records descent and ascent
time separately, dropping into depth in under 0.35 seconds loses
points with a specific cue, and summarizeSet reports average and best
score, partial rate, and a fatigue trend comparing the first half of
a set with the second half when at least 4 reps exist. Synthetic
skeleton tests only, no real webcam accuracy claim.

## Version 4, 2026-12-23

Left and right asymmetry now names a side. analyzePose reports a signed
symmetry gap (left joint angle minus right), each rep records which
side bent more at its worst symmetry moment, and feedback names that
side, for example your left elbow bends more than the other, instead
of only saying even out. summarizeSet adds an asymmetry summary: left
and right sided rep counts and a dominant side callout only when at
least 3 sided reps split 2 to 1 or stronger, so one odd rep does not
become a habit claim. Under 8 degrees either way reads as even.
Synthetic skeleton and synthetic metric tests only, no real webcam
accuracy claim.
Dec 23 update: v5 set consistency, tempo and score variation across reps, so repeatable sets read steadier than one good rep carrying the rest.
Dec 23 update: v6 next set recommendation. Clean repeatable sets earn a small rep increase, partial heavy sets back off, and sets that faded late or leaned on one side hold steady first. A plain heuristic, not coaching or medical advice.
Dec 23 update: v7 depth trend across a set. summarizeSet and the exported depthTrend compare first half and second half depth angle and range of motion, report the range percent drop, and give a shallowing, holding, or deepening verdict, shown under the feedback line on the standalone page. Needs at least 4 reps. Synthetic tests only, no real webcam accuracy claim.
Dec 23 update: v8 rep tempo trend across a set. summarizeSet and the exported tempoTrend compare first half and second half rep tempo and ascent time, report the percent change, and give a slowing, holding, or speeding up verdict. Needs at least 4 timed reps. The thresholds are a plain heuristic, not coaching or medical advice. Synthetic tests only, no real webcam accuracy claim.
Dec 23 update: v9 clean rep streak across a set. summarizeSet and the exported cleanStreak count reps scoring 85 or better, the longest clean streak, the streak still running, and the first rep under 70 where form broke, shown under the depth trend line on the standalone page. The 85 and 70 cutoffs are a plain heuristic on the 2D video score, not a CFA judge and not medical advice. Synthetic tests only, no real webcam accuracy claim.
Dec 23 update: v10 fault profile across a set. summarizeSet and the exported faultProfile check every rep against the same fault cutoffs the feedback cues use (shallow depth, back not straight or torso lean by exercise, one side bending more, tempo too fast, dropping into the bottom), count each fault across the set, and name the main limiter only when one fault flags on at least 2 reps, at least 30 percent of the set, and strictly more reps than any other fault. A tie reads as spread, and when the exercise is unknown depth, back, and lean are not judged instead of guessed. The cutoffs are a plain heuristic on the 2D video angles, not a CFA judge and not medical advice. Synthetic tests only, no real webcam accuracy claim.
Dec 23 update: v11 range of motion consistency across a set. summarizeSet and the exported rangeConsistency compare every rep range of motion, report the average, shortest, and longest range with the variation as a coefficient of variation, and name the shortest rep when it falls under 75 percent of the average, for example ranges of 80, 82, 48, 81, and 79 degrees read as variable with rep 3 shortest at 65 percent of average. Variation at or under 8 percent reads as consistent, at or under 15 percent as fairly consistent, above that as variable. Needs at least 3 reps with range data. The cutoffs are a plain heuristic on 2D video angles, not a CFA judge and not medical advice. Synthetic tests only, no real webcam accuracy claim.
Dec 23 update: v12 symmetry trend across a set. summarizeSet and the exported symmetryTrend compare the average left to right symmetry gap in the first half of a set with the second half, name the worst rep, and count reps over the 20 degree fault cutoff, so a gap widening late in a set (one side taking over as the other tires) shows up as a number. For example gaps of 4, 6, 5, 18, 24, and 22 degrees read as worsening, average gap 5 degrees in the first half against 21.3 in the second, worst rep 5 at 24 degrees. A change of 8 degrees or more either way earns a worsening or improving call. Needs at least 4 reps with symmetry data, shown under the clean streak line on the standalone page. The cutoffs are a plain heuristic on 2D video angles, not a CFA judge and not medical advice. Synthetic tests only, no real webcam accuracy claim.
Dec 23 update: v13 posture trend across a set. summarizeSet and the exported postureTrend compare average posture in the first half of a set with the second half, back deviation for push-ups (fault cutoff 18 degrees) and torso lean for squats (fault cutoff 50 degrees), name the worst rep, and count reps over the cutoff, so hips sagging a little more every rep shows up even while depth still looks fine. For example back deviation of 6, 8, 7, 16, 20, and 19 degrees reads as worsening, average 7 degrees in the first half against 18.3 in the second, worst rep 5 at 20 degrees. A change of 6 degrees or more either way earns a worsening or improving call. The exercise comes from the caller or from the reps themselves and is not guessed when unknown. Needs at least 4 reps with posture data, shown under the symmetry trend line on the standalone page. The cutoffs are a plain heuristic on 2D video angles, not a CFA judge and not medical advice. Synthetic tests only, no real webcam accuracy claim.
Dec 23 update: v14 descent trend across a set. Rep tempo trend already landed in v8, so this adds the way down on its own: summarizeSet and the exported descentTrend compare average descent time in the first half of a set with the second half, name the fastest rep, and count reps under the 0.35 second dropped descent cutoff, so reps dropping into the bottom late in a set show up even while total tempo looks unchanged. For example descent times of 0.8, 0.8, 0.8, 0.4, 0.3, and 0.2 seconds read as dropping faster, average 0.8 seconds down in the first half against 0.3 in the second, fastest rep 6 at 0.2 seconds. A change of 25 percent or more either way earns a dropping faster or more controlled call. Needs at least 4 reps with descent data, shown under the posture trend line on the standalone page. The cutoffs are a plain heuristic on 2D video timing, not a CFA judge and not medical advice. Synthetic tests only, no real webcam accuracy claim.
Dec 23 update: v15 rep duration variability trend across a set. Consistency already gives one variation number for the whole set and tempo trend says whether reps drift slower or faster, so this adds whether timing gets erratic late: summarizeSet and the exported durationVariabilityTrend compare the coefficient of variation of rep duration in the first half with the second half and name the rep furthest from the set average, since a set can hold the same average tempo while the last reps swing between rushed and grinding. For example rep times of 2, 2, 2, 1.6, 2.4, and 2 seconds read as more variable, variation 0 percent in the first half against 16.3 percent in the second at the same 2 second average, rep 4 furthest from average at 1.6 seconds. A change of 10 percentage points or more either way earns a more variable or steadier call. Needs at least 6 reps with tempo data so each half has 3. The cutoffs are a plain heuristic on 2D video timing, not a CFA judge and not medical advice. Synthetic tests only, no real webcam accuracy claim.
Dec 23 update: v16 phase balance trend across a set. Descent trend already tracks descent seconds on their own and tempo trend tracks total seconds per rep, so this adds the split between the way down and the way up: summarizeSet and the exported phaseBalanceTrend compare the average descent share of rep time in the first half of a set with the second half, report the average descent and ascent seconds behind each share, and name the rep with the smallest descent share, since a tiring set often drops into the bottom and grinds back up while total tempo barely moves, the faster drop and slower ascent cancelling out. For example three reps of 0.8 seconds down and 1.2 up followed by three of 0.4 down and 1.6 up read as dropping and grinding, descent share falling from 40 percent to 20 percent at the same 2 second tempo, where tempo trend reads holding. A share change of 10 percentage points or more either way earns the call. Needs at least 4 reps with descent and ascent data. The cutoffs are a plain heuristic on 2D video timing, not a CFA judge and not medical advice. Synthetic tests only, no real webcam accuracy claim.
