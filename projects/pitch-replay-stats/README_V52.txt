Pitch Replay v52

What changed
- Direction reversal audit. The player motion audit
  (v49) flags steps that are too fast and the frozen
  position audit (v51) flags steps that barely move,
  but nothing reported the heading between one step
  and the next. A track that runs one way and then,
  one sample later, runs almost exactly back the way
  it came is a classic sign of an identity swap at a
  crossing, a detection bouncing between two nearby
  players, or mapping jitter, and every distance and
  speed stat then credits that zigzag as real running.
  A usable frame is a dict whose players value is a
  list or tuple and whose t value is a usable number,
  and a player entry counts when it is a dict with a
  usable track id and a usable position, the same
  entry rule as the frozen position audit. A duplicate
  track id in one frame adds an entry but not an
  appearance. For each track, consecutive appearances
  in stored order form a step pair when the time step
  is positive and at most 1 second, exactly 1 second
  counts. Two consecutive step pairs form a turn
  candidate, eligible only when both steps are valid
  pairs and both step lengths are at least 0.5 metres,
  exactly 0.5 counts, because the heading of a shorter
  step is mostly mapping noise. The heading change is
  the angle between the two step vectors, 0 degrees
  for running straight on to 180 degrees for running
  exactly back, and a turn is a reversal when that
  angle is strictly above 150 degrees, exactly 150
  does not count. A reversal run is a maximal run of
  consecutive reversal turns for one track, its
  duration is the last appearance time of the run
  minus the first, and a run is a zigzag run at 3 or
  more reversal turns. The audit reports eligible
  turns and excluded turn candidates by cause,
  reversal turns and their share of eligible turns,
  median, mean, and largest heading change, run count
  with median, mean, and longest run duration, the
  most turns in one run, zigzag runs and their share
  of runs, tracks with a reversal or a zigzag run,
  and the most reversals on one track. The run length
  is the diagnostic: one reversal can be a real cut
  back, while one track reversing sample after sample
  is the spot to check in the replay. For scale, the
  demo simulation stores 151 frames with all 22
  simulated players in every frame, so 3322
  appearances, 3300 step pairs, and 3278 turn
  candidates, with 1348 eligible turns, 1930 excluded
  for a short step, and 563 reversals, 41.8 percent of
  eligible turns, median heading change 142.8
  degrees, 399 reversal runs, 30 zigzag runs, and 35
  reversals on the most reversing track. Simulated
  positions are a home spot plus a ball pull plus
  fresh gaussian noise redrawn every sample, so stored
  steps are noise dominated and that high share is the
  expected fingerprint of redrawn noise, a scale check
  on the maths, not an identity swap claim about real
  footage, where a real sharp turn can also reverse
  heading.
- Limits, stated plainly. A reversal does not prove
  an identity swap. A real sharp turn, a cut back
  inside a defender, a player checking back to the
  ball, or a goalkeeper resetting can honestly reverse
  heading between samples, and at a slow sample rate a
  curved run can look like a reversal because the
  stored points only show where the player was at each
  sample, not the path between them. The 0.5 metre
  step floor cuts both ways: it keeps centimetre
  jitter out, but a swap between two close players can
  hide in short steps and leave no eligible turn. The
  reverse does not hold either: no reversal does not
  prove identities are right, because a swap onto a
  player running the same way changes no heading.
  Stored frames are after stitching, cleaning, and
  smoothing, so this audits the positions the stats
  used, not raw detections, and a zigzag the cleaning
  already removed leaves no trace here. The audit
  deletes and repairs nothing: every other stat still
  uses the stored positions exactly as stored,
  including reversing ones, so a long zigzag run means
  distance and speed numbers for that track deserve a
  look, not automatic distrust of the whole clip.
