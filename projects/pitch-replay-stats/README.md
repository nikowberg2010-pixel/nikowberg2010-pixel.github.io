Pitch Replay Stats
==================

Upload a soccer clip, click visible pitch landmarks such as the center
spot, penalty spots, and line crossings, then analyse. You get a 2D pitch
replay, heatmaps, player stats, team stats, manual event tagging, saved
analyses, and CSV export.

Run on Windows by double clicking run_windows.bat, then open
http://127.0.0.1:5000. See README_V14.txt for the v14 upgrade steps.

Distance, speed, space control, and possession are estimates. Possession
means the nearest tracked player was within 4 m of the detected ball, so
a loose ball near a player counts for that team. Team grouping forces
every track, including goalkeepers and the referee, into one of two
colour clusters. Shots, passes, tackles, and similar events are counted
only when you tag them.

## Version 13, 2026-12-23

Pass library and metrics integrated. Detected ball transfers are now
classified by team: same team is a completed pass, other team is an
interception, unknown team stays unknown instead of being guessed.
Each result carries passes plus pass_metrics with attempted, completed,
intercepted, completion percent, average length, and per player and
per team rows. Saved analyses in the history list show pass counts, a
new /api/library endpoint summarises saved games oldest first with a
first to latest trend when at least two exist, and CSV export includes
pass rows. Track ids are per clip, so the library never claims the
same track id is the same person across games. Synthetic tests only,
no real footage result is claimed for v13.

## Version 14, 2026-12-23

