Pitch Replay v42

What changed
- Visible pairwise spacing. Teammate support (v34)
  reports each visible player distance to the single
  nearest visible teammate, compactness (v30) reports
  mean distance from the centroid, and visible core
  spread (v41) reports the middle half spread on each
  axis, but none of them says how far apart the
  visible teammates are from each other across every
  pair. For each sampled frame and team with at least
  five visible tracked players, the Euclidean distance
  is measured for every unordered pair of visible
  teammates, 10 pairs for five players and 55 pairs
  for eleven, and the frame mean and frame median of
  those pair distances are taken. It reports frames
  used, average visible players, average pairs per
  frame, median, mean, smallest, and largest frame
  mean pair distance, median and mean frame median
  pair distance, and the share of used frames with
  frame mean pair distance of 20 metres or more. The
  20 metre cut is a defined line for comparison, not
  a coaching standard, and the boundary is inclusive:
  exactly 20 counts as wide, only values below 20 do
  not. The frame median sits beside the frame mean
  because a few very long pairs, for example a deep
  goalkeeper to a high striker, pull the mean up
  while most pairs stay close. For scale, the demo
  simulation has all 11 players per team in all 151
  demo frames, 55 pairs per team per frame, and its
  mirrored shapes give a median frame mean pair
  distance of 28.5 metres and a median frame median
  pair distance of 27.3 metres for both teams, wide
  in every frame. That is a scale check on the maths,
  not a realistic shape example.
- Only visible tracked players count, and that limit
  is not one way. An off screen teammate near the
  middle would add short pairs and lower the mean,
  while an off screen teammate far away would add
  long pairs and raise it, so the visible mean pair
  distance is not a lower or upper bound on the whole
  team value, and camera crop that hides the far side
  of the team shifts it toward the visible play. More
  visible players also changes which pairs exist,
  which is why average visible players and average
  pairs per frame sit beside every number, and values
  from different visible counts are not directly
  comparable. Mean pair distance is not shape quality,
  control, or territory: two tight clusters far apart
  can give the same mean as one even spread, and
  opponents between teammates are not counted here.
  Frames are excluded per team when that team has
  fewer than five visible players, because pairs from
  two or three players are not a team spacing; the
  other team still counts in that frame. Consecutive
  sampled frames are not independent observations, so
  fewer than 30 used frames is flagged small sample.
  Untimed frames, players with unusable positions,
  and players with unknown team are excluded and
  counted, never guessed.
- In the synthetic test, five visible players per
  team sit on the line y = 34 in every one of 30
  frames, so each pair distance is the absolute x
  difference and there are 10 pairs per team per
  frame. For five equally spaced players with spacing
  s the pair distances are s four times, 2s three
  times, 3s twice, and 4s once, summing to 20s, so
  the frame mean and frame median pair distances are
  both 2s by hand. Team 0 spacing is 10, 5, and 15
  metres for ten frames each, so frame mean pair
  distances are 20, 10, and 30 metres. The median is
  20, the mean is 600 / 30 = 20, the smallest is 10,
  the largest is 30, and exactly 20 counts as wide,
  so 20 of 30 frames, 66.7 percent, are wide. Team 1
  spacing is 5 for 15 frames, 10 for 10 frames, and
  15 for 5 frames, so frame mean pair distances are
  10, 20, and 30 with those counts. The median is
  (10 + 20) / 2 = 15, the mean is 500 / 30 = 16.7
  rounded, and 15 of 30 frames, 50.0 percent, are
  wide. Edge tests cover six visible players on a
  line at 10 metre steps (15 pairs summing to 350,
  frame mean 350 / 15 = 23.3 rounded, frame median
  20), five players at one point giving zero pair
  distance, a team under five visible players
  excluded for that team only with no spacing
  invented, and exclusions counted by cause: two
  untimed frames, four bad player entries, and two
  unknown team players.
- Each team card shows its visible pairwise spacing
  line with the visible players only warning, average
  visible count and pairs per frame, the not a bound
  warning, and the not shape quality, control, or
  territory warning. CSV export includes visible
  pairwise spacing rows with the distance columns
  labelled as estimates.
- Tested on synthetic data only so far: 63 synthetic
  tests pass, up from 61 at v41. Real footage
  verification of player tracking is still in
  progress, and no real footage result is claimed
  for v42.
- Everything from v41 stays: visible core spread,
  visible hull area, visible centroid separation,
  visible line gap, pitch third occupancy, ball side
  overload, pitch channel occupancy, teammate
  support, opponent pressure, team centroid, team
  stretch, team compactness, pass speed distribution,
  pass streaks, pass completion by clip phase, pass
  completion by starting channel, pass completion by
  starting third, pass completion by direction, pass
  completion by length, penalty box entries, pass
  tempo, pass network, pass direction split, pass
  length distribution, switch of play passes,
  progressive passes, pass thirds, possession
  sequences, pass metrics by team, library summary
  and trend, 2D replay, heatmaps, annotated video.
