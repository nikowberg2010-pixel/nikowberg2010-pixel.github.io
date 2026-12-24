Pitch Replay v46

What changed
- Frame sampling audit. Every speed, distance, tempo,
  and pass speed number divides by a stored time step
  or assumes a sampling cadence, and the ball track
  audit (v44) and player track audit (v45) both trust
  that stored timestamps run forward at a regular
  rate, but nothing reported whether they do. Over
  usable timestamps in stored order the audit now
  reports usable and unusable timestamp counts, first
  and last usable timestamp, stored span (last minus
  first) beside the full time range (maximum minus
  minimum), duplicate steps (time step exactly zero),
  backwards steps (negative time step), and over
  positive steps only the interval median, mean,
  minimum, maximum, and 10th and 90th percentiles by
  nearest rank. Typical sampled frames per second is
  one over the median interval. Overall stored frames
  per second is usable frames minus one over the
  stored span, reported beside the typical value and
  never instead of it, because long gaps pull it down
  while duplicate and backwards steps can inflate it.
  Jitter is the share of positive intervals within
  10 percent of the median interval, boundary
  included, plus the share strictly below half the
  median. A long gap is a positive interval strictly
  over twice the median: exactly twice the median is
  not a long gap. For long gaps it reports count,
  share, longest, total time, share of positive step
  time, and estimated missing sampled frames: for
  each long gap, the gap over the median interval
  rounded to the nearest whole number, minus one,
  summed. For scale, the demo simulation stores 151
  frames every 0.2 seconds from 0 to 30 seconds, so
  150 positive intervals all 0.2, typical and overall
  sampled fps both 5, every interval within tolerance,
  and no duplicate, backwards, or long gap steps. That
  is a scale check on the maths, not a timing quality
  claim, and the demo source frame rate metadata is
  30, which sampled fps must not be confused with.
- Limits, stated plainly. Stored frames are sampled
  frames, taken well below the source frame rate, so
  this audit cannot see dropped source frames between
  samples, and sampled frames per second is not the
  source video frame rate. It cannot check the source
  container timestamps, audio sync, or whether the
  whole timeline is shifted or uniformly scaled: a
  uniform shift or scale leaves intervals regular
  while every speed is still wrong, because there is
  no external clock to compare against. Regular
  timestamps do not prove the positions, identities,
  or calibration are right. Irregular timestamps do
  not prove the stats are wrong either: stored
  timestamps are rounded to hundredths of a second in
  this app, which makes small interval jitter on its
  own, and a variable frame rate source, a deliberate
  pause, a trimmed section, a clip splice, or a
  sampling rate change can all produce a long gap with
  no sampled frame missing, so the missing frame
  estimate assumes the median cadence was meant to run
  through the gap and is not a count of dropped
  frames. The audit deletes and repairs nothing: every
  other stat still uses the stored timestamps exactly
  as stored, so duplicate, backwards, or long gap
  steps mean speed and distance numbers around them
  deserve a look, not automatic distrust of the whole
  clip.
- Unusable timestamps are excluded and counted, never
  guessed, and steps are then taken between
  consecutive usable timestamps, so a step can span
  over an excluded frame and look longer than the
  sampling cadence for that reason alone. With no
  positive interval the median, frames per second,
  jitter, and long gap share are unavailable, not
  zero. Fewer than 30 positive intervals is flagged
  small sample, and consecutive intervals are not
  independent observations. Bad input never raises:
  anything that is not a list or tuple of frames is
  treated as no frames, and an unusable threshold
  falls back to its default.
- In the synthetic test, 35 positive intervals are
  built from a stated list, so 36 timed frames from
  t = 0: two intervals of 0.1, two of 0.18, twenty
  four of 0.2, two of 0.22, two of 0.3, then 0.4, 0.6,
  and 1.0. Median interval 0.2 seconds, typical
  sampled fps 5, intervals sum to 8.4 seconds, mean
  interval 0.24, overall stored fps 35 / 8.4 = 4.2
  rounded, p10 0.18 and p90 0.3 by nearest rank.
  Within 10 percent of the median is 0.18 to 0.22
  inclusive, 28 of 35 intervals, 80 percent. Below
  half the median is strictly under 0.1, so the two
  0.1 intervals do not count. Long gaps are strictly
  over 0.4, so 0.6 and 1.0 count but exactly 0.4 does
  not: 2 long gaps, 5.7 percent, longest 1.0 second,
  long gap time 1.6 seconds, 19.0 percent of positive
  step time, and estimated missing sampled frames
  2 + 4 = 6. Edge tests cover five unusable timestamps
  counted by kind with one duplicate and one backwards
  step, stored span 0.7 beside time range 1.2, overall
  stored fps inflated to 5.7 by the bad steps, no
  frames and non list input inventing no audit number,
  one timed frame with unavailable interval stats, and
  all duplicate timestamps with no positive interval.
- The first team card shows the frame sampling audit
  line for both teams, since the audit is clip wide
  and not per team, with the sampled frame, source
  frame rate, regular timestamp, and rounding warnings
  and the warning that other stats still use stored
  timestamps as stored. CSV export includes a frame
  sampling audit row.
- Tested on synthetic data only so far: 72 synthetic
  tests pass, up from 69 at v45. Real footage
  verification of frame timing is still in progress,
  and no real footage result is claimed for v46.
- Everything from v45 stays: player track audit,
  ball track audit, visible ball proximity, visible
  pairwise spacing, visible core spread, visible hull
  area, visible centroid separation, visible line gap,
  pitch third occupancy, ball side overload, pitch
  channel occupancy, teammate support, opponent
  pressure, team centroid, team stretch, team
  compactness, pass speed distribution, pass streaks,
  pass completion by clip phase, pass completion by
  starting channel, pass completion by starting third,
  pass completion by direction, pass completion by
  length, penalty box entries, pass tempo, pass
  network, pass direction split, pass length
  distribution, switch of play passes, progressive
  passes, pass thirds, possession sequences, pass
  metrics by team, library summary and trend, 2D
  replay, heatmaps, annotated video.
