Pitch Replay v43

What changed
- Visible ball proximity. Nearest opponent distance
  already exists as opponent pressure (v33), pooled
  over player frames, so v43 answers a different
  question: in each sampled frame, how far is each
  team closest visible tracked player from the ball,
  and which team has the single closest visible
  player. Ball side overload (v36) counts bodies
  within 15 m of the ball but never says how close
  the closest body is, and the possession estimate
  only records a team when its nearest player is
  within 4 m. For each sampled frame with a usable
  ball position where both teams have at least five
  visible tracked players, the nearest distance per
  team is the smallest Euclidean distance from the
  ball to a visible player of that team. It reports
  frames used, average visible players, median, mean,
  smallest, and largest nearest distance, the share
  of used frames where the nearest visible player is
  2 metres or less from the ball, the share of used
  frames where that team has the strictly closest
  visible player, the tied share, and the median and
  mean margin, defined as opponent nearest distance
  minus own nearest distance, so a positive margin
  means this team closest visible player was nearer
  the ball. The 2 metre cut is a defined line for
  comparison, not a coaching standard, and the
  boundary is inclusive: exactly 2 counts as close,
  only values above 2 do not. A tie needs the two
  nearest distances to be exactly equal, so near ties
  still count for the nearer team. For scale, the
  demo simulation has all 11 players per team and a
  usable ball in all 151 demo frames, with the ball
  swinging around the centre while both shapes sit in
  their own halves, giving a median nearest distance
  of 11.4 metres for team 0 and 9.5 metres for team
  1, no close frames, and closest shares of 42.4 and
  57.6 percent with no ties. That is a scale check on
  the maths, not a realistic contest example.
- A frame counts only when the ball position is
  usable and both teams have at least five visible
  players, the same stricter rule as v36, because the
  closest team comparison is only fair when both
  sides are actually visible: a frame where one team
  is mostly off screen would hand closest to the
  other team by framing alone. Frames with no ball,
  frames with an unusable ball position, untimed
  frames, and frames where either team has too few
  visible players are excluded and counted separately,
  and players with unusable positions or unknown team
  are excluded and counted, never guessed. Shares use
  used frames as the denominator, so they describe
  ball known frames where both teams were visible
  enough to compare, not every sampled frame.
- Only visible tracked players count. An off screen
  teammate nearer the ball would lower that team
  nearest distance, so each visible nearest distance
  is an upper bound on the whole team value, and an
  off screen player on either side can flip which
  team looks closest. Camera framing follows the
  ball, so the players nearest the ball are the ones
  most likely to be on screen, which softens that
  limit but does not remove it, and a wrong ball
  detection moves both distances at once. Nearest to
  the ball is not possession, control, or who wins
  the next duel: the closest visible player can be
  chasing a loose ball or closing down an opponent
  who already holds it, and goalkeeper and referee
  count here if tracked into a colour cluster.
  Consecutive sampled frames are not independent
  observations, so fewer than 30 used frames is
  flagged small sample.
- In the synthetic test, the ball sits at (50, 34) in
  all 30 frames and each team has five visible
  players, one nearest player on the line y = 34 at a
  set distance from the ball and four far players
  over 40 m away, so the nearest distance is the set
  distance by hand. Frames 1 to 10: team 0 nearest
  1 m, team 1 nearest 3 m, team 0 closest with margin
  +2. Frames 11 to 20: both nearest exactly 2 m, a
  tie with margin 0, and exactly 2 counts as close
  for both. Frames 21 to 30: team 0 nearest 6 m,
  team 1 nearest 5 m, team 1 closest and team 0
  margin -1. Team 0 nearest values 1, 2, and 6 ten
  times each give median 2, mean 90 / 30 = 3,
  smallest 1, largest 6, and close in 20 of 30
  frames, 66.7 percent. Team 1 nearest values 3, 2,
  and 5 ten times each give median 3, mean
  100 / 30 = 3.3 rounded, smallest 2, largest 5, and
  close in 10 of 30 frames, 33.3 percent. Each team
  is strictly closest in 10 frames, 33.3 percent, and
  10 frames, 33.3 percent, are tied. Team 0 margins
  +2, 0, and -1 ten times each give median 0 and
  mean 10 / 30 = 0.3 rounded, team 1 the negatives.
  Edge tests cover a nearest player on the ball at
  0 m against exactly 2 m, a frame with one team
  under five visible players excluded for both teams
  with no number invented, exclusions counted by
  cause (two untimed frames, one no ball frame, two
  bad ball frames, four bad player entries, and two
  unknown team players), and no frames inventing no
  proximity number.
- Each team card shows its visible ball proximity
  line with the visible players only warning, average
  visible count, the upper bound and closest can
  flip warning, and the not possession or control
  warning. CSV export includes visible ball
  proximity rows with the nearest distance columns
  labelled as estimate upper bounds.
- Tested on synthetic data only so far: 65 synthetic
  tests pass, up from 63 at v42. Real footage
  verification of player tracking is still in
  progress, and no real footage result is claimed
  for v43.
- Everything from v42 stays: visible pairwise
  spacing, visible core spread, visible hull area,
  visible centroid separation, visible line gap,
  pitch third occupancy, ball side overload, pitch
  channel occupancy, teammate support, opponent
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
