Pitch Replay v55

What changed
- Boundary clamp audit. The pitch bounds audit (v48)
  reports positions stored strictly outside the 105 m
  by 68 m rectangle and counts a position exactly on
  a line as inside, but nothing reported how many
  stored positions sit exactly on a line. That gap
  matters because the cleaning step clamps every
  smoothed player position into the pitch rectangle
  before storing it, so a calibration that maps a
  player past a touchline or goal line does not store
  an outside position for v48 to count. It stores the
  line itself, and the overshoot distance is lost. A
  pile up of positions exactly on one line, especially
  the same track pinned to the same line sample after
  sample, is the visible fingerprint that clamping
  may have hidden. A usable frame is a dict whose
  players value is a list or tuple and whose t value
  is a usable number, and a player entry counts when
  it is a dict with a usable track id and a usable
  position, the same entry rule as the team count
  balance audit. A duplicate track id in one frame
  adds an entry but not an appearance. An appearance
  is outside when strictly past a line and never also
  on boundary. For an inside appearance the nearest
  line distance is the smallest of x, 105 minus x, y,
  and 68 minus y. It is on boundary when that
  distance is at most 0.01 m, exactly 0.01 counts,
  the centimetre rounding cleaned positions are
  stored at, in the near band when the distance is
  at most 1 m, exactly 1 counts, and interior beyond
  that. Each on boundary appearance is counted by
  side, low x, high x, low y, and high y, and a
  corner appearance counts on both of its sides and
  once as a corner, so the side counts can sum to
  more than the on boundary total. The band is the
  comparison that gives the pile up meaning: players
  who honestly play near a touchline should also
  populate the metre just inside it, while clamped
  overshoot lands on the line itself and adds nothing
  to the band, so the audit reports the on boundary
  to near band ratio beside both counts. A pinned run
  is a maximal run of consecutive usable frames where
  the same track is on boundary on the same side, its
  duration is the last frame time of the run minus
  the first, and a run is a sustained run at 3 or
  more frames. A corner track carries one run per
  side. The audit reports on boundary, near band,
  interior, and outside appearances with shares, on
  boundary appearances by side, corner appearances,
  and by team label, frames carrying an on boundary
  appearance with median, mean, and largest count per
  usable frame, distinct tracks and tracks ever on
  boundary with the largest count on one track, and
  pinned runs with median, mean, and longest run in
  frames and seconds, sustained runs and their share
  of runs, and tracks with a sustained run. The ball
  is not audited here: the clamp applies to player
  tracks, the ball position is not clamped there, and
  v48 already reports ball positions outside on their
  own samples. For scale, the demo simulation clips
  every simulated position into the rectangle from
  2, 2 to 103, 66, at least 2 m from every line, so
  all 3322 appearances in 151 frames are interior,
  none on boundary, none in the near band, none
  outside, the ratio is unavailable because the band
  is empty, and there is no pinned run. That is the
  expected fingerprint of a simulation that never
  lets a player reach a line, a scale check on the
  maths, not a claim about real footage, where wide
  players honestly store on the touchline.
- Limits, stated plainly. An on boundary position
  does not prove clamping or calibration failed. A
  winger hugging the touchline, a full back taking a
  throw in, a corner taker at the flag, and a
  goalkeeper standing on the goal line can all
  honestly store on a line, and centimetre rounding
  puts a position a few millimetres inside the line
  onto the line itself. The near band comparison is
  context, not proof either: a team playing very wide
  populates the line and the band together, and a
  clip cropped to one touchline can show many honest
  line positions with little band. The run length is
  the stronger diagnostic, and even that is not proof,
  because a wide player can stay on the touchline for
  a whole phase of play. The reverse does not hold
  either: no on boundary pile up does not prove
  calibration is right, because a shifted or squeezed
  homography can keep every stored point inside the
  rectangle and off the lines while putting each one
  in the wrong place, and clamping only ever hides
  overshoot past the rectangle, never error inside
  it. Stored frames are after stitching, merging,
  cleaning, and smoothing, so this audits the
  positions the stats used, not raw detections, and
  the original overshoot distance of a clamped
  position cannot be recovered from the stored line
  value. The audit deletes and repairs nothing: every
  other stat still uses the stored positions exactly
  as stored, including pinned ones, so distance along
  a line and team width for a pinned stretch can be
  understated, and a large sustained pile up on one
  side means shape and width numbers for that stretch
  deserve a look, not automatic distrust of the whole
  clip.
