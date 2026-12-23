# Biplane Flight Simulator

Original educational RC biplane simulator inspired by setup-panel flight
simulators: payload bottles, twin motor static thrust, electronics weight
and position, motor on or off, wind speed, direction and gusts, elevator
trim, and throttle.

Outputs weight build-up, thrust to weight, wing loading, stall speed,
liftoff speed, takeoff roll, climb rate, climb gradient and obstacle
clearance, engine-out best glide speed, glide ratio, sink rate and range
from a chosen start altitude, banked turn load factor, turn stall speed,
radius and rate at a chosen bank angle, landing distance over a 15 m obstacle with approach and touchdown speeds and ground roll at a chosen brake friction, service and absolute ceiling estimates capped at 3000 m, CG stability verdict, motor-out
yaw warning, and wind warnings.

Run on Windows: double click run_windows.bat, open http://127.0.0.1:5012
Tests: python -m pytest test_biplane.py

Honest limits: simplified educational model, fixed wing area and CLmax,
simple thrust falloff, no ground effect or slipstream model. Learning
tradeoffs only, not a flight manual for a real aircraft.

Changelog:
Dec 23 update: climb gradient and obstacle clearance estimate. Climb rate alone does not say whether trees at the end of the field are a problem, so the analysis now also reports climb gradient over the ground at 1.3 x stall climb speed, the climb angle, an estimated distance from brake release to clear a 15 m obstacle, and a verdict with a warning under 5 percent. The default setup climbs at about 54.8 percent, roughly 28.7 degrees, and clears 15 m in about 33.0 m including the takeoff roll, which is very steep and typical of a light model with strong twin motors. Estimate only: it ignores the rotation and acceleration transition after liftoff, so real clearance will be a bit worse. Headwind steepens the ground gradient without changing climb rate, and a setup that cannot climb reports no gradient instead of a fake number.

Later Dec 23 update: engine-out best glide estimate. If both motors quit, the analysis now reports best glide speed, maximum glide ratio, sink rate, time aloft, and still-air and wind-adjusted ground range from a glide start altitude input (default 100 m), derived from the fixed drag polar where parasite and induced drag are equal. The default setup glides best at about 38.3 km/h with a 7.14 to 1 ratio and 1.47 m/s sink, reaching about 714.5 m in still air in about 67.9 s, or about 578.8 m over the ground into the default 2 m/s headwind. Extra payload does not change the ratio or still-air range, it only raises glide speed and sink rate so it arrives sooner, which the verdict states. Estimate only: no stopped propeller drag, no turns, and ground range holds the current heading and wind component all the way down, going negative with a warning if the headwind beats glide horizontal speed.

Later Dec 23 update: banked turn estimate. A bank angle input (default 30 degrees, capped at 75) now reports load factor, turn stall speed, turn speed keeping a 1.3 stall margin, turn radius, turn rate, and time for a 180 degree turn, with a warning at 45 degrees and steeper. In a level turn the wing must lift weight divided by cos(bank), so stall speed rises with the square root of load factor, which is the trap in a steep low turn to final flown at a comfortable straight flight speed. The default setup at 30 degrees pulls 1.15 g, stall speed rises from 31.6 to 34.0 km/h, and flying 44.2 km/h gives a 26.6 m radius turn at 26.4 degrees per second, about 6.8 s for 180 degrees. At 60 degrees it pulls 2.00 g and stall speed jumps to 44.7 km/h. Estimate only: level turn, sea level air, fixed CLmax, no power limit, so a real steep turn also needs throttle to hold height.

Later Dec 23 update: landing distance estimate. The analysis now reports approach speed at 1.3 x stall, touchdown speed at 1.15 x stall, touchdown ground speed after wind, air distance descending from a 15 m obstacle at the drag polar glide angle, ground roll integrated in small steps from braking friction (new input, default 0.20) plus aerodynamic drag that fades as speed drops, total landing distance, and a verdict with a tailwind warning. The default setup approaches at about 41.1 km/h, touches down at 36.4 km/h airspeed and 29.2 km/h over the ground into the 2 m/s headwind, and needs about 87.3 m of air distance plus a 12.7 m roll, 100.0 m total, so the obstacle descent is most of the distance. A 3 m/s tailwind stretches the total to about 170.2 m with a 36.0 m roll. Estimate only: no flare float, which adds distance, flat grass, and brake friction is a guess. With no brakes in a strong tailwind it reports that the model will not stop instead of a fake roll distance.

Later Dec 23 update: service and absolute ceiling estimate. Climb rate at sea level does not say how climb fades as air thins, so the analysis now runs the same excess power climb at altitude: true stall and climb speed rise by 1 over sqrt(density ratio), drag at that speed is unchanged, propeller thrust scales with density ratio, and the service ceiling is where climb falls to 0.5 m/s (about the 100 ft/min convention) while the absolute ceiling is where it reaches zero. The search stops at a 3000 m model cap on purpose, because a light model with strong motors extrapolates to absurd altitudes in a simple model, and battery endurance, motor cooling, radio range, visibility, and airspace rules bite long before physics does. The default setup climbs at 5.16 m/s at sea level and is still climbing at 3.38 m/s at the 3000 m cap, so it reports above the cap instead of a fake precise ceiling. Cut throttle to 0.35 and the service ceiling comes down to about 2196 m, at 0.30 throttle it is about 987 m with an absolute ceiling near 2804 m, and 8 bottles of payload pulls it to about 2764 m even at full default throttle. A setup that cannot climb at sea level reports no ceiling. Estimate only, not a clearance to fly high.
