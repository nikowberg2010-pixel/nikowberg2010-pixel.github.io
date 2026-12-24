Pitch Replay v54

What changed
- Team count balance audit. The detection count
  stability audit (v47) reports how many distinct
  tracks are stored per frame in total, but no audit
  splits that count by team, and the total can look
  right while the split is impossible: 12 stored
  tracks labelled team 0 beside 10 labelled team 1 is
  still 22 in total, yet one side cannot field 12
  players in an 11 a side match, so at least one
  stored track is a duplicate, a fragment of a player
  already counted, a non player such as the referee,
  or a player given the wrong team label, and every
  team stat for that frame credits the extra track to
  that team. A usable frame is a dict whose players
  value is a list or tuple and whose t value is a
  usable number, and a player entry counts when it is
  a dict with a usable track id and a usable
  position, the same entry rule as the player
  acceleration audit. A duplicate track id in one
  frame adds an entry but not an appearance. An
  appearance has a known team only when its team
  value is the integer 0 or the integer 1, so a bool,
  a string, or any other value is an unknown team
  appearance, counted in the frame total but in
  neither team count. A usable frame is overfull for
  a team when that team count is strictly above 11,
  so exactly 11 is a full team and not overfull, and
  overfull overall when either team is overfull.
  Excess appearances sum how far each team count
  sits above 11, so a 13 beside 12 frame carries 3
  excess appearances. An overfull run is a maximal
  run of consecutive usable frames overfull for
  either team, its duration is the last frame time of
  the run minus the first, and a run is a sustained
  run at 3 or more overfull frames. A frame is
  imbalanced when the absolute difference between the
  two team counts is at least 4 players, exactly 4
  counts. The audit reports appearances split by team
  and unknown label with their shares, distinct
  tracks overall and per team label, tracks carrying
  both team labels or an unknown label, median,
  mean, smallest, and largest count per team, median,
  mean, and largest absolute count difference and the
  mean signed difference (team 0 minus team 1),
  frames at exactly 11 per team and both teams full,
  overfull frames overall, per team, and both teams
  with shares, excess appearances and the largest
  single frame excess, imbalanced frames overall and
  by which team is ahead, frames with a team count
  of zero, overfull runs with median, mean, and
  longest run in frames and seconds, and sustained
  runs and their share of runs. The run length is
  the diagnostic: one overfull frame can be a brief
  duplicate detection, while one team overfull sample
  after sample points at a fragmented track, a non
  player tracked all clip, or a wrong team label on
  a real player. For scale, the demo simulation
  stores 151 frames with 11 simulated players per
  team in every frame, so 1661 appearances per team,
  3322 in all, median and mean counts 11, difference
  0, every frame both teams full, and no overfull or
  imbalanced frame. That is the expected fingerprint
  of a simulation that fields exactly 11 a side with
  no referee track, a scale check on the maths, not a
  claim about real footage, where a tracked referee
  alone would make one team show 12.
- Limits, stated plainly. An overfull frame does not
  prove a duplicate detection. Team grouping forces
  every track, including goalkeepers and the referee,
  into one of two colour clusters, so a tracked
  referee alone makes one team show 12 beside 11 with
  nothing else wrong, and substitutes warming up, a
  coach, or another non player inside the pitch
  rectangle can do the same. The 11 player cap also
  assumes an 11 a side match: a smaller sided format
  needs a lower cap, which the max_team_players
  argument allows, and a sending off or an injury
  honestly lowers the real count below the cap. The
  reverse does not hold either: no overfull frame
  does not prove the split is right, because a
  missing player and a duplicate track can cancel
  out, a tracked referee can hide behind one
  undetected player, and two players with swapped
  team labels leave both counts unchanged. An
  imbalanced frame is weaker evidence still and is
  not an error flag: the camera crop, occlusion, and
  one team pushed into a corner legitimately show far
  more of one team than the other, so imbalance is
  context for how much of each team the team stats
  could see, not a fault. Stored frames are after
  stitching, merging, cleaning, and smoothing, short
  raw fragments are removed upstream, and the stored
  team label is one label per track from colour
  clustering stamped onto every frame, so this audits
  the counts and labels the stats used, not raw
  detections or per frame jersey reads, and a wrong
  cluster assignment moves a whole track to the wrong
  team in every frame it appears. The audit deletes
  and repairs nothing: every other stat still uses
  the stored frames exactly as stored, including
  overfull ones, so a long sustained run means team
  numbers for that stretch deserve a look, not
  automatic distrust of the whole clip.
