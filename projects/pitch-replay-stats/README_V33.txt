Pitch Replay v33

What changed
- Opponent pressure distance. Compactness (v30), stretch
  (v31), and centroid (v32) describe a team shape on its
  own, but none of them says how close the other team
  was. For each sampled frame and team, every visible
  player gets the distance in metres to the nearest
  visible opponent, and those player frame distances are
  pooled per team. Per team it reports frames used,
  average visible players and opponents, player frames,
  median and mean nearest opponent distance, the share
  of player frames under 2 m (tight pressure), the share
  over 5 m (free), and the first third against final
  third median change. Exactly 2 m is not tight and
  exactly 5 m is not free. The 2 m and 5 m bands are
  descriptive cutoffs chosen for readability, not
  validated pressure thresholds. For scale, the demo
  simulation keeps both full 11 player shapes in their
  own halves, so its median nearest opponent distance is
  28.9 m for team 0 and 29.0 m for team 1 over all 151
  demo frames, with 0.0 percent tight and 100.0 percent
  free. That is a scale check on the maths, not a
  realistic pressing example.
- Only visible tracked players count, and that limit cuts
  one way. An opponent off screen cannot be the nearest
  opponent in this measure, so every distance is an upper
  bound: the true nearest opponent can only be as close
  or closer. The camera crop also biases the sample
  toward the ball side of the pitch, where players
  cluster, so tight shares describe the visible part of
  play, not the whole pitch. This is proximity for every
  visible player, goalkeeper included, not pressure on
  the ball carrier and not pressing intent. A frame is
  excluded for both teams when either team has fewer
  than five visible players, and counted, because nearest
  opponent is meaningless when most opponents are off
  screen. Consecutive sampled frames are not independent
  observations, so fewer than 30 used frames is flagged
  small sample. Untimed frames, players with unusable
  positions, and players with unknown team are excluded
  and counted, never guessed into a distance.
- In the synthetic test, each team is a line of five
  players 10 m apart in y, and the two lines sit at the
  same y values, so every player nearest opponent is the
  player directly across and the distance is exact by
  hand. The gap between the lines closes over 30 frames,
  8.0 m in the first third, 4.0 m in the middle, and
  1.5 m in the final third. Each team pools 150 player
  frames, 50 at each gap, for a median nearest opponent
  distance of 4.0 m, a mean of 4.5 m, 33.3 percent tight
  (only the 1.5 m block), 33.3 percent free (only the
  8.0 m block), and a final minus first median change of
  minus 6.5 m. Edge tests cover exactly five visible
  players per team counting, exactly 2.0 m not counting
  as tight and exactly 5.0 m not counting as free (two
  frames pooling to a 3.5 m median with 0.0 percent tight
  and free), an asymmetric case where team 0 median is
  10.0 m and team 1 median is 50.0 m with 20.0 percent
  tight and 80.0 percent free for both, a frame with
  four visible players on either side being excluded for
  both teams, one frame inventing no trend, and untimed,
  bad position, and unknown team inputs being counted,
  not guessed.
- Team cards show opponent pressure with the visible
  players only warning, average visible players against
  opponents, the off screen upper bound warning, and the
  crop bias toward the ball side note, and CSV export
  includes opponent pressure rows per team with the
  distance columns labelled as upper bound estimates.
- Tested on synthetic data only so far. Real footage
  verification of player tracking is still in progress,
  and no real footage result is claimed for v33.
- Everything from v32 stays: team centroid, team
  stretch, team compactness, pass speed distribution,
  pass streaks, pass completion by clip phase, pass
  completion by starting channel, pass completion by
  starting third, pass completion by direction, pass
  completion by length, penalty box entries, pass tempo,
  pass network, pass direction split, pass length
  distribution, switch of play passes, progressive
  passes, pass thirds, possession sequences, pass metrics
  by team, library summary and trend, 2D replay,
  heatmaps, annotated video.
