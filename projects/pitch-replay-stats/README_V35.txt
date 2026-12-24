Pitch Replay v35

What changed
- Pitch channel occupancy. Pass completion by channel
  (v26) says where passes start. It does not say where
  the visible players actually were. This splits the
  68 m pitch width into three equal channels of about
  22.7 m: low y under 22.7 m, central from 22.7 m to
  under 45.3 m, and high y at 45.3 m or more, using
  exact thirds of the pitch width for the boundaries.
  For each sampled frame and team, every visible
  tracked player counts once in the channel their
  mapped y position falls in, and those player frames
  are pooled per team. Per team it reports frames used,
  average visible players, player frames, the player
  frame count and share in each channel, and the
  dominant channel with its share. A tie for the
  largest share is reported as tied, never broken by
  channel order. Shares are rounded to one decimal, so
  they can sum to 99.9 or 100.1 percent. Clip
  orientation is not known, so the wide channels are
  named low y and high y, never left or right flank,
  the same naming as v26. A mapped y just off the pitch
  still lands in the nearest wide channel instead of
  vanishing from the count, also as in v26. For scale,
  the demo simulation keeps both full 11 player shapes
  symmetric across the width, so central is the
  dominant channel at 45.5 percent for both teams over
  all 151 demo frames, with 27.3 percent low y and
  27.3 percent high y for team 0 (100.1 percent in
  total after rounding) and 27.3 percent low y and
  27.2 percent high y for team 1. That is a scale check
  on the maths, not a realistic occupancy example.
- Only visible tracked players count, so the shares
  describe the visible players, not whole team shape.
  Camera framing decides who is visible: a crop that
  follows the ball on one side will load that side
  channel and hide far side players who would pull the
  shares back toward even, and a tight crop can make a
  team look central when its wide players are simply
  off screen. Occupancy is also not width held with
  intent, not a formation, and not where a team
  attacks, because it pools every visible player,
  goalkeeper included, in every sampled frame
  regardless of who has the ball. Frames are excluded
  per team when that team has fewer than five visible
  players, and counted, because channel shares from
  two or three players are not a team pattern; the
  other team still counts in that frame. Consecutive
  sampled frames are not independent observations, so
  fewer than 30 used frames is flagged small sample.
  Untimed frames, players with unusable positions, and
  players with unknown team are excluded and counted,
  never guessed into a channel.
- In the synthetic test, six visible players per team
  hold fixed y positions for 30 frames, so every count
  is exact by hand. Team 0 at y 5, 10, 15, 30, 50, 60
  gives three low y, one central, and two high y per
  frame, pooling 180 player frames into 90 low y (50.0
  percent), 30 central (16.7 percent), and 60 high y
  (33.3 percent), dominant channel low y at 50.0
  percent. Team 1 at y 10, 25, 34, 40, 55, 62 gives
  one low y, three central, and two high y per frame,
  pooling 180 player frames into 30 low y (16.7
  percent), 90 central (50.0 percent), and 60 high y
  (33.3 percent), dominant channel central at 50.0
  percent. Edge tests cover exactly five visible
  players per team counting, boundary y values landing
  in the higher channel (exactly one third of 68 m is
  central, exactly two thirds is high y), a mapped y
  just off the pitch landing in the nearest wide
  channel, a 20.0, 40.0, 40.0 percent split reporting
  the dominant channel as tied, a frame with four
  visible players excluding only that team while the
  other team still counts at 100.0 percent central,
  and untimed, bad position, and unknown team inputs
  being counted, not guessed.
- Team cards show channel occupancy with the visible
  players only warning, average visible count, the
  shares describe visible players not whole team shape
  note, the camera framing bias note, and the low y
  and high y are pitch sides not left or right flank
  note, and CSV export includes pitch channel
  occupancy rows per team.
- Tested on synthetic data only so far. Real footage
  verification of player tracking is still in progress,
  and no real footage result is claimed for v35.
- Everything from v34 stays: teammate support,
  opponent pressure, team centroid, team stretch, team
  compactness, pass speed distribution, pass streaks,
  pass completion by clip phase, pass completion by
  starting channel, pass completion by starting third,
  pass completion by direction, pass completion by
  length, penalty box entries, pass tempo, pass
  network, pass direction split, pass length
  distribution, switch of play passes, progressive
  passes, pass thirds, possession sequences, pass
  metrics by team, library summary and trend, 2D
  replay, heatmaps, annotated video.
