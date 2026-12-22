"""Reentry Heating Estimator. Run python app.py, open http://127.0.0.1:5013

Educational estimator, not flight design software.

Physics model
-------------
Stagnation point convective heating uses the Sutton-Graves correlation:

    q = k * sqrt(rho / Rn) * V**3

where q is in W/cm^2, rho is atmospheric density in kg/m^3, Rn is the
nose radius in metres, and V is velocity in m/s. The constant k is
1.7415e-8 for Earth air and 1.9027e-8 for the carbon dioxide atmosphere
of Mars, in the units above. Sutton and Graves published this correlation
in 1971 from equilibrium boundary layer theory. It estimates convective
heating at the stagnation point only. It does not include radiative
heating, which matters at lunar return speeds, turbulent heating, or
heating anywhere else on the vehicle.

The trajectory is a ballistic (no lift) point mass entry integrated over
time with a simple exponential atmosphere, rho = rho0 * exp(-h / H).
Drag deceleration is rho * V^2 / (2 * beta), where the ballistic
coefficient beta = mass / (Cd * area). Gravity varies with altitude and
the curvature of the planet is included in the flight path angle rate.

Heat shield material limits in this app are approximate, order of
magnitude educational values gathered from public descriptions of each
material class. Real limits depend on thickness, bondline temperature,
exposure time, and vehicle design, so treat the comparison as a way to
learn the tradeoffs, not as engineering data.
"""
import math
from flask import Flask, jsonify, request

app = Flask(__name__)

PLANETS = {
    "earth": {"name": "Earth", "rho0": 1.225, "scale_height": 7200.0,
              "gravity": 9.80665, "radius": 6371000.0, "k_sutton_graves": 1.7415e-8},
    "mars": {"name": "Mars", "rho0": 0.020, "scale_height": 11100.0,
             "gravity": 3.71, "radius": 3389500.0, "k_sutton_graves": 1.9027e-8},
}

# Approximate educational limits. peak_flux_w_cm2 is a rough sustained
# stagnation heating capability for the material class, heat_load_j_cm2 a
# rough total energy capability for a typical thickness. Both vary a lot
# with design, so the app labels them approximate everywhere they appear.
MATERIALS = [
    {"name": "PICA (phenolic impregnated carbon ablator)", "peak_flux_w_cm2": 1200,
     "heat_load_j_cm2": 60000,
     "note": "Lightweight ablator flown on Stardust and Dragon. Handles very high peak heating for short pulses."},
    {"name": "AVCOAT", "peak_flux_w_cm2": 900,
     "heat_load_j_cm2": 45000,
     "note": "Apollo era ablator, reformulated for Orion. Proven at lunar return speeds, heavier than PICA."},
    {"name": "Carbon phenolic", "peak_flux_w_cm2": 3000,
     "heat_load_j_cm2": 90000,
     "note": "Extremely heat resistant and dense. Used where heating is brutal, such as probe heat shields and nozzles."},
    {"name": "Silica tile (Shuttle style)", "peak_flux_w_cm2": 60,
     "heat_load_j_cm2": 8000,
     "note": "Reusable insulation, not an ablator. Fine for gentle LEO returns on a lifting vehicle, far too weak for a capsule at lunar speed."},
]

PRESETS = {
    "orion": {"label": "Orion lunar return", "planet": "earth", "mass_kg": 10400,
              "diameter_m": 5.03, "nose_radius_m": 2.65, "cd": 1.2,
              "velocity_ms": 11000, "angle_deg": -6.5, "start_alt_km": 122},
    "apollo": {"label": "Apollo lunar return", "planet": "earth", "mass_kg": 5500,
               "diameter_m": 3.91, "nose_radius_m": 4.69, "cd": 1.2,
               "velocity_ms": 11000, "angle_deg": -6.5, "start_alt_km": 122},
    "leo": {"label": "LEO return (station crew capsule)", "planet": "earth", "mass_kg": 8500,
            "diameter_m": 3.7, "nose_radius_m": 1.85, "cd": 1.2,
            "velocity_ms": 7800, "angle_deg": -2.0, "start_alt_km": 122},
    "mars": {"label": "Mars entry (rover class capsule)", "planet": "mars", "mass_kg": 2400,
             "diameter_m": 4.5, "nose_radius_m": 2.25, "cd": 1.2,
             "velocity_ms": 5900, "angle_deg": -14.0, "start_alt_km": 125},
}


def sutton_graves(rho, nose_radius_m, velocity_ms, k):
    """Stagnation point convective heating in W/cm^2."""
    if rho <= 0 or velocity_ms <= 0:
        return 0.0
    return k * math.sqrt(rho / nose_radius_m) * velocity_ms ** 3


