Pitch Replay v48

What changed
- Pitch bounds audit. Every distance, third, channel,
  shape, and proximity number trusts that stored
  player and ball positions sit on the 105 m by 68 m
  pitch the homography maps onto, yet nothing
  reported how many stored positions fall outside
  that rectangle. That is the first check when
  calibration extrapolates beyond the clicked
  landmarks: a homography fitted to landmarks in one
  part of the frame can throw far side detections
  metres past a touchline or goal line, and those
  positions then stretch team shape, shift centroids,
  and land in end thirds as if they were real. A
  usable frame is a dict whose players value is a
  list or tuple, the stored frame schema in this app,
  and a player entry counts when it is a dict with a
  usable track id and a usable position, the same
  entry rule as the player track audit. A position
  exactly on a line, x of 0 or 105 or y of 0 or 68,
  is inside, boundary included, and outside is
  strictly past a line. Each outside entry is counted
  by side, low x, high x, low y, and high y, and a
  corner entry past two lines counts on both sides,
  so the side counts can sum to more than the number
  of outside entries. The overshoot of an outside
  entry is the largest single axis distance past a
  line, so a corner entry 5 m past each line has an
  overshoot of 5 m, not the longer diagonal to the
  corner. The audit reports the median, mean, and
  largest player overshoot, the share of player
  entries and of usable frames with an outside
  player, how many distinct tracks ever sit outside,
  and the observed player x and y range. A far
  outside entry is strictly more than 5 m past a
  line, so exactly 5 m is outside but not far. The
  ball gets the same inside, outside, side,
  overshoot, and far outside treatment on its own
  samples, never pooled with players, because the
  ball legitimately leaves the pitch far more often
  than a player does. For scale, the demo simulation
  stores 151 frames with all 22 simulated players
  clipped inside the pitch in every frame and a
  simulated ball that stays inside, so all 3322
  player entries and all 151 ball samples are inside,
  no frame has an outside player, no track is ever
  outside, and the overshoot stats are unavailable
  rather than zero. That is a scale check on the
  maths, not a calibration claim about real footage,
  where players step off the pitch and the ball
  leaves play.
- Limits, stated plainly. An outside position does
  not prove calibration or detection failed. Players
  step off the pitch to take a throw in or a corner,
  run past a goal line chasing a ball, stand behind
  the goal, or leave the field for treatment, and
  the ball is out of play for throw ins, goal kicks,
  and corners, so a small outside share near a line
  can be exactly right. A small overshoot can also
  be ordinary mapping noise: the stored point is a
  detection centre mapped through the homography,
  not a surveyed foot position, so a player standing
  on the line can store a metre past it. The pattern
  is what matters: many entries far outside, one side
  carrying almost all of the overshoot, or the same
  tracks outside for long stretches points at
  extrapolation beyond the landmarks, a wrong
  landmark, or detections on people who are not
  players, while a few entries a metre past a line
  near a restart do not. The reverse does not hold
  either: every position inside the rectangle does
  not prove calibration is right, because a shifted
  or squeezed homography can keep every stored point
  on the pitch while putting each one in the wrong
  place. Stored frames are after stitching, merging,
  cleaning, and smoothing, so this audits the
  positions the stats used, not raw detections, and
  smoothing can pull a raw outside point back inside
  or push an inside point out. The audit deletes and
  repairs nothing: every other stat still uses the
  stored positions exactly as stored, including
  outside ones, so a large far outside share means
  shape, third, and channel numbers deserve a look,
  not automatic distrust of the whole clip.
