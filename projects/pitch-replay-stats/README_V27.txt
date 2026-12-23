Pitch Replay v27

What changed
- Pass completion by clip phase. Completion by length (v23),
  direction (v24), starting third (v25) and starting channel
  (v26) split passes by where and how they were played. This
  splits them by when: attempted passes, completed plus
  intercepted, are bucketed into the first, middle and final
  third of the clip by pass start time. Each phase reports
  attempted, completed, intercepted, share of attempted
  passes, and completion rate, overall and per team on the
  same boundaries, with the final minus first completion gap
  as the headline, because a team can look steady overall
  while its passing falls apart late in the clip.
- Clip phase is clip time only. A clip can start mid match,
  so no phase is labelled a half, a minute mark, or fatigue,
  and nothing here claims why a trend happened. When the clip
  duration is known the thirds are thirds of the clip,
  otherwise thirds of the span from the first to the last
  timed attempted pass, and the boundaries and basis used are
  reported either way.
- In the synthetic test, a 90 second clip with 60 known
  outcome passes completes at 66.7 percent overall and only
  dips from 70.0 percent in the first third to 60.0 in the
  final third, a minus 10.0 point gap. That calm overall line
  hides both teams: team 0 fades from 90.0 to 70.0 to 40.0
  percent, a minus 50.0 point gap, while team 1 improves
  from 50.0 to 70.0 to 80.0, plus 30.0 points, and both
  finish at exactly 66.7 percent overall.
- Unknown outcome transfers and passes without a usable start
  time are excluded and counted separately, never guessed
  into either column. Start time comes from detection, so a
  pass near a phase boundary can land either side.
- Phases with fewer than five attempts are flagged small
  sample, because a 50 percent record on two attempts is not
  a reliable rate. Team cards show completion by clip phase,
  and CSV export includes pass completion by phase rows
  overall and per team.
- Tested on synthetic data only so far. Real footage
  verification of pass detection is still in progress, and no
  real footage result is claimed for v27.
- Everything from v26 stays: pass completion by starting
  channel, pass completion by starting third, pass completion
  by direction, pass completion by length, penalty box
  entries, pass tempo, pass network, pass direction split,
  pass length distribution, switch of play passes,
  progressive passes, pass thirds, possession sequences, pass
  metrics by team, library summary and trend, 2D replay,
  heatmaps, annotated video.
