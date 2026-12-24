Pitch Replay v36

What changed
- Ball side overload. Channel occupancy (v35) says
  where visible players were across the pitch width,
  and teammate support (v34) says how close visible
  teammates were to each other. Neither says which
  team had more bodies around the ball. For each
  sampled frame with a usable ball position, this
  counts the visible tracked players of each team
  within 15 m of the ball, with a player exactly 15 m
  away counting as within. Per team it reports frames
  used, average visible players, the median and mean
  per frame near count, the share of used frames
  where that team had strictly more players within
  15 m than the opponent (the overload share), and
  the tied share, which is the same for both teams.
  The two overload shares plus the tied share sum to
  100 percent apart from rounding to one decimal. The
  15 m radius is a descriptive cutoff chosen for
  readability, not a validated overload threshold,
  and a bigger radius would pull in players who are
  near the ball only on a map. For scale, the demo
  simulation has a ball and all 11 players per team
  in all 151 demo frames, so every frame is used, and
  its spread out shapes give a median near count of
  one player per team, means of 1.3 and 1.6, overload
  shares of 35.1 and 43.7 percent, and a tied share
  of 21.2 percent. That is a scale check on the
  maths, not a realistic overload example.
- A frame counts only when the ball position is
  usable and both teams have at least five visible
  players, because the overload comparison is only
  fair when both sides are actually visible: a frame
  where one team is mostly off screen would hand the
  overload to the other team by framing alone. That
  is stricter than the per team exclusion in v34 and
  v35, where one team could still count on its own.
  Frames with no ball, frames with an unusable ball
  position, untimed frames, and frames where either
  team has too few visible players are excluded and
  counted separately by reason, and players with
  unusable positions or unknown team are excluded and
  counted, never guessed. The shares use used frames
  as the denominator, so they describe ball known
  frames where both teams were visible enough to
  compare, not every sampled frame.
- Only visible tracked players count, and camera
  framing loads the ball side: the crop follows the
  ball, so players near the ball are the ones most
  likely to be on screen, while far side players who
  would even the count up are the ones most likely
  to be hidden. That inflates both counts and can
  tilt the comparison toward whichever team the crop
  happens to show more of. Counts near the ball also
  do not prove possession or control: a team can
  crowd the ball while chasing it, a loose ball can
  sit between two groups that neither controls, and
  the team with fewer players nearby can be the one
  holding the ball with space around it. This is
  bodies near the ball, goalkeeper and referee
  included if tracked, not pressure quality, not a
  passing option count, and not who should win the
  next duel. Consecutive sampled frames are not
  independent observations, so fewer than 30 used
  frames is flagged small sample.
- In the synthetic test, the ball sits fixed at
  (50, 34), near spots are all within 4 m of it, far
  spots are all over 15 m away, and each team shows
  six visible players in every one of 30 frames, so
  every count is exact by hand. Twelve frames have
  team 0 with five near against team 1 with two, 8
  frames have two against three, and 10 frames are
  tied at four against four. Team 0 near counts of
  five, two, and four give a median of 4.0 and a mean
  of 3.9, with the overload in 12 frames, 40.0
  percent. Team 1 near counts of two, three, and
  four give a median of 3.0 and a mean of 2.9, with
  the overload in 8 frames, 26.7 percent. The tied
  share is 10 of 30 frames, 33.3 percent, and the
  three shares sum to 100.0 percent. Edge tests
  cover exactly five visible players per team
  counting, a player exactly 15 m from the ball
  counting as within while 15.1 m does not, a tied
  frame giving neither team the overload, and
  exclusions counted by reason: two untimed frames,
  two frames with no ball, four frames with a bad
  ball position, two frames with too few visible
  players on one team, three bad player positions,
  and two unknown team players, with no overload
  number invented when no frame is usable.
- Tested on synthetic data only so far. Real footage
  verification of player tracking is still in
  progress, and no real footage result is claimed
  for v36.
- Everything from v35 stays: pitch channel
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
