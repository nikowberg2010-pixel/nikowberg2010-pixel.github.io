# Sleep Calculator

Plan bedtime from a wake up time, or wake up time from a bedtime, using
90 minute sleep cycles plus time to fall asleep. Includes a recommended
option for teens, wind down and caffeine cutoff times, and a sleep log with
sleep debt and duration consistency analysis against your target. The log
also compares hours slept on nights you rated rested against nights you
rated poor, once enough nights are rated. Log optional bed and wake times and
it also estimates social jetlag from the sleep midpoint shift between
weekday and weekend nights. It also reports wake time regularity:
typical wake up time, typical swing in minutes, and the earliest to
latest spread, using circular clock handling so times either side of
midnight compare correctly. The plan also suggests a nap window from
the recommended wake and bed times, with latest start times for a
short 20 minute nap and a full 90 minute cycle nap. With bed and wake
times logged it also estimates sleep efficiency, the share of time in
bed spent asleep, with average minutes awake in bed. It also fits a
trend line to the sleep midpoint of each timed night to show whether
sleep timing is drifting earlier or later, in minutes per day, with
the trend extended a week past the last logged night. It also reports
bedtime regularity alongside wake time regularity: typical bedtime,
typical swing in minutes, and the earliest to latest spread, with
circular handling so bedtimes either side of midnight compare
correctly. It also intersects the bed to wake windows to
find the core stretch every timed night shares, as hours and as a
percent of the average window, with midnight handled correctly and
bedtimes before noon treated as after midnight. The core window is
time in bed, not proven time asleep. It also reports the sleep
duration distribution: median night, the middle half from first to
third quartile, and how many nights fall in each hourly band from
under 6 hours to 9 hours or more, so one long catch up night cannot
hide a short typical night. The social jetlag readout also breaks
the weekend midpoint shift into its bedtime and wake time halves,
so it is clear whether a later weekend clock comes from staying
up later, sleeping in later, or both, with the change in time in
bed. It also reports target streaks: the longest run of consecutive
nights meeting the target, the longest run under it, and the streak
ending on the latest logged night, with a missing date breaking a
run, so short nights in a block read differently from short nights
scattered between full ones. It also reports night to night
variability from successive differences between back to back
nights: average and median absolute change, the biggest jump up
and down with dates, and how often duration changes by an hour
or more against staying within half an hour, with missing dates
breaking pairs. Descriptive only. It also turns the
net sleep debt into a repayment plan: the extra sleep a night
needed to clear the shortfall evenly over 3, 7 or 14 nights with
finish dates, and how many nights clearing it takes at half an
hour or a full hour extra a night, with a plain verdict. Extra
sleep does not literally repay a shortfall hour for hour.
Planning summary only, not medical advice.

Run on Windows by double clicking `run_windows.bat`, then open
http://127.0.0.1:5004 if the browser does not open.

Make it yours: log two weeks of sleep, compare rested scores with bedtime,
and adjust the cycle length or latency to match your own data.

Version: 1.15.0

Changelog:
- 2026-12-23 (1.15.0): Sleep log now reports a debt repayment
  plan. The capped catch up suggestion only spreads a shortfall
  over 3 nights, which can hide how unrealistic that pace is, so
  the same arithmetic debt is priced over 3, 7 and 14 nights and
  the other way around, as nights needed at half an hour or a
  full hour extra a night, with finish dates counted from the
  night after the latest logged night and a plain verdict. Seven
  synthetic 8 hour nights against a 9 hour target leave a 7 hour
  shortfall, which takes 2.33 extra hours a night for 3 nights,
  1.0 for 7 nights, or 0.5 for 14 nights, and a 21 hour shortfall
  is called too much for two weeks instead of promising a fix.
  Nights ahead of target in total need no plan, and it needs at
  least 3 logged nights. Extra sleep does not literally repay a
  shortfall hour for hour. Planning summary only, not medical
  advice. Tests: 33 passed.
