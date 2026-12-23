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
