Pitch Replay v12

What changed
- 2D render rebuilt around track identity. Every dot is matched by
  track ID, never by its position in a list, and interpolated between
  sampled frames in the browser at real playback speed.
- Pitch coordinates get a median filter, then exponential smoothing.
  Any step faster than 10 m/s is clamped instead of teleporting.
- Short fragmented tracks under 8 points or 1.6 seconds are removed
  from the 2D render and player stats.
- Gaps up to 2 seconds interpolate and fade. A lost track holds and
  fades for 0.6 seconds, then disappears instead of jumping onto a
  different player.
- Visible area view zooms the 2D pitch and heatmap to the calibrated
  part of the pitch. Full pitch view is still available in the toggle.
  A clip that only shows the box area no longer crams every dot into
  one corner of a full pitch drawing.
- Annotated original video remains the main output, with landmark
  calibration, camera motion compensation, player boxes, floating
  labels, trails, and pass arrow from v11.

Install
1. Close the old black Pitch Replay window.
2. Unzip v12.
3. Copy only app.py from v12 into your existing pitch-replay-app
   folder and replace the old one.
4. Double click run_windows.bat.
5. Refresh http://127.0.0.1:5000
6. Analyse First 2 minutes with 6 to 8 spread landmarks.
7. Create the annotated video first. Then open the 2D replay and try
   Visible area view.

Test numbers, synthetic panning partial pitch clip
- 8 seconds, 960 by 540, 30 fps, camera panning across a partial
  pitch view, 14 players in the scene, 6 visible landmarks.
- V11 2D dot jump: max 8.09 m, mean 0.287 m per sampled frame.
- V12 2D dot jump: max 2.01 m, mean 0.245 m per sampled frame.
- Average players per sampled frame: 11.7 in v12, 12.2 in v11.
  The small drop is short fragments being removed on purpose.
- Track fragmentation: 1.4 tracks per visible player in v12,
  1.6 in v11. Tracks kept: 17 in v12, 19 in v11.
- Visible bounds for the test clip: x 37.1 to 88.8 m,
  y 7.6 to 61.3 m, so the 2D view zooms to the seen area.
- Annotated export: HTTP 200, 240 frames, 30 fps, 960 by 540,
  8.0 seconds, 0.93 MB, 14.4 boxes per frame, camera compensation
  100 percent, max label jump 7.7 px. The synthetic ball was not
  found in this test clip, so no pass arrow was drawn or claimed.

Honest limits
- Synthetic test only. Real footage with shadows, white kits, and
  players crossing will still split tracks and lose players.
- Smoothing cannot fix a wrong calibration. Spread landmarks left,
  right, near, and far still matters most for the 2D map.
- Jersey numbers are manual entry only. Speed is an estimate.
