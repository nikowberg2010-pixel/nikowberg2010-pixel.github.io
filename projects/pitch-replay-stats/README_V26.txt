Pitch Replay v26

What changed
- Pass completion by starting channel. Completion by
  starting third (v25) splits the pitch along its length,
  this splits it across its width. Attempted passes,
  completed plus intercepted, are bucketed by the lateral
  channel the pass starts in, three bands across the 68 m
  pitch width: low y wide channel under 22.7 m, central
  channel 22.7 to under 45.3 m, high y wide channel 45.3 m
  or more. Each channel reports attempted, completed,
  intercepted, share of attempted passes, and completion
  rate, overall and per team, with the central minus
  combined wide completion gap as the headline, because
  central passes play through traffic where an interception
  hurts most and wide passes have the touchline and room.
- Clip orientation is not known, so the wide channels are
  named low y and high y, never left or right flank, and
  neither is dressed up as a named wing.
- In the synthetic test, 44 known outcome passes complete at
  72.7 percent overall, but passes starting central complete
  at only 66.7 percent against 76.9 percent starting wide,
  a minus 10.2 point gap. Team 0 completes only 50.0
  percent starting central against 77.8 percent wide, a
  minus 27.8 point gap its overall 69.2 percent hides,
  while team 1 runs the other way, 80.0 percent central
  and 75.0 percent wide.
- Unknown outcome transfers are excluded and counted
  separately, never guessed into either column. Passes
  without usable ball positions are skipped. Start position
  is an estimate, so a pass starting near the 22.7 m or
  45.3 m line can land either side.
- Channels with fewer than five attempts are flagged small
  sample, because a 50 percent record on two attempts is not
  a reliable rate. Team cards show completion by starting
  channel, and CSV export includes pass completion by
  channel rows overall and per team.
- Tested on synthetic data only so far. Real footage
  verification of pass detection is still in progress, and no
  real footage result is claimed for v26.
- Everything from v25 stays: pass completion by starting
  third, pass completion by direction, pass completion by
  length, penalty box entries, pass tempo, pass network,
  pass direction split, pass length distribution, switch of
  play passes, progressive passes, pass thirds, possession
  sequences, pass metrics by team, library summary and
  trend, 2D replay, heatmaps, annotated video.
