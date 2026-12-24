Pitch Replay v53

What changed
- Player acceleration audit. The player motion audit
  (v49) flags steps that are too fast, the frozen
  position audit (v51) flags steps that barely move,
  and the direction reversal audit (v52) flags heading
  flips, but none of them reports how abruptly a track
  velocity changes. A track can stay under the 11 m/s
  speed gate and never reverse heading yet jump from
  standing to near sprint, or stop dead, between two
  samples, which no player does and which distance and
  top speed stats still credit as real running. A
  usable frame is a dict whose players value is a list
  or tuple and whose t value is a usable number, and a
  player entry counts when it is a dict with a usable
  track id and a usable position, the same entry rule
  as the direction reversal audit. A duplicate track id
  in one frame adds an entry but not an appearance. For
  each track, consecutive appearances in stored order
  form a step when the time step is positive and at
  most 1 second, exactly 1 second counts, and the step
  velocity is the displacement divided by the time
  step. Two consecutive steps form an acceleration
  candidate, eligible only when both steps are valid.
  The implied acceleration is the magnitude of the
  velocity change divided by the time between the two
  step midpoints, half the sum of the two time steps,
  so uneven sampling uses the same formula. A
  candidate is flagged when the implied acceleration
  is strictly above 8 metres per second squared,
  exactly 8 does not count. A flagged run is a maximal
  run of consecutive flagged candidates for one track,
  its duration is the last appearance time of the run
  minus the first, and a run is a burst run at 3 or
  more flagged candidates. The audit reports eligible
  candidates and candidates touching an excluded step,
  flagged candidates and their share of eligible
  candidates, median, mean, and largest implied
  acceleration and velocity change, run count with
  median, mean, and longest run duration, the most
  flagged candidates in one run, burst runs and their
  share of runs, tracks with a flag or a burst run,
  and the most flags on one track. The run length is
  the diagnostic: one flag can be a real explosive
  first step or a hard stop, while one track flagging
  sample after sample is the spot to check in the
  replay. For scale, the demo simulation stores 151
  frames with all 22 simulated players in every frame,
  so 3322 appearances, 3300 step pairs, and 3278
  acceleration candidates, all eligible, with 3054
  flagged, 93.2 percent, median implied acceleration
  25.6 metres per second squared, largest 87.8, 221
  flagged runs, 184 burst runs, and 144 flags on the
  most flagged track. Simulated positions are a home
  spot plus a ball pull plus fresh gaussian noise
  redrawn every sample, and acceleration divides that
  noise by the 0.2 second midpoint gap, so implied
  accelerations are noise dominated and that high
  share is the expected fingerprint of redrawn noise
  at a fast sample rate, a scale check on the maths,
  not a claim about real footage, where a real
  explosive first step can also flag.
- Limits, stated plainly. A flag does not prove a
  wrong detection or an identity swap. A real
  explosive first step, a hard deceleration into a
  tackle or a turn, a jump and landing, or a
  goalkeeper diving can honestly change velocity
  fast, and this is an average over the time between
  step midpoints, not a peak acceleration, so it can
  miss a brief real burst inside one step. Short time
  steps cut the other way: the same mapping noise
  divided by a shorter midpoint gap gives a larger
  implied acceleration, so clips sampled faster flag
  more for the same position noise and flag shares are
  not comparable across sample rates. The reverse does
  not hold either: no flag does not prove positions or
  identities are right, because a swap onto a player
  moving at a similar velocity changes little. Stored
  frames are after stitching, cleaning, and smoothing,
  so this audits the positions the stats used, not raw
  detections, and smoothing can both hide a real burst
  and spread one bad position over neighbouring steps.
  The audit deletes and repairs nothing: every other
  stat still uses the stored positions exactly as
  stored, including flagged ones, so a long burst run
  means distance and speed numbers for that track
  deserve a look, not automatic distrust of the whole
  clip.
- A frame that is not a dict, whose players value is
  missing or not a list or tuple, or whose t value is
  unusable is excluded and counted by cause, never
  read as an empty pitch or a zero time. Entries with
  an unusable track id or position are excluded and
  counted by cause, an entry with an unknown team
  label still counts, and duplicate entries and frames
  carrying one are reported separately. Candidates
  touching a longer gap than 1 second or a nonpositive
  time step are counted, given no acceleration, and
  break any run. With no eligible candidate the
  flagged share and acceleration stats are unavailable,
  not zero, and with eligible candidates but no
  flagged run the run duration stats and burst share
  stay unavailable rather than zero. Fewer than 30
  eligible candidates is flagged small sample, and
  consecutive candidates share a step, so they are not
  independent observations. Bad input never raises:
  anything that is not a list or tuple of frames is
  treated as no frames, and unusable threshold or gap
  values fall back to their defaults.
- In the synthetic test, 40 usable frames half a
  second apart carry 4 tracks each, so 160
  appearances, 156 step pairs, and 152 acceleration
  candidates, all eligible. Track 1 bounces between
  (10, 10) and (11.25, 10), so velocity alternates
  plus and minus 2.5 m/s, a velocity change of 5.0 m/s
  over a 0.5 second midpoint gap is 10.0 metres per
  second squared, and all 38 candidates flag in one
  run lasting 19.5 s, a burst run. Track 2 runs
  straight east at a constant 1 m/s, acceleration 0.
  Track 3 alternates 0.5 m and 2.5 m east steps, so
  velocity alternates 1 and 5 m/s and acceleration is
  exactly 8.0, which does not count because the gate
  is strictly above 8. Track 4 walks a 1 m square at
  2 m/s turning 90 degrees each step, velocity change
  2.83 m/s and acceleration 5.66, never flagged.
  Flagged candidates are 38 of 152, 25.0 percent,
  median acceleration 6.8, mean 5.9, largest 10.0,
  median velocity change 3.4 m/s, mean 3.0, largest
  5.0. One run lasts 19.5 s over 38 candidates and is
  a burst run. One of 4 tracks with eligible
  candidates has a flag and a burst run, 25.0 percent,
  and the most flags on one track is 38. Edge tests
  cover a non dict frame, a bad players value, and a
  bad t value excluded and counted by cause,
  duplicate, invalid track, invalid position, and
  unknown team entries separated, a long gap pair and
  a nonpositive time step pair excluded with their
  candidates counted, an exactly 1 second pair
  counted, an exactly 8.0 acceleration not flagged, no
  frames and non list input inventing no audit number,
  all unusable frames counted by cause, and one
  constant velocity track with real zero flagged share
  but unavailable run stats.
- The first team card shows the player acceleration
  audit line for both teams, since the audit is clip
  wide and not per team, with the flagged and eligible
  candidate counts and share, median, mean, and
  largest implied acceleration, median velocity
  change, run count with median and longest run
  duration and candidates, burst runs, tracks with a
  burst run, the most flags on one track, excluded
  candidates, and the real explosive first step, hard
  deceleration, average not peak, sample rate, identity
  swap, no flag does not prove positions are right,
  stored frame, and other stats still use stored
  positions warnings. CSV export includes a player
  acceleration audit row.
- Tested on synthetic data only so far: 100 synthetic
  tests pass, up from 96 at v52. Real footage
  verification of player acceleration is still in
  progress, and no real footage result is claimed for
  v53.
- Everything from v52 stays: direction reversal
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
