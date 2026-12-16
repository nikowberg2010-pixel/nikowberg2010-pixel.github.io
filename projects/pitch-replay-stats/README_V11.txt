Pitch Replay v11

What changed
- Camera motion compensation. The camera follows the ball, so screen
  coordinates go stale fast. V11 tracks the camera frame to frame with
  ORB feature matching on pitch lines, with sanity checks that reject
  garbage homographies from repetitive lines, plus a phase correlation
  fallback. Trails, pass paths, and label anchors are warped through
  the camera motion, so they stick to the field and the players during
  pans and zooms instead of sliding across the screen.
- Boxes on everyone. Detection recall is up for small and distant
  players: lower size thresholds, stationary players merged in, thin
  pitch lines removed before contour finding so players standing on
  lines do not merge into one giant blob, and the ball itself is no
  longer detected as a player. The annotated video draws a box on
  every kept detection, with a Player boxes toggle, and an on screen
  count of boxes, ball found or lost, and camera compensation on or off.
- Ball and passes. The ball detector cuts line paint out of the white
  mask first, so a ball sitting on a line is still found. It scores
  roundness, size, green surround, motion, and distance from the
  predicted position, rejects heads and jersey fragments, and tracks
  with velocity prediction and gating. A pass line is drawn only when
  one player owns the ball, it travels at least 4 m, and a different
  player receives it. The arrow follows the real ball path, warped
  through camera motion, and no line is drawn when the ball is lost.

Install
1. Close the old black Pitch Replay window.
2. Unzip v11.
3. Copy only app.py from v11 into your existing pitch-replay-app
   folder and replace the old one.
4. Double click run_windows.bat.
5. Refresh http://127.0.0.1:5000
6. Analyse First 2 minutes with 6 to 8 spread landmarks.
7. Click Create annotated video. Watch the preview or download the MP4.

Test numbers, synthetic panning camera clip
- 8 seconds, 960 by 540, 30 fps, camera panning 480 px following play,
  14 players in the scene, one pass at 3.0 to 4.5 seconds.
- Average 9.9 players per sampled frame, 11.5 boxes per annotated frame.
- Ball found in 37 of 40 sampled frames, 97 percent of annotated frames.
- Camera compensation on 100 percent of frames. A fixed field point
  tracked through a 360 px pan landed 12 px from its true screen spot.
- Exactly 1 pass event, correct passer and receiver, arrow along the
  ball path. No fake pass lines.
- Max label jump 7.7 px between output frames.

Honest limits
- Real footage is harder than the synthetic test. Long shadows, white
  kits, and a ball hidden behind players will still cause misses.
- If the overlay says Ball lost or Camera compensation off, pass lines
  and trails will be weaker for that section. That is shown honestly
  instead of drawing fake lines.
- Jersey numbers are manual entry only. Speed is an estimate.
