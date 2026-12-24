Pitch Replay v34

What changed
- Teammate support distance. Compactness (v30) reports a
  per frame mean nearest teammate spacing, then a median
  of those frame means, so it cannot say how many players
  were actually close to support or left isolated.
  Opponent pressure (v33) pools player frames for the
  other team. This pools player frames for the same team:
  for each sampled frame and team, every visible player
  gets the distance in metres to the nearest other
  visible teammate, and those player frame distances are
  pooled per team. Per team it reports frames used,
  average visible players, player frames, median and mean
  nearest teammate distance, the share of player frames
  under 5 m (close support), the share over 15 m
  (isolated), and the first third against final third
  median change. Exactly 5 m is not close support and
  exactly 15 m is not isolated. The 5 m and 15 m bands
  are descriptive cutoffs chosen for readability, not
  validated support thresholds. For scale, the demo
  simulation keeps both full 11 player shapes spread over
  their own halves, so its median nearest teammate
  distance is 14.6 m for team 0 and 14.5 m for team 1
  over all 151 demo frames, with 0.0 percent close
  support and 41.4 percent isolated. That is a scale
  check on the maths, not a realistic support example.
- Only visible tracked players count, and that limit cuts
  one way. A teammate off screen cannot be the nearest
  teammate in this measure, so every distance is an upper
  bound: the true nearest teammate can only be as close
  or closer, and the isolated share can only be
  overstated. The camera crop also biases the sample
  toward the ball side of the pitch, where teammates
  cluster, so close support shares describe the visible
  part of play, not the whole pitch. Support distance is
  not pass option quality: a close teammate can be marked,
  behind the ball, or in a lane blocked by an opponent,
  and a distant teammate can be the open switch. This is
  proximity for every visible player, goalkeeper
  included, not support around the ball carrier. Frames
  are excluded per team when that team has fewer than
  five visible players, and counted, because a support
  distance from two or three players is not a team shape;
  the other team still counts in that frame. Consecutive
  sampled frames are not independent observations, so
  fewer than 30 used frames is flagged small sample.
  Untimed frames, players with unusable positions, and
  players with unknown team are excluded and counted,
  never guessed into a distance.
- In the synthetic test, each team is a line of five
  players along y centred on 34 m, so every player
  nearest teammate is a neighbour in the line and the
  distance is exact by hand. The spacing tightens over
  30 frames, 16.0 m in the first third, 10.0 m in the
  middle, and 4.0 m in the final third. Each team pools
  150 player frames, 50 at each spacing, for a median
  nearest teammate distance of 10.0 m, a mean of 10.0 m,
  33.3 percent close support (only the 4.0 m block),
  33.3 percent isolated (only the 16.0 m block), and a
  final minus first median change of minus 12.0 m. Edge
  tests cover exactly five visible players per team
  counting, exactly 5.0 m not counting as close support
  and exactly 15.0 m not counting as isolated (two frames
  pooling to a 10.0 m median with 0.0 percent close and
  isolated), an asymmetric case where team 0 median is
  16.0 m with 40.0 percent close support and 60.0
  percent isolated against a plain 10.0 m team 1 line, a
  frame with four visible players excluding only that
  team while the other team still counts, one frame
  inventing no trend, and untimed, bad position, and
  unknown team inputs being counted, not guessed.
- Team cards show teammate support with the visible
  players only warning, average visible count, the off
  screen upper bound warning, and the support distance is
  not pass option quality note, and CSV export includes
  teammate support rows per team with the distance
  columns labelled as upper bound estimates.
- Tested on synthetic data only so far. Real footage
  verification of player tracking is still in progress,
  and no real footage result is claimed for v34.
- Everything from v33 stays: opponent pressure, team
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
