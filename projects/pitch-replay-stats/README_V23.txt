Pitch Replay v23

What changed
- Pass completion by length. The v18 length distribution says
  what lengths a team completes, this says what lengths it can
  actually pull off. Attempted passes, completed plus
  intercepted, are bucketed short under 10 m, medium 10 to
  under 20 m, long 20 to under 35 m, and very long 35 m or
  more, the same buckets as v18 so the two read together.
- The headline is the drop off from short completion to long
  plus completion, long and very long together. In the
  synthetic test, 20 known outcome passes complete at 70.0
  percent overall, but short passes complete at 87.5 percent
  while long plus passes complete at only 57.1 percent, a
  30.4 point drop off the overall number hides. Team 0 in that
  test completes 83.3 percent of short passes and 50.0 percent
  of long plus passes.
- Unknown outcome transfers are excluded and counted
  separately, never guessed into either column. Passes without
  usable ball positions are skipped. Length is start to end
  ball distance, an estimate, so a pass near a bucket edge can
  land either side.
- Buckets with fewer than five attempts are flagged small
  sample, because one interception in three attempts is not a
  reliable rate. Team cards show short versus long plus
  completion when both exist, and CSV export includes pass
  completion by length rows overall and per team.
- Tested on synthetic data only so far. Real footage
  verification of pass detection is still in progress, and no
  real footage result is claimed for v23.
- Everything from v22 stays: penalty box entries, pass tempo,
  pass network, pass direction split, pass length
  distribution, switch of play passes, progressive passes,
  pass thirds, possession sequences, pass metrics by team,
  library summary and trend, 2D replay, heatmaps, annotated
  video.
