Pitch Replay v44

What changed
- Ball track audit. Possession, ball side overload
  (v36), visible ball proximity (v43), and detected
  passes all read the stored ball position, but nothing
  reported how often a usable ball position exists or
  whether consecutive positions imply a plausible ball
  speed. Detection quality covered players, camera, and
  calibration, never the ball, so every ball number
  rested on an unexamined input. Over timed sampled
  frames the audit now reports how many carry a usable
  stored ball position (ball coverage percent), how many
  have no ball or an unusable ball position, the first
  and last ball sample times and span, the median and
  longest gap between consecutive usable ball samples,
  and the implied speed between consecutive usable
  samples no more than 1 second apart, with median,
  mean, and largest implied speed. Implied speed is
  straight line distance over time gap, an average
  between samples and not peak ball speed. A pair is
  flagged only when its implied speed is strictly above
  40 metres per second (144 km/h): exactly 40 is not
  flagged, and the flagged count and share of speed
  pairs are reported. For scale, the demo simulation
  stores a usable ball in all 151 demo frames every
  0.2 seconds, so coverage is 100 percent with 150
  speed pairs, median implied speed 5.5 metres per
  second, mean 5.0, largest 7.3, and nothing flagged.
  That is a scale check on the maths, not a detection
  quality claim.
- Pairs more than 1 second apart are counted as long
  gap pairs and get no speed, because the ball can
  travel, stop, and restart across a long loss, and
  pairs with a duplicate or backwards timestamp are
  counted and get no speed or gap. Untimed frames are
  excluded and counted, and a ball position with
  unusable coordinates is counted as bad, never guessed.
  Coverage uses timed frames as the denominator.
  Consecutive sampled frames are not independent
  observations, so fewer than 30 speed pairs is flagged
  small sample.
- The flag is a prompt to check the replay, not proof
  of a wrong detection: a hard shot or clearance, a
  calibration jump, a camera shift, or a detection on a
  line marking or a white boot can all produce one.
  The audit never deletes or repairs a position, so
  possession, pass, overload, and proximity numbers
  still include flagged positions exactly as stored,
  and a flagged pair means those numbers deserve a
  look at that moment, not automatic distrust of the
  whole clip. Coverage counts stored positions, not raw
  detections: in the real pipeline a stored position
  can be a smoothed detection or a brief coasted
  prediction after the ball is lost, so full coverage
  does not prove the ball was seen in every frame, and
  a low implied speed does not prove a position is
  right, because smoothing shrinks jumps. A missing
  ball can mean occlusion, the ball off screen, or a
  position mapped outside the pitch, not only detector
  failure. Low coverage or a long gap means the ball
  stats rest on the frames where a ball position
  survived, which can bias them toward open play where
  the ball is easy to see.
- In the synthetic test, 31 usable ball samples sit
  every 0.5 seconds from t = 0 to t = 15 along y = 34,
  starting at x = 10. The first 20 steps move 2 metres
  each, so 2 / 0.5 = 4 metres per second and x reaches
  50. The next 9 steps move 10 metres each, alternating
  direction, so 20 metres per second and x ends at 60.
  The last step moves 25 metres, so 50 metres per
  second, strictly above the 40 flag line, ending at
  x = 85. Speeds are 4 twenty times, 20 nine times, and
  50 once over 30 pairs: median 4, mean
  (80 + 180 + 50) / 30 = 310 / 30 = 10.3 rounded,
  largest 50, flagged 1 of 30, 3.3 percent. Ten timed
  no ball frames follow, so 31 of 41 timed frames carry
  a ball, 75.6 percent coverage, and every gap between
  ball samples is 0.5 seconds, median and largest 0.5,
  none over 1 second. Edge tests cover exactly
  40 metres per second not flagged against 40.2 flagged
  (median and mean 40.1, flagged 1 of 2), a ball lost
  for 2.5 seconds getting no speed however far it
  reappears (coverage 66.7 percent, no speed invented),
  exclusions counted by cause (three unusable frames,
  one no ball frame, two bad ball frames, coverage
  25 percent), duplicate and backwards timestamps
  excluded with no speed, and no frames inventing no
  audit number.
- The first team card shows the ball track audit line
  for both teams, since the audit is clip wide and not
  per team, with the stored position warning, the flag
  is not proof warning, and the warning that other ball
  stats still include flagged positions. CSV export
  includes a ball track audit row with the implied
  speed columns labelled as estimates.
- Tested on synthetic data only so far: 67 synthetic
  tests pass, up from 65 at v43. Real footage
  verification of player tracking is still in
  progress, and no real footage result is claimed
  for v44.
- Everything from v43 stays: visible ball proximity,
  visible pairwise spacing, visible core spread,
  visible hull area, visible centroid separation,
  visible line gap, pitch third occupancy, ball side
  overload, pitch channel occupancy, teammate support,
  opponent pressure, team centroid, team stretch, team
  compactness, pass speed distribution, pass streaks,
  pass completion by clip phase, pass completion by
  starting channel, pass completion by starting
  third, pass completion by direction, pass
  completion by length, penalty box entries, pass
  tempo, pass network, pass direction split, pass
  length distribution, switch of play passes,
  progressive passes, pass thirds, possession
  sequences, pass metrics by team, library summary
  and trend, 2D replay, heatmaps, annotated video.
