Pitch Replay v24

What changed
- Pass completion by direction. The v19 direction split says
  which way completed passes travel, this says which directions
  a team can actually pull off. Attempted passes, completed
  plus intercepted, are classed by the same dominant net
  movement rule as v19: toward high x or toward low x when x
  movement is at least y movement, lateral when y movement is
  larger. Each direction reports attempted, completed,
  intercepted, share of attempted passes, and completion rate,
  overall and per team.
- Forward and backward need attacking direction, which a clip
  does not know by default, so they follow the v19 rule. When
  attacking signs are supplied, forward, lateral and backward
  shares and completion rates are filled in per team and
  overall. Without signs, forward and backward stay unknown
  instead of guessed, and toward high x, toward low x and
  lateral carry the numbers on the team cards.
- In the synthetic test with team 0 attacking toward high x
  and team 1 toward low x, 24 known outcome passes complete
  at 75.0 percent overall, but forward passes are half of all
  attempts and complete at only 66.7 percent, lateral passes
  complete at 71.4 percent, and backward passes complete at
  100.0 percent on five attempts, a minus 33.3 point forward
  gap the overall number hides. Team 1 completes only 50.0
  percent of its forward passes in that test.
- Unknown outcome transfers are excluded and counted
  separately, never guessed into either column. A pass with
  no net movement is counted separately and kept out of the
  direction buckets. Passes without usable ball positions are
  skipped. Direction is start to end ball movement, an
  estimate, so a pass near the diagonal can land either side
  of the lateral line.
- Directions with fewer than five attempts are flagged small
  sample, because a perfect record on three backward passes
  is not a reliable rate. Team cards show completion toward
  high x, lateral and toward low x, and CSV export includes
  pass completion by direction rows overall and per team.
- Tested on synthetic data only so far. Real footage
  verification of pass detection is still in progress, and no
  real footage result is claimed for v24.
- Everything from v23 stays: pass completion by length,
  penalty box entries, pass tempo, pass network, pass
  direction split, pass length distribution, switch of play
  passes, progressive passes, pass thirds, possession
  sequences, pass metrics by team, library summary and trend,
  2D replay, heatmaps, annotated video.
