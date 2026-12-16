Pitch Replay v5 fixes
1. Camera tracking follows pans and zooms using pitch markings.
2. Player detection uses camera-aligned motion so pitch lines cancel out.
3. Analyse First 2 minutes is the default test mode. Switch to Full video after it works.
4. Short false tracks are filtered before stats, heatmap and 2D replay.

Upgrade: close the old black terminal, copy app.py from v5 into your pitch-replay-app folder, replace the old file, run run_windows.bat, refresh 127.0.0.1:5000.
Then upload the video, load a wide frame, add at least 4 spread-out landmarks, keep First 2 minutes, and press Analyse video.