- A frame that is not a dict, or whose players value
  is missing or not a list or tuple, is excluded and
  counted, never read as an empty pitch, and its
  ball value is not audited either. Entries with an
  unusable track id or position are excluded and
  counted by cause, an entry with an unknown team
  label still counts, and a duplicate track id in
  one frame is counted as its own stored entry,
  because the other stats read the stored list as
  stored, with the duplicate entries and frames
  carrying one reported separately. A missing or
  None ball is no ball, a usable point is a ball
  sample, and anything else is a bad ball position,
  counted and excluded. With no usable player entry
  the player shares, range, and overshoot stats are
  unavailable, not zero, and with no outside entry
  the overshoot stats are unavailable rather than
  zero, because no overshoot was observed. The same
  rule holds for ball samples and ball overshoot.
  Fewer than 30 usable frames is flagged small
  sample, and consecutive frames are not independent
  observations. Bad input never raises: anything
  that is not a list or tuple of frames is treated
  as no frames, and an unusable far outside
  threshold falls back to its default.
- In the synthetic test, 40 usable frames carry 5
  player entries each, tracks 1 to 5, so 200 player
  entries: 30 all inside frames, then frames holding
  outside entries at (-2, 34), (107, 34), (52, -1),
  and (52, 69), then (-6, 34), then the corner
  (110, 72), then (-3, -4), then the boundary points
  (105, 68) and (0, 0) counted inside, then
  (52, 74) and (52, -6), an all inside frame,
  (-0.5, 34), (105.5, 34), and an all inside frame.
  Outside entries are 11 of 200, 5.5 percent, in 7
  of 40 frames, 17.5 percent. Sides are low x 4,
  high x 3, low y 3, and high y 3, summing to 13
  because the two corner entries count on both
  sides. Overshoots are 2, 2, 1, 1, 6, 5, 4, 6, 6,
  0.5, and 0.5, summing to 34, so the mean overshoot
  is 3.09 m rounded, the median is 2 m, the largest
  is 6 m, and far outside, strictly over 5 m with
  the exactly 5 m corner entry not far, is 3
  entries, 27.3 percent of outside entries. Four of
  5 distinct tracks are ever outside, 80 percent,
  and the observed player range is x from -6 to 110
  and y from -6 to 74. Ball samples are 38, with 1
  frame with no ball and 1 bad ball, 3 outside
  samples, 7.9 percent, overshoots 1, 7, and 2 with
  median 2 m, mean 3.33 m rounded, largest 7 m, and
  1 far sample. Edge tests cover a non dict frame
  and a bad players value excluded and counted with
  its ball not audited, duplicate, invalid track,
  invalid position, and unknown team entries
  separated, a boundary player counted inside, no
  frames and non list input inventing no audit
  number, all unusable frames with their ball
  values not audited, and an all inside frame with
  a real zero outside share but unavailable
  overshoot stats.
- The first team card shows the pitch bounds audit
  line for both teams, since the audit is clip wide
  and not per team, with the outside share, frames
  affected, distinct tracks ever outside, observed
  range, overshoot, side counts, ball outside share,
  and the throw in, extrapolation, inside does not
  prove calibration, stored frame, and other stats
  still use stored positions warnings. CSV export
  includes a pitch bounds audit row.
- Tested on synthetic data only so far: 80 synthetic
  tests pass, up from 76 at v47. Real footage
  verification of pitch bounds is still in progress,
  and no real footage result is claimed for v48.
- Everything from v47 stays: detection count
  stability audit, frame sampling audit, player track
  audit, ball track audit, visible ball proximity,
  visible pairwise spacing, visible core spread,
  visible hull area, visible centroid separation,
  visible line gap, pitch third occupancy, ball side
  overload, pitch channel occupancy, teammate
  support, opponent pressure, team centroid, team
  stretch, team compactness, pass speed distribution,
  pass streaks, pass completion by clip phase, pass
  completion by starting channel, pass completion by
  starting third, pass completion by direction, pass
  completion by length, penalty box entries, pass
  tempo, pass network, pass direction split, pass
  length distribution, switch of play passes,
  progressive passes, pass thirds, possession
  sequences, pass metrics by team, library summary
  and trend, 2D replay, heatmaps, annotated video.
