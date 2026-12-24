Pitch Replay v30

What changed
- Team compactness over time. Team width and length
  already report the bounding box of the visible players,
  but a bounding box is set by the single widest or
  deepest player, so one winger hugging the touchline
  makes the whole team look stretched. This measures the
  shape with every visible player included. For each
  sampled frame and team, the compactness radius is the
  mean distance from each visible player to the team
  centroid, and nearest teammate spacing is the mean
  distance from each visible player to their closest
  teammate. A small radius with small spacing is a tight
  block, a large radius is a stretched shape. Per team it
  reports frames used, average visible players, median,
  mean, tightest and widest radius, median and mean
  nearest teammate spacing, the share of compact frames
  at a radius of 15 m or less, and the first third
  against final third median radius, so a shape that
  tightened or stretched as the clip went on shows up.
  The 15 m compact cut is a defined line for comparison,
  not a coaching standard. For scale, the full 11 player
  shape in the demo simulation sits at a median radius of
  19.1 m, so compact here means a genuinely tight block,
  not a normal team shape.
- Only visible tracked players count, and that is the big
  limit. A normal clip does not show all 22 players, the
  camera crop cuts players out, and a team with its far
  side players off screen will look more compact than it
  really is. Frames with fewer than five visible players
  for a team are excluded and counted, because a radius
  from two or three players is not a team shape, and the
  average visible player count sits beside every number
  so a radius built on five players is never read as one
  built on eleven. The goalkeeper is included when
  tracked, which stretches the radius of a team defending
  deep. Consecutive sampled frames are not independent
  observations, so fewer than 30 used frames is flagged
  small sample. Untimed frames, players with unusable
  positions, and players with unknown team are excluded
  and counted, never guessed into a shape.
- In the synthetic test, each team is five players, a
  centre player plus four players on the axes, so the
  radius and spacing are exact. Team 0 starts tight and
  stretches out, radius 8.0 m in the first third, 10.0 m
  in the middle, 12.0 m in the final third, for a median
  and mean radius of 10.0 m, median nearest teammate
  spacing of 12.5 m, 100.0 percent compact frames, and a
  final minus first change of plus 4.0 m over 30 frames.
  Team 1 holds one wide shape, median radius 16.0 m,
  median nearest teammate spacing 20.0 m, 0.0 percent
  compact frames, and no change over the same 30 frames.
  Edge tests cover exactly five visible players counting,
  exactly 15.0 m radius counting as compact, four visible
  players being excluded, and untimed, bad position, and
  unknown team inputs being counted, not guessed.
- Team cards show team compactness with the visible
  players only warning and average visible count, and
  CSV export includes team compactness rows per team.
- Tested on synthetic data only so far. Real footage
  verification of player tracking is still in progress,
  and no real footage result is claimed for v30.
- Everything from v29 stays: pass speed distribution,
  pass streaks, pass completion by clip phase, pass
  completion by starting channel, pass completion by
  starting third, pass completion by direction, pass
  completion by length, penalty box entries, pass tempo,
  pass network, pass direction split, pass length
  distribution, switch of play passes, progressive
  passes, pass thirds, possession sequences, pass metrics
  by team, library summary and trend, 2D replay,
  heatmaps, annotated video.
