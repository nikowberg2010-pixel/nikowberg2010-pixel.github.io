# Orbital Rendezvous Planner

Educational Python and Flask project that plans how a chaser spacecraft
catches a target in a circular Earth orbit.

## The idea

To catch a target ahead of you in the same orbit, you do not speed up.
Speeding up raises your orbit, a higher orbit has a longer period, and you
fall further behind. Real rendezvous works the other way:

1. Drop into a lower phasing orbit. Lower means a shorter period, so you
   gain a few degrees on the target every orbit.
2. Wait until the phase angle is right. The target has to lead by a
   specific angle at burn 1, because it keeps moving during the transfer.
3. Fly a Hohmann transfer back up: burn 1 enters the transfer ellipse,
   burn 2 circularizes at the target orbit.

## Physics

- Circular orbit speed from vis-viva: v = sqrt(mu / r)
- Orbital period from Kepler third law: T = 2 pi sqrt(r^3 / mu)
- Hohmann transfer burns from vis-viva on the transfer ellipse:
  v = sqrt(mu (2/r - 1/a))
- Catch-up rate from the difference in angular rates between the phasing
  orbit and the target orbit
- Required lead angle: 180 degrees minus how far the target travels
  during the transfer

## Inputs and outputs

Inputs: target altitude, how far ahead the target is in degrees, and the
chaser altitude offset (negative means lower, which is how you catch up).

Outputs: burn 1, burn 2, total delta-v, transfer time, catch-up rate in
degrees per orbit, orbits to rendezvous, total time, and the required
lead angle at burn 1.

Presets: ISS rendezvous, GEO satellite servicing, and Hubble style
servicing.

## Honest limits

Educational model only. Circular coplanar orbits, impulsive burns, no
atmospheric drag, no J2 perturbation, no plane change, no relative
navigation errors. Real rendezvous uses detailed force models, ground
tracking, and onboard sensors in the final approach.

## Run it

```
pip install -r requirements.txt
python app.py
```

Then open http://127.0.0.1:5014

## Tests

```
pytest test_rendezvous.py
```
