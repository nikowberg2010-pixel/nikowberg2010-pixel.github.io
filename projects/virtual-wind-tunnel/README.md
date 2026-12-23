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
- 2026-12-23 best glide angle: new sweep (0 to 20 degrees in half degree
  steps, Find best glide angle button and /api/best-angle) finds where
  lift to drag ratio peaks. Airfoil peaks near 4.5 degrees at about 21.5,
  the jet near 7 degrees at about 11.2, both well before stall. Shapes
  with no positive lift report no best glide angle instead of a fake
  optimum. The standalone wind_tunnel.html demo shows lift to drag and
  the same best glide angle from its own coefficients.
Dec 23 update: Reynolds regime label, including the drag crisis range where fixed coefficients for round shapes are least trustworthy.
Dec 23 update: stall margin readout. Lifting shapes now report degrees remaining to the stall angle (15 degrees for the airfoil, 18 for the jet in the Python app, 15 for both in the standalone page, matching each model), with a verdict from comfortable through approaching and near stall to stalled. Shapes that make no lift report no margin instead of a fake number.
Dec 23 update: drag power required. Results now include drag times speed in watts, kilowatts and horsepower, in both the Python app and the standalone wind_tunnel.html readout. It is the thrust power that must reach the air before engine and propeller losses, and because drag grows with speed squared, drag power grows with speed cubed. Doubling speed takes about eight times the power. The airfoil at 180 km/h needs about 1.45 kW in the Python model, while the car at the same speed needs about 50.5 kW.
Dec 23 update: induced drag share. Lifting shapes now split out the induced part of drag, the k times cl squared term already inside the drag coefficient (k is 0.045 for the airfoil and 0.08 for the jet in the Python app, 0.045 for both in the standalone page, matching each model), with induced drag in newtons, its share of total drag, and a verdict from profile dominated to induced dominated. Shapes that make no lift report no readout instead of a fake zero. The airfoil at 180 km/h and 6 degrees makes 28.9 N of drag, and 17.9 N of it, 61.9 percent, is induced, the price of the lift. Ease to 2 degrees and the share falls to 15.3 percent, which is why best glide sits at a modest angle.
Dec 23 update: glide sink rate and range. Lifting shapes now report what happens if the engine quits at the current angle and speed: sink rate in metres per second and feet per minute, glide range from 1,000 m up, and a verdict from sailplane like to very steep and fast. It assumes a steady unpowered glide with no wind, so it is an educational estimate, and shapes that make no lift, or a wing at zero or negative lift, report no glide instead of a fake number. The airfoil at 180 km/h and 6 degrees sinks at 2.39 m/s (470 ft/min) in the Python model and would glide about 20.9 km from 1,000 m up, while the jet at 500 km/h and 8 degrees sinks at 12.49 m/s and only reaches about 11.1 km. Same angle at double the speed sinks twice as fast but glides just as far, because glide ratio depends on the coefficients, not the speed.
