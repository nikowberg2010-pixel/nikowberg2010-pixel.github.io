# Swim Stroke Analyzer

Freestyle swim analysis from live webcam or uploaded video. MediaPipe Pose, a pretrained landmark detector, finds body landmarks in the browser. Original analysis logic in `static/analyzer.js` detects recovery to catch/pull hand entry, counts strokes, estimates stroke rate SPM, body roll, head position, elbow angle, left/right symmetry, tempo, distance per stroke, pace, splits, and feedback tips.

Run Windows: double click `run_windows.bat`, open http://127.0.0.1:5009

Demo mode uses a synthetic swimmer with live metrics if no camera or video is available. Manual lap timer, CSV export, and JSON export are included.

Honest limits: underwater occlusion, splash, lane lines, and camera angle affect pose tracking. Side view works best. Metrics are estimates, not coaching or medical advice.

Test: `node test_analyzer.js`
