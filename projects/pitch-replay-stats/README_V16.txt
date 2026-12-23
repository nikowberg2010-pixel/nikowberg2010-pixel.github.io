Pitch Replay v16

What changed
- Progressive passes. A completed pass that moves the ball at least
  15 metres along pitch x counts, with the count, the share of
  completed passes, and the average x gain, overall and per team.
- If attacking direction is supplied per team, only gains toward
  that team attacking end count. Direction is not known from a clip
  by default, so the default gain is absolute pitch x movement and
  a long backward pass counts too. The result note says which mode
  was used, so the number is not dressed up as attacking
  progression when direction was not known.
- Only completed passes count. Interceptions and unknown outcomes
  do not inflate the numbers.
- CSV export includes progressive pass rows per team.
- Tested on synthetic data only so far. Real footage verification
  of pass detection is still in progress, and no real footage
  result is claimed for v16.
- Everything from v15 stays: pass thirds, possession sequences,
  pass metrics by team, library summary and trend, 2D replay,
  heatmaps, annotated video.