def simulate(planet="earth", mass_kg=10400, diameter_m=5.03, nose_radius_m=2.65,
             cd=1.2, velocity_ms=11000, angle_deg=-6.5, start_alt_km=122, dt=0.05):
    p = PLANETS[planet]
    area = math.pi * (diameter_m / 2) ** 2
    beta = mass_kg / (cd * area)
    h = start_alt_km * 1000.0
    v = float(velocity_ms)
    gamma = math.radians(angle_deg)
    t = 0.0
    heat_load = 0.0
    peak_q = 0.0
    peak_q_time = 0.0
    peak_q_alt = h
    peak_g = 0.0
    series = []
    max_steps = int(3600 / dt)
    for step in range(max_steps):
        rho = p["rho0"] * math.exp(-h / p["scale_height"])
        q = sutton_graves(rho, nose_radius_m, v, p["k_sutton_graves"])
        drag_accel = rho * v * v / (2 * beta)
        g = p["gravity"] * (p["radius"] / (p["radius"] + h)) ** 2
        if q > peak_q:
            peak_q, peak_q_time, peak_q_alt = q, t, h
        peak_g = max(peak_g, drag_accel / 9.80665)
        if step % 20 == 0:
            series.append({"t": round(t, 1), "alt_km": round(h / 1000, 2),
                           "velocity_ms": round(v), "q_w_cm2": round(q, 2),
                           "g": round(drag_accel / 9.80665, 2)})
        heat_load += q * dt
        # Ballistic point mass equations of motion.
        dv = (-drag_accel - g * math.sin(gamma)) * dt
        dgamma = (-(g / max(v, 1.0) - v / (p["radius"] + h)) * math.cos(gamma)) * dt
        dh = v * math.sin(gamma) * dt
        v += dv
        gamma += dgamma
        h += dh
        t += dt
        if h <= 0 or v < 50:
            break
        if h > (start_alt_km + 200) * 1000:
            break  # skipped back out of the atmosphere
    materials = []
    for m in MATERIALS:
        flux_ok = peak_q <= m["peak_flux_w_cm2"]
        load_ok = heat_load <= m["heat_load_j_cm2"]
        materials.append({**m, "peak_flux_ok": flux_ok, "heat_load_ok": load_ok,
                          "verdict": "Within approximate limits" if flux_ok and load_ok
                          else "Exceeds approximate limits"})
    return {
        "planet": p["name"],
        "ballistic_coefficient_kg_m2": round(beta, 1),
        "peak_heating_w_cm2": round(peak_q, 1),
        "total_heat_load_j_cm2": round(heat_load),
        "peak_g": round(peak_g, 2),
        "time_of_peak_heating_s": round(peak_q_time, 1),
        "altitude_at_peak_heating_km": round(peak_q_alt / 1000, 1),
        "entry_time_s": round(t, 1),
        "final_velocity_ms": round(max(v, 0)),
        "series": series,
        "materials": materials,
        "model_note": "Educational estimator. Sutton-Graves convective stagnation heating only, "
                      "no radiative heating, exponential atmosphere, ballistic entry. "
                      "Material limits are approximate. Ballistic entry overstates peak g versus a lifting capsule like Orion. Not flight design data.",
    }


@app.get("/")
def index():
    return HTML


@app.get("/api/presets")
def api_presets():
    return jsonify(PRESETS)


@app.get("/api/simulate")
def api_simulate():
    try:
        planet = request.args.get("planet", "earth")
        if planet not in PLANETS:
            return jsonify(error="Unknown planet"), 400
        params = {
            "planet": planet,
            "mass_kg": float(request.args.get("mass_kg", 10400)),
            "diameter_m": float(request.args.get("diameter_m", 5.03)),
            "nose_radius_m": float(request.args.get("nose_radius_m", 2.65)),
            "cd": float(request.args.get("cd", 1.2)),
            "velocity_ms": float(request.args.get("velocity_ms", 11000)),
            "angle_deg": float(request.args.get("angle_deg", -6.5)),
            "start_alt_km": float(request.args.get("start_alt_km", 122)),
        }
        if params["mass_kg"] <= 0 or params["diameter_m"] <= 0 or params["nose_radius_m"] <= 0:
            return jsonify(error="Mass, diameter, and nose radius must be positive"), 400
        if not -45 <= params["angle_deg"] < 0:
            return jsonify(error="Entry angle must be between -45 and 0 degrees"), 400
        return jsonify(simulate(**params))
    except ValueError:
        return jsonify(error="Inputs must be numbers"), 400


