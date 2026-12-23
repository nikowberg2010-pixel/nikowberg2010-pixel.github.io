# Premier League Match Predictor

Predicts upcoming Premier League matches with win, draw, and loss percentages, expected goals xG, most likely scoreline, top scorelines, and confidence.

Run on Windows: double click run_windows.bat, then open http://127.0.0.1:5007

Data: tries the public Fantasy Premier League API for the next matchweek fixtures, no key needed. Team stats snapshot is after Matchweek 15 on 2026-12-15. If live fetch fails, bundled Matchweek 16 fixtures Dec 19 to 21, 2026 are used and labelled.

Model: Elo style strength from points and goal difference, attack rating from goals scored, defence weakness from goals conceded, home advantage, Poisson goal model for predicted goals and scorelines, logistic blend for win draw loss. The blend weights are hand picked, not trained or backtested, and the same goals data feeds several features. Team stats stay frozen at the Dec 15, 2026 snapshot even when fixtures come live, so predictions get staler every week until the table is updated. Expected goals here means model predicted goals, not shot based xG. This is a transparent statistical model, not a black box and not betting advice. It does not know injuries, confirmed lineups, tactics, weather, or red cards.

## Version 2, 2026-12-23

Added goal markets derived from the Poisson scoreline matrix: both
teams to score, over and under 2.5 goals, clean sheet chances, and
expected points. They are computed before the logistic blend, so they
stay consistent with the top scorelines. Team name lookup now ignores
case and extra spacing, so man city and MAN CITY both resolve. Same
honest limits as above: hand picked weights, frozen Dec 15 snapshot,
not betting advice.
