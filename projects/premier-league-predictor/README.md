# Premier League Match Predictor

Predicts upcoming Premier League matches with win, draw, and loss percentages, expected goals xG, most likely scoreline, top scorelines, and confidence.

Run on Windows: double click run_windows.bat, then open http://127.0.0.1:5007

Data: tries the public Fantasy Premier League API for the next matchweek fixtures, no key needed. Team stats snapshot is after Matchweek 15 on 2026-12-15. If live fetch fails, bundled Matchweek 16 fixtures Dec 19 to 21, 2026 are used and labelled.

Model: Elo style strength from points and goal difference, attack rating from goals scored, defence weakness from goals conceded, home advantage, Poisson goal model for xG and scorelines, logistic calibration blend for win draw loss. This is a transparent statistical model, not a black box and not betting advice. It does not know injuries, confirmed lineups, tactics, weather, or red cards.
