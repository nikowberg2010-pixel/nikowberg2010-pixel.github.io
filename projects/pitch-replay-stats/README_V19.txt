Pitch Replay v19

What changed
- Pass direction split. Every completed pass is classed by its net
  ball movement from release to reception: toward high x or toward
  low x when the movement along the pitch is at least the movement
  across it, and sideways when the movement across the pitch is
  larger, with counts and shares overall and per team.
- Progressive passes and switches only count the long ones. The
  direction split covers every completed pass, so it shows whether
  a team mostly plays along the pitch, keeps recycling the ball
  sideways, or mixes the two, even on short passes.
- Toward high x is not called forward. Forward depends on which
  goal a team attacks, and attacking direction is not known from a
  clip by default, so forward and backward stay unknown instead of
  being guessed. When attacking direction is supplied, forward and
  backward counts and shares are reported per team and overall.
- Only completed passes count. Interceptions and unknown outcomes
  do not shape a team's direction split, and a pass with no net
  movement is counted separately instead of being forced into a
  direction.
- CSV export includes pass direction split rows per team.
- Tested on synthetic data only so far. Real footage verification
  of pass detection is still in progress, and no real footage
  result is claimed for v19.
- Everything from v18 stays: pass length distribution, switch of
  play passes, progressive passes, pass thirds, possession
  sequences, pass metrics by team, library summary and trend, 2D
  replay, heatmaps, annotated video.
