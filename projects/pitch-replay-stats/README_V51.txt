Pitch Replay v51

What changed
- Frozen position audit. The player motion audit (v49)
  flags steps that are too fast, but nothing reported
  the opposite failure: a track stored at almost
  exactly the same pitch position sample after sample.
  That pattern is the first sign of a stale or coasted
  detection carried forward while the player moved, a
  smoothing window holding an old spot, or a position
  clamped at a pitch boundary, and every shape,
  spacing, occupancy, and space control stat then
  treats that frozen spot as a live player. A usable
  frame is a dict whose players value is a list or
  tuple and whose t value is a usable number, and a
  player entry counts when it is a dict with a usable
  track id and a usable position, the same entry rule
  as the player motion audit. A duplicate track id in
  one frame adds an entry but not an appearance. For
  each track, consecutive appearances in stored order
  form a step pair when the time step is positive and
  at most 1 second, exactly 1 second counts. A step
  is frozen when its straight line distance is at most
  0.01 metres, exactly 0.01 counts, which is the
  centimetre rounding the cleaned positions are stored
  at, and exact zero when the distance is zero. A
  frozen run is a maximal run of consecutive frozen
  steps for one track, its duration is the last
  appearance time minus the first, and a run is long
  at 2 seconds or more, exactly 2 counts. The audit
  reports frozen and exact zero step pairs and shares,
  frozen time and its share of step time, run count
  with median, mean, and longest run duration, the
  most steps in one run, long runs and their share of
  runs, tracks with a frozen step or a long run, and
  the most frozen steps on one track. The run length
  is the diagnostic: a brief frozen step or two is
  ordinary rounding, while one track frozen for many
  seconds while play moves is the spot to check in
  the replay. For scale, the demo simulation stores
  151 frames with all 22 simulated players in every
  frame, so 3322 appearances and 150 step pairs per
  track, 3300 step pairs over 660.0 s of step time,
  with no frozen step and no run. Simulated positions
  carry unrounded noise, unlike cleaned real track
  positions stored at centimetre rounding, so that
  zero is a scale check on the maths, not a stale
  detection claim about real footage, where a standing
  player can honestly repeat a rounded position and a
  coasted track can sit frozen.
- Limits, stated plainly. A frozen step does not prove
  a stale detection. A goalkeeper set for a shot, a
  player in a wall, a corner crowd, or anyone standing
  still at a stoppage can honestly stay within a
  centimetre of mapped centre for seconds, and the
  stored point is a detection centre mapped through
  the homography, not a surveyed foot position. The
  reverse does not hold either: no frozen step does
  not prove every position is fresh, because mapping
  noise and smoothing can jitter a coasted position by
  more than a centimetre each sample. Stored frames
  are after stitching, cleaning, and smoothing, so
  this audits the positions the stats used, not raw
  detections, and a stale stretch the cleaning already
  removed leaves no trace here. The audit deletes and
  repairs nothing: every other stat still uses the
  stored positions exactly as stored, including frozen
  ones, so a long frozen run means shape and spacing
  numbers around that spot deserve a look, not
  automatic distrust of the whole clip.
- A frame that is not a dict, whose players value is
  missing or not a list or tuple, or whose t value is
  unusable is excluded and counted by cause, never
  read as an empty pitch or a zero time. Entries with
  an unusable track id or position are excluded and
  counted by cause, an entry with an unknown team
  label still counts, and duplicate entries and frames
  carrying one are reported separately. Pairs over a
  longer gap than 1 second or with a nonpositive time
  step are counted, given no step, and break any
  frozen run. With no step pair the frozen shares and
  frozen time are unavailable, not zero, and with step
  pairs but no frozen run the run duration stats and
  long run share stay unavailable rather than zero.
  Fewer than 30 step pairs is flagged small sample,
  and consecutive steps are not independent
  observations. Bad input never raises: anything that
  is not a list or tuple of frames is treated as no
  frames, and unusable threshold or gap values fall
  back to their defaults.
- In the synthetic test, 40 usable frames half a
  second apart carry 4 tracks each, so 160
  appearances and 156 step pairs. Track 1 at (10, 10)
  is frozen exact zero for all 39 steps, one run of
  19.5 s. Track 2 moves 0.5 m each frame, no frozen
  step. Track 3 at (50, 50) for the first 5 frames is
  frozen exact zero for 4 steps, one run of exactly
  2.0 s, which counts as long, then moves 1 m each
  frame. Track 4 creeps exactly 0.01 m each frame,
  frozen but never exact zero, 39 steps, one run of
  19.5 s. Frozen steps are 82 of 156, 52.6 percent,
  exact zero steps are 43, 27.6 percent of step pairs
  and 52.4 percent of frozen steps, and frozen time
  is 41.0 s of 78.0 s step time, 52.6 percent. Three
  runs last 19.5, 2.0, and 19.5 s, so the median is
  19.5 s, the mean is 13.67 s, the longest is 19.5 s
  over 39 steps, and all 3 runs are long. Three of 4
  tracks have a frozen step and a long run, 75
  percent, and the most frozen steps on one track is
  39. Edge tests cover a non dict frame, a bad players
  value, and a bad t value excluded and counted by
  cause, duplicate, invalid track, invalid position,
  and unknown team entries separated, a long gap pair
  and a nonpositive time step pair excluded and
  breaking runs, an exactly 1 second pair counted, an
  exactly 0.01 m step counted frozen but not exact
  zero, no frames and non list input inventing no
  audit number, all unusable frames counted by cause,
  and one moving track with real zero frozen shares
  but unavailable run stats.
- The first team card shows the frozen position audit
  line for both teams, since the audit is clip wide
  and not per team, with the frozen and exact zero
  step counts and shares, frozen time and step time,
  run count with median and longest run duration and
  steps, long runs, tracks with a long run, the most
  frozen steps on one track, and the standing still,
  centimetre rounding, stale or coasted, clamped at a
  pitch boundary, no frozen step does not prove every
  position is fresh, stored frame, and other stats
  still use stored positions warnings. CSV export
  includes a frozen position audit row.
- Tested on synthetic data only so far: 92 synthetic
  tests pass, up from 88 at v50. Real footage
  verification of frozen positions is still in
  progress, and no real footage result is claimed for
  v51.
- Everything from v50 stays: coincident track audit,
  player motion audit, pitch bounds audit, detection
  count stability audit, frame sampling audit, player
  track audit, ball track audit, visible ball
  proximity, visible pairwise spacing, visible core
  spread, visible hull area, visible centroid
  separation, visible line gap, pitch third occupancy,
  ball side overload, pitch channel occupancy,
  teammate support, opponent pressure, team centroid,
  team stretch, team compactness, pass speed
  distribution, pass streaks, pass completion by clip
  phase, pass completion by starting channel, pass
  completion by starting third, pass completion by
  direction, pass completion by length, penalty box
  entries, pass tempo, pass network, pass direction
  split, pass length distribution, switch of play
  passes, progressive passes, pass thirds, possession
  sequences, pass metrics by team, library summary and
  trend, 2D replay, heatmaps, annotated video.