- A frame that is not a dict, whose players value is
  missing or not a list or tuple, or whose t value is
  unusable is excluded and counted by cause, never
  read as an empty pitch or a zero time. Entries with
  an unusable track id or position are excluded and
  counted by cause, an entry with an unknown team
  label still counts, and duplicate entries and frames
  carrying one are reported separately. Turn
  candidates touching a short step, a longer gap than
  1 second, or a nonpositive time step are counted by
  cause, given no angle, and break any run. With no
  eligible turn the reversal share and heading change
  stats are unavailable, not zero, and with eligible
  turns but no reversal run the run duration stats and
  zigzag share stay unavailable rather than zero.
  Fewer than 30 eligible turns is flagged small
  sample, and consecutive turns share a step, so they
  are not independent observations. Bad input never
  raises: anything that is not a list or tuple of
  frames is treated as no frames, and unusable
  threshold, step floor, or gap values fall back to
  their defaults.
- In the synthetic test, 40 usable frames half a
  second apart carry 4 tracks each, so 160
  appearances, 156 step pairs, and 152 turn
  candidates. Track 1 bounces between (10, 10) and
  (11, 10), so all 38 turns are eligible reversals at
  180 degrees, one run of 38 turns lasting 19.5 s, a
  zigzag run. Track 2 runs straight east in steps of
  exactly 0.5 m, which counts as eligible, 38 turns
  at 0 degrees, no reversal. Track 3 runs east in 1 m
  steps except one step at 150 degrees from east, so
  36 turns at 0 degrees and 2 at exactly 150 degrees,
  which does not count because the gate is strictly
  above 150. Track 4 bounces in 0.1 m steps under the
  floor, so all 38 turns are excluded for a short
  step. Eligible turns are 114, reversals 38 of 114,
  33.3 percent, heading changes are 74 at 0, 2 at
  150, and 38 at 180 degrees, so the median is 0.0
  degrees, the mean is 62.6 degrees, and the largest
  is 180.0 degrees. One run lasts 19.5 s over 38
  turns and is a zigzag run. One of 3 tracks with
  eligible turns has a reversal and a zigzag run, 33.3
  percent, and the most reversals on one track is 38.
  Edge tests cover a non dict frame, a bad players
  value, and a bad t value excluded and counted by
  cause, duplicate, invalid track, invalid position,
  and unknown team entries separated, a long gap pair
  and a nonpositive time step pair excluded with
  their turn candidates counted, an exactly 1 second
  pair counted, short step turns excluded, no frames
  and non list input inventing no audit number, all
  unusable frames counted by cause, and one straight
  running track with real zero reversal share but
  unavailable run stats.
- The first team card shows the direction reversal
  audit line for both teams, since the audit is clip
  wide and not per team, with the reversal and
  eligible turn counts and share, median, mean, and
  largest heading change, the step floor, run count
  with median and longest run duration and turns,
  zigzag runs, tracks with a zigzag run, the most
  reversals on one track, excluded turn candidates by
  cause, and the real sharp turn, curved run at a slow
  sample rate, identity swap, no reversal does not
  prove identities are right, short step, stored
  frame, and other stats still use stored positions
  warnings. CSV export includes a direction reversal
  audit row.
- Tested on synthetic data only so far: 96 synthetic
  tests pass, up from 92 at v51. Real footage
  verification of direction reversals is still in
  progress, and no real footage result is claimed for
  v52.
- Everything from v51 stays: frozen position audit,
  coincident track audit, player motion audit, pitch
  bounds audit, detection count stability audit, frame
  sampling audit, player track audit, ball track
  audit, visible ball proximity, visible pairwise
  spacing, visible core spread, visible hull area,
  visible centroid separation, visible line gap, pitch
  third occupancy, ball side overload, pitch channel
  occupancy, teammate support, opponent pressure, team
  centroid, team stretch, team compactness, pass speed
  distribution, pass streaks, pass completion by clip
  phase, pass completion by starting channel, pass
  completion by starting third, pass completion by
  direction, pass completion by length, penalty box
  entries, pass tempo, pass network, pass direction
  split, pass length distribution, switch of play
  passes, progressive passes, pass thirds, possession
  sequences, pass metrics by team, library summary and
  trend, 2D replay, heatmaps, annotated video.
