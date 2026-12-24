# Muscle Macro Planner

Estimate daily calories, protein, carbs and fat for lean muscle gain.
Uses Mifflin St Jeor for resting metabolism, an activity multiplier for
maintenance calories, and a modest surplus based on the chosen gain rate.
Optional weigh in entries let it compare your real weekly trend with the
planned rate and suggest a capped calorie adjustment. Set your training
days per week and it also gives training day and rest day targets that keep
the same weekly average, with protein and fat steady and carbs carrying the
difference. It also gives a fiber target and a water intake range,
with extra water on training days. It also reports protein, carbs and
fat in grams per kg of body weight, with protein shown against a
general 1.6 to 2.2 g per kg guidance range. It also reports the
calorie split percent by macro, with a sanity check that the macro
calories from the general 4, 4 and 9 kcal per gram factors add up to
the reported daily total and the percents add to 100 within rounding.
It also splits the day meal by meal: carbs and fat follow a meal size
template for the chosen meal count while protein stays even, and the
meal grams and calories add up to the daily totals exactly. It also
projects dynamically: maintenance moves as weight changes, so it gives
check in milestones every 5 lb with the calories that keep the planned
rate there, plus a fixed calorie simulation showing how progress slows
and where it would stall. It also judges the planned rate of change as
a percent of body weight per week against a general sensible range,
so the same lb per week reads differently at different body weights.
It also prices the same plan at every
activity level, since the activity multiplier is the roughest input,
with protein and fat held fixed and carbs absorbing the difference,
so the one step swing shows the size of that guess. It also shows
the weekly grocery scale: one week of calories, protein, carbs, fat
and fiber at exactly 7 times the reported daily numbers, plus rough
food equivalents for scale only, such as the weekly protein as
cooked chicken breast, the carbs as dry rice, and the fat as olive
oil, clearly labeled as rough estimates and not a shopping list.
It also checks protein meal by meal against a rough general
target of about 0.4 g per kg of body weight per meal, with the
gap for each meal, how many meals meet it, and the extra protein
every meal hitting it would take, so adding meals spreading the
same daily protein too thin is visible. It also estimates leucine
per meal, assuming leucine is about 8 percent of protein, with the
smallest meal also shown across a 6.5 to 10 percent source range
because the real amount depends on the foods eaten, and compares
each meal with a rough general reference point of about 2.5 g a
meal from adult research. That reference is not a requirement and
not a target proven for teenagers. It also shows a maintenance
uncertainty band, an illustrative plus or minus 10 percent on
the maintenance estimate, with the calorie and carb range that
would keep the same planned rate across the band and the rate
today's calories would imply at either end. That band is not a
confidence interval. It also previews maintaining the goal
weight once the surplus or deficit stops: maintenance calories
and protein, carbs, fat, fiber and water at the target weight
with the same formulas, against today's plan. General
information only, not medical advice.

Defaults are set up for a 160 lb athlete aiming for 175 lb. Change the height
to your real height before using the numbers.

Run on Windows by double clicking `run_windows.bat`, then open
http://127.0.0.1:5005 if the browser does not open.

This is a planning estimate, not medical advice. Adjust from weekly average
weight trends, training performance, hunger and how your clothes fit.

Make it yours: log weigh ins for a few weeks, then check whether the trend
adjustment suggestion matches how training and hunger actually feel.

Version: 1.15.0

Changelog:
- 2026-12-23 (1.15.0): Added a goal weight macro preview. The
  dynamic projection shows calories that keep the planned rate
  at each milestone, but not what eating looks like once the
  goal weight is reached and the surplus or deficit stops. This
  previews maintenance at the target weight with the same
  height, age, activity and macro formulas, plus fiber and
  water at the new weight, with deltas against today's plan. On
  the default plan, gaining 160 to 175 lb on 3349 calories,
  maintaining 175 lb is estimated at 3294 maintenance calories
  and 3291 preview calories with 158 g protein, 460 g carbs and
  91 g fat, which is 58 calories under the gaining plan because
  the surplus stops even though maintenance rose by 122. On a
  cut the preview sits above the cutting calories instead. Same
  inputs are assumed, which will not all hold, and body
  composition at the goal weight is unknown, so it is a preview
  to recheck on arrival. It shows in the results and the CSV
  export. General information only, not medical advice.
  Tests: 34 passed.
