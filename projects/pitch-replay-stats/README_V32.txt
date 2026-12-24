Pitch Replay v32

What changed
- Team centroid territory over time. Compactness (v30)
  measures spread around the centroid and stretch (v31)
  measures the bounding box, but neither says where on
  the pitch the shape actually was. A team can be compact
  pinned in its own corner or compact camped high, and
  those are opposite stories. For each sampled frame and
  team, the centroid is the mean x and mean y of the
  visible tracked players. Per team it reports frames
  used, average visible players, median and mean centroid
  x and y, the share of frames with the centroid in each
  pitch third, first third against final third median
  centroid x, and the centroid x range from smallest to
  largest. Pitch thirds are absolute x bands on the 105 m
  pitch: low x under 35 m, middle 35 m to under 70 m, and
  high x 70 m or more, the same bands as pass thirds
  (v15). Attacking direction is not known from a clip, so
  no band is labelled own half or attacking half, and
  direction is not assumed for either team. For scale,
  the full 11 player shapes in the demo simulation sit
  at a median centroid x of 28.4 m for team 0 and 78.0 m
  for team 1, median centroid y of 34.3 m for both, with
  team 0 in the low x third and team 1 in the high x
  third in all 151 demo frames.
- Only visible tracked players count, and that is the big
  limit. The camera crop biases the centroid toward the
  visible side of the pitch: when play is at one end,
  the players left off screen at the other end cannot
  pull the centroid back, so the centroid of visible
  players is not team territory and not the true team
  centre when players are off screen. A centroid shift
  can mean the team moved, or only that the camera
  panned and a different subset of players became
  visible, and the average visible player count beside
  every number is the check on that. The goalkeeper is
  included when tracked, which pulls the centroid toward
  the goal the team is defending. Frames with fewer than
  five visible players for a team are excluded and
  counted, because a centroid of two or three players is
  not a team centre. Consecutive sampled frames are not
  independent observations, so fewer than 30 used frames
  is flagged small sample. Untimed frames, players with
  unusable positions, and players with unknown team are
  excluded and counted, never guessed into a centroid.
- In the synthetic test, each team is five players
  symmetric around a centre point, so the centroid is
  exact by hand. Team 0 moves up the pitch, centroid x
  20.0 m in the first third, 50.0 m in the middle, and
  80.0 m in the final third at y 30.0 m, for a median
  and mean centroid x of 50.0 m, median centroid y of
  30.0 m, 33.3 percent of frames in each pitch third, a
  final minus first centroid x change of plus 60.0 m,
  and a centroid x range of 60.0 m over 30 frames. Team
  1 holds one centroid, x 60.0 m and y 40.0 m, 100.0
  percent of frames in the middle third, range 0.0 m,
  and no change over the same 30 frames. Edge tests
  cover exactly five visible players counting, a centroid
  at exactly 35 m landing in the middle third and
  exactly 70 m in the high x third, four visible players
  being excluded, one frame inventing no trend, and
  untimed, bad position, and unknown team inputs being
  counted, not guessed.
- Team cards show team centroid with the visible players
  only warning, average visible count, the crop bias
  warning, and the attacking direction not assumed note,
  and CSV export includes team centroid rows per team.
- Tested on synthetic data only so far. Real footage
  verification of player tracking is still in progress,
  and no real footage result is claimed for v32.
- Everything from v31 stays: team stretch, team
  compactness, pass speed distribution, pass streaks,
  pass completion by clip phase, pass completion by
  starting channel, pass completion by starting third,
  pass completion by direction, pass completion by
  length, penalty box entries, pass tempo, pass network,
  pass direction split, pass length distribution, switch
  of play passes, progressive passes, pass thirds,
  possession sequences, pass metrics by team, library
  summary and trend, 2D replay, heatmaps, annotated
  video.
