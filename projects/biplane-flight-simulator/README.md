# Biplane Flight Simulator

Original educational RC biplane simulator inspired by setup-panel flight
simulators: payload bottles, twin motor static thrust, electronics weight
and position, motor on or off, wind speed, direction and gusts, elevator
trim, and throttle.

Outputs weight build-up, thrust to weight, wing loading, stall speed,
liftoff speed, takeoff roll, climb rate, CG stability verdict, motor-out
yaw warning, and wind warnings.

Run on Windows: double click run_windows.bat, open http://127.0.0.1:5012
Tests: python -m pytest test_biplane.py

Honest limits: simplified educational model, fixed wing area and CLmax,
simple thrust falloff, no ground effect or slipstream model. Learning
tradeoffs only, not a flight manual for a real aircraft.

Changelog:
Dec 23 update: climb gradient and obstacle clearance estimate. Climb rate alone does not say whether trees at the end of the field are a problem, so the analysis now also reports climb gradient over the ground at 1.3 x stall climb speed, the climb angle, an estimated distance from brake release to clear a 15 m obstacle, and a verdict with a warning under 5 percent. The default setup climbs at about 54.8 percent, roughly 28.7 degrees, and clears 15 m in about 33.0 m including the takeoff roll, which is very steep and typical of a light model with strong twin motors. Estimate only: it ignores the rotation and acceleration transition after liftoff, so real clearance will be a bit worse. Headwind steepens the ground gradient without changing climb rate, and a setup that cannot climb reports no gradient instead of a fake number.
