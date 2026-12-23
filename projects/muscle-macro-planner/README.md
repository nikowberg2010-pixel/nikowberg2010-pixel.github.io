# Muscle Macro Planner

Estimate daily calories, protein, carbs and fat for lean muscle gain.
Uses Mifflin St Jeor for resting metabolism, an activity multiplier for
maintenance calories, and a modest surplus based on the chosen gain rate.
Optional weigh in entries let it compare your real weekly trend with the
planned rate and suggest a capped calorie adjustment.

Defaults are set up for a 160 lb athlete aiming for 175 lb. Change the height
to your real height before using the numbers.

Run on Windows by double clicking `run_windows.bat`, then open
http://127.0.0.1:5005 if the browser does not open.

This is a planning estimate, not medical advice. Adjust from weekly average
weight trends, training performance, hunger and how your clothes fit.

Make it yours: log weigh ins for a few weeks, then check whether the trend
adjustment suggestion matches how training and hunger actually feel.

Version: 1.1.0

Changelog:
- 2026-12-23 (1.1.0): Added weigh in trend adjustment. With 3 or more weigh
  ins spanning 14 days, the app fits your weekly rate, compares it with the
  planned rate, and suggests a calorie change capped at 300 a day. Planning
  estimate only, not medical advice.
