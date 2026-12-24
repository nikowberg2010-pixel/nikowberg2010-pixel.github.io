Pitch Replay v40

What changed
- Visible hull area. Team stretch (v31) reports the
  bounding box of the visible players, a rectangle
  that counts its empty corners as covered ground,
  compactness (v30) reports mean distance from the
  centroid, and visible centroid separation (v39)
  reports how far apart the two visible team centres
  are, but none of them says how much ground the
  outermost visible players actually enclose. For
  each sampled frame and team with at least five
  visible tracked players, the convex hull is the
  smallest convex polygon through the outermost
  visible players, and its area is measured with the
  shoelace formula. It reports frames used, average
  visible players, median, mean, smallest, and
  largest hull area, average hull vertices (players
  on the hull corners; interior players and players
  exactly on a hull edge are not vertices), and the
  share of used frames with hull area under 500
  square metres. The 500 square metre cut is a
  defined line for comparison, not a coaching
  standard, and the boundary is strict: exactly 500
  does not count as compact, only areas below 500
  do. All visible players on one line or at one
  point give an honest zero area with two or one
  hull vertices, never an invented shape. For scale,
  the demo simulation has all 11 players per team in
  all 151 demo frames, and its mirrored shapes give
  median hull areas of 1620.2 and 1619.2 square
  metres, means of 1619.6 and 1618.5, six hull
  vertices on average for both teams, and no compact
  frames. That is a scale check on the maths, not a
  realistic shape example.
- Only visible tracked players count, and that limit
  runs one way. Adding an off screen teammate can
  only grow the hull or leave it unchanged, never
  shrink it, so the visible hull area is a lower
  bound on the whole team hull area, and camera crop
  that hides wide or deep players truncates it. More
  visible players also mechanically tends to mean a
  larger hull, which is why average visible players
  sits beside every number, and hull areas from
  different visible counts are not directly
  comparable. Hull area is not shape quality,
  control, or territory: one deep goalkeeper and one
  high striker can inflate it while the middle is
  empty, a large hull can be stretched thin, and
  opponents inside the hull are not counted here.
  Frames are excluded per team when that team has
  fewer than five visible players, because a hull
  from two or three players is not a team surface;
  the other team still counts in that frame.
  Consecutive sampled frames are not independent
  observations, so fewer than 30 used frames is
  flagged small sample. Untimed frames, players with
  unusable positions, and players with unknown team
  are excluded and counted, never guessed.
- In the synthetic test, five visible players per
  team sit at four rectangle corners plus the centre
  in every one of 30 frames, so the hull is the
  rectangle and its area is width times height by
  hand, with four hull vertices because the centre
  is interior. Team 0 rectangles are 20 by 10, 30 by
  20, and 40 by 25 for ten frames each, areas 200,
  600, and 1000 square metres. The median is 600,
  the mean is 18000 / 30 = 600, the smallest is 200,
  the largest is 1000, and only the 200 frames are
  under 500, so the compact share is 10 of 30
  frames, 33.3 percent. Team 1 rectangles are 10 by
  10, 20 by 25, and 30 by 30, areas 100, 500, and
  900. The median and mean are both 500, the
  smallest is 100, the largest is 900, and exactly
  500 does not count as compact, so again only 10
  of 30 frames, 33.3 percent, are compact. Edge
  tests cover exactly five visible players counting,
  five players on one line giving zero area with two
  vertices, five players at one point giving zero
  area with one vertex, a player exactly on a hull
  edge and an interior player not counting as
  vertices, a team under five visible players
  excluded for that team only with no area invented,
  and exclusions counted by cause: two untimed
  frames, four bad player entries, and two unknown
  team players.
- Each team card shows its visible hull area line
  with the visible players only warning, average
  visible count, the lower bound warning, and the
  not shape quality, control, or territory warning.
  CSV export includes visible hull area rows with
  the area columns labelled as lower bound
  estimates.
- Tested on synthetic data only so far. Real footage
  verification of player tracking is still in
  progress, and no real footage result is claimed
  for v40.
- Everything from v39 stays: visible centroid
  separation, visible line gap, pitch third
  occupancy, ball side overload, pitch channel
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
