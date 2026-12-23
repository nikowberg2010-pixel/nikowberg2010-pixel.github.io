Pitch Replay v20

What changed
- Pass network. Completed passes are grouped by ordered sender to
  receiver pair, so 4 to 8 and 8 to 4 are different connections.
  The result reports distinct connections, repeat connections used
  at least twice, the top connections with their share of completed
  passes, per player sent, received, total involvement, and
  distinct partners, and the hub player with the most involvement.
- Team pass counts hide whether play runs through one hub and one
  repeated combination or spreads across the whole side. The
  network shows that directly, overall and per team.
- Only completed passes count. An interception never becomes a
  connection between opponents, and unknown outcomes, missing
  senders or receivers, and self passes are skipped instead of
  guessed.
- Track ids are per clip, so the hub is a track in this clip, never
  a claim about a named player across games.
- CSV export includes pass network rows per connection, with the
  hub track and its total involvements.
- Tested on synthetic data only so far. Real footage verification
  of pass detection is still in progress, and no real footage
  result is claimed for v20.
- Everything from v19 stays: pass direction split, pass length
  distribution, switch of play passes, progressive passes, pass
  thirds, possession sequences, pass metrics by team, library
  summary and trend, 2D replay, heatmaps, annotated video.
