Pitch Replay Stats
==================

Upload a soccer clip, click visible pitch landmarks such as the center
spot, penalty spots, and line crossings, then analyse. You get a 2D pitch
replay, heatmaps, player stats, team stats, manual event tagging, saved
analyses, and CSV export.

Run on Windows by double clicking run_windows.bat, then open
http://127.0.0.1:5000. See README_V12.txt for the v12 upgrade steps.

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
