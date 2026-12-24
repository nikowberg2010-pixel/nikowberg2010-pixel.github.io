Pitch Replay v45

What changed
- Player track audit. Every player and team stat
  trusts stored track ids, but nothing in the result
  reported whether a track stays present through its
  own span or keeps dropping out and returning.
  Quality diagnostics carries one fragmentation ratio
  (tracks per visible player) for analysed clips, but
  it cannot show which stored tracks are broken up,
  how much of each track span is missing, or whether
  one id appears twice in a frame. Over timed sampled
  frames in stored order the audit now reports
  distinct tracks, usable player entries, appearances
  (one per track per frame, so a duplicate id in one
  frame adds an entry but not an appearance), total
  and per track segments, tracks with more than one
  segment, missing timed frames inside each track
  first to last span, pooled and per track within
  span coverage, absence runs and return gaps, short
  tracks under 5 appearances, duplicate id entries,
  and average and median distinct visible tracks per
  timed frame. A segment breaks when the track is
  absent from at least one timed sampled frame
  between appearances, or when consecutive
  appearances are more than 1 second apart even with
  no sampled frame between them (a sampling hole):
  exactly 1 second with no missing sampled frame
  does not break a segment. For scale, the demo
  simulation stores 22 tracks in all 151 demo frames,
  so 3322 entries and appearances, 22 segments,
  nothing missing, coverage 100 percent, and no short
  or duplicate tracks. That is a scale check on the
  maths, not a detection quality claim.
- Within span coverage deliberately does not penalise
  a player who enters late or leaves early: frames
  before the first and after the last appearance are
  outside the denominator. An absence is not proof of
  detector failure: the player can be off screen,
  substituted, occluded, or outside the camera crop.
  A short track can be a brief genuine appearance.
  Distinct tracks are not distinct people: one player
  can be split across several ids, which this audit
  cannot reunite, and an id can swap to another
  player while staying present every frame, which
  continuity alone cannot see. Stored frames are
  after stitching, merging, cleaning, and smoothing,
  and short raw fragments are removed upstream, so
  this audits the tracks the stats actually used, not
  raw detections, and full continuity does not prove
  the positions or identities are right. The audit
  deletes nothing: distance, heatmap, and team stats
  still include fragmented and short tracks exactly
  as stored, so a broken up track means those numbers
  deserve a look, not automatic distrust of the whole
  clip.
- Untimed frames are excluded and counted. Entries
  with an unusable track id or position are excluded
  and counted by cause, never guessed. An entry with
  an unknown team label still counts for presence and
  is counted separately, because presence does not
  need a team. Return gaps with a nonpositive time
  step are counted and get no gap value. Fewer than
  30 timed frames is flagged small sample. Timed
  frames with no players give unavailable coverage,
  not zero, because no track span exists to cover.
- In the synthetic test, 41 timed frames run every
  0.5 seconds. Track 1 is in all 41. Track 2 is in
  frames 0 to 20 and 25 to 40, so 37 appearances, 4
  missing frames inside its span, 2 segments, and a
  2.5 second return gap. Track 3 is in frames 10 to
  30 only, 21 appearances and nothing missing inside
  its span. Track 4 is in every even frame, 21
  appearances, 20 missing frames, and 21 segments.
  Track 5 is in the last 3 frames, a short track.
  Totals: 5 tracks, 123 appearances, 147 span slots,
  24 missing, pooled coverage 123 / 147 = 83.7
  percent, per track coverage median 100 and mean
  88.3, 26 segments with 2 of 5 tracks broken up,
  21 absence runs (median 1 frame, longest 4), 21
  return gaps (median 1 second, longest 2.5), average
  3 visible tracks per frame, and 1 short track,
  20 percent. Edge tests cover a pure sampling hole
  breaking a segment with no missing frame and full
  coverage, exactly 1 second not breaking, a
  duplicate id adding an entry but not an appearance,
  exclusions counted by cause (three unusable frames,
  one bad players frame, two invalid track entries,
  two invalid position entries, one unknown team
  entry still counted for presence), a backwards
  timestamp return counted with no gap value, timed
  frames with no players giving unavailable coverage,
  and no frames inventing no audit number.
- The first team card shows the player track audit
  line for both teams, since the audit is clip wide
  and not per team, with the absence, identity, and
  stored frame warnings and the warning that other
  stats still include fragmented and short tracks.
  CSV export includes a player track audit row.
- Tested on synthetic data only so far: 69 synthetic
  tests pass, up from 67 at v44. Real footage
  verification of player tracking is still in
  progress, and no real footage result is claimed
  for v45.
- Everything from v44 stays: ball track audit,
  visible ball proximity, visible pairwise spacing,
  visible core spread, visible hull area, visible
  centroid separation, visible line gap, pitch third
  occupancy, ball side overload, pitch channel
  occupancy, teammate support, opponent pressure,
  team centroid, team stretch, team compactness, pass
  speed distribution, pass streaks, pass completion
  by clip phase, pass completion by starting channel,
  pass completion by starting third, pass completion
  by direction, pass completion by length, penalty
  box entries, pass tempo, pass network, pass
  direction split, pass length distribution, switch
  of play passes, progressive passes, pass thirds,
  possession sequences, pass metrics by team, library
  summary and trend, 2D replay, heatmaps, annotated
  video.
