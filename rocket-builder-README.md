# Rocket Builder

A single file browser mini game in `rocket-builder.html`. Pick a nose,
body, material, engine, fins and control system, check the flight
computer numbers, then launch and steer. Physics includes gravity, air
drag that thins with altitude, fuel burning off, and the rocket
equation. Numbers are game scale so a flight fits in about a minute.

Open `rocket-builder.html` in a browser to play. Headless tests for the
flight computer math live in `rocket-builder.test.js` and run with
`node rocket-builder.test.js`.

Changelog:
- 2026-12-23 max-Q: flight computer now predicts peak dynamic pressure
  (max-Q) and the altitude where it hits during the ascent estimate, and
  warns above 60 kPa, with an extreme warning above 100 kPa. Real rockets
  throttle down around max-Q so the airframe is not crushed. The Speed
  demon preset peaks near 142 kPa; Balanced near 42 kPa.
- 2026-12-23 landing estimate: flight computer predicts parachute landing
  speed from dry mass and warns before launch if even a parachute landing
  will be hard or a crash.
Dec 23 update: the flight computer tracks gravity loss and drag loss and warns when they eat a large share of the delta-v budget.
Dec 23 update: propellant mass fraction and wet to dry mass ratio in the flight computer, with a fuel light, balanced, or fuel heavy verdict and a warning when structure dominates. Bands are for this game scale, and the readout notes real orbital rockets are mostly propellant, often near 90 percent.
Dec 23 update: peak g at burnout. Burn time was already shown, so the flight computer now adds what the end of that burn feels like. Thrust is roughly constant while mass falls, so the hardest push comes right before the engine stops, when only dry mass is left. Balanced peaks near 3.4 g, in the range crewed rockets aim for. Solid chaos peaks near 8.7 g and cannot throttle down to cap it. Drag is ignored, so the number is a slight overestimate.
Dec 23 update: burnout state estimate. Thrust to weight already had a verdict and stability already had a score, so the flight computer now adds the estimated speed and altitude at burnout, when the fuel runs out, plus how much altitude coasting after burnout adds to apogee. Balanced burns out near 623 m/s at about 16.0 km and coasts about 16.2 km more to its roughly 32.3 km apogee. Speed demon burns out near 869 m/s, so most of its apogee is coast. Straight line estimate, so steering and wobble change the real numbers. A build that cannot lift off reports no burnout state instead of fake numbers.
Dec 23 update: peak Mach prediction. The flight computer now estimates peak Mach number, the altitude where it happens, and where the rocket first crosses Mach 1, using a standard atmosphere approximation where the speed of sound falls from about 340 m/s at sea level to about 295 m/s at 11 km and holds flat above that, so very high altitude peak Mach is a slight overestimate. Balanced crosses Mach 1 near 4.7 km and peaks near Mach 2.11. Heavy lifter shows why altitude matters, since its roughly 375 m/s burnout speed would be barely supersonic at sea level sound speed but is about Mach 1.27 up where it happens. A build peaking between Mach 0.85 and 1.15 gets a transonic buffeting warning. Straight line estimate, like the rest of the flight computer.
Dec 23 update: aerodynamic heating estimate. The flight computer now estimates peak supersonic nose stagnation temperature, ambient temperature times (1 + 0.2 times Mach squared), and the altitude where it hits, with a warning above 300 degrees Celsius. It is an upper bound for the hottest point on the nose, not the whole skin, and subsonic builds report no supersonic heating instead of a fake number. Balanced peaks near 137 degrees Celsius at about 16.0 km. Speed demon peaks near 324 degrees Celsius and trips the warning. Heavy lifter shows the altitude effect, since it only goes supersonic in freezing air and its nose peak stays near 14 degrees Celsius despite Mach 1.27. Straight line estimate, like the rest of the flight computer.
Dec 23 update: payload mass fraction. The flight computer now shows payload (nose section) mass as a share of liftoff mass, with a verdict against the few percent real orbital rockets manage, and warns when the share passes 12 percent. Balanced carries a 120 kg pointed nose, about 4.1 percent of liftoff mass. Swapping in the crew capsule raises that to 320 kg and about 10.2 percent, a generous share for this game scale, while a steel capsule with no fuel loaded trips the payload heavy warning near 17.9 percent. Material scales the payload like the rest of the structure, so carbon fiber lightens it too.
Dec 23 update: static stability margin in calibers. The flight computer now estimates center of gravity versus center of pressure along the body and reports the gap in body diameters at liftoff and at burnout, since burning fuel moves the gravity center, with a verdict against the 1 to 2 caliber range model rockets aim for and warnings when the margin is marginal or negative. Balanced sits near 1.18 calibers at liftoff and 1.25 at burnout, with the pressure center about 80 percent of the length from the nose versus gravity center about 64 percent. Heavy lifter is near 1.01 calibers, because a wide body measures the same physical gap in bigger calibers. Solid chaos, with no fins, is about minus 3.04 calibers, pressure center ahead of gravity center, which is why it flips. Removing the fins from Balanced also flips the margin negative, while delta fins raise it to about 1.58. Game scale component estimate with assumed part positions and fin force weights, not a Barrowman calculation, so treat the second decimal as decoration and the band as the signal.
