# Air Writing

Write capital letters in the air with your index finger and watch them turn into text. Point to put the pen down, ball your hand into a fist to lift it. Standalone project: the old Sign Language mode was removed, this is Air Writing only.

## Run

Windows: double click `run_windows.bat`, then open http://127.0.0.1:5010

Mac or Linux: `./run_mac_linux.sh`, then open http://127.0.0.1:5010

Your browser will ask for camera permission. Video stays on your device. MediaPipe loads from a CDN, so the first run needs internet. No camera? Draw with mouse or touch on the stage.

## How it works

1. MediaPipe Hands, a pretrained landmark detector, finds 21 landmarks per hand in the browser. Detection and tracking confidence gates are set to 0.5 so the hand is caught in more frames.
2. Gesture logic in `static/airwriting.js` reads finger curl, reach, and joint angles. A clear point is pen down, a fist is pen up, and a relaxed natural point with the middle finger half raised still counts.
3. The tracking Session owns stroke continuity. Short hand dropouts (up to about 320 ms) are bridged with interpolated points so a missed frame does not split a stroke or leave a hole in a letter. Longer losses finalize the stroke. A fingertip jump that is too far to be drawing is held for one frame: if the next frame confirms the new spot it starts a fresh stroke there instead of drawing a line across the stage or freezing. Points seen while the gesture is unclear are buffered and flushed into the stroke if drawing resumes, so a gesture misread does not delete part of a letter.
4. Smoothing is a One Euro filter with velocity prediction. Slow movement is steadied so jitter dies, fast movement is followed closely so the trail stays on the fingertip, and the filter is frame rate aware.
5. Landmarks are mapped through the object-fit cover crop in mirrored selfie coordinates, so the trail sits under your fingertip and letters read left to right as you draw them facing the camera.
6. Recognition segments strokes into letters in drawing order, using gaps, x overlap (crossbars and Q tails stay with their letter), and guide box slots when the guide is on. Each letter is normalized with aspect ratio partially compressed, resampled by arc length, and template matched against several common hand drawn forms per letter by capped chamfer distance, with small ink length, aspect, and stroke count penalties. Top 3 guesses with confidence are shown per letter and are clickable to fix a letter. A dictionary suggestion uses the top 3 alternatives, so one wrong letter does not block the right word.

Guide box: letters go in the dashed lane, one per slot. Resize it, or draw one letter at your natural size and press Fit guide to my letters. The size is remembered on the device. A letter that starts two slots after the previous one reads as a space.

Undo stroke, undo letter, clear, add word to sentence, delete last word, and speak are built in. Ctrl+Z undoes a stroke when the demo has focus.

## Tests and benchmarks

- `node test_airwriting.js` checks all 26 letters, tight gap words, guide slot spaces, mirror and cover mapping, gestures, pen hysteresis, dropout bridging, long loss splitting, outlier holding, gesture misread buffering, undo, and smoothing.
- `node bench_recognizer.js` runs 1,092 synthetic letters (jitter, shear, rotation, squeeze, frame dropout, single stroke forms, small letters) plus 64 synthetic words. Version 2: 98.9 percent letters, 16 of 16 words exact even at a tight 5 px ink gap. Version 1 on the same bench: 95.7 percent letters, 2 of 16 tight words, and it crashed with a stack overflow on some words.
- `node bench_tracking.js` simulates fingertip frame streams through the version 1 pipeline and the version 2 Session under dropped frames, jitter, hand loss bursts, fast strokes, gesture misreads, and landmark outliers. Headline: at 30 percent dropped frames, ink coverage goes from 48 percent to 97 percent and exact words from 0 of 24 to 15 of 24. At 15 percent dropped frames, words go from 1 of 24 to 22 of 24.

Synthetic benchmarks are not a webcam test. They prove the pipeline logic, not real world accuracy, which depends on light, camera, and how clearly the fist is made between letters.

## Honest limits

Capital letters only, one word at a time, and letters still need a small gap or their own guide slot. Similar shapes like O and Q or I and T can confuse it, which is why top 3 guesses are shown. Template matching with hand tuned tracking, not a trained neural network. If the pen never lifts between letters the strokes join into one scribble that cannot be split reliably, so make the fist clear between letters.

