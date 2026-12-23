Pitch Replay v22

What changed
- Penalty box entries by pass. Pass thirds say where play happens,
  box entries say whether a team actually gets the ball into the
  area chances come from. An entry is a completed pass that starts
  outside a penalty box and is received inside that same box. The
  box is 16.5 m deep and 40.32 m wide on the 105 by 68 m pitch,
  so x 0 to 16.5 or 88.5 to 105, with y from 13.84 to 54.16.
- A pass that starts and ends inside the box is reported as ended
  in box, not as a new entry, so recycling the ball inside the
  area does not inflate the count. In the synthetic test, 7
  completed passes with positions produce 3 entries (42.9 percent
  of completed passes, 2 into the high x box and 1 into the low x
  box) while 5 passes end in a box, because two of them started
  there already.
- Only completed passes count. An intercepted cross into the box
  is not an entry, a pass received wide of the box at the same x
  is not an entry, and a dribble into the box is not counted at
  all because this only sees passes.
- Attacking direction is not known from a clip by default, so
  entries are reported by pitch end, low x box and high x box,
  never as attacking entries. When attacking direction is
  supplied, attacking box entries are filled in per team and
  overall. Without it they stay unknown instead of being guessed.
- Ball positions are estimates, so a reception right on the box
  line can be classed either way. Team cards show the box entry
  line when a team has completed passes with positions, and CSV
  export includes penalty box entry rows overall and per team.
- Tested on synthetic data only so far. Real footage verification
  of pass detection is still in progress, and no real footage
  result is claimed for v22.
- Everything from v21 stays: pass tempo, pass network, pass
  direction split, pass length distribution, switch of play
  passes, progressive passes, pass thirds, possession sequences,
  pass metrics by team, library summary and trend, 2D replay,
  heatmaps, annotated video.