- 2026-12-23 (1.14.0): Added a maintenance uncertainty band.
  Maintenance is estimated, not measured, so an illustrative
  plus or minus 10 percent band is put on it, with the calorie
  range that would keep the same surplus or deficit at each
  end, the carbs that range implies with protein and fat held
  fixed, and the rate today's calories would imply if
  maintenance really sat at either end. On the default plan
  maintenance is estimated at 3172 calories, the band runs
  2854 to 3489, keeping the planned 0.35 lb a week gain across
  it takes 3030 to 3660 calories (390 to 548 g carbs), and
  today's 3349 calories imply about 0.99 lb a week gained at
  the low end or 0.28 lb a week lost at the high end. The band
  is an illustration of the size of the guess, not a confidence
  interval, and the truth can sit outside it. Weigh in trends
  are how the guess gets corrected. It shows in the results
  and the CSV export. General information only, not medical
  advice. Tests: 32 passed.
- 2026-12-23 (1.13.0): Added isocaloric macro swap options
  (recorded here after the fact, it shipped in the previous
  run). Every pairwise protein, carbs and fat trade is priced
  at unchanged daily calories, with resulting grams, protein
  per kg and calorie split, and infeasible trades flagged. On
  the default plan trading 100 kcal of carbs for protein gives
  183 g protein at 2.52 g per kg, and all 6 options hold 3349
  calories exactly. General information only, not medical
  advice.
- 2026-12-23 (1.12.0): Added a leucine estimate per meal. It
  assumes leucine is about 8 percent of protein, a rough figure
  for mixed animal protein sources, and gives the estimate for
  every meal, the daily and average per meal amounts, and how
  many meals reach a rough general reference point of about
  2.5 g a meal from adult research. The smallest meal is also
  shown across a 6.5 to 10 percent range, since many plant
  sources run lower and whey runs higher, so the source
  uncertainty stays visible. It shows in the results and the CSV
  export. The reference point is not a requirement and not a
  target proven for teenagers, and the daily protein total
  matters more. General information only, not medical advice.
- 2026-12-23 (1.11.0): Added a per meal protein target check.
  Each meal in the split is checked against a rough general
  target of about 0.4 g of protein per kg of body weight per
  meal, with the gap in grams for every meal, how many of the
  chosen meals meet it, the smallest meal, and the extra
  protein every meal hitting the target would take on top of
  the daily total. Because protein is split evenly, too many
  meals spread the same daily protein thin and every meal
  misses together, which the check now shows instead of only
  averaging. It shows in the results and the CSV export. The
  target is a comparison point, not a requirement for every
  meal, and the daily total matters more. General information
  only, not medical advice.
- 2026-12-23 (1.10.0): Added a weekly grocery scale readout. One
  week of the plan is shown at exactly 7 times the reported daily
  calories, protein, carbs, fat and fiber, so it reconciles with
  the daily plan. Rough food equivalents put that scale in plain
  terms, as if one food supplied each whole macro: cooked chicken
  breast at about 31 g protein per 100 g, dry rice at about 80 g
  carbs per 100 g, and olive oil at about 14 g fat per tablespoon.
  The equivalents are rough estimates for scale only, not a
  shopping list and not a suggestion to eat one food per macro. It
  shows in the results and the CSV export. General information
  only, not medical advice.
- 2026-12-23 (1.9.0): Added an activity level sensitivity check. The
  same plan is priced at every activity level with protein and fat
  held fixed and carbs absorbing the difference, showing maintenance,
  calories and the change from the current plan at each level, plus
  the one step swing as the rough uncertainty in the activity guess.
  It shows in the results and the CSV export. General information
  only, not medical advice.
- 2026-12-23 (1.8.0): Added a rate of change verdict. The planned
  rate is shown in lb per week and per month and as a percent of
  body weight per week, now and at target weight, and judged against
  a general sensible range of about 0.25 to 0.5 percent of body
  weight per week for gaining (0.5 to 1 percent for a cut). It shows
  in the results and the CSV export. General information only, not
  medical advice, with an under 18 growth note.
- 2026-12-23 (1.7.0): Added a dynamic projection. Maintenance is
  recalculated as weight changes, with check in milestones every 5 lb
  showing maintenance and the calories that keep the planned rate at
  that weight. A week by week simulation at today's fixed calories
  shows the slower honest timeline, weight after 12 weeks, and the
  equilibrium weight where progress would stall. It shows in the
  results and the CSV export. General information only, not medical
  advice.
