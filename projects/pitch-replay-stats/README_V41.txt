Pitch Replay v41

What changed
- Visible core spread. Team stretch (v31) reports the
  full visible bounding box, which is set by the
  single most extreme visible player each way,
  visible hull area (v40) reports the ground enclosed
  by the outermost visible players, and compactness
  (v30) reports mean distance from the centroid, but
  none of them says how spread out the middle half of
  the visible team is once the extremes are set
  aside. For each sampled frame and team with at
  least five visible tracked players, the first and
  third quartiles of the visible x positions and of
  the visible y positions are measured, and the core
  spread is third quartile minus first quartile on
  each axis. Quartiles use linear interpolation at
  rank p times (n minus 1) in the sorted values, so
  with five visible players the quartiles are the
  second and fourth sorted values. It reports frames
  used, average visible players, median, mean,
  smallest, and largest core x spread, median and
  mean core y spread, median first and third
  quartile x so the core can be located on the
  pitch, and the share of used frames with core x
  spread of 20 metres or more. The 20 metre cut is a
  defined line for comparison, not a coaching
  standard, and the boundary is inclusive: exactly 20
  counts as stretched core, only values below 20 do
  not. For scale, the demo simulation has all 11
  players per team in all 151 demo frames, and its
  mirrored shapes give median core x spreads of 21.5
  and 21.4 metres, median core y spread of 22.0
  metres for both teams, and stretched core in every
  frame. That is a scale check on the maths, not a
  realistic shape example.
- Only visible tracked players count, and unlike hull
  area this limit is not one way. An off screen
  teammate can move either quartile in either
  direction, so the visible core spread is not a
  lower or upper bound on the whole team core spread,
  and camera crop that hides a whole line of players
  shifts the quartiles toward the visible play. More
  visible players also changes which players sit at
  the quartiles, which is why average visible players
  sits beside every number. Core spread ignores the
  most extreme visible players by design, so a deep
  goalkeeper or a high striker outside the middle
  half does not widen it: it is not total team depth
  or width, and it is not shape quality, control, or
  territory. The x and y axes carry no attacking,
  defensive, left, or right label because clip
  orientation is unknown. Frames are excluded per
  team when that team has fewer than five visible
  players, because quartiles from two or three
  players are not a team core; the other team still
  counts in that frame. Consecutive sampled frames
  are not independent observations, so fewer than 30
  used frames is flagged small sample. Untimed
  frames, players with unusable positions, and
  players with unknown team are excluded and
  counted, never guessed.
- In the synthetic test, five visible players per
  team sit in every one of 30 frames, so the
  quartiles are the second and fourth sorted values
  and core spread is fourth minus second by hand.
  Team 0 core x spreads are 20, 30, and 10 metres
  for ten frames each. The median is 20, the mean is
  600 / 30 = 20, the smallest is 10, the largest is
  30, and exactly 20 counts as stretched, so 20 of
  30 frames, 66.7 percent, are stretched. Team 0
  core y median is 20 and the mean is 500 / 30 =
  16.7 rounded, with median quartile x values of 20
  and 40. Team 1 core x spreads are 10, 20, and 30,
  so the median and mean are both 20 and again 20 of
  30 frames, 66.7 percent, are stretched, with core
  y median and mean of 20 and median quartile x
  values of 60 and 80. Edge tests cover six visible
  players with interpolated quartiles (core x 25
  from quartiles 12.5 and 37.5, core y 15 from
  quartiles 2.5 and 17.5, with an extreme x of 100
  not setting the core), five players at one point
  giving zero core spread, a team under five visible
  players excluded for that team only with no spread
  invented, and exclusions counted by cause: two
  untimed frames, four bad player entries, and two
  unknown team players.
- Each team card shows its visible core spread line
  with the visible players only warning, average
  visible count, the not a bound warning, and the
  not total depth, width, or shape quality warning.
  CSV export includes visible core spread rows with
  the spread and quartile columns labelled as
  estimates.
- Tested on synthetic data only so far: 61 synthetic
  tests pass, up from 59 at v40. Real footage
  verification of player tracking is still in
  progress, and no real footage result is claimed
  for v41.
- Everything from v40 stays: visible hull area,
  visible centroid separation, visible line gap,
  pitch third occupancy, ball side overload, pitch
  channel occupancy, teammate support, opponent
  pressure, team centroid, team stretch, team
  compactness, pass speed distribution, pass
  streaks, pass completion by clip phase, pass
  completion by starting channel, pass completion by
  starting third, pass completion by direction, pass
  completion by length, penalty box entries, pass
  tempo, pass network, pass direction split, pass
  length distribution, switch of play passes,
  progressive passes, pass thirds, possession
  sequences, pass metrics by team, library summary
  and trend, 2D replay, heatmaps, annotated video.
