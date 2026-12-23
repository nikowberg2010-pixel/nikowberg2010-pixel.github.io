# Virtual Wind Tunnel
Educational airflow visualizer for an airfoil, F/A-18 style jet, car, sphere, cylinder, and box.
Change wind speed, angle of attack, object scale, and altitude. It animates streamlines and estimates lift, drag, drag coefficient, lift coefficient, dynamic pressure, and Reynolds number, with a stall warning at high angle.
This is not CFD. It uses standard drag coefficients and thin airfoil theory, so treat numbers as learning estimates.
Run on Windows: double click run_windows.bat, then open http://127.0.0.1:5006
Experiments: compare sphere vs airfoil drag, raise angle past 15 degrees and watch stall, double wind speed and see drag roughly quadruple, raise altitude and watch forces drop.
Changelog:
- 2026-12-23 Mach and lift to drag: results now include Mach number using an
  ISA lapse rate speed of sound (colder air at altitude means higher Mach at
  the same speed), a flow regime label with a transonic warning that the
  incompressible coefficients are unreliable near Mach 1, and lift to drag
  ratio. Non finite inputs are rejected instead of producing nan forces.
