# Athlete Operating System

One screen for readiness, sleep, HRV, resting heart rate, training load,
macros, weight trend, and CFA progress. Built for a soccer RB/CB and varsity
swim captain preparing for a service academy, leaning from 160 to 175 lb.

## Run it

Windows: unzip, double click `run_windows.bat`, open http://127.0.0.1:5011

Mac or Linux: `./run_mac_linux.sh`, then open http://127.0.0.1:5011

Needs Python with Flask (`pip install flask`). The run scripts install it.

## How it works

- Readiness score is explainable: sleep duration 30%, HRV vs your baseline
  25%, resting heart rate 15%, sleep quality 10%, soreness 10%, training
  load balance 10%. Every component shows its score and the numbers behind it.
- Daily check-in for sleep, HRV, resting HR, soreness, weight, and macros.
  Type wearable numbers in, or import a CSV.
- CSV import accepts Athlete OS exports and Apple Health style headers
  (Date, Sleep, Heart Rate Variability, Resting Heart Rate, Weight...).
- Training log for soccer, swim, lift, run, and CFA sessions. Load is
  minutes times RPE, with acute to chronic ratio for spike warnings.
- Macro targets for a lean bulk: modest surplus, protein 0.9 g per lb of
  goal weight. Weight trend chart toward 175 lb.
- CFA event progress against strong target marks, plus a template week plan
  balancing soccer, swim, lifting, and CFA work.
- Starts with clearly labeled synthetic demo data. "Reset to my data" clears
  it. Everything is stored in your browser localStorage, nothing uploads.

## Honest limits

Readiness is an estimate from the inputs you enter, not medical advice and
not a wearable replacement. HRV and resting HR are only as good as the
device and the consistency of when you measure. Shoulder pain, dizziness,
or illness beats any score.

## Tests

`node test_core.js` checks readiness math, training load, macros, CFA
progress, CSV import and export round trip, Apple Health style headers,
and demo data.
