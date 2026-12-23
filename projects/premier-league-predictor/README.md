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

## Version 3, 2026-12-23

Dixon-Coles low score correction. Independent Poisson undercounts 0-0
and 1-1 and overcounts 1-0 and 0-1, because goals in a real match are
not fully independent. The scoreline matrix now gets the standard tau
adjustment on those four scores with rho -0.08, then renormalizes, so
win draw loss, top scorelines, and goal markets all read from the
corrected matrix. Rho is hand picked from the literature, not fitted
to this snapshot, and there is still no backtest, so this is a
modelling correction, not an accuracy claim. Same frozen Dec 15, 2026
snapshot and not betting advice limits as above.
Dec 23 update: v4 win margin chances, home or away by two or more and one goal game, from the same scoreline matrix. No accuracy claim.
Dec 23 update: v5 draw no bet chances and scoreline spread, entropy and effective scorelines from the same matrix, so open matches read wider than tight ones. No accuracy claim.
Dec 23 update: v6 double chance chances, home or draw, away or draw, and home or away, derived from the same scoreline matrix as the other markets, before the logistic blend on headline win draw loss. No accuracy claim, not betting advice.
Dec 23 update: v7 home advantage sensitivity. Each prediction now also reruns the same fixture at a neutral venue, with the 65 point Elo home edge removed and both goal bases set to their geometric mean, and reports the neutral win draw loss split plus how many percentage points of home win chance the home edge assumption is worth for that pairing. It is a sensitivity readout on a hand picked assumption, not a measured home advantage. No accuracy claim, not betting advice.
Dec 23 update: v8 goal timing. Each prediction now also reports the chance the first half stays goalless, which side scores first or nobody does, and the average minute of the first goal when one comes, by treating goals as a Poisson process with a constant scoring rate split by expected goals. Real matches score more late than early, so the constant rate is a stated simplification. No accuracy claim, not betting advice.
Dec 23 update: v9 half time to full time paths. Each prediction now splits expected goals evenly between the halves, treats the halves as independent Poisson counts, and reports the half time state (home lead, level, away lead, most likely half time score), all nine half time to full time paths, how often a side trailing at half time still wins, and how often a half time lead fails to become a win. Arsenal against Manchester United reads 66.4 percent home lead at half time, most likely 1-0, with a comeback win 2.6 percent of the time and a half time lead not won 6.9 percent of the time. Real matches score more late than early and leading sides often sit back, so equal independent halves are a stated simplification, and this readout skips the Dixon-Coles and logistic blend, so its full time split can differ slightly from the headline percentages. No accuracy claim, not betting advice.
Dec 23 update: v10 goal difference distribution. Each prediction now buckets every scoreline by final margin (home by 3 or more, home by 2, home by 1, draw, away by 1, away by 2, away by 3 or more, adding to exactly 100 percent), and reports the expected goal difference, the single most likely margin, and the chance the match is drawn or decided by one goal. Arsenal against Manchester United reads an expected margin of +2.22 goals, most likely margin home by 2 at 22.4 percent, home by 3 or more 41.7 percent, with 34.8 percent of the chance in a draw or one goal game. Read off the same Dixon-Coles corrected matrix as the other markets, before the logistic blend, and the matrix stops at 7 goals a side so the 3 or more buckets are slightly understated for very open matches. No accuracy claim, not betting advice.
Dec 23 update: v11 total goals distribution. Each prediction now buckets every scoreline by total goals in the match (0, 1, 2, 3, 4, and 5 or more, adding to exactly 100 percent), and reports the expected total, the single most likely total, and the low scoring (0 or 1 goal) and high scoring (4 or more) shares, since one over 2.5 line hides whether a match is mostly 2 or 3 goal games or swings between 0 and 5. Arsenal against Manchester United reads an expected total of 3.34 goals, most likely total 3 at 22.1 percent, low scoring 14.5 percent, 5 or more goals 24.9 percent. Read off the same Dixon-Coles corrected matrix as the other markets, before the logistic blend, and the matrix stops at 7 goals a side so the 5 or more bucket is slightly understated for very open matches. No accuracy claim, not betting advice.
Dec 23 update: v12 result type breakdown. Each prediction now splits every scoreline into home win to nil, home win conceding, goalless draw, score draw, away win conceding, and away win to nil, adding to exactly 100 percent, and names the most likely result type, since headline win draw loss hides whether a win is a shutout or a shootout and whether a draw is goalless or a score draw. Arsenal against Manchester United reads most likely a home win to nil at 53.2 percent, home win conceding 30.1 percent, score draw 8.4 percent, goalless draw 3.8 percent, away win conceding 2.4 percent, away win to nil 2.1 percent. Read off the same Dixon-Coles corrected matrix as the other markets, before the logistic blend, so its win and draw totals can differ slightly from the headline percentages. No accuracy claim, not betting advice.
Dec 23 update: v13 lead path. Expected points were already in the model since v2 (Arsenal against Manchester United reads 2.62 to 0.26), so this adds who leads at some point instead: how often each side ever trails, how often both sides lead in the same match, how often a win comes from behind, and how often a win is wire to wire, by counting every goal order for each final score as equally likely and weighting by the Dixon-Coles corrected matrix. Arsenal against Manchester United reads home trailing at some point 17.6 percent of the time, away 88.8 percent, both sides leading 10.2 percent, a home win from behind 8.4 percent against a wire to wire home win 67.3 percent. Real goal order is not random, leading sides sit back and trailing sides push, so equal orders are a stated simplification, read before the logistic blend. No accuracy claim, not betting advice.