- 2026-12-23 (1.6.0): Added a meal by meal split template. Carbs and
  fat follow a meal size template for the chosen meal count (25, 30, 30
  and 15 percent for 4 meals) while protein is split evenly so each meal
  stays near the per meal protein target. Grams are allocated by
  largest remainder and meal calories are derived from those grams, so
  meals add up to the daily totals exactly. It shows in the results and
  the CSV export. General information only, not medical advice.
- 2026-12-23 (1.5.0): Added calorie split percent by macro with a
  reconciliation sanity check. Protein, carbs and fat calories use the
  general 4, 4 and 9 kcal per gram factors, the check confirms they add
  up to the reported daily calories and the percents add to 100 within
  rounding, and the gap from the pre rounding calorie target is shown.
  It appears in the results and the CSV export. Planning summary only,
  not medical advice.
- 2026-12-23 (1.4.0): Added macros per kg of body weight. Protein,
  carbs and fat are reported in grams per kg of current body weight,
  and protein is shown as below, within or above a general 1.6 to
  2.2 g per kg guidance range. General information only, not medical
  advice and not a prescription.
- 2026-12-23 (1.3.0): Added fiber and water targets. Fiber is about
  14 grams per 1000 calories with a per meal split, and water is the
  middle of a 30 to 40 ml per kg range plus about 500 ml on training
  days. General guidance only, not medical advice.
- 2026-12-23 (1.2.0): Added training day and rest day targets based on
  training days per week. The two days sit 400 calories apart around the
  daily target so the weekly average stays the same, protein and fat do not
  change, and carbs absorb the difference. Planning estimate only, not
  medical advice.
- 2026-12-23 (1.1.0): Added weigh in trend adjustment. With 3 or more weigh
  ins spanning 14 days, the app fits your weekly rate, compares it with the
  planned rate, and suggests a calorie change capped at 300 a day. Planning
  estimate only, not medical advice.
Dec 23 update: protein spread check per meal against the roughly 0.4 grams per kilogram target.
Dec 23 update: fiber target per day and per meal plus a water intake range with extra on training days. General guidance only, not medical advice.
Dec 23 update: protein, carbs and fat in grams per kg of body weight, with protein shown against a general 1.6 to 2.2 g per kg guidance range. General information only, not medical advice.
Dec 23 update: calorie split percent by macro with a sanity check that macro calories reconcile with the reported daily total. Planning summary only, not medical advice.
Dec 23 update: meal by meal split template with even protein and meal size carbs and fat, reconciling exactly to daily totals. General information only, not medical advice.
Dec 23 update: dynamic projection with 5 lb check in milestones, fixed calorie timeline, and equilibrium weight where progress stalls. General information only, not medical advice.
Dec 23 update: rate of change verdict as a percent of body weight per week against a general sensible range. General information only, not medical advice.
Dec 23 update: activity level sensitivity check pricing the same plan at every activity level, with the one step swing as the uncertainty band. General information only, not medical advice.
Dec 23 update: weekly grocery scale readout with weekly totals at 7 times the daily plan and rough food equivalents for scale only, not a shopping list. General information only, not medical advice.
Dec 23 update: per meal protein target check against about 0.4 g per kg per meal, with the gap for each meal and the extra protein every meal hitting it would take. General information only, not medical advice.
Dec 23 update: leucine estimate per meal at an assumed 8 percent of protein, with a 6.5 to 10 percent source range and a rough 2.5 g general reference point that is not a requirement. General information only, not medical advice.
Dec 23 update: isocaloric macro swap options pricing every pairwise protein, carbs and fat trade at unchanged daily calories, with resulting grams, protein per kg and calorie split, and infeasible trades flagged. General information only, not medical advice.
Dec 23 update: maintenance uncertainty band putting an illustrative plus or minus 10 percent on the maintenance estimate, with the calorie and carb range that keeps the planned rate and the implied rate at either end. Not a confidence interval. General information only, not medical advice.
Dec 23 update: goal weight macro preview estimating maintenance calories and macros at the target weight once the surplus or deficit stops, against today's plan. General information only, not medical advice.
