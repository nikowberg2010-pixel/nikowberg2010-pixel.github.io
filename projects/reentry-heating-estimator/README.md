# Reentry Heating Estimator

How hot does a capsule heat shield get coming home from the Moon, and why
does the shape of the capsule matter so much? This project simulates a
ballistic atmospheric entry and estimates stagnation point heating with
the Sutton-Graves correlation.

## Run it

Windows: double click `run_windows.bat`, or:

```
pip install -r requirements.txt
python app.py
```

Then open http://127.0.0.1:5013

## The physics

Stagnation point convective heating:

```
q = k * sqrt(rho / Rn) * V^3
```

q is in W/cm^2, rho is atmospheric density in kg/m^3, Rn is nose radius in
metres, V is velocity in m/s. The constant k is 1.7415e-8 for Earth air
and 1.9027e-8 for Mars carbon dioxide, in those units. Sutton and Graves
published this correlation in 1971.

The trajectory is a ballistic (no lift) point mass entry integrated over
time through an exponential atmosphere. Drag deceleration is
rho * V^2 / (2 * beta), where beta is the ballistic coefficient,
mass / (Cd * area). Gravity varies with altitude and planet curvature is
included.

Outputs: peak heating in W/cm^2, total heat load in J/cm^2, peak g, time
and altitude of peak heating, a heating versus time chart, and a heat
shield material comparison.

## Presets

- Orion lunar return, about 11 km/s
- Apollo lunar return, about 11 km/s
- LEO return from station orbit, 7.8 km/s
- Mars entry, rover class capsule

## Honest limits

This is an educational estimator, not flight design software. It covers
convective stagnation heating only. It leaves out radiative heating,
which is significant at lunar return speeds, turbulent heating, lift,
guidance, ablation shape change, and heating anywhere except the
stagnation point. The atmosphere is a simple exponential fit. Heat shield
material limits shown in the app are approximate, order of magnitude
educational values, because real limits depend on thickness, bondline
temperature, and vehicle design.

## Things to try

- Steepen the entry angle. Peak heating and g climb, total heat load falls.
- Increase the nose radius. Peak heating drops. Blunt bodies survive.
- Compare lunar return with LEO return. Heating scales with velocity
  cubed, so 11 km/s is a different world from 7.8 km/s.
- Run the Mars preset. The air is thin, so the capsule barely slows down
  high up and heating peaks much lower and later.

## Tests

```
python test_reentry.py
```

Ballistic entry also overstates peak g compared with a real lifting
capsule. Orion flies a guided skip entry and keeps crew loads far below
the ballistic number this model reports.