- A frame that is not a dict, whose players value is
  missing or not a list or tuple, or whose t value is
  unusable is excluded and counted by cause, never
  read as an empty pitch or a zero time, and it
  breaks any pinned run because continuity across it
  is unknown. Entries with an unusable track id or
  position are excluded and counted by cause, and
  duplicate entries and frames carrying one are
  reported separately. With no usable appearance the
  shares and the ratio are unavailable, not zero, and
  with appearances but no pinned run the run stats
  and sustained share stay unavailable rather than
  zero. Fewer than 30 usable frames is flagged small
  sample, and neighbouring frames are not independent
  observations because the same tracks persist across
  them. Bad input never raises: anything that is not
  a list or tuple of frames is treated as no frames,
  and unusable tolerance or band values fall back to
  their defaults.
- In the synthetic test, 40 usable frames half a
  second apart carry 5 tracks each, 200 appearances:
  track 1 on the low x line in all 40 frames, track
  2 in the high x, high y corner for 10 frames then
  interior, track 3 in the near band at x 0.5 in all
  40, track 4 interior in all 40, and track 5 with
  an unknown team label on the high y line for 5
  frames, outside at x minus 2 for 5, then interior
  for 30. On boundary appearances are 55, 27.5
  percent, near band 40, 20.0 percent, interior 100,
  50.0 percent, outside 5, 2.5 percent, ratio 55
  over 40 stored rounded 1.38. Sides are low x 40,
  high x 10, low y 0, high y 15, summing to 65
  because the 10 corner appearances count on both
  sides. On boundary by team is 40 team 0, 10 team
  1, 5 unknown. Every frame carries an on boundary
  appearance, per frame counts 3 in 5 frames, 2 in
  5, and 1 in 30, so median 1, mean stored 1.4,
  largest 3. Distinct tracks 5, ever on boundary 3,
  60.0 percent, most on one track 40. Pinned runs
  are 40, 10, 10, and 5 frames, median 10, mean 65
  over 4 stored rounded 16.2, longest 40, durations
  19.5, 4.5, 4.5, and 2.0 s, median 4.5, mean 30.5
  over 4 stored rounded 7.62, longest 19.5, all 4
  sustained, 3 tracks with a sustained run. Edge
  tests cover a non dict frame breaking a pinned run,
  a bad players value and a bad t value excluded and
  counted by cause, duplicate, invalid track, and
  invalid position entries separated, exactly 0.01
  from a line counting as on boundary on both the
  low and high sides, exactly 1 m counting as near
  band, an outside appearance never on boundary,
  bool and string team values counted as unknown,
  corner appearances counted on both sides, custom
  tolerance and band honoured at their exact edges,
  unusable tolerance and band values falling back to
  defaults, no frames and non list input inventing no
  audit number, all unusable frames counted by cause,
  and one interior frame with a real zero on boundary
  share but unavailable ratio and run stats.
- The result carries boundary_clamp_audit beside the
  other audits and CSV export includes a boundary
  clamp audit row, verified end to end through the
  export route on the demo result with matching
  header and value column counts. The first team card
  line for this audit is left for parent integration,
  so this version does not claim a card display yet.
  Suggested card content, clip wide for both teams:
  on boundary appearances and share, near band
  appearances and the on boundary to near band ratio,
  side split with corner appearances, frames carrying
  an on boundary appearance, tracks ever on boundary,
  pinned runs with median and longest run and
  sustained runs, and the honest line play, near band
  context, no pile up does not prove calibration,
  ball not audited, stored frame, and other stats
  still use stored positions warnings.
- Tested on synthetic data only so far: 108 synthetic
  tests pass, up from 104 at v54. Real footage
  verification of boundary clamping is still in
  progress, and no real footage result is claimed for
  v55.
- Everything from v54 stays: team count balance
  audit, player acceleration audit, direction reversal
  audit, frozen position audit, coincident track
  audit, player motion audit, pitch bounds audit,
  detection count stability audit, frame sampling
  audit, player track audit, ball track audit,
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