- A frame that is not a dict, whose players value is
  missing or not a list or tuple, or whose t value is
  unusable is excluded and counted by cause, never
  read as an empty pitch or a zero time, and it
  breaks any overfull run because continuity across
  it is unknown. Entries with an unusable track id or
  position are excluded and counted by cause, and
  duplicate entries and frames carrying one are
  reported separately. With no usable frame the count
  stats and shares are unavailable, not zero, and
  with usable frames but no overfull run the run
  stats and sustained share stay unavailable rather
  than zero. Fewer than 30 usable frames is flagged
  small sample, and neighbouring frames are not
  independent observations because the same tracks
  persist across them. Bad input never raises:
  anything that is not a list or tuple of frames is
  treated as no frames, and unusable cap or gap
  values fall back to their defaults.
- In the synthetic test, 40 usable frames half a
  second apart run in four blocks: 20 frames at 11
  beside 11, 10 frames at 12 beside 10, 5 frames at
  8 beside 12, and 5 frames at 7 beside 7 plus 1
  unknown team appearance. Appearances are 415 per
  team and 5 unknown, 835 in all, each team share
  49.7 percent and unknown 0.6 percent, with 25
  distinct tracks. Median count is 11 and mean 10.4
  for both teams, smallest 7, largest 12. Absolute
  differences are 0 in 25 frames, 2 in 10, and 4 in
  5, so median 0, mean 1.0, largest 4, mean signed
  difference 0. Both teams are full in 20 frames,
  50.0 percent. Overfull frames are 15, 37.5
  percent, 10 for team 0 and 5 for team 1, never
  both, with 15 excess appearances and largest frame
  excess 1, in one run of 15 frames from t 10.0 to
  t 17.0, duration 7.0 s, a sustained run. Imbalanced
  frames at a difference of at least 4 are the 5
  frames at 8 beside 12, exactly 4 counts, 12.5
  percent, all with team 1 ahead. Edge tests cover a
  non dict frame breaking an overfull run, a bad
  players value and a bad t value excluded and
  counted by cause, duplicate, invalid track, and
  invalid position entries separated, bool and string
  team values counted as unknown, a track carrying
  both team labels, a 13 beside 12 frame with excess
  3, an empty usable frame, a smaller sided cap of 7
  honoured, unusable cap and gap values falling back
  to defaults, no frames and non list input inventing
  no audit number, all unusable frames counted by
  cause, and one balanced frame with real zero
  overfull share but unavailable run stats.
- The first team card shows the team count balance
  audit line for both teams, since the audit is clip
  wide and not per team, with median and largest
  visible count per team, median absolute difference,
  both teams full frames and share, overfull frames
  and share split by team with excess appearances and
  largest frame excess, imbalanced frames and share,
  overfull runs with median and longest run and
  sustained runs, unknown team appearances, and the
  tracked referee, non player, 11 a side cap, no
  overfull does not prove the split is right,
  imbalance is not an error flag, stored frame and
  per track label, and other stats still use stored
  frames warnings. CSV export includes a team count
  balance audit row.
- Tested on synthetic data only so far: 104 synthetic
  tests pass, up from 100 at v53. Real footage
  verification of team count balance is still in
  progress, and no real footage result is claimed for
  v54.
- Everything from v53 stays: player acceleration
  audit, direction reversal audit, frozen position
  audit, coincident track audit, player motion audit,
  pitch bounds audit, detection count stability
  audit, frame sampling audit, player track audit,
  ball track audit, visible ball proximity, visible
  pairwise spacing, visible core spread, visible hull
  area, visible centroid separation, visible line
  gap, pitch third occupancy, ball side overload,
  pitch channel occupancy, teammate support, opponent
  pressure, team centroid, team stretch, team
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
