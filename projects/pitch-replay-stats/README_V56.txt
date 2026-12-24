Pitch Replay v56

What changed
- Ball ownership margin audit. Pass detection names a
  ball owner as the nearest tracked player strictly
  inside 2.2 m of the stored ball position, with no
  margin check: a player 0.01 m nearer than an
  opponent wins the call exactly as surely as a
  player alone with the ball, and three such frames
  in a row make a stable owner who can send or
  receive a detected pass. The visible ball proximity
  audit (v43) reports team level nearest distances
  and margins in frames with at least five visible
  players per team, but nothing reported the
  individual owner call the pass detector actually
  makes, how close the runner up was, or whether that
  runner up was a teammate or an opponent. That gap
  matters because an opponent runner up within a
  small margin is the case where a small position
  error can flip the owner team, and with it a
  completed pass into an interception, while a
  teammate runner up can only flip which sender or
  receiver the pass network credits. A usable frame
  is a dict whose players value is a list or tuple
  and whose t value is a usable number, and a player
  entry counts when it is a dict with a usable track
  id and a usable position, the same entry rule as
  the boundary clamp audit. A duplicate track id in
  one frame adds an entry but not an appearance, so
  the first stored entry for a track is the one
  ownership reads. An appearance has a known team
  only when its team value is the integer 0 or the
  integer 1. A frame with no ball value and a frame
  with an unusable ball value are counted separately,
  and neither names an owner. The owner is the
  appearance nearest the ball when that distance is
  strictly below 2.2 m, exactly 2.2 m names no owner,
  the same strict rule pass detection uses, and a tie
  for nearest goes to the appearance stored first,
  also as pass detection reads it. The margin is the
  runner up distance, the nearest appearance of a
  different track, minus the owner distance. An owned
  frame is contested when a runner up exists and the
  margin is at most 0.5 m, exactly 0.5 counts, and
  contested frames split by whether the runner up is
  a known opponent, a known teammate, or a team
  comparison that cannot be made because either team
  is unknown. An owned frame with no other appearance
  has no margin and is counted on its own, never read
  as a large margin. An owned frame is near the
  cutoff when the owner distance is more than 1.7 m,
  so the same half metre of position error that could
  swap a contested owner could also erase this owner
  entirely. An ownership spell is a maximal run of
  consecutive usable frames with the same owner
  track, its duration is the last frame time of the
  run minus the first, and a spell is stable at 3 or
  more frames, the run pass detection asks for. The
  audit reports owned frames with their share of
  usable frames and split by owner team, frames with
  a usable ball but no owner, frames with no ball and
  with an unusable ball, owner distance median, mean,
  and largest, margin median, mean, and smallest,
  contested frames with their share of owned frames
  and the opponent, teammate, and unknown split, near
  cutoff frames with their share of owned frames,
  distinct owner tracks with the largest owned frame
  count on one track, owner changes between
  consecutive usable frames that both name an owner,
  and ownership spells with median, mean, and longest
  spell in frames and seconds and stable spells with
  their share of spells. This audit mirrors the 2.2 m
  pass detection radius only: the possession estimate
  names a team from the nearest player within 4 m, a
  different and looser call this audit does not
  grade. For scale, the demo ball swings around the
  centre while both simulated shapes sit in their own
  halves, so in 150 of 151 demo frames nobody is
  inside the 2.2 m owner radius and pass detection
  would name no owner at all. The one owned frame has
  a team 1 owner 2.02 m from the ball, near the
  cutoff, with a 5.91 m margin, so nothing is
  contested and the single spell is one frame, not
  stable. That is a scale check on the maths and a
  reminder that the simulation rarely puts a player
  on the ball, not a claim about real footage, where
  an owner inside 2.2 m is the normal case.
- Limits, stated plainly. Nearest inside 2.2 m is a
  proxy for ownership, not a touch: a loose ball
  rolling past a player names that player owner, and
  a player shielding the ball with a body between the
  stored position and the ball can read farther than
  the opponent pressing them. A contested frame does
  not prove the owner call is wrong, because a real
  duel, a tackle, and a crowded box all put two
  players honestly within half a metre of the ball
  distance, and the nearer stored position can still
  be the player in control. The reverse does not hold
  either: no contested frames does not prove ownership
  is right, because a ball position error, a
  calibration shift that moves every player the same
  way, or a nearer player the detector missed entirely
  can name the wrong owner with a wide margin over
  every tracked runner up, and this audit can only
  compare appearances that were stored. Stored frames
  are after stitching, merging, cleaning, and
  smoothing, so this audits the positions pass
  detection used, not raw detections, and smoothing
  can shrink or stretch a real margin. The audit
  deletes and repairs nothing: pass detection still
  names the nearest player inside 2.2 m exactly as
  before, including in contested frames, so a large
  contested opponent share means completed and
  intercepted counts for that stretch deserve a look,
  not automatic distrust of the whole clip.
