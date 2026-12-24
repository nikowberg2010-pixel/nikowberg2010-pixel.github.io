Pitch Replay v29

What changed
- Pass speed distribution. Pass length (v18) says how far
  completed passes go and pass tempo (v21) says how often
  they start, but neither says how quickly the ball itself
  moves. A side can play the same lengths as another while
  rolling the ball slowly or zipping it, and the receiver
  gets a very different amount of time either way.
  Completed passes are bucketed by estimated average ball
  speed, slow under 5 m/s, medium 5 to under 10 m/s, fast
  10 to under 15 m/s, and very fast 15 m/s or more, with
  count, share, median, mean and fastest speed, and the
  fast plus share at 10 m/s or more, overall and per team.
- Speed is the straight line length from release to
  reception, the same length pass_metrics reports, divided
  by the detected release to reception time. It is an
  average over the pass, not peak ball speed, and not the
  distance the ball actually rolled or flew. Release and
  reception times come from sampled detection, so a short
  pass timed a fraction of a second off can land a bucket
  away, and the fastest single pass is the least reliable
  number here. Only completed passes count, so an
  intercepted ball travelling quickly does not inflate a
  team speed line.
- In the synthetic test, 20 completed passes bucket 6, 6,
  5, 3 across slow, medium, fast and very fast, with
  median 8.0 m/s, mean 9.2 m/s and 40.0 percent fast plus.
  Team 0 zips it, median 11.0 m/s, mean 11.7 m/s, fastest
  25.0 m/s and 60.0 percent fast plus over 10 completed
  passes. Team 1 rolls it, median 6.0 m/s, mean 6.7 m/s,
  fastest 13.0 m/s and 20.0 percent fast plus over the
  same 10 completed passes. Same pass count, very
  different ball speed.
- Unknown outcome and intercepted passes are excluded and
  counted separately, and completed passes without usable
  ball positions, a positive duration, or any ball
  movement are excluded and counted as unusable, never
  guessed into a bucket. Buckets with fewer than five
  passes are flagged small sample, because one pass in
  three is not a 33 percent truth. Team cards show pass
  speed, and CSV export includes pass speed rows overall
  and per team.
- Tested on synthetic data only so far. Real footage
  verification of pass detection is still in progress, and
  no real footage result is claimed for v29.
- Everything from v28 stays: pass streaks, pass completion
  by clip phase, pass completion by starting channel, pass
  completion by starting third, pass completion by
  direction, pass completion by length, penalty box
  entries, pass tempo, pass network, pass direction split,
  pass length distribution, switch of play passes,
  progressive passes, pass thirds, possession sequences,
  pass metrics by team, library summary and trend, 2D
  replay, heatmaps, annotated video.