HTML = r'''<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Reentry Heating Estimator</title>
<style>body{font-family:Arial;background:#08111d;color:#eef5ff;margin:0}main{max-width:1100px;margin:auto;padding:20px}
.card{background:#102038;border:1px solid #28466e;border-radius:14px;padding:16px;margin:14px 0}
button{background:#f5c518;border:0;border-radius:9px;padding:11px 15px;font-weight:700;cursor:pointer;margin:2px}
input,select{padding:9px;border-radius:8px;width:110px}label{display:inline-block;margin:6px 10px 6px 0}
canvas{width:100%;background:#0a2a4a;border-radius:10px}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:10px}.stat{font-size:26px;font-weight:800}
table{width:100%;border-collapse:collapse}td,th{padding:8px;border-bottom:1px solid #28466e;text-align:left}
.ok{color:#37d67a}.bad{color:#ff7a7a}.note{color:#b9cbe4;font-size:14px}</style>
<main><h1>Reentry Heating Estimator</h1>
<p>How hot does a capsule heat shield get coming home? This uses the Sutton-Graves
stagnation heating correlation, q = k sqrt(rho / Rn) V^3, with a ballistic entry
through an exponential atmosphere. Educational estimator, not flight design.</p>
<section class="card"><h2>Presets</h2><div id="presets"></div></section>
<section class="card"><h2>Your capsule</h2>
<label>Planet <select id="planet"><option value="earth">Earth</option><option value="mars">Mars</option></select></label>
<label>Mass kg <input id="mass_kg" type="number" value="10400"></label>
<label>Diameter m <input id="diameter_m" type="number" step="0.1" value="5.03"></label>
<label>Nose radius m <input id="nose_radius_m" type="number" step="0.05" value="2.65"></label>
<label>Cd <input id="cd" type="number" step="0.05" value="1.2"></label>
<label>Entry velocity m/s <input id="velocity_ms" type="number" value="11000"></label>
<label>Entry angle deg <input id="angle_deg" type="number" step="0.5" value="-6.5"></label>
<label>Start altitude km <input id="start_alt_km" type="number" value="122"></label>
<button onclick="run()">Simulate entry</button> <span id="status"></span>
<p class="note">Try this: steepen the entry angle and watch peak heating and g climb while total heat load falls.
Then make the nose radius bigger and watch peak heating drop. Blunt is good.</p></section>
<section class="card"><canvas id="chart" width="1050" height="420"></canvas>
<div class="cards" id="stats"></div></section>
<section class="card"><h2>Heat shield materials, approximate limits</h2><div id="materials"></div>
<p class="note" id="modelnote"></p></section></main>
<script>
const fields=["planet","mass_kg","diameter_m","nose_radius_m","cd","velocity_ms","angle_deg","start_alt_km"];
let presets={};
async function loadPresets(){presets=await(await fetch("/api/presets")).json();
 document.getElementById("presets").innerHTML=Object.entries(presets).map(([k,p])=>
 `<button onclick="applyPreset('${k}')">${p.label}</button>`).join("");}
function applyPreset(k){const p=presets[k];fields.forEach(f=>{if(p[f]!==undefined)document.getElementById(f).value=p[f]});run();}
async function run(){document.getElementById("status").textContent="Integrating entry...";
 const q=new URLSearchParams(fields.map(f=>[f,document.getElementById(f).value]));
 const data=await(await fetch("/api/simulate?"+q)).json();
 document.getElementById("status").textContent=data.error||"";if(data.error)return;draw(data);render(data);}
function draw(data){const c=document.getElementById("chart"),x=c.getContext("2d");
 x.fillStyle="#0a2a4a";x.fillRect(0,0,1050,420);const s=data.series;if(!s.length)return;
 const tMax=Math.max(...s.map(p=>p.t),1),qMax=Math.max(...s.map(p=>p.q_w_cm2),1);
 x.strokeStyle="#ff8f3d";x.lineWidth=3;x.beginPath();
 s.forEach((p,i)=>{const px=40+p.t/tMax*970,py=380-p.q_w_cm2/qMax*330;i?x.lineTo(px,py):x.moveTo(px,py)});x.stroke();
 x.fillStyle="#eef5ff";x.font="16px Arial";
 x.fillText("Stagnation heating W/cm2 vs time s, peak "+data.peak_heating_w_cm2,40,30);}
function render(data){
 document.getElementById("stats").innerHTML=[
 ["Peak heating",data.peak_heating_w_cm2+" W/cm2"],["Total heat load",data.total_heat_load_j_cm2.toLocaleString()+" J/cm2"],
 ["Peak g",data.peak_g],["Peak heating at",data.time_of_peak_heating_s+" s"],
 ["Altitude at peak",data.altitude_at_peak_heating_km+" km"],
 ["Ballistic coefficient",data.ballistic_coefficient_kg_m2+" kg/m2"]]
 .map(([k,v])=>`<div class="card"><div class="stat">${v}</div>${k}</div>`).join("");
 document.getElementById("materials").innerHTML="<table><tr><th>Material</th><th>Approx peak limit</th><th>Approx load limit</th><th>Verdict</th></tr>"+
 data.materials.map(m=>`<tr><td><b>${m.name}</b><br><span class="note">${m.note}</span></td>
 <td>${m.peak_flux_w_cm2} W/cm2</td><td>${m.heat_load_j_cm2.toLocaleString()} J/cm2</td>
 <td class="${m.verdict.startsWith("Within")?"ok":"bad"}">${m.verdict}</td></tr>`).join("")+"</table>";
 document.getElementById("modelnote").textContent=data.model_note;}
loadPresets().then(run);
</script>'''

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5013)
