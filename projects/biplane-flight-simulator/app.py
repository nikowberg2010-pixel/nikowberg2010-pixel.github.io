"""Biplane Flight Simulator, Flask front end for physics.py.
Run: python app.py then open http://127.0.0.1:5012
Educational model only. See physics.py for assumptions.
"""
from flask import Flask, jsonify, request
from physics import analyse

app = Flask(__name__)
PAGE = """<!doctype html><title>Biplane Flight Simulator</title>
<h1>Biplane Flight Simulator</h1>
<p>Educational RC biplane model. Set payload bottles, motor thrust, electronics
weight and position, wind, gusts, elevator trim and throttle, then analyse.
Climb gradient and the distance to clear a 15 m obstacle are estimates at
1.3 x stall climb speed, ignoring the rotation transition after liftoff.
Engine-out best glide speed, glide ratio, sink rate, time aloft and range
from the glide start altitude are educational estimates from a fixed drag
polar, with no stopped propeller drag and no turns. Still-air range ignores
wind, ground range holds the current heading and wind component all the
way down. Extra weight does not change glide ratio or still-air range, it
only raises glide speed and sink rate. Banked turn load factor, turn stall
speed, turn speed at a 1.3 stall margin, turn radius, turn rate and time for
a 180 degree turn are educational estimates for a level turn at sea level
with fixed CLmax and no power limit, so a real steep turn also needs
throttle to hold height. Landing distance over a 15 m obstacle uses a 1.3 x stall approach and 1.15 x stall touchdown, with the ground roll integrated from braking friction plus aerodynamic drag. It ignores flare float, which adds distance, so treat it as a planning estimate. Service and absolute ceiling
estimates fade the excess power climb with altitude as air thins, and stop
at a 3000 m model cap instead of extrapolating a light model to absurd
altitudes, because battery, cooling, radio range, visibility, and airspace
rules bite long before physics does. Crosswind crab angle is the nose
into wind angle needed to hold the runway track at 1.3 x stall approach
speed, with ground speed along the track and the crosswind that gives a
15 degree crab as a rule of thumb, not a published limit. If the
crosswind matches approach speed it reports that the track cannot be
held instead of a fake angle. Endurance and still air range assume the
battery watt hours you enter (default 24.4 Wh, an assumed 3S 2200 mAh
pack), only 80 percent of it usable so a reserve remains, and 65
percent motor, ESC and propeller efficiency together. Those are
educational assumptions, not measured values. Range speed is the best
lift to drag speed, endurance speed is the minimum power speed capped
at 1.15 x stall because the true minimum power speed sits below stall
for this draggy airframe. Wind, climbs, turns, takeoff and landing
spend energy the estimate does not charge for, so treat it as an
upper bound. Stall speed at nearby payload weights (one bottle less,
current, one and two bottles more) shows stall, liftoff at 1.15 x
stall and approach at 1.3 x stall speeds side by side, because stall
speed follows the square root of weight and every margin speed rises
with it. Estimate only: sea level air, fixed CLmax, no trim or CG
change from the payload shift. Rejected takeoff distance assumes
an abort right at liftoff speed, one second of pilot reaction,
then braking with the landing brake friction plus aerodynamic
drag, added to the takeoff roll, so the field length that keeps
an abort on the grass is visible before committing. Estimate
only: flat grass, brake friction is a guess, and an earlier
abort needs less room. One motor out estimate assumes the
stronger motor quits, the weaker motor is firewalled to full
throttle, and reports one motor climb rate, climb gradient
over the ground, and takeoff roll from the same excess power
climb and roll model. Estimate only: no dead propeller drag
and no rudder drag for holding the yaw straight, so a real
one motor climb will be a bit worse. Wind adjusted glide speed
to fly scans the same drag polar for the engine-out speed that
goes farthest over the ground in the current wind, faster than
still air best glide into a headwind and slower with a tailwind,
bounded below by 1.1 x stall and above by 2 x still air best
glide speed, with ground ratio, range, time aloft and gain over
flying still air best glide speed in the same wind. If the
optimum sits at a bound it says so, and if even the cap speed
cannot make positive ground speed against the headwind it
reports no positive ground range instead of a fake number.
Estimate only: fixed drag polar, no stopped propeller drag, no
turns, wind component held all the way down.</p>
<form id=f>
<label>Bottles <input name=bottles type=number value=2 min=0 max=8></label>
<label>Bottle kg <input name=bottle_kg type=number step=0.1 value=0.5></label>
<label>Left thrust N <input name=thrust_left_n type=number step=0.5 value=14></label>
<label>Right thrust N <input name=thrust_right_n type=number step=0.5 value=14></label>
<label>Electronics kg <input name=electronics_kg type=number step=0.05 value=0.45></label>
<label>Electronics position cm, positive aft <input name=electronics_pos_cm type=number step=0.5 value=0></label>
<label>Wind m/s <input name=wind_ms type=number step=0.5 value=2></label>
<label>Wind direction deg, 0 headwind <input name=wind_dir_deg type=number step=5 value=0></label>
<label>Gusts m/s <input name=gust_ms type=number step=0.5 value=1></label>
<label>Elevator trim deg <input name=elevator_trim_deg type=number step=1 value=0></label>
<label>Throttle 0 to 1 <input name=throttle type=number step=0.05 value=0.85></label>
<label>Glide start altitude m <input name=glide_altitude_m type=number step=10 value=100 min=0></label>
<label>Bank angle deg, 0 to 75 <input name=bank_angle_deg type=number step=5 value=30 min=0 max=75></label>
<label>Landing brake friction, 0 to 1 <input name=landing_brake_mu type=number step=0.05 value=0.2 min=0 max=1></label>
<label>Battery Wh, assumed pack <input name=battery_wh type=number step=0.1 value=24.4 min=0></label>
<label>Left motor running <input name=left_running type=checkbox checked></label>
<label>Right motor running <input name=right_running type=checkbox checked></label>
<button>Analyse</button></form><pre id=out></pre>
<script>
f.onsubmit=async e=>{e.preventDefault();const d={};
for(const el of f.elements){if(!el.name)continue;
d[el.name]=el.type==='checkbox'?el.checked:parseFloat(el.value);}
const r=await fetch('/api/analyse',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(d)});
out.textContent=JSON.stringify(await r.json(),null,2);};
</script>"""


@app.route("/")
def home():
    return PAGE


@app.route("/api/analyse", methods=["POST"])
def api():
    try:
        return jsonify(analyse(**(request.get_json(force=True) or {})))
    except (ValueError, TypeError) as e:
        return jsonify(error=str(e)), 400


if __name__ == "__main__":
    app.run(port=5012)