- 2026-12-23 (1.14.0): Sleep log now reports night to night
  variability from successive differences between consecutive
  calendar nights, because duration stdev ignores order and a
  steady slide can score like a nightly zigzag. It gives the
  mean and median absolute change, the largest increase and
  decrease with their dates, and the percent of pairs changing
  by an hour or more against staying within half an hour, with
  a plain verdict. A missing date breaks a pair and it needs
  at least 3 consecutive pairs. On a synthetic zigzag week
  (7, 10, 9, 7, 10, 9, 9 hours) the mean absolute change is
  1.67 hours, the median 1.5 hours, 83.3 percent of pairs
  change by an hour or more, and the verdict is big night to
  night swings, while a steady synthetic week averages 0.15
  hours of change. A big jump up after a short night can be
  ordinary catch up. Descriptive only, planning summary only,
  not a medical measure. Tests: 31 passed.
- 2026-12-23 (1.13.0): Sleep log recovery pattern (recorded
  here after the fact, it shipped in the previous run). The
  night after a short night is compared with the night after
  a night meeting the target, with missing dates breaking
  pairs. In the synthetic example the night after a short
  night averaged 10.0 hours and met the target 100 percent of
  the time, against 8.5 hours after a night meeting the
  target. Descriptive only, planning summary only, not a
  medical measure.
- 2026-12-23 (1.12.0): Sleep log now reports target streaks: the
  longest run of consecutive calendar nights meeting the target,
  the longest run under it, each with start and end dates, and the
  streak ending on the latest logged night, with a plain verdict
  on whether short nights come in a block or are scattered. A
  missing date breaks a run, a night exactly on target counts as
  meeting it, and ties keep the earliest run. Needs at least 3
  nights. Descriptive only, planning summary only, not a medical
  measure.
- 2026-12-23 (1.11.0): The social jetlag readout now breaks the
  weekday against weekend sleep midpoint shift into its two
  halves. Typical bedtime and wake time are averaged on the 24
  hour circle for each side, so times either side of midnight
  compare correctly, and each shift contributes about half of
  itself to the midpoint shift. It names what drives the shift,
  mostly the later bedtime, mostly the later wake time, both
  moving together, or the two pulling in opposite directions,
  and shows average time in bed on each side with the
  difference. Time in bed is bed to wake time, not proven time
  asleep. Descriptive only, planning summary only, not a
  medical measure.
- 2026-12-23 (1.10.0): Sleep log now reports the sleep duration
  distribution: median night, first and third quartiles with the
  interquartile range, and counts and percents in descriptive hour
  bands (under 6, 6 to under 7, 7 to under 8, 8 to under 9, and
  9 hours or more), with a plain verdict on the typical night
  against the target. Nights exactly on a boundary count in the
  higher band. Needs at least 5 nights. The bands are descriptive
  only, not health thresholds. Planning summary only, not a
  medical measure.
- 2026-12-23 (1.9.0): Sleep log now reports the core sleep window,
  the stretch every timed night shares, from intersecting the bed to
  wake windows on a noon to noon timeline so midnight needs no
  special case. It gives core start and end, core hours, percent of
  the average window, and a plain verdict. Needs at least 3 timed
  nights. Time in bed, not proven time asleep, and bedtimes before
  noon are treated as after midnight. Planning summary only, not a
  medical measure.
- 2026-12-23 (1.8.0): Sleep log now reports bedtime regularity
  alongside wake time regularity. From the logged bedtimes it gives
  the typical bedtime (circular mean), typical swing in minutes,
  earliest to latest spread, and a plain verdict from very regular
  to very irregular. Bedtimes either side of midnight read as
  minutes apart, not almost a day. Needs at least 3 timed nights.
  Planning summary only, not a medical measure.
- 2026-12-23 (1.7.0): Sleep log now reports sleep timing drift. A least
  squares line through the sleep midpoint of each timed night gives the
  drift in minutes per day, the total shift over the logged span, and
  where the midpoint would sit if the trend kept up for another week.
  Midpoints are unwrapped across midnight. Needs at least 4 timed
  nights. The projection is the recent trend extended, not a
  prediction. Planning summary only, not a medical measure.
