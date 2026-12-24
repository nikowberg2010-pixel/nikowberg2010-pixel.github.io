Pitch Replay v38

What changed
- Visible line gap. Team stretch (v31) reports total
  visible length and pitch third occupancy (v37)
  reports how visible players split across thirds,
  but neither says whether the visible players form
  one connected shape along the pitch or two groups
  with empty x space between them. Nearest teammate
  spacing already exists in team compactness (v30)
  and teammate support (v34), so this is a different
  question. For each sampled frame and team, visible
  tracked player x positions are sorted and the gaps
  between consecutive x values are measured. The
  largest gap is that frame line gap, and its
  midpoint x says where along the pitch the split
  sits. A tie for largest gap keeps the lowest x
  gap, so the midpoint rule is stated rather than
  hidden. Per team it reports frames used, average
  visible players, median, mean, and widest largest
  gap, median gap midpoint x, and the share of used
  frames where the largest gap is 15 m or more. The
  15 m cut is a defined line for comparison, not a
  coaching standard, and exactly 15 m counts as
  disconnected. For scale, the demo simulation has
  all 11 players per team in all 151 demo frames,
  and its mirrored shapes give both teams a median
  and mean largest gap of 12.6 m, a widest gap of
  13.6 m, and no disconnected frames, with median
  midpoints of 39.3 m and 67.3 m. That is a scale
  check on the maths, not a realistic shape example.
- Only visible tracked players count, and that limit
  runs one way. A teammate off screen inside the gap
  would split it into smaller gaps, so the visible
  largest gap is an upper bound on the true largest
  gap, never an understatement. Camera framing can
  therefore manufacture a split: a crop that hides
  the bridging players makes one connected team look
  like two groups, and fewer visible players
  mechanically means larger gaps, which is why
  average visible players sits beside every number.
  This is an x only projection, not real lines or a
  formation: players at the same x but far apart in
  y count as no gap, a diagonal shape can show a
  small x gap while still being spread out, and one
  deep goalkeeper can create the largest gap on
  their own. It also says nothing about passing
  lanes, because an opponent standing in the gap is
  not counted here. Frames are excluded per team
  when that team has fewer than five visible
  players, because gaps from two or three players
  are not a team pattern, and the other team still
  counts in that frame. Consecutive sampled frames
  are not independent observations, so fewer than 30
  used frames is flagged small sample. Untimed
  frames, players with unusable positions, and
  players with unknown team are excluded and
  counted, never guessed.
- In the synthetic test, each team shows six visible
  players in every one of 30 frames at fixed x
  positions, so every gap is exact by hand. Team 0
  x values 10, 18, 26, 34, 42, 60 give consecutive
  gaps of 8, 8, 8, 8, and 18 m, so the largest gap
  is 18 m with midpoint 51 m, disconnected in all
  30 frames for a 100.0 percent share. Team 1 x
  values 20, 28, 36, 44, 52, 60 give five gaps of
  8 m, so the largest gap is 8 m, the tie keeps the
  lowest x gap with midpoint 24 m, and no frame is
  disconnected. Edge tests cover exactly five
  visible players per team counting, a gap of
  exactly 15 m counting as disconnected with the
  tied largest gaps keeping the lowest x midpoint
  of 17.5 m, a team under five visible players
  excluded for that team only with no gap invented,
  and exclusions counted by reason: two untimed
  frames, three bad player positions, and two
  unknown team players, with no gap number invented
  when no frame is usable.
- Team cards show visible line gap with the visible
  players only warning, average visible count, the
  upper bound warning, and the x only projection
  warning, and CSV export includes visible line gap
  rows per team with the gap columns labelled as
  estimates and upper bounds.
- Tested on synthetic data only so far. Real footage
  verification of player tracking is still in
  progress, and no real footage result is claimed
  for v38.
- Everything from v37 stays: pitch third occupancy,
  ball side overload, pitch channel occupancy,
  teammate support, opponent pressure, team centroid,
  team stretch, team compactness, pass speed
  distribution, pass streaks, pass completion by
  clip phase, pass completion by starting channel,
  pass completion by starting third, pass completion
  by direction, pass completion by length, penalty
  box entries, pass tempo, pass network, pass
  direction split, pass length distribution, switch
  of play passes, progressive passes, pass thirds,
  possession sequences, pass metrics by team, library
  summary and trend, 2D replay, heatmaps, annotated
  video.
