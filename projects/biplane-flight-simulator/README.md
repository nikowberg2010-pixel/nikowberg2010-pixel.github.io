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
