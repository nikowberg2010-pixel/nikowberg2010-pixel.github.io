Pitch Replay v50

What changed
- Coincident track audit. Detection suppression,
  stitching, and merging are meant to leave one stored
  track per player, yet nothing in the result reported
  whether two different track ids sit at nearly the
  same pitch position in the same sampled frame. That
  pattern is the first sign of one player detected
  twice and carried as two tracks, two tracks merged
  onto the same person after an occlusion, or a false
  detection pinned to a real player, and it double
  counts that spot in detection counts, team shape,
  occupancy, spacing, and space control. A usable
  frame is a dict whose players value is a list or
  tuple and whose t value is a usable number, and a
  player entry counts when it is a dict with a usable
  track id and a usable position, the same entry rule
  as the player motion audit. A duplicate track id in
  one frame adds an entry but not an appearance, so a
  track never pairs with itself. In each usable frame
  with at least two appearances, every unordered pair
  of distinct tracks gets its straight line distance.
  A pair instance is close when that distance is at
  most 0.5 metres, exactly 0.5 counts as close, and
  near identical when it is at most 0.1 metres,
  exactly 0.1 counts. The audit reports the median,
  mean, and smallest closest pair distance per pair
  frame, close and near identical pair instances and
  their frame shares, how many distinct unordered
  track pairs were ever close, the most close frames
  carried by one pair and that pair share of all
  close instances, how many tracks were ever in a
  close pair, and close instances split into same
  team, cross team, and unknown team. The split and
  the persistence are the diagnostic: one pair close
  in most frames points at a duplicated or merged
  track, while brief close pairs scattered across
  many pairings look like ordinary contests for the
  ball. For scale, the demo simulation stores 151
  frames with all 22 simulated players in every frame,
  so 3322 appearances, 151 pair frames, and 231
  unordered pairs per frame, 34881 pair instances,
  with a median closest pair distance of 9.05 m, a
  mean of 9.07 m, a smallest of 7.41 m, and no close
  pair. That is a scale check on the maths, not a
  duplication claim about real footage, where players
  contest the ball shoulder to shoulder and detections
  can double up on one player, and the demo closest
  distances mostly price the spread of the simulated
  home positions, not real player spacing.
- Limits, stated plainly. A close pair does not prove
  a duplicate detection. Two real players shoulder to
  shoulder in a duel, a wall, a corner crowd, or a
  goalkeeper and a defender on the line can have
  mapped centres within half a metre, and the stored
  point is a detection centre mapped through the
  homography, not a surveyed foot position, so mapping
  noise alone can pull two nearby players together.
  The reverse does not hold either: no close pair
  does not prove every track is a different player,
  because a duplicated track can sit a metre or two
  away and still double count, and smoothing can pull
  two tracks apart. Stored frames are after stitching,
  merging, cleaning, and smoothing, so this audits the
  positions the stats used, not raw detections, and a
  pair the cleaning already removed leaves no trace
  here. The audit deletes and repairs nothing: every
  other stat still uses the stored positions exactly
  as stored, including close pairs, so a persistent
  close pair means counts and shape numbers deserve a
  look, not automatic distrust of the whole clip.
- A frame that is not a dict, whose players value is
  missing or not a list or tuple, or whose t value is
  unusable is excluded and counted by cause, never
  read as an empty pitch or a zero time. Entries with
  an unusable track id or position are excluded and
  counted by cause, an entry with an unknown team
  label still counts and its close pairs count as
  unknown team, and duplicate entries and frames
  carrying one are reported separately. With no pair
  frame the closest distance and close share stats are
  unavailable, not zero, and with pair frames but no
  close pair the close shares are real zeros while
  the most frequent pair share stays unavailable
  rather than zero. Fewer than 30 pair frames is
  flagged small sample, and consecutive frames are
  not independent observations. Bad input never
  raises: anything that is not a list or tuple of
  frames is treated as no frames, and unusable
  threshold values fall back to their defaults.
- In the synthetic test, 40 usable frames half a
  second apart carry 5 tracks each, so 200 entries,
  200 appearances, 40 pair frames, and 400 pair
  instances. Track 1 at (10, 10) team 0 and track 2 at
  (10.4, 10) team 0 are 0.4 m apart, a same team close
  pair in all 40 frames. Track 3 at (30, 20) team 1
  and track 4 team 0 alternating (30.1, 20) and
  (31, 20) are 0.1 m apart, near identical, on 20
  frames and 1 m apart, not close, on the other 20,
  and track 5 at (50, 50) is far from everyone. The
  closest pair distance is 0.1 m on 20 frames and
  0.4 m on 20 frames, so the median and mean are both
  0.25 m and the smallest is 0.1 m. Close instances
  are 60 of 400, 15 percent, in all 40 pair frames,
  near identical instances are 20, in 50 percent of
  pair frames, 2 distinct pairs were ever close, the
  most persistent pair was close in 40 frames, 66.7
  percent of close instances, 4 of 5 tracks were
  ever close, and close instances split 40 same team,
  20 cross team, 0 unknown team. Edge tests cover a
  non dict frame, a bad players value, and a bad t
  value excluded and counted by cause, duplicate,
  invalid track, invalid position, and unknown team
  entries separated with the duplicate forming no self
  pair, an exactly 0.5 m pair counted close and
  unknown team, a single player frame with no pair,
  no frames and non list input inventing no audit
  number, all unusable frames counted by cause, and
  two tracks 10 m apart with real zero close shares
  but an unavailable most frequent pair share.
- The first team card shows the coincident track
  audit line for both teams, since the audit is clip
  wide and not per team, with the median, mean, and
  smallest closest pair distance, the close and near
  identical counts, the distinct close pairs and most
  persistent pair, the tracks ever close, the same
  team, cross team, and unknown team split, and the
  shoulder to shoulder, mapping noise, persistent
  pair, no close pair does not prove every track is a
  different player, stored frame, and other stats
  still use stored positions warnings. CSV export
  includes a coincident track audit row.
- Tested on synthetic data only so far: 88 synthetic
  tests pass, up from 84 at v49. Real footage
  verification of coincident tracks is still in
  progress, and no real footage result is claimed for
  v50.
- Everything from v49 stays: player motion audit,
  pitch bounds audit, detection count stability audit,
  frame sampling audit, player track audit, ball track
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
