Pitch Replay v57

What changed
- Possession estimate margin audit. The headline
  possession estimate credits each stored frame to the
  team of the single nearest tracked player strictly
  inside 4 m of the stored ball, then reports each
  team share of credited frames, or 50 and 50 when no
  frame is credited. The ball ownership margin audit
  (v56) grades the tighter 2.2 m owner call pass
  detection makes and states plainly that it does not
  grade this looser 4 m call, so nothing reported how
  many credited frames had an opponent almost as close
  to the ball, how many credits went to a player too
  far away to be a pass owner at all, or how far the
  reported share could move if the close calls
  flipped. A usable frame is a dict whose players
  value is a list or tuple and whose t value is a
  usable number, and a player entry counts when it is
  a dict with a usable track id and a usable position,
  the same entry rule as the ball ownership margin
  audit. A duplicate track id in one frame adds an
  entry but not an appearance, so the first stored
  entry for a track is the one the credit reads. An
  appearance has a known team only when its team value
  is the integer 0 or the integer 1. A frame with no
  ball value and a frame with an unusable ball value
  are counted separately, and neither is credited. A
  frame is credited when the nearest appearance is
  strictly inside 4 m, exactly 4 m credits nobody, and
  that nearest appearance has a known team, which is
  the call the possession estimate makes, with a tie
  for nearest going to the appearance stored first. A
  nearest appearance inside 4 m with an unknown team
  blocks the credit entirely, even when a known team
  player is next nearest inside 4 m, and those blocked
  frames are counted on their own, as are frames whose
  nearest appearance is at or beyond 4 m and frames
  with a usable ball but no appearance at all. The
  opponent margin is the distance of the nearest known
  opponent appearance minus the credited distance, so
  a teammate runner up, who cannot flip the credited
  team, never makes a frame contested here. A credited
  frame is contested when a known opponent exists and
  the opponent margin is at most 0.5 m, exactly 0.5
  counts. A credited frame is loose when the credited
  distance is at least 2.2 m, so the credited player
  is inside the possession radius but outside the
  strict pass owner radius and pass detection would
  name no owner from that player. A credited frame is
  near the cutoff when the credited distance is more
  than 3.5 m. A credited frame has both teams inside
  the radius when the nearest known opponent is also
  strictly inside 4 m, whatever the margin. A
  possession spell is a maximal run of consecutive
  usable frames credited to the same team, and its
  duration is the last frame time of the run minus the
  first. The audit also reports the team 0 share of
  credited frames beside the range that share would
  span if every contested frame credited to team 0
  flipped to team 1 at one end, or every contested
  frame credited to team 1 flipped to team 0 at the
  other, so the width of that range is the contested
  share itself. That range is a sensitivity bound on
  close calls only, not a confidence interval. For
  scale, the demo ball swings around the centre while
  both simulated shapes sit in their own halves, so
  only 12 of 151 demo frames credit any team at all, 3
  to team 0 and 9 to team 1, the 25 and 75 percent
  headline split, and 11 of those 12 credits are
  loose, at least 2.2 m from the ball, with 5 near the
  4 m cutoff and a median credited distance of 3.31 m.
  No credited demo frame is contested and no opponent
  is inside the radius in a credited frame, so the
  flip range has zero width at 25 percent even though
  the share rests on 12 mostly loose credits. That is
  a scale check on the maths and a reminder that the
  simulation rarely puts a player near the ball, not a
  claim about real footage, where a player inside 4 m
  is the normal case.
- Limits, stated plainly. Nearest inside 4 m is a
  proxy for possession, not control: a loose ball
  rolling toward a defender credits the defending
  team, a player 3.9 m away with no touch credits
  their team, and the team actually keeping the ball
  can lose the credit whenever an opponent presses
  closer to the stored ball position than the player
  on it. A contested frame does not prove the credit
  is wrong, because a real press puts an opponent
  honestly within half a metre of the ball distance
  while the credited team keeps possession. No
  contested frames does not prove the share is right
  either, because a ball position error, a calibration
  shift, a nearer player the detector missed, or a
  wrong team label can credit the wrong team with a
  wide opponent margin, and this audit can only
  compare appearances that were stored. The flip range
  understates total error for the same reason: it only
  moves frames already flagged contested, so
  uncontested wrong credits and uncredited frames
  where one team plainly had the ball sit outside it.
  Credited shares weight every stored frame equally,
  so they inherit the sampling cadence of the stored
  frames and are not time weighted possession. Stored
  frames are after stitching, merging, cleaning, and
  smoothing, so this audits the positions the
  possession estimate used, not raw detections. The
  audit deletes and repairs nothing: the possession
  estimate still credits the nearest player inside 4 m
  exactly as before, including in contested and loose
  frames, and still shows 50 and 50 when no frame is
  credited, which this audit reports as an unavailable
  share rather than a measured tie.