## Portfolio snippet

`python3 build_snippet.py` regenerates `index.html` and the self contained portfolio card at `../air-writing-snippet.html` from `static/airwriting.js` and `static/ui.js`, so the local app and the portfolio demo never drift apart.

## Version 3, 2026-12-23

Tracking refinement: a medium one frame fingertip spike (landmark
glitch) is now held for one frame instead of drawing a spike line out
and back. If the next frame returns near the stroke the spike is
discarded and counted in spikesRejected. If it confirms near the held
point, both points are drawn, so a genuine fast flick is kept one
frame late. Threshold is max(95 px, 11 percent of stage width), above
the roughly 55 px per frame fast strokes in the tracking bench.
Synthetic tests and benches only, no real webcam accuracy claim.

## Version 4, 2026-12-23

Slant tolerant recognition. Each letter is also scored under four
deskew shears around its centre (plus and minus 0.12 and 0.24) and the
best score wins, with a small penalty per shear step so an upright
letter is not talked into a different one. People write with a
consistent lean, and a leaning V used to read as W. Synthetic checks:
all 26 template letters sheared by plus or minus 0.25 read correctly,
up from 24 of 26 each way, a sheared HELLO reads as HELLO, and the
recognizer bench improves to 99.1 percent letters (1082 of 1092) with
shear plus rotate at 100 percent, words still 16 of 16 exact at every
gap. Cost is about five times the old per letter scoring, roughly
18 ms per letter, still fine after the preview debounce. Synthetic
tests and benches only, no real webcam accuracy claim.
Dec 23 update: v5 letter ambiguity flag. Close calls and coin flips between two letters are named instead of presenting a guess as certain.
Dec 23 update: v6 word completions while writing. Letters so far suggest likely finished words from the built in dictionary, and an ambiguous letter keeps both branches alive instead of forcing the first guess.
Dec 23 update: v7 writing pace feedback. After a few letters it shows about how many letters a minute you are writing over the last minute, and warns when the pace is rushed enough that letters tend to lose their gaps and shape. The warning is a heuristic, not a measured accuracy score.
Dec 23 update: v8 stroke count fit. The exported strokeFit compares how many strokes a letter was drawn in against the stroke counts of the built in template forms for the top letter guess, and flags extra strokes that may mean a pen lift split a stroke. A heuristic from the template set, not a measured accuracy score. Synthetic tests only, no real webcam accuracy claim.
Dec 23 update: v9 letter size consistency across a word. The exported letterSizeFit compares each letter height from the segmentation boxes against the median height for the word, reports the height spread, and names a letter under 55 percent or over 180 percent of the typical height as the likeliest misread, shown under the word on the standalone page when sizes stand out or look uneven. The cutoffs are a heuristic, not a measured accuracy score. Synthetic tests only, no real webcam accuracy claim.
Dec 23 update: v10 letter spacing fit. The exported letterSpacingFit measures the horizontal gap between each pair of letters from the segmentation boxes as a percent of the median letter height, and names a touching pair, a gap at or under 10 percent of letter height (near where segmentation merges letters into one), or a gap at or over 100 percent (wide enough to look like a space), shown under the word on the standalone page when spacing needs attention. The cutoffs are a heuristic grounded in the segmentation threshold, not a measured accuracy score. Synthetic tests only, no real webcam accuracy claim.
Dec 23 update: v11 baseline drift check. The exported baselineDrift fits a line through the letter box bottoms from the segmentation boxes and reports drift per letter and fitted drift across the word as a percent of the median letter height, naming a baseline falling (letters sinking, fitted drift at or over 25 percent of a letter height), a baseline rising (letters climbing, at or under minus 25 percent), or a baseline uneven (spread at or over 40 percent with no steady drift), shown under the word on the standalone page when drift needs attention. For example baselines stepping down 12 px per letter on 100 px letters read as falling, 48 percent of a letter height across five letters. Needs at least 3 letters. The cutoffs are a heuristic, not a measured accuracy score. Synthetic tests only, no real webcam accuracy claim.
Dec 23 update: v12 letter height trend across a word. The exported letterHeightTrend fits a line through the letter heights from the segmentation boxes and reports the fitted change across the word as a percent of the median letter height, naming letters shrinking (fitted drop at or over 30 percent of a letter height) or letters growing (rise at or over 30 percent), shown under the word on the standalone page when the trend needs attention. Size fit already covers how much heights vary and baseline drift covers where the bottoms sit, this covers letters steadily getting smaller or bigger as the word is written. For example heights of 120, 110, 100, 90, and 80 px read as shrinking, a fitted drop of 40 percent of a letter height across five letters. Needs at least 4 letters. The cutoffs are a heuristic, not a measured accuracy score. Synthetic tests only, no real webcam accuracy claim.
Dec 23 update: v13 letter spacing trend across a word. The exported letterSpacingTrend fits a line through the gaps between letters from the segmentation boxes, each gap as a percent of the median letter height, and reports the fitted gap change across the word, naming letters crowding (fitted gap shrink at or over 30 percent of a letter height) or letters spreading (growth at or over 30 percent), shown under the word on the standalone page when the trend needs attention. Spacing fit already names the single tightest pair, this covers gaps steadily closing up as the writer runs out of room, the path to letters merging. For example gaps of 50, 35, 20, and 5 percent of letter height read as crowding, a fitted shrink of 45 percent across five letters with the last gap at 5 percent. Needs at least 4 letters. The cutoffs are a heuristic, not a measured accuracy score. Synthetic tests only, no real webcam accuracy claim.
Dec 23 update: v14 letter aspect trend across a word. The exported letterAspectTrend fits a line through each letter width to height ratio from the segmentation boxes and reports the fitted change across the word as a percent of the typical ratio, naming letters widening (fitted growth at or over 30 percent of the typical ratio) or letters narrowing (shrink at or over 30 percent). Height trend already covers letters shrinking or growing and spacing trend covers gaps closing, this covers letters stretching sideways or squeezing thin for their height. For example aspect ratios of 0.5, 0.6, 0.7, 0.8, and 0.9 read as widening, a fitted growth of 57.1 percent of the typical ratio across five letters. Needs at least 4 letters, and a word mixing naturally wide and narrow letters like W next to I will trip it without anything being wrong. The cutoffs are a heuristic, not a measured accuracy score. Synthetic tests only, no real webcam accuracy claim.
Dec 23 update: v15 letter spacing variability across a word. The exported letterSpacingVariability measures each gap between letters from the segmentation boxes as a percent of the median letter height and reports the mean, median, smallest and largest gap, the range and standard deviation of the gaps, and how often the gap direction flips, naming spacing uneven when the range reaches 40 percent of a letter height or the standard deviation reaches 15 percent. Spacing fit already names the single tightest pair and spacing trend covers gaps steadily closing or opening, this covers gaps jumping around with no steady trend, where a wide gap can look like a space and the next tight gap can merge letters in the same word. For example gaps of 10, 50, 10, and 50 percent of letter height read as uneven, range 40 percent and standard deviation 20 percent across five letters, while the spacing trend on the same word reads steady. Needs at least 5 letters. The cutoffs are a heuristic, not a measured accuracy score. Synthetic tests only, no real webcam accuracy claim.
Dec 23 update: v16 letter aspect variability across a word. The exported letterAspectVariability measures each letter width to height ratio from the segmentation boxes and reports the mean, median, narrowest and widest ratio, the range and standard deviation as percents of the median ratio, how often the shape direction flips, and which letters are widest and narrowest for their height, naming shapes uneven when the range reaches 50 percent of the median ratio or the standard deviation reaches 20 percent. Aspect trend already covers letters steadily widening or narrowing and spacing variability covers gaps jumping around, this covers letter shapes jumping around with no steady trend, stretched and squeezed letters in the same word. For example ratios of 0.5, 0.9, 0.5, 0.9, and 0.5 read as uneven, range 80 percent of the median ratio and standard deviation 39.2 percent, while the aspect trend on the same word reads steady. Needs at least 5 letters, and a word mixing naturally wide and narrow letters like W next to I will trip it without anything being wrong. The cutoffs are a heuristic, not a measured accuracy score. Synthetic tests only, no real webcam accuracy claim. Recognizer bench unchanged at 99.1 percent letters (1082 of 1092), words 16 of 16 exact at every gap, since this is a diagnostic readout and does not change recognition.
