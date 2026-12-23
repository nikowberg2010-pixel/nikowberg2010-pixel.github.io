Pitch Replay v14

What changed
- Possession sequences. Completed passes from v13 are chained into
  sequences. A sequence continues only when the player who received
  the last pass makes the next completed pass, for the same team,
  within 12 seconds of receiving it.
- An interception, an unknown outcome, a different sender, or a gap
  longer than 12 seconds ends the sequence. Chains are never stitched
  together across a turnover or a stoppage.
- Each result now carries possession_sequences: sequence count,
  longest chain in passes, average passes per sequence, how many
  sequences were a single pass, and one row per sequence with team,
  passes, players involved, duration, and signed net x change.
- CSV export includes possession sequence rows under the pass rows.
- Net x change is signed pitch x only. Attacking direction is not
  known from a clip, so it is not labelled progression toward a goal.
- Everything from v13 stays: pass completion by team, pass metrics,
  library summary and trend, 2D replay, heatmaps, annotated video.

Install
1. Close the old black Pitch Replay window.
2. Unzip v14.
3. Copy only app.py from v14 into your existing pitch-replay-app
   folder and replace the old one.
4. Double click run_windows.bat.
5. Refresh http://127.0.0.1:5000
6. Analyse a clip, then export CSV to see the possession sequence
   rows under the pass rows.

Test numbers, synthetic only
- Unit tests: 7 passed. New tests cover a 3 pass chain (players
  1, 2, 3, 4, net x change 60 m, duration 7 seconds) and breaks on
  interception, a 34 second gap, and a sender who was not the
  previous receiver.
- CSV export checked through the app test client: a synthetic 2 pass
  sequence exports as one possession_sequence row.
- The built in demo simulation detects no passes, so it reports zero
  sequences. That is the honest result for that demo, not a bug.

Honest limits
- Synthetic tests only. No real footage result is claimed for v14.
- Sequences are only as good as the detected passes under them. A
  missed or invented pass splits or extends a chain.
- Track ids are per clip. A sequence player list is track numbers in
  this clip, not named players, and not the same person across games.
- Distance, speed, possession, and pass length are estimates.