- A frame that is not a dict, whose players value is
  missing or not a list or tuple, or whose t value is
  unusable is excluded and counted by cause, never
  read as an empty pitch or a zero time, and it breaks
  any ownership spell because continuity across it is
  unknown. Entries with an unusable track id or
  position are excluded and counted by cause, and
  duplicate entries and frames carrying one are
  reported separately. With no owned frame the owned
  shares, distance stats, and margin stats are
  unavailable, not zero, and with owned frames but no
  spell the spell stats stay unavailable rather than
  zero. Fewer than 30 usable frames is flagged small
  sample, and neighbouring frames are not independent
  observations because the same owner persists across
  them. Bad input never raises: anything that is not a
  list or tuple of frames is treated as no frames, and
  unusable radius or margin values fall back to their
  defaults.
- In the synthetic test, 40 usable frames half a
  second apart carry 4 tracks each with the ball fixed
  at 50, 34, 160 appearances: track 1 owns on the ball
  with an opponent runner up 0.4 m behind for 10
  frames, track 2 owns at 1.0 m with margin 1.5 for
  10, track 3 owns at 2.0 m near the cutoff with
  margin exactly 0.5 for 5, nobody inside 2.2 m for
  5, track 4 owns at 1.0 m with a teammate runner up
  margin 0.3 for 5, and track 1 owns at 0.5 m with
  margin 9.5 for 5. Owned frames are 35, 87.5
  percent, 20 team 0 and 15 team 1, with 5 ball but
  no owner frames. Owner distance median 1.0, mean
  27.5 over 35 stored rounded 0.79, largest 2.0.
  Margin median 0.5, mean 70.5 over 35 stored rounded
  2.01, smallest 0.3. Contested frames 20, 57.1
  percent of owned, 15 by an opponent, 42.9 percent of
  owned, 5 by a teammate. Near cutoff frames 5, 14.3
  percent of owned. Spells are 10, 10, 5, 5, and 5
  frames, median 5, mean 7.0, longest 10, durations
  4.5, 4.5, 2.0, 2.0, and 2.0 s, median 2.0, mean 3.0,
  longest 4.5, all 5 stable, distinct owners 4, most
  owned frames on one track 15, owner changes 3
  because the no owner stretch breaks the chain. Edge
  tests cover a nearest player at exactly 2.2 m naming
  no owner, an owner at 2.19 m near the cutoff with
  margin exactly 0.5 contested, a nearest tie going to
  the appearance stored first with margin 0, a non
  dict frame breaking a spell, a duplicate entry
  sitting on the ball not replacing the first stored
  entry, invalid track and invalid position entries
  separated, no ball and bad ball frames separated, a
  lone unknown team owner with no runner up, bool and
  string team values counted as unknown, custom radius
  and margin honoured at their exact edges, unusable
  radius and margin values falling back to defaults, a
  margin that cannot fit inside a small custom radius
  falling back to half of it, no frames and non list
  input inventing no audit number, all unusable frames
  counted by cause, and one ball but no owner frame
  with a real zero owned share but unavailable
  contested and spell stats.
- The result carries ball_ownership_margin_audit
  beside the other audits and CSV export includes a
  ball ownership margin audit row, verified end to end
  through the export route on the demo result with
  matching header and value column counts, 51 each.
  The first team card line for this audit is left for
  parent integration, so this version does not claim a
  card display yet. Suggested card content, clip wide
  for both teams: owned frames and share with the
  owner team split, ball but no owner frames, margin
  median and smallest, contested frames and share with
  the opponent and teammate split, near cutoff frames,
  ownership spells with median and longest spell and
  stable spells, and the honest nearest is a proxy not
  a touch, contested does not prove the call wrong, no
  contested frames does not prove ownership right,
  possession estimate not graded, stored frame, and
  pass detection unchanged warnings.
- Tested on synthetic data only so far: 112 synthetic
  tests pass, up from 108 at v55. Real footage
  verification of ball ownership margins is still in
  progress, and no real footage result is claimed for
  v56.
- Everything from v55 stays: boundary clamp audit,
  team count balance audit, player acceleration audit,
  direction reversal audit, frozen position audit,
  coincident track audit, player motion audit, pitch
  bounds audit, detection count stability audit, frame
  sampling audit, player track audit, ball track audit,
  visible ball proximity, visible pairwise spacing,
  visible core spread, visible hull area, visible
  centroid separation, visible line gap, pitch third
  occupancy, ball side overload, pitch channel
  occupancy, teammate support, opponent pressure, team
  centroid, team stretch, team compactness, pass speed
  distribution, pass streaks, pass completion by clip
  phase, pass completion by starting channel, pass
  completion by starting third, pass completion by
  direction, pass completion by length, penalty box
  entries, pass tempo, pass network, pass direction
  split, pass length distribution, switch of play
  passes, progressive passes, pass thirds, possession
  sequences, pass metrics by team, library summary and
  trend, 2D replay, heatmaps, annotated video.
