Pitch Replay v31

What changed
- Team stretch over time. Team width and length on the
  card are plain averages of the visible player bounding
  box, so they hide whether a team held one shape or
  stretched out as the clip went on, and a few extreme
  frames can pull the average. This reports the
  distribution instead. For each sampled frame and team,
  length is max x minus min x and width is max y minus
  min y across visible tracked players, with bounding box
  area and length to width ratio beside them. Per team it
  reports frames used, average visible players, median,
  mean, shortest and longest length, median, mean,
  narrowest and widest width, median box area, median
  length to width ratio, the share of frames stretched
  to 40 m or more in length, in width, or in either, and
  the first third against final third median length and
  width. The 40 m cuts are defined lines for comparison,
  not coaching standards. A long narrow shape and a short
  wide shape can share a compactness radius, so this sits
  beside v30 rather than repeating it: compactness says
  how far players sit from the centroid, stretch says
  which way the shape extends. For scale, the full 11
  player shape in the demo simulation sits at a median
  length of 43.0 m and median width of 48.0 m for both
  teams, so both demo teams read stretched in every one
  of the 151 demo frames.
- Only visible tracked players count, and that is the big
  limit. The camera crop cuts players out, so a team with
  its far side or deepest players off screen measures
  shorter and narrower than it really is, and stretch
  from a cropped clip is a floor, not the true shape. A
  bounding box is also set by the single most extreme
  player each way, so one mis-tracked player, the
  goalkeeper standing deep, or the referee forced into a
  colour cluster can inflate a frame. Frames with fewer
  than five visible players for a team are excluded and
  counted, because a box around two or three players is
  not a team shape, and the average visible player count
  sits beside every number so a box built on five players
  is never read as one built on eleven. Consecutive
  sampled frames are not independent observations, so
  fewer than 30 used frames is flagged small sample.
  Untimed frames, players with unusable positions, and
  players with unknown team are excluded and counted,
  never guessed into a shape.
- In the synthetic test, each team is five players, four
  corners plus a centre player, so length, width, area,
  and ratio are exact. Team 0 stretches out, length 20.0
  m in the first third, 32.0 m in the middle, 44.0 m in
  the final third, width 16.0 then 24.0 then 32.0 m, for
  a median and mean length of 32.0 m, median width of
  24.0 m, median box area of 768.0 square metres, median
  length to width ratio of 1.3, 33.3 percent of frames
  stretched in length and in either direction, 0.0
  percent stretched in width, and final minus first
  changes of plus 24.0 m in length and plus 16.0 m in
  width over 30 frames. Team 1 holds one long wide shape,
  median length 50.0 m, median width 45.0 m, median box
  area 2250.0 square metres, ratio 1.1, 100.0 percent
  stretched, and no change over the same 30 frames. Edge
  tests cover exactly five visible players counting,
  exactly 40.0 m counting as stretched in both length
  and width, four visible players being excluded, a flat
  line of players giving zero width and an unknown ratio
  instead of a divide by zero, and untimed, bad position,
  and unknown team inputs being counted, not guessed.
- Team cards show team stretch with the visible players
  only warning, average visible count, and the crop floor
  warning, and CSV export includes team stretch rows per
  team.
- Tested on synthetic data only so far. Real footage
  verification of player tracking is still in progress,
  and no real footage result is claimed for v31.
- Everything from v30 stays: team compactness, pass speed
  distribution, pass streaks, pass completion by clip
  phase, pass completion by starting channel, pass
  completion by starting third, pass completion by
  direction, pass completion by length, penalty box
  entries, pass tempo, pass network, pass direction
  split, pass length distribution, switch of play passes,
  progressive passes, pass thirds, possession sequences,
  pass metrics by team, library summary and trend, 2D
  replay, heatmaps, annotated video.
