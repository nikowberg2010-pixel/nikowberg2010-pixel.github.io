Pitch Replay v25

What changed
- Pass completion by starting third. Pass thirds (v15) say
  where completed passes start, this says where a team can
  actually complete them. Attempted passes, completed plus
  intercepted, are bucketed by the third the pass starts in,
  the same three 35 m pitch x bands as v15: low x third under
  35 m, middle third 35 to under 70 m, high x third 70 m or
  more. Each third reports attempted, completed, intercepted,
  share of attempted passes, and completion rate, overall and
  per team, with the high x minus low x completion gap as the
  headline.
- Attacking direction is not known from a clip, so the bands
  are named low x, middle and high x, never defensive or
  final third, and no band is dressed up as the attacking
  end.
- In the synthetic test, 38 known outcome passes complete at
  71.1 percent overall, but passes starting in the high x
  third complete at only 61.5 percent against 75.0 percent
  starting low, a minus 13.5 point gap. Team 0 completes
  80.0 percent starting low and only 40.0 percent starting
  high, a minus 40.0 point gap its overall 69.6 percent
  hides, while team 1 runs the other way, 50.0 percent low
  and 75.0 percent high.
- Unknown outcome transfers are excluded and counted
  separately, never guessed into either column. Passes
  without usable ball positions are skipped. Start position
  is an estimate, so a pass starting near the 35 m or 70 m
  line can land either side.
- Thirds with fewer than five attempts are flagged small
  sample, because a 50 percent record on two attempts is not
  a reliable rate. Team cards show completion by starting
  third, and CSV export includes pass completion by third
  rows overall and per team.
- Tested on synthetic data only so far. Real footage
  verification of pass detection is still in progress, and no
  real footage result is claimed for v25.
- Everything from v24 stays: pass completion by direction,
  pass completion by length, penalty box entries, pass tempo,
  pass network, pass direction split, pass length
  distribution, switch of play passes, progressive passes,
  pass thirds, possession sequences, pass metrics by team,
  library summary and trend, 2D replay, heatmaps, annotated
  video.
