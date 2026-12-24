Pitch Replay v37

What changed
- Pitch third occupancy. Team centroid (v32) says
  which third the average of the visible players sat
  in, but one centre point can hide a split shape:
  half the visible players deep and half high can
  average to a middle third centroid with nobody
  actually in the middle. Pass thirds (v15) and
  completion by starting third (v25) count passes,
  not bodies, and channel occupancy (v35) splits the
  pitch width, not its length. This splits the 105 m
  pitch length into the same three 35 m thirds as v15
  and v32: low x under 35 m, middle from 35 m to
  under 70 m, and high x at 70 m or more. For each
  sampled frame and team, every visible tracked
  player counts once in the third their mapped x
  position falls in, and those player frames are
  pooled per team. Per team it reports frames used,
  average visible players, player frames, the player
  frame count and share in each third, the dominant
  third with its share (a tie reported as tied), and
  the high x share minus the low x share in
  percentage points, so a side camped at one end
  reads as a large positive or negative gap and a
  split shape reads near zero even when its centroid
  sits in the middle. Shares are rounded to one
  decimal, so they can sum to 99.9 or 100.1 percent.
  For scale, the demo simulation has all 11 players
  per team in all 151 demo frames, so each team pools
  1661 player frames, and its mirrored shapes give
  team 0 a low x dominant share of 70.2 percent with
  a gap of minus 70.2 points and team 1 a high x
  dominant share of 71.0 percent with a gap of plus
  71.0 points, with no far end player frames for
  either team. That is a scale check on the maths,
  not a realistic territory example.
- Only visible tracked players count, so the shares
  describe the visible players, not whole team shape
  and not territory held. Camera framing decides who
  is visible: a crop that follows play at one end
  loads that end third and hides far end players who
  would pull the shares back toward even, and a tight
  crop can make a team look camped in one third when
  its players at the other end are simply off screen.
  Occupancy is also not a formation, not a defensive
  line, and not where a team attacks, because it pools
  every visible player, goalkeeper included, in every
  sampled frame regardless of who has the ball, so a
  goalkeeper standing deep adds end third player
  frames in every frame. Attacking direction is not
  known from a clip, so the end thirds are named low
  x and high x, never defensive or attacking third,
  and a mapped x just off the pitch still lands in
  the nearest end third instead of vanishing from the
  count. Frames are excluded per team when that team
  has fewer than five visible players, because third
  shares from two or three players are not a team
  pattern, and the other team still counts in that
  frame. Consecutive sampled frames are not
  independent observations, so fewer than 30 used
  frames is flagged small sample. Untimed frames,
  players with unusable positions, and players with
  unknown team are excluded and counted, never
  guessed.
- In the synthetic test, each team shows six visible
  players in every one of 30 frames at fixed x
  positions, so every count is exact by hand. Team 0
  x values 10, 20, 30, 40, 60, 80 give three low x,
  two middle, and one high x per frame, pooling to
  90, 60, and 30 player frames, shares of 50.0, 33.3,
  and 16.7 percent, dominant low x, and a high minus
  low gap of minus 33.3 points. Team 1 x values 25,
  45, 65, 75, 85, 95 give one low x, two middle, and
  three high x per frame, pooling to 30, 60, and 90
  player frames, shares of 16.7, 33.3, and 50.0
  percent, dominant high x, and a gap of plus 33.3
  points. Edge tests cover exactly five visible
  players per team counting, boundary x values of
  exactly 35 m and exactly 70 m landing in the higher
  third, mapped x values just off the pitch landing
  in the nearest end third, a tied dominant third,
  a team under five visible players excluded for that
  team only with no share invented, and exclusions
  counted by reason: two untimed frames, three bad
  player positions, and two unknown team players,
  with no occupancy number invented when no frame is
  usable.
- Team cards show pitch third occupancy with the
  visible players only warning and average visible
  count, and CSV export includes pitch third
  occupancy rows per team.
- Tested on synthetic data only so far. Real footage
  verification of player tracking is still in
  progress, and no real footage result is claimed
  for v37.
- Everything from v36 stays: ball side overload,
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