- A frame that is not a dict, whose players value is
  missing or not a list or tuple, or whose t value is
  unusable is excluded and counted by cause, never
  read as an empty pitch or a zero time, and it breaks
  any possession spell because continuity across it is
  unknown. Entries with an unusable track id or
  position are excluded and counted by cause, and
  duplicate entries and frames carrying one are
  reported separately. With no credited frame the
  credited shares, distance stats, margin stats, and
  flip range are unavailable, not zero. Fewer than 30
  usable frames is flagged small sample, and
  neighbouring frames are not independent observations
  because the same team keeps the ball across them.
  Bad input never raises: anything that is not a list
  or tuple of frames is treated as no frames, and
  unusable radius or margin values fall back to their
  defaults.
- In the synthetic test, 40 usable frames half a
  second apart carry 4 tracks each with the ball fixed
  at 50, 34, 160 appearances: team 0 credited at 1.0 m
  with opponent margin 0.4 contested for 10 frames,
  team 1 credited loose at 3.0 m with margin exactly
  0.5 contested for 10, team 0 credited loose at 3.8 m
  near the cutoff with margin 6.2 for 5, nearest
  player 5 m away beyond the radius for 5, team 1
  credited at 0.5 m with a teammate runner up but
  opponent margin 1.5 for 5, and team 0 credited loose
  at exactly 2.2 m with margin 7.8 for 5. Credited
  frames are 35, 87.5 percent, 20 team 0 and 15 team
  1, so team 0 holds 57.1 percent of credited frames.
  Contested frames 20, 57.1 percent of credited, 10
  credited to each team, so the team 0 flip range runs
  from 28.6 to 85.7 percent. Credited distance median
  2.2, mean 72.5 over 35 stored rounded 2.07, largest
  3.8. Opponent margin median 0.5, mean 86.5 over 35
  stored rounded 2.47, smallest 0.4. Loose frames 20,
  57.1 percent of credited, near cutoff 5, 14.3
  percent, both teams inside the radius 25, 71.4
  percent. Spells are 10, 10, 5, 5, and 5 frames,
  median 5, mean 7.0, longest 10, durations 4.5, 4.5,
  2.0, 2.0, and 2.0 s, median 2.0, mean 3.0, longest
  4.5, team changes 3 because the beyond radius
  stretch breaks the chain. Edge tests cover a nearest
  player at exactly 4.0 m crediting nobody, a credit
  at 3.99 m loose and near the cutoff with margin
  exactly 0.5 contested, an opponent tie going to the
  appearance stored first with margin 0, an unknown
  team nearest player blocking the credit despite a
  known team player next nearest inside 4 m, a non
  dict frame breaking a spell, a duplicate entry
  sitting on the ball not replacing the first stored
  entry, invalid track and invalid position entries
  separated, no ball and bad ball frames separated,
  credits with no known opponent, bool and string team
  values counted as unknown, custom radii and margin
  honoured at their exact edges, unusable radius and
  margin values falling back to defaults, values that
  cannot fit inside a small custom credit radius
  falling back to half of it, no frames and non list
  input inventing no audit number and never the 50 and
  50 headline default, all unusable frames counted by
  cause, and one beyond radius frame with a real zero
  credited share but unavailable team shares and flip
  range.
- The result carries possession_estimate_margin_audit
  beside the other audits and CSV export includes a
  possession estimate margin audit row, verified end
  to end through the demo and export routes on the
  demo result with matching header and value column
  counts, 55 each. The first team card line for this
  audit is left for parent integration, so this version
  does not claim a card display yet. Suggested card
  content, clip wide for both teams: credited frames
  and share with the team split and team 0 share,
  beyond radius, blocked unknown team, no ball, and
  bad ball frames, opponent margin median and
  smallest, contested frames and share with the team
  split and the flip range, loose and near cutoff
  frames, both teams inside frames, possession spells
  with median and longest spell, and the honest
  nearest is a proxy not control, contested does not
  prove the credit wrong, no contested frames does not
  prove the share right, flip range is not a
  confidence interval, shares are not time weighted,
  stored frame, and possession estimate unchanged
  warnings.
- Tested on synthetic data only so far: 4 new
  synthetic tests pass. The full suite runs 115 passed
  and 1 failed, the failure being a pre-existing
  direction reversal demo assertion (563 reversal turns
  observed against 573 asserted) in code this version
  does not touch. Real footage verification of
  possession estimate margins is still in progress,
  and no real footage result is claimed for v57.
- Everything from v56 stays: ball ownership margin
  audit, boundary clamp audit, team count balance
  audit, player acceleration audit, direction reversal
  audit, frozen position audit, coincident track
  audit, player motion audit, pitch bounds audit,
  detection count stability audit, frame sampling
  audit, player track audit, ball track audit, visible
  ball proximity, visible pairwise spacing, visible
  core spread, visible hull area, visible centroid
  separation, visible line gap, pitch third occupancy,
  ball side overload, pitch channel occupancy,
  teammate support, opponent pressure, team centroid,
  team stretch, team compactness, pass speed
  distribution, pass streaks, pass completion by clip
  phase, pass completion by starting channel, pass
  completion by starting third, pass completion by
  direction, pass completion by length, penalty box
  entries, pass tempo, pass network, pass direction
  split, pass length distribution, switch of play
  passes, progressive passes, pass thirds, possession
  sequences, pass metrics by team, library summary and
  trend, 2D replay, heatmaps, annotated video.
