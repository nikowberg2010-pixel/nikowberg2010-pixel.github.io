# Rocket Flight Simulator

A Python and Flask model rocket simulator. It models thrust, propellant mass
loss, gravity, altitude dependent air density, drag, coast and parachute descent.

Run on Windows by double clicking `run_windows.bat`, then open
http://127.0.0.1:5001 if the browser does not open.

Experiments to make it yours:
1. Predict apogee before changing one variable, then test your prediction.
2. Find the launch angle that gives the longest range.
3. Size the parachute for a landing speed under 5 m/s.
4. Compare a simulation with a real model rocket flight if you launch one.

Resume bullet after you run and change it: Built a Python rocket flight
simulator modelling thrust, drag, gravity and parachute descent, with flight
path graphing and CSV export.

Changelog:
- 2026-12-23 landing safety: summary now reports actual landing speed,
  predicted parachute terminal velocity at sea level density, and a landing
  verdict (safe at or under 5 m/s, hard up to 8 m/s, unsafe above that).
  Note the default parachute lands at about 6.6 m/s, so try a bigger canopy.
- 2026-12-23 wind drift: optional steady wind speed (negative blows back
  toward the pad) now acts on velocity relative to the moving air. The
  summary reports descent drift from apogee to touchdown for recovery
  planning, plus vertical descent rate. The landing verdict now judges
  vertical descent rate, the part a bigger parachute fixes, while total
  landing speed still includes wind driven ground speed. At 8 m/s wind
  the default rocket drifts about 263 m downwind under canopy.
Dec 23 update: rail exit speed for a chosen rail length, with a weathercock risk verdict when the exit is slow.
Dec 23 update: ejection timing check. Set a motor ejection delay in seconds after burnout, or minus 1 to deploy at apogee. The summary reports deploy time, speed and altitude, timing versus apogee, and a verdict, because opening a parachute at high speed can tear the canopy. For the default rocket a 5 second delay deploys gently near apogee, while 0 or 8 seconds deploy violently.
Dec 23 update: burnout readout. The summary now reports burnout time, altitude and speed, plus how much altitude the coast after burnout adds and what share of apogee that coast gain is. For the default rocket the motor stops at 1.6 seconds, 56.9 m up at 69.5 m/s, and coasting adds the other 73.6 percent of the 215.5 m apogee.
Dec 23 update: descent duration. The summary now splits flight time into ascent to apogee and descent from apogee to touchdown, with the descent share of the whole flight. For the default rocket ascent takes 6.9 seconds and descent takes 33.1 seconds, about 82.7 percent of the 40.1 second flight. A bigger parachute lands softer but stays up longer, and that extra time under canopy is what lets wind carry the rocket away from the pad.
Dec 23 update: parachute sizing recommendation. The summary now reports the canopy area, and the diameter of a round canopy with that area, needed for a 5 m/s landing at sea level air density, plus whether the current canopy already meets that size. The default 0.12 m2 canopy lands hard at about 6.6 m/s, and sizing says it needs about 0.206 m2, roughly 0.51 m across, to land at 5 m/s. Flying that recommended area in the simulator lands at about the target speed.
Dec 23 update: delta-v budget. The summary now reports the ideal delta-v from the rocket equation, the specific impulse implied by the thrust, burn time and propellant mass, and how much of that budget survives as actual speed after gravity, drag and launch angle take their share. It is an estimate that treats thrust as constant. The default motor implies about 57 seconds of specific impulse and 91.6 m/s of ideal delta-v, and the flight reaches 69.5 m/s, so about 75.9 percent is kept. Raising the drag coefficient to 1.5 leaves the ideal budget unchanged but drops the kept share to about 66.7 percent.
Dec 23 update: motor class from total impulse. The summary now reports total impulse in newton seconds (average thrust times burn time) and the standard model rocket motor class letter it falls in, with the class range. Each letter doubles the impulse range, so average thrust alone does not tell the whole story. The default motor, 28 N for 1.6 seconds, is 44.8 newton seconds, an F class motor (40 to 80). The same thrust for half the burn time drops to 22.4 newton seconds and E class, even though liftoff thrust is unchanged. No propellant reports no class instead of a fake letter.
Dec 23 update: touchdown energy estimate. The summary now reports kinetic energy at landing in joules (one half dry mass times total touchdown speed squared) and the equivalent drop height that would reach the same speed in still air, with a verdict tied to the landing speed bands. Speed alone hides mass, so this shows what the fins and body actually have to absorb. The default rocket lands at 6.6 m/s carrying about 9.7 joules, like a drop from about 2.19 m. A 0.30 m2 canopy cuts that to about 3.9 joules and a 0.88 m drop, while no parachute at all is about 955 joules, roughly a hundred times worse, because energy grows with speed squared. Wind counts too, since total touchdown speed includes ground speed: at 8 m/s wind the vertical descent rate is unchanged but touchdown energy rises to about 24.1 joules. Estimate only, because how the energy spreads through the airframe and whether the ground is grass or concrete decides the real damage.
Dec 23 update: max-Q peak air pressure. The summary now reports peak dynamic pressure on ascent in kilopascals, with the altitude and time where it hits and a rough air load verdict, because air loads grow with speed squared and with air density, so top speed alone does not say what the fins and body tube have to survive. The default rocket peaks at about 2.94 kPa right at burnout, 1.6 seconds in at about 57 m, where speed is highest and the air is still thick. An 80 N motor reaches about 22.0 kPa, over seven times the air load for under three times the top speed, and trips the severe band where fin flutter is a real risk. Bands are a rough guide for a light model airframe, not a structural rating, since fin material and attachment decide what a real rocket survives.
Dec 23 update: dry mass sensitivity sweep. The summary now reruns the same rocket, motor and parachute at minus 10 percent, base and plus 10 percent dry mass, and reports apogee, max speed and landing speed for each with percent changes against the base flight, because paint, glue and recovery gear make real rockets heavier than the design and the cost should be visible before flight day. For the default rocket, 10 percent lighter (0.405 kg) reaches 237.1 m, up 10.0 percent, at 76.6 m/s and lands at 6.2 m/s, while 10 percent heavier (0.495 kg) reaches only 194.6 m, down 9.7 percent, at 63.4 m/s and lands faster at 6.9 m/s under the same parachute. Mass growth costs height and landing softness at the same time. A variant outside simulator limits reports nulls instead of failing the flight, and a rocket that never lifts off reports no percent change instead of a fake one.
Dec 23 update: parachute opening shock estimate. The summary now reports the estimated peak force when the canopy opens, the load in g on the airframe, and the equivalent hanging mass, with a verdict. It assumes the canopy is instantly fully open at deploy speed relative to the air, so it is an upper bound estimate and a real canopy that inflates gradually peaks lower. The default rocket deploys near apogee at about 2.6 m/s for only about 0.7 N, roughly 0.2 g. Zero ejection delay opens at burnout speed near 69.5 m/s and the estimate jumps to about 494 N, about 112 g, like hanging 50.4 kg off the shock cord, because force grows with speed squared. An 8 second delay deploys falling at about 25.1 m/s for about 63 N and 14.4 g. A bigger canopy lands softer but opens harder at the same deploy speed, since shock force also scales with canopy area. Never deployed or no canopy reports nulls with a reason instead of fake zeros. Bands are a rough guide for a light model airframe, not a rating for any particular shock cord or canopy.
