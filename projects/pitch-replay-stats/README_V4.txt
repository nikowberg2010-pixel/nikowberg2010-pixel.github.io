Pitch Replay v4 fixes

1. You no longer need to see the four field corners.
   Pick visible landmarks instead: center spot, penalty spots, box corners,
   halfway line touchline points, six yard corners, goal centers, or corner
   flags if visible. Click at least four spread out landmarks. More is better.
2. You can load a calibration frame from any second in the video. Use a wide
   moment where the most pitch markings are visible.
3. Detection is more forgiving for zoomed footage: lower threshold, smaller
   players allowed, and players near the edge of the calibrated area are kept.
4. Heatmap is on by default for the first player track. Tick Me on another
   player to switch the heatmap.
5. Results now show diagnostics: player tracks found and average players per
   sampled frame. If no tracks are found, the app says so instead of showing
   a blank stats area.

Upgrade: close the old black terminal, copy app.py from v4 into your existing
pitch-replay-app folder, replace the old app.py, run run_windows.bat again,
and refresh http://127.0.0.1:5000.

Important: if the camera pans and zooms a lot, one calibration cannot stay
correct for the whole 40 minutes. The stats will be rough. A fixed wide
camera gives the best result. For a panning video, analyse a shorter section
where the camera view stays similar.
