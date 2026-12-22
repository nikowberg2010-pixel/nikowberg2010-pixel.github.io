# Constellation Coverage Planner

How many satellites, at what altitude and inclination, does it take to keep
a place on Earth covered? Set altitude, inclination, satellite count,
orbital planes, minimum elevation angle, and a ground site latitude. The
planner computes each satellite footprint, instant Earth coverage, whether
the site can expect continuous coverage, and a revisit gap estimate.

## Run

Windows: double click `run_windows.bat`, then open http://127.0.0.1:5016

Any system:

    pip install -r requirements.txt
    python app.py

## Physics and geometry

- Footprint central angle: lambda = acos((Re / (Re + h)) cos E) - E, where
  E is the minimum elevation angle a ground user needs.
- Footprint ground radius: Re times lambda.
- Orbital period from Kepler: T = 2 pi sqrt(a^3 / mu).
- One satellite covers a spherical cap, fraction (1 - cos lambda) / 2 of
  Earth. Instant coverage upper bound is satellite count times that
  fraction, capped at 100 percent.
- Overlap adjusted estimate uses 1 - exp(-N times cap fraction), the result
  for randomly placed footprints. A well phased Walker constellation lands
  between the adjusted estimate and the upper bound.
- Continuous coverage estimate checks whether the footprint diameter
  bridges both the along track spacing inside a plane and the cross track
  spacing between planes at the site latitude, and whether the site is
  inside inclination plus footprint reach.

## Presets

- GPS like: 20200 km, 55 degrees, 24 satellites, 6 planes.
- Iridium like: 780 km, 86.4 degrees, 66 satellites, 6 planes.
- Starlink like: 550 km, 53 degrees, 1584 satellites, 72 planes,
  25 degree minimum elevation.
- Missile warning LEO: 1200 km, 87 degrees, 28 satellites, 7 planes.

## Honest limits

Instant coverage is an upper bound. Footprints overlap, and whether a
specific site is covered at a specific minute depends on orbital phasing,
which this planner does not simulate. Continuous coverage and revisit gap
are geometry estimates for trade studies, the first pass before a full
simulation. Cost, launch mass, link budget, and ground station geometry
are not modeled.

## Tests

    python -m pytest test_coverage.py