- 2026-12-23 (1.6.0): Sleep log now estimates sleep efficiency from
  timed nights: hours asleep divided by time in bed from the logged bed
  and wake times, weighted by totals, with average minutes awake in bed
  and a verdict against the commonly cited 85 percent mark. Nights
  where hours asleep exceed time in bed are excluded and counted.
  Needs at least 3 usable timed nights. Planning summary only, not a
  medical measure.
- 2026-12-23 (1.5.0): Added a nap timing suggestion to the plan. The
  window opens about 6 hours after the recommended wake time and a nap
  should end at least 6 hours before the recommended bedtime, with
  latest start times for a 20 minute nap and a 90 minute cycle nap.
  Planning summary only, not medical advice, and a nap does not replace
  a full night of sleep.
- 2026-12-23 (1.4.0): Sleep log now reports wake time regularity from
  the logged wake times: circular mean wake up time, standard deviation
  in minutes, shortest arc spread from earliest to latest, and a plain
  verdict from very regular to very irregular. Needs at least 3 timed
  nights. Planning summary only, not a medical measure.
- 2026-12-23 (1.3.0): Sleep log now accepts optional bed and wake times
  and estimates social jetlag, the shift in sleep midpoint between
  weekday and weekend nights, averaging clock times correctly across
  midnight. Planning summary only, not a medical measure.
- 2026-12-23 (1.2.0): Sleep log now reports a rested score pattern: average
  rested rating, and average hours on nights rated 4 or 5 versus nights
  rated 1 or 2. It needs at least 5 rated nights before it says much, and
  it is a pattern in your own log, not a medical measure.
- 2026-12-23 (1.1.0): Sleep log now reports sleep debt against the target,
  nights meeting target, duration consistency, trend versus the previous
  window, and a capped catch up suggestion. Planning summary only, not a
  medical measure.
Dec 23 update: weekday against weekend night comparison in the sleep log. Planning summary only, not a medical measure.
Dec 23 update: optional bed and wake times in the log now estimate social jetlag from the weekday against weekend sleep midpoint shift. Planning summary only, not a medical measure.
Dec 23 update: wake time regularity in the sleep log, with typical wake up time, swing in minutes, and earliest to latest spread. Planning summary only, not a medical measure.
Dec 23 update: nap timing suggestion with a window from the recommended wake and bed times and latest start times for short and full cycle naps. Planning summary only, not medical advice.
Dec 23 update: sleep efficiency estimate from timed log nights, share of time in bed asleep with minutes awake in bed. Planning summary only, not a medical measure.
Dec 23 update: sleep timing drift in the sleep log, minutes per day the sleep midpoint is sliding earlier or later, with the trend extended a week. Planning summary only, not a medical measure.
Dec 23 update: bedtime regularity in the sleep log, with typical bedtime, swing in minutes, and earliest to latest spread across midnight. Planning summary only, not a medical measure.
Dec 23 update: core sleep window in the sleep log, the stretch every timed night shares, across midnight. Planning summary only, not a medical measure.
Dec 23 update: sleep duration distribution in the sleep log, with median night, quartiles, and hour bands so a long catch up night cannot hide a short typical night. Planning summary only, not a medical measure.
Dec 23 update: social jetlag breakdown splitting the weekend midpoint shift into bedtime and wake time halves across midnight, naming what drives the shift. Descriptive only, planning summary only, not a medical measure.
Dec 23 update: target streaks in the sleep log, longest runs of nights meeting and missing the target plus the current streak, with missing dates breaking a run. Descriptive only, planning summary only, not a medical measure.
Dec 23 update: recovery pattern in the sleep log comparing the night after a short night with the night after a night meeting the target, with missing dates breaking pairs. Descriptive only, planning summary only, not a medical measure.
Dec 23 update: night to night variability in the sleep log from successive differences between back to back nights, with average and median absolute change, biggest jump up and down, and missing dates breaking pairs. Descriptive only, planning summary only, not a medical measure.
Dec 23 update: sleep debt repayment plan pricing the shortfall over 3, 7 and 14 nights and at half hour and full hour paces, with finish dates and a plain verdict. Planning summary only, not medical advice.
