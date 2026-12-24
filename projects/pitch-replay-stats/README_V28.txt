Pitch Replay v28

What changed
- Pass streaks. Possession sequences (v14) chain passes only
  when the receiver makes the next pass within 12 seconds, so
  a sequence can end while the same team still has the ball.
  This asks the simpler team question: how many completed
  passes did a team string together in a row before the run
  broke. Timed known outcome passes are read in start time
  order, and a streak is a maximal run of consecutive
  completed passes by the same team, with no receiver chain
  and no time limit. Each row reports completed passes,
  streak count, longest streak with its start and end times,
  average streak length, the share of completed passes that
  came in streaks of five or more, and the streak length
  distribution, overall and per team.
- An intercepted pass by either team ends a streak and
  starts none, a completed pass by the other team ends it
  and starts a new one, and a timed unknown outcome transfer
  ends it too, so a streak is never stitched across an
  outcome that was not seen. Only detected transfers can
  break a streak, so a shot, a foul, the ball going out, or
  an undetected turnover in between does not end one, and
  with no time limit a streak can span a stoppage. It is
  consecutive detected completed passes, not proof of one
  continuous possession.
- In the synthetic test, 18 completed passes form 6 streaks
  averaging 3.0 passes, with distribution 1, 2, 1, 1, 1
  across the one, two, three, four, and five plus buckets.
  Team 0 has the longest streak at 6 completed in a row,
  10 completed over 3 streaks averaging 3.33, and 60.0
  percent of its completed passes in streaks of five or
  more. Team 1 peaks at 4, with 8 completed over 3 streaks
  averaging 2.67 and none in a streak of five or more. The
  six pass run includes a 38 second gap and no receiver
  chain, which is exactly where it differs from v14.
- Unknown outcome, untimed, and unknown team passes are
  excluded and counted separately, never guessed into a
  streak. Rows with fewer than five streaks are flagged
  small sample, because one long run in three streaks is
  not a reliable share. Team cards show pass streaks, and
  CSV export includes pass streak rows overall and per team.
- Tested on synthetic data only so far. Real footage
  verification of pass detection is still in progress, and no
  real footage result is claimed for v28.
- Everything from v27 stays: pass completion by clip phase,
  pass completion by starting channel, pass completion by
  starting third, pass completion by direction, pass
  completion by length, penalty box entries, pass tempo,
  pass network, pass direction split, pass length
  distribution, switch of play passes, progressive passes,
  pass thirds, possession sequences, pass metrics by team,
  library summary and trend, 2D replay, heatmaps, annotated
  video.