Possession sequences. Completed passes are now chained into sequences:
a sequence continues only when the receiver makes the next completed
pass for the same team within 12 seconds. An interception, an unknown
outcome, a different sender, or a longer gap ends it, so chains are
never stitched across a turnover or a stoppage. Each result carries
possession_sequences with sequence count, longest chain, average
passes per sequence, single pass sequences, and per sequence team,
passes, players involved, duration, and signed net x change. CSV
export includes possession sequence rows. Net x change is signed pitch
x only, because attacking direction is not known. Synthetic tests
only, no real footage result is claimed for v14. See README_V14.txt.
Dec 23 update: v15 pass thirds, completed passes by starting pitch third and reaching the high x third. See README_V15.txt. Synthetic tested only.
Dec 23 update: v16 progressive passes, completed passes moving the ball at least 15 metres along pitch x, count and share per team, with attacking direction only claimed when it is supplied. See README_V16.txt. Synthetic tested only.
Dec 23 update: v17 switch of play passes, completed passes shifting the ball at least 20 metres across pitch y, count, share and average lateral shift per team, direction reported only as toward low y or high y because left and right depend on clip orientation. See README_V17.txt. Synthetic tested only.
Dec 23 update: v18 pass length distribution, completed passes bucketed short under 10 m, medium 10 to under 20 m, long 20 to under 35 m, very long 35 m or more, with count, share, per team counts and longest completed pass, because an average hides whether a team plays short combinations or mixes in long diagonals. See README_V18.txt. Synthetic tested only, no real footage result is claimed for v18.
Dec 23 update: v19 pass direction split, every completed pass classed toward high x, toward low x, or sideways by its dominant net movement, count and share per team, with forward and backward reported only when attacking direction is supplied and otherwise left unknown instead of guessed. See README_V19.txt. Synthetic tested only, no real footage result is claimed for v19.
Dec 23 update: v20 pass network, completed passes grouped by ordered sender to receiver pair with distinct and repeat connections, top connection share, per player involvement, and hub track per team and overall, because team totals hide whether play runs through one hub or spreads across the side. See README_V20.txt. Synthetic tested only, no real footage result is claimed for v20.
Dec 23 update: v21 pass tempo, gaps between completed pass start times overall and per team with median gap as the headline, mean and longest gap beside it so stoppage skew stays visible, median tempo in passes per minute for flowing play and clip passes per minute including stoppages, team card line and CSV rows. See README_V21.txt. Synthetic tested only, no real footage result is claimed for v21.
Dec 23 update: v22 penalty box entries, completed passes received inside a penalty box after starting outside it, count, share and low x or high x box split per team, ended in box reported separately so recycling inside the area does not inflate entries, attacking entries only when attacking direction is supplied and otherwise left unknown, team card line and CSV rows. See README_V22.txt. Synthetic tested only, no real footage result is claimed for v22.
Dec 23 update: v23 pass completion by length, attempted passes (completed plus intercepted) in the same short, medium, long, and very long buckets as v18, with completion rate per bucket per team, short versus long plus (20 m or more) drop off in percentage points, unknown outcomes excluded and counted, buckets under five attempts flagged small sample, team card line and CSV rows. See README_V23.txt. Synthetic tested only, no real footage result is claimed for v23.
Dec 23 update: v24 pass completion by direction, attempted passes (completed plus intercepted) classed toward high x, toward low x, or lateral by the same dominant net movement rule as v19, with share of attempts and completion rate per direction per team, forward and backward shares and completion only when attacking direction is supplied and otherwise left unknown instead of guessed, unknown outcomes excluded and counted, no net movement counted separately, directions under five attempts flagged small sample, team card line and CSV rows. See README_V24.txt. Synthetic tested only, no real footage result is claimed for v24.
Dec 23 update: v25 pass completion by starting third, attempted passes (completed plus intercepted) bucketed by the pitch x third the pass starts in, the same 35 m bands as v15, with share of attempts and completion rate per third per team and the high x minus low x completion gap, bands named low x, middle, and high x only because attacking direction is not known, unknown outcomes excluded and counted, thirds under five attempts flagged small sample, team card line and CSV rows. See README_V25.txt. Synthetic tested only, no real footage result is claimed for v25.
Dec 23 update: v26 pass completion by starting channel, attempted passes (completed plus intercepted) bucketed by the lateral channel the pass starts in, three bands across the 68 m pitch width at 22.7 m and 45.3 m, with share of attempts and completion rate per channel per team and the central minus combined wide completion gap, channels named low y wide, central, and high y wide only because clip orientation is not known, unknown outcomes excluded and counted, channels under five attempts flagged small sample, team card line and CSV rows. See README_V26.txt. Synthetic tested only, no real footage result is claimed for v26.
Dec 23 update: v27 pass completion by clip phase, attempted passes (completed plus intercepted) bucketed into the first, middle, and final third of the clip by pass start time, with share of attempts and completion rate per phase per team and the final minus first completion gap, clip phase named as clip time only because a clip can start mid match, so no phase is labelled a half, a minute mark, or fatigue, unknown outcome and untimed passes excluded and counted, phases under five attempts flagged small sample, team card line and CSV rows. See README_V27.txt. Synthetic tested only, no real footage result is claimed for v27.
Dec 23 update: v28 pass streaks, consecutive timed detected completed passes by the same team with no receiver chain and no time limit, longest streak, average streak length, streak length distribution and share of completed passes in streaks of five or more per team, distinct from v14 possession sequences, an interception by either team, a completed pass by the other team, or a timed unknown outcome transfer ends a streak, unknown outcome, untimed and unknown team passes excluded and counted, rows under five streaks flagged small sample, team card line and CSV rows. See README_V28.txt. Synthetic tested only, no real footage result is claimed for v28.
Dec 23 update: v29 pass speed distribution, completed passes bucketed by estimated average ball speed, slow under 5 m/s, medium 5 to under 10 m/s, fast 10 to under 15 m/s, very fast 15 m/s or more, median, mean, fastest and fast plus share per team, speed is straight line release to reception length over detected release to reception time, an average and not peak ball speed, sampled detection timing makes short passes especially noisy, unknown outcome, intercepted and unusable passes excluded and counted, buckets under five passes flagged small sample, team card line and CSV rows. See README_V29.txt. Synthetic tested only, no real footage result is claimed for v29.
Dec 23 update: v31 team stretch, per frame visible player bounding box length (max x minus min x) and width (max y minus min y) with median, mean, extremes, median box area and length to width ratio, share of frames stretched 40 m or more in length, width, or either, and first third against final third median length and width per team, distinct from the plain average width and length and from v30 compactness radius, visible players only so camera crop makes stretch a floor, frames under five visible players excluded and counted, team card line and CSV rows. See README_V31.txt. Synthetic tested only, no real footage result is claimed for v31.
Dec 23 update: v34 teammate support, per frame distance from each visible player to the nearest other visible teammate pooled as player frames per team with median, mean, close support share under 5 m, isolated share over 15 m, and first third against final third median change, distinct from the v30 per frame mean spacing and from v33 opponent pressure, visible players only so an off screen teammate makes every distance an upper bound, support distance is not pass option quality, frames excluded per team under five visible players and counted, team card line and CSV rows. See README_V34.txt. Synthetic tested only, no real footage result is claimed for v34.
Dec 23 update: v35 pitch channel occupancy, visible tracked players pooled as player frames per team across the low y, central, and high y thirds of the 68 m pitch width with count and share per channel and the dominant channel (a tie reported as tied), distinct from v26 pass completion by starting channel, visible players only so the shares describe the visible players and not whole team shape, camera framing biases who is visible toward the ball side, wide channels named low y and high y and never left or right flank because clip orientation is not known, frames excluded per team under five visible players and counted, team card line and CSV rows. See README_V35.txt. Synthetic tested only, no real footage result is claimed for v35.
Dec 23 update: v36 ball side overload, visible tracked players within 15 m of the ball counted per team in frames with a usable ball position where both teams have at least five visible players, with median and mean near count per team, the share of used frames where each team has strictly more players near the ball than the opponent, and the tied share, distinct from v35 channel occupancy and v34 teammate support, visible players only so camera framing follows the ball and loads the ball side, counts near the ball do not prove possession or control, frames with no ball, a bad ball position, or too few visible players on either team excluded and counted by reason. See README_V36.txt. Synthetic tested only, no real footage result is claimed for v36.
Dec 23 update: v37 pitch third occupancy, visible tracked players pooled as player frames per team across the low x, middle, and high x thirds of the 105 m pitch length with count and share per third, the dominant third (a tie reported as tied), and the high x minus low x share gap in percentage points, distinct from v32 centroid thirds, v15 pass thirds, and v35 channel occupancy, visible players only so the shares describe the visible players and not whole team shape or territory, camera framing biases who is visible toward the end play is at, end thirds named low x and high x and never defensive or attacking third because attacking direction is not known, frames excluded per team under five visible players and counted, team card line and CSV rows. See README_V37.txt. Synthetic tested only, no real footage result is claimed for v37.
