# Radar Cross Section Estimator

Educational estimator for how big simple shapes look to a radar. It uses
basic physical optics approximations, not measured data.

## Run

```
pip install -r requirements.txt
python app.py
```

Open http://127.0.0.1:5015

## What it does

- Shapes: sphere, flat plate, cone, cylinder, trihedral corner reflector
- Band presets L, S, X, and Ku, or any frequency in GHz
- Angle sweep 0 to 90 degrees with a polar plot in dBsm
- Peak RCS, values at 30 and 60 degrees, and detection range scaling
  from the radar equation fourth root law, relative to a 1 m2 target
- Rough public comparison estimates (bird, Cessna class, F-16 class,
  stealth class). These are order of magnitude figures from open
  sources, not classified data.
- Validity note for Rayleigh, resonance, and optical regions

## Formulas

- Sphere (optical region): sigma = pi * r^2
- Flat plate at normal incidence: sigma = 4 * pi * A^2 / lambda^2,
  with cos and sinc falloff as it tilts away
- Cylinder broadside: sigma = 2 * pi * r * L^2 / lambda
- Trihedral corner reflector peak: sigma = 4 * pi * a^4 / (3 * lambda^2)
- Cone: nose-on approximation growing toward broadside
- Detection range factor: (sigma / 1 m2) ^ 0.25

## Honest limits

Real aircraft RCS depends on exact shaping, materials, edge treatment,
frequency, polarization, and aspect. Stealth design works by reflecting
energy away from the radar and absorbing the rest, which is why a flat
plate facing the radar is the worst case and angled surfaces help.
This tool teaches the scaling laws. It does not predict any real
aircraft signature.

## Tests

```
python -m pytest test_rcs.py
```
