Pitch Replay v21

What changed
- Pass tempo. Completed passes are timed by their start times, and
  the result reports the gap between consecutive completed passes
  overall and per team: median gap, mean gap, longest gap, first
  and last pass time, and completed timed count.
- Median gap is the headline because one long stoppage wrecks a
  mean. In the synthetic test, a team passing every 2 seconds with
  one 30 second stoppage keeps a 2.0 second median gap while its
  mean gap is dragged to 9.0 seconds, and both numbers are shown
  so the skew is visible instead of hidden.
- Passes per minute comes two ways, because they answer different
  questions. Median tempo is 60 over the median gap, the rate
  during typical flowing play (30.0 per minute in that test).
  Clip passes per minute divides by the whole clip length,
  stoppages included (5.0 per minute in that test). A team with
  fewer than two timed completed passes reports no gap instead of
  a fake tempo.
- Only completed passes with a finite start time count.
  Interceptions, unknown outcomes, and untimed passes are skipped
  instead of guessed. Gaps run across turnovers and stoppages
  inside the clip, so this is clip tempo, not a claim about in
  possession speed.
- Team cards show the median tempo line when it exists, and CSV
  export includes pass tempo rows overall and per team.
- Tested on synthetic data only so far. Real footage verification
  of pass detection is still in progress, and no real footage
  result is claimed for v21.
- Everything from v20 stays: pass network, pass direction split,
  pass length distribution, switch of play passes, progressive
  passes, pass thirds, possession sequences, pass metrics by team,
  library summary and trend, 2D replay, heatmaps, annotated video.
