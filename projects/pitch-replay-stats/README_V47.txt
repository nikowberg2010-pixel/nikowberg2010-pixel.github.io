Pitch Replay v47

What changed
- Detection count stability audit. Every team shape,
  spacing, and occupancy number is built from however
  many players were stored in each sampled frame, and
  the player track audit (v45) reports only the
  average and median visible tracks per frame, but
  nothing reported whether the count itself holds
  steady, collapses for a run of frames, or jumps
  between neighbouring frames. A usable frame is a
  dict whose players value is a list or tuple, the
  stored frame schema in this app, and its count is
  the number of distinct usable track ids in it: an
  entry counts when it is a dict with a usable track
  id and a usable position, the same entry rule as
  the player track audit. Over usable frame counts in
  stored order the audit now reports the median,
  mean, minimum, maximum, and 10th and 90th
  percentiles by nearest rank, the share of frames
  exactly at the median count, and the shares
  strictly below and strictly above the median. A low
  count frame is at most half the median count,
  boundary included, so exactly half the median is
  low. A high count frame is at least one and a half
  times the median count, boundary included. Zero
  detection frames are reported on their own. The
  longest run of consecutive low count frames is
  reported in frames and, when the first and last
  timestamps of that run are usable and run forward,
  as the span from the first to the last timestamp
  of the run, which excludes the sampling interval
  after the last low frame. Ties for the longest run
  go to the run with the longest usable span, then
  the earliest. Count changes are taken only between
  frames that are neighbours in the stored sequence
  and both usable, so an excluded frame breaks a step
  and a low run instead of being silently spanned.
  It reports the mean and median absolute change,
  the largest absolute jump, and the shares of steps
  unchanged, increasing, and decreasing. For scale,
  the demo simulation stores 151 frames with all 22
  simulated players in every frame, so median, mean,
  minimum, maximum, p10, and p90 counts are all 22,
  every frame sits exactly at the median count, no
  frame is low, high, or zero detection, and all 150
  neighbouring steps are unchanged. That is a scale
  check on the maths, not a detection quality claim,
  and on real footage the camera crop alone keeps the
  visible count below 22 for much of a clip.
- Limits, stated plainly. A stable count does not
  prove the identities, positions, or calibration
  are right: the same count can hide one player
  swapped for another, a shadow counted while a real
  player is missed, or every position shifted by a
  bad homography. An unstable count does not prove
  detection failed either. Occlusion, players moving
  out of frame, substitutions, a sending off, and a
  camera pan or zoom that changes how much of the
  pitch is visible all legitimately change the
  visible count, and a low count can be correct at
  the edges of a clip, during a close up, or in a
  passage where play is crowded into one corner of
  the frame. The median is the median of this clip,
  not a target of 22: a tight crop can hold a stable
  count of 12 all clip and still be missing half the
  match, so stability is about change inside the
  clip, not completeness against a full team. Stored
  frames are after stitching, merging, cleaning, and
  smoothing, and short raw fragments are removed
  upstream, so this audits the counts the stats used,
  not raw detections, and a count held steady by
  coasting a track through a miss will look stable
  here. The audit deletes and repairs nothing: every
  other stat still uses the stored frames exactly as
  stored, so low count runs and large jumps mean
  shape and spacing numbers around them deserve a
  look, not automatic distrust of the whole clip.
- A frame that is not a dict, or whose players value
  is missing or not a list or tuple, is excluded and
  counted, never read as zero players. Entries with
  an unusable track id or position are excluded and
  counted by cause, a duplicate id in one frame adds
  an entry but not to the count, and an entry with
  an unknown team label still counts, because a
  detected player does not need a team to be present.
  A usable timestamp is not required for a frame to
  count, so frames with a missing or unusable
  timestamp still contribute their count and are
  reported separately; only the longest low run span
  in seconds needs timestamps. When the median count
  is zero the high threshold would be zero and every
  frame would read as high, so the high threshold,
  count, and share are unavailable, not zero. With
  no usable frame the count stats and shares are
  unavailable, not zero, and with no neighbouring
  usable pair the change stats are unavailable.
  Fewer than 30 usable frames is flagged small
  sample, and consecutive frames are not independent
  observations. Bad input never raises: anything that
  is not a list or tuple of frames is treated as no
  frames, and an unusable threshold falls back to
  its default.
- In the synthetic test, 36 usable frames carry
  stated counts in stored order at 0.2 second
  timestamps: 4, 8, 10, then mostly 20s with 22, 18,
  a collapse to 0, 0, 6, 9, then 21, 19, 30, 32, 16,
  24, 12, 28, and 18, 22 mixed in. Median count 20,
  counts sum to 639 so the mean is 17.75, p10 6 and
  p90 24 by nearest rank. Exactly at the median is
  17 frames, 47.2 percent; below is 12, 33.3
  percent; above is 7, 19.4 percent. Low count, at
  most 10 with the boundary included, is 7 frames,
  19.4 percent, including 2 zero detection frames.
  High count, at least 30 with the boundary
  included, is 2 frames, 5.6 percent. Low runs are
  the first three frames and the 0, 0, 6, 9 collapse,
  so the longest low run is 4 frames spanning 0.6
  seconds from first to last low frame. Of 35
  neighbouring steps, 9 are unchanged (25.7
  percent), 16 increase, and 10 decrease; absolute
  changes sum to 148, so the mean absolute change is
  4.23 players, the median absolute change is 2, and
  the largest jump is 20, from 20 down to 0. Edge
  tests cover a non dict frame and bad players values
  excluded and counted by kind with duplicate,
  invalid track, invalid position, and unknown team
  entries separated, a frame with an unusable
  timestamp still counting, an excluded frame
  breaking the step between its neighbours, counts
  2, 2, 0, 0 with median 1 and no frame exactly at
  it, no frames and non list input inventing no audit
  number, all unusable frames never read as zero
  detections, a zero median with the high threshold
  unavailable, and one usable frame with unavailable
  change stats.
- The first team card shows the detection count
  stability audit line for both teams, since the
  audit is clip wide and not per team, with the
  stable count, clip median, occlusion and camera
  movement, clip edge, and stored frame warnings and
  the warning that other stats still use stored
  frames as stored. CSV export includes a detection
  count stability audit row.
- Tested on synthetic data only so far: 76 synthetic
  tests pass, up from 72 at v46. Real footage
  verification of detection count stability is still
  in progress, and no real footage result is claimed
  for v47.
- Everything from v46 stays: frame sampling audit,
  player track audit, ball track audit, visible ball
  proximity, visible pairwise spacing, visible core
  spread, visible hull area, visible centroid
  separation, visible line gap, pitch third
  occupancy, ball side overload, pitch channel
  occupancy, teammate support, opponent pressure,
  team centroid, team stretch, team compactness,
  pass speed distribution, pass streaks, pass
  completion by clip phase, pass completion by
  starting channel, pass completion by starting
  third, pass completion by direction, pass
  completion by length, penalty box entries, pass
  tempo, pass network, pass direction split, pass
  length distribution, switch of play passes,
  progressive passes, pass thirds, possession
  sequences, pass metrics by team, library summary
  and trend, 2D replay, heatmaps, annotated video.
