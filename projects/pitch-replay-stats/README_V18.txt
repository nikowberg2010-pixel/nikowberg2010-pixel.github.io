Pitch Replay v18

What changed
- Pass length distribution. Completed passes are bucketed by
  straight line length from release to reception: short under
  10 metres, medium 10 to under 20 metres, long 20 to under
  35 metres, and very long 35 metres or more, with the count,
  the share of completed passes, per team counts, and the
  longest completed pass.
- Average pass length hides the shape of a team's passing. A side
  playing short combinations and a side mixing short passes with
  long diagonals can share the same average, and the buckets show
  the difference.
- Only completed passes count. Interceptions and unknown outcomes
  do not inflate the long passing numbers, however far they travel.
- Length is the straight line between the first and last ball
  positions, the same length pass metrics already reports, not the
  distance the ball actually rolled or flew.
- CSV export includes pass length distribution rows per bucket.
- Tested on synthetic data only so far. Real footage verification
  of pass detection is still in progress, and no real footage
  result is claimed for v18.
- Everything from v17 stays: switch of play passes, progressive
  passes, pass thirds, possession sequences, pass metrics by team,
  library summary and trend, 2D replay, heatmaps, annotated video.
