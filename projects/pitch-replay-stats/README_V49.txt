Pitch Replay v49

What changed
- Player motion audit. Distance and top speed in
  this app silently drop any track step whose implied
  speed is over 11 metres per second, yet nothing in
  the result reported how many stored steps that gate
  removes, how fast stored positions usually imply a
  player moved, or whether the flagged steps belong
  to one track or many. A flagged step is the first
  sign of an id swap to a distant player, a detection
  on a shadow or a line marking, a calibration jump
  when the camera moves, or a homography
  extrapolating past the landmarks, and a large
  flagged share means distance, top speed, and every
  shape number built on those positions deserve a
  look before they are quoted. A usable frame is a
  dict whose players value is a list or tuple and
  whose t value is a usable number, and a player
  entry counts when it is a dict with a usable track
  id and a usable position, the same entry rule as
  the player track audit. A duplicate track id in one
  frame adds an entry but not an appearance, so a
  track never forms a motion pair with itself inside
  one frame. For each track, consecutive appearances
  in stored order form an appearance pair, and a pair
  gets an implied speed only when its time step is
  positive and no more than 1 second: straight line
  distance over time step, an average between samples
  and not peak speed. Pairs with a nonpositive time
  step and pairs more than 1 second apart are counted
  by cause and get no speed, because across a long
  loss a player can legitimately travel, stop, and
  restart, and a backwards or duplicate timestamp
  cannot price a step at all. A speed pair is flagged
  only when its implied speed is strictly above 11
  metres per second (39.6 km/h), the same gate the
  distance and top speed calculation applies to track
  points, so exactly 11 is not flagged. The audit
  reports the median, mean, and largest implied speed
  and step distance, the flagged share of speed
  pairs, the flagged step distance and its share of
  all step distance, how many tracks carry a flagged
  pair, and the most flagged pairs on one track. The
  audit reads stored frames while the distance gate
  reads track points, so the two counts can differ
  when stitching, cleaning, or smoothing has moved a
  position between the two views. For scale, the demo
  simulation stores 151 frames a fifth of a second
  apart with all 22 simulated players in every frame,
  so 3322 appearances and 3300 same track pairs, all
  with a 0.2 second step, so all 3300 are speed pairs
  with a median implied speed of 3.01 m/s, a largest
  of 9.63 m/s, and no flagged pair. That is a scale
  check on the maths, not a motion claim about real
  footage, where detections jump, ids swap, and the
  camera moves, and the demo median mostly prices
  simulated position noise over a short time step,
  not simulated running.
- Limits, stated plainly. A flagged step does not
  prove a wrong detection or an id swap. A genuine
  sprint can approach the gate, a small time step
  turns ordinary mapping noise into a large implied
  speed because the stored point is a detection
  centre mapped through the homography and not a
  surveyed foot position, and a camera pan that the
  calibration only partly follows shifts every stored
  position at once. The pattern is what matters: many
  flagged steps on one track points at that track
  swapping identity or sitting on a false detection,
  flagged steps on many tracks in the same stretch
  points at camera or calibration movement, and one
  isolated flagged step in a long clip is usually
  noise the distance gate already removed. The
  reverse does not hold either: no flagged step does
  not prove positions or identities are right,
  because smoothing shrinks jumps, an id can swap to
  a nearby opponent at a plausible speed, and a
  shifted homography can move every point smoothly
  to the wrong place. Stored frames are after
  stitching, merging, cleaning, and smoothing, so
  this audits the positions the stats used, not raw
  detections. The audit deletes and repairs nothing:
  every other stat still uses the stored positions
  exactly as stored, including flagged ones, and the
  distance gate still drops flagged track steps
  exactly as before, so a large flagged share means
  distance and top speed deserve a look, not
  automatic distrust of the whole clip.
- A frame that is not a dict, whose players value is
  missing or not a list or tuple, or whose t value is
  unusable is excluded and counted by cause, never
  read as an empty pitch or a zero time. Entries with
  an unusable track id or position are excluded and
  counted by cause, an entry with an unknown team
  label still counts, and duplicate entries and
  frames carrying one are reported separately. With
  no speed pair the speed, step distance, and flagged
  share stats are unavailable, not zero, and with no
  step distance observed the flagged distance share
  is unavailable rather than zero, while a track
  standing still gives a real zero speed and a real
  zero flagged share. Fewer than 30 speed pairs is
  flagged small sample, and consecutive frames are
  not independent observations. Bad input never
  raises: anything that is not a list or tuple of
  frames is treated as no frames, and unusable
  threshold or gap values fall back to their
  defaults.
- In the synthetic test, 40 usable frames half a
  second apart carry 5 tracks each, so 200 entries,
  200 appearances, and 39 consecutive pairs per
  track, 195 speed pairs. Track 1 moves 1 m per
  frame, so 2 m/s, track 2 never moves, track 3
  alternates 2.5 m, so 5 m/s, track 4 alternates
  6 m, so 12 m/s with every pair flagged, and track
  5 alternates 5.5 m, so exactly 11 m/s with no pair
  flagged. Speeds are 39 each of 0, 2, 5, 11, and
  12, so the median is 5 m/s, the mean is 6 m/s, and
  the largest is 12 m/s. Step distances are 39 each
  of 0, 1, 2.5, 5.5, and 6 m, so the median is
  2.5 m, the mean is 3 m, the largest is 6 m, and
  the total is 585 m. Flagged pairs are 39 of 195,
  20 percent, carrying 234 m, 40 percent of all step
  distance, on 1 of 5 tracks, with 39 flagged pairs
  on that track. Edge tests cover a non dict frame, a
  bad players value, and a bad t value excluded and
  counted by cause, duplicate, invalid track,
  invalid position, and unknown team entries
  separated with the duplicate forming no self pair,
  a duplicate timestamp pair and a long gap pair
  counted with no speed, no frames and non list
  input inventing no audit number, all unusable
  frames counted by cause, and a stationary track
  with a real zero speed and flagged share but an
  unavailable flagged distance share.
- The first team card shows the player motion audit
  line for both teams, since the audit is clip wide
  and not per team, with the median, mean, and
  largest implied speed, the flagged share and
  distance, the tracks carrying flagged pairs, the
  excluded pair counts, and the id swap, mapping
  noise, camera movement, no flagged step does not
  prove positions right, stored frame, and other
  stats still use stored positions warnings. CSV
  export includes a player motion audit row.
- Tested on synthetic data only so far: 84 synthetic
  tests pass, up from 80 at v48. Real footage
  verification of player motion is still in progress,
  and no real footage result is claimed for v49.
- Everything from v48 stays: pitch bounds audit,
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
