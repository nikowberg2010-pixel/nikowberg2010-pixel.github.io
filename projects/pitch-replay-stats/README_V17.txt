Pitch Replay v17

What changed
- Switch of play passes. A completed pass that moves the ball at
  least 20 metres across pitch y counts, with the count, the share
  of completed passes, and the average lateral shift of the switch
  passes, overall and per team.
- Direction is reported only as toward low y or toward high y.
  Which touchline is left or right depends on clip orientation and
  which way a team attacks, so the result never labels a switch as
  left or right when that is not known.
- Only completed passes count. Interceptions and unknown outcomes
  do not inflate the numbers, however far sideways they travel.
- CSV export includes switch of play rows per team.
- Tested on synthetic data only so far. Real footage verification
  of pass detection is still in progress, and no real footage
  result is claimed for v17.
- Everything from v16 stays: progressive passes, pass thirds,
  possession sequences, pass metrics by team, library summary and
  trend, 2D replay, heatmaps, annotated video.
