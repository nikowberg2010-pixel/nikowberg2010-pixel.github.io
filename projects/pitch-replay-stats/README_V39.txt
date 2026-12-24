Pitch Replay v39

What changed
- Visible centroid separation. Team centroid (v32)
  reports where each visible team centre sits on its
  own, ball side overload (v36) counts bodies near the
  ball, and visible line gap (v38) looks for a split
  inside one team, but none of them says how far apart
  the two visible team centres are in the same frame.
  For each sampled frame where both teams have at
  least five visible tracked players, each team
  centroid is the mean x and mean y of its visible
  players, and the separation is the Euclidean
  distance between the two centroids. It reports
  median, mean, smallest, and largest total
  separation, median and mean absolute x separation
  and absolute y separation, frames used, average
  visible players per team, and the share of used
  frames with separation under 10 m. The 10 m cut is
  a defined line for comparison, not a coaching
  standard, and the boundary is strict: a separation
  of exactly 10 m does not count as close, only
  separations below 10 m do. For scale, the demo
  simulation has all 11 players per team in all 151
  demo frames, and its mirrored shapes give a median
  and mean separation of 49.7 m, smallest 49.4 m,
  largest 50.1 m, median x split 49.7 m, median y
  split 0.1 m, and no close frames. That is a scale
  check on the maths, not a realistic shape example.
- Only visible tracked players count, so both
  centroids are visible team centres, not whole team
  centres. Camera crop biases both centroids toward
  the ball and the play the camera is following,
  because the players near the action are the ones on
  screen and far side or far end players are the ones
  hidden. That pull on both centres usually shrinks
  the measured separation compared with the full
  teams, but it is not a proven bound in either
  direction: a crop that hides one team's far players
  and not the other's can move one centroid more than
  the other. Separation is not team shape quality and
  not pressing: two compact teams can sit far apart
  with no pressure on the ball, two stretched teams
  can share almost the same centroid, and a small
  separation can mean a midfield scrum or both teams
  squeezed into the visible crop. A centroid is an
  average point and can sit where no player is, for
  example in the empty middle of a ring or between a
  deep goalkeeper and a high line. The x and y splits
  are absolute distances only, because pitch
  orientation and attacking direction are unknown, so
  no attacking, defensive, left, or right label is
  attached to either component. Frames are used only
  when both teams have at least five visible players,
  because a centre from two or three visible players
  is not a team centre; frames where either team is
  too few are excluded and counted, with per team
  subcounts that can both count the same frame when
  both teams are too few. Consecutive sampled frames
  are not independent observations, so fewer than 30
  used frames is flagged small sample. Untimed
  frames, players with unusable positions, and
  players with unknown team are excluded and counted,
  never guessed.
- In the synthetic test, five visible players per
  team sit symmetrically around a stated centre in
  every one of 30 frames, so each centroid is exact
  by hand. Ten frames have centres (40, 34) and
  (46, 42) for an x split of 6 m, a y split of 8 m,
  and a separation of exactly 10 m, which does not
  count as close. Ten frames have centres (40, 34)
  and (43, 38) for splits of 3 m and 4 m and a
  separation of 5 m, which is close. Ten frames have
  centres (30, 20) and (42, 36) for splits of 12 m
  and 16 m and a separation of 20 m. The median
  separation is 10.0 m, the mean is 11.7 m, the
  smallest is 5.0 m, the largest is 20.0 m, the
  median x split is 6.0 m with mean 7.0 m, the median
  y split is 8.0 m with mean 9.3 m, and the close
  share is 10 of 30 frames, 33.3 percent. Edge tests
  cover exactly five visible players per team
  counting, identical centroids giving zero separation
  counted as close, a separation of exactly 10 m not
  counted as close, and exclusions counted by cause:
  two untimed frames, four bad player entries, two
  unknown team players, one frame with team 1 too few
  only, and one frame with both teams too few, with
  no separation number invented when no frame is
  usable.
- The first team card shows the visible centroid
  separation line once, since the number is between
  the two teams rather than per team, with the
  visible players only warning, average visible count
  per team, the camera crop warning, and the not
  shape quality or pressing warning. CSV export
  includes one visible centroid separation row with
  the separation columns labelled as estimates.
- Tested on synthetic data only so far. Real footage
  verification of player tracking is still in
  progress, and no real footage result is claimed
  for v39.
- Everything from v38 stays: visible line gap, pitch
  third occupancy, ball side overload, pitch channel
  occupancy, teammate support, opponent pressure,
  team centroid, team stretch, team compactness, pass
  speed distribution, pass streaks, pass completion
  by clip phase, pass completion by starting channel,
  pass completion by starting third, pass completion
  by direction, pass completion by length, penalty
  box entries, pass tempo, pass network, pass
  direction split, pass length distribution, switch
  of play passes, progressive passes, pass thirds,
  possession sequences, pass metrics by team, library
  summary and trend, 2D replay, heatmaps, annotated
  video.
