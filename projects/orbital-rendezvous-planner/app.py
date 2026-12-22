"""Orbital Rendezvous Planner. Run python app.py, open http://127.0.0.1:5014

Educational model only. Circular, coplanar orbits around Earth, impulsive
burns, no drag, no J2, no plane change. Real rendezvous planning uses
full relative navigation and much more detailed force models.

The counterintuitive part this project demonstrates: to catch a target
ahead of you in the same orbit, you do NOT speed up. Speeding up raises
your orbit, a higher orbit has a longer period, and you fall further
behind. Instead you drop into a lower phasing orbit, where your shorter
period gains angle on the target every orbit, then burn back up with a
Hohmann transfer when the geometry lines up.
"""
import math
from flask import Flask, jsonify, request

app = Flask(__name__)

MU = 398600.4418      # Earth gravitational parameter, km^3/s^2
R_EARTH = 6371.0      # mean Earth radius, km

PRESETS = {
    "iss": {"name": "ISS rendezvous", "target_alt_km": 420, "phase_gap_deg": 120, "offset_km": -40},
    "geo": {"name": "GEO satellite servicing", "target_alt_km": 35786, "phase_gap_deg": 25, "offset_km": -120},
    "hubble": {"name": "Hubble style servicing", "target_alt_km": 540, "phase_gap_deg": 200, "offset_km": -60},
}


def circular_speed(radius_km):
    """Vis-viva for a circular orbit: v = sqrt(mu / r)."""
    return math.sqrt(MU / radius_km)


def orbital_period(radius_km):
    """Kepler third law for a circular orbit, seconds."""
    return 2 * math.pi * math.sqrt(radius_km ** 3 / MU)


def hohmann(r1_km, r2_km):
    """Two impulsive burns between circular orbits r1 and r2.

    Returns signed burn sizes in km/s (positive means prograde, speed up;
    negative means retrograde, slow down) and transfer time in seconds.
    Vis-viva on the transfer ellipse: v = sqrt(mu * (2/r - 1/a)).
    """
    a_transfer = (r1_km + r2_km) / 2
    v1 = circular_speed(r1_km)
    v_transfer_at_r1 = math.sqrt(MU * (2 / r1_km - 1 / a_transfer))
    v2 = circular_speed(r2_km)
    v_transfer_at_r2 = math.sqrt(MU * (2 / r2_km - 1 / a_transfer))
    burn1 = v_transfer_at_r1 - v1
    burn2 = v2 - v_transfer_at_r2
    transfer_time = math.pi * math.sqrt(a_transfer ** 3 / MU)
    return burn1, burn2, transfer_time


def plan(target_alt_km, phase_gap_deg, offset_km):
    """Plan a phasing plus Hohmann rendezvous.

    target_alt_km: altitude of the target circular orbit.
    phase_gap_deg: how far ahead of the chaser the target is now, degrees.
    offset_km: chaser orbit altitude minus target altitude. Negative means
               the chaser sits lower, which is how you catch up.
    """
    if not 150 <= target_alt_km <= 40000:
        raise ValueError("Target altitude must be between 150 and 40000 km")
    chaser_alt_km = target_alt_km + offset_km
    if chaser_alt_km < 150:
        raise ValueError("Chaser orbit would be below 150 km altitude, too low to phase safely")
    if chaser_alt_km > 42000:
        raise ValueError("Chaser orbit altitude is above the supported range")

    r_target = R_EARTH + target_alt_km
    r_chaser = R_EARTH + chaser_alt_km
    gap_deg = phase_gap_deg % 360.0

    period_target = orbital_period(r_target)
    period_chaser = orbital_period(r_chaser)
    omega_target = 360.0 / period_target    # deg per second
    omega_chaser = 360.0 / period_chaser

    # Catch-up rate: angle the chaser gains on the target per chaser orbit.
    # Lower orbit, shorter period, positive gain. Higher orbit, negative.
    catch_up_deg_per_orbit = (omega_chaser - omega_target) * period_chaser

    burn1, burn2, transfer_time = hohmann(r_chaser, r_target)

    # During the Hohmann transfer the chaser sweeps 180 degrees while the
    # target keeps moving, so at burn 1 the target must lead by this angle.
    required_lead_deg = (180.0 - omega_target * transfer_time) % 360.0

    # Phase now, and how it changes while phasing. The gap shrinks when the
    # chaser gains, so gap(t) = gap - (omega_chaser - omega_target) * t.
    relative_rate = omega_chaser - omega_target  # deg per second, gap closing rate
    if abs(relative_rate) < 1e-12:
        if abs((gap_deg - required_lead_deg + 180) % 360 - 180) < 0.5:
            phasing_time = 0.0
            feasible = True
            note = "Same orbit and already at the right phase. Burn now."
        else:
            phasing_time = None
            feasible = False
            note = ("Same orbit as the target, so the gap never changes. "
                    "Drop lower to catch up, or climb higher to let it lap you. "
                    "Speeding up in place just raises your orbit and you fall behind.")
    else:
        # Smallest positive t where gap(t) equals required lead, mod 360.
        delta_deg = (gap_deg - required_lead_deg) % 360.0
        if relative_rate > 0:
            phasing_time = delta_deg / relative_rate
        else:
            phasing_time = (delta_deg - 360.0) / relative_rate
        feasible = True
        if offset_km < 0:
            note = ("Chaser is lower, so its shorter period gains angle every orbit. "
                    "Wait in the phasing orbit, then burn up to meet the target.")
        else:
            note = ("Chaser is higher, so it falls behind and lets the target lap around. "
                    "That works, but it is usually the slow way. Dropping lower is faster.")

    result = {
        "target_alt_km": target_alt_km,
        "chaser_alt_km": chaser_alt_km,
        "offset_km": offset_km,
        "phase_gap_deg": round(gap_deg, 2),
        "target_speed_km_s": round(circular_speed(r_target), 3),
        "chaser_speed_km_s": round(circular_speed(r_chaser), 3),
        "target_period_min": round(period_target / 60, 2),
        "chaser_period_min": round(period_chaser / 60, 2),
        "catch_up_deg_per_orbit": round(catch_up_deg_per_orbit, 3),
        "burn1_m_s": round(burn1 * 1000, 1),
        "burn2_m_s": round(burn2 * 1000, 1),
        "total_delta_v_m_s": round((abs(burn1) + abs(burn2)) * 1000, 1),
        "transfer_time_min": round(transfer_time / 60, 2),
        "required_lead_deg": round(required_lead_deg, 2),
        "feasible": feasible,
        "note": note,
    }
    if phasing_time is not None:
        result["phasing_time_hours"] = round(phasing_time / 3600, 2)
        result["orbits_to_rendezvous"] = round(phasing_time / period_chaser, 2)
        result["total_time_hours"] = round((phasing_time + transfer_time) / 3600, 2)
    else:
        result["phasing_time_hours"] = None
        result["orbits_to_rendezvous"] = None
        result["total_time_hours"] = None
    return result


@app.get("/")
def index():
    return HTML


@app.get("/api/plan")
def api_plan():
    try:
        target_alt = float(request.args.get("target_alt_km", 420))
        phase_gap = float(request.args.get("phase_gap_deg", 120))
        offset = float(request.args.get("offset_km", -40))
        return jsonify(plan(target_alt, phase_gap, offset))
    except (TypeError, ValueError) as exc:
        return jsonify(error=str(exc)), 400


@app.get("/api/presets")
def api_presets():
    return jsonify(PRESETS)


HTML = r"""<!doctype html>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Orbital Rendezvous Planner</title>
<style>
body{font-family:Arial,sans-serif;background:#08111d;color:#eef5ff;margin:0}
main{max-width:1100px;margin:auto;padding:20px}
.card{background:#102038;border:1px solid #28466e;border-radius:14px;padding:16px;margin:14px 0}
button{background:#f5c518;border:0;border-radius:9px;padding:11px 15px;font-weight:700;cursor:pointer;margin:4px}
button.preset{background:#1d3a63;color:#eef5ff;border:1px solid #35507a}
input{padding:10px;border-radius:8px;width:110px}
label{margin-right:14px;display:inline-block;margin-bottom:8px}
canvas{width:100%;background:#050b16;border-radius:10px}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:10px}
.stat{font-size:26px;font-weight:800}
.small{color:#b9cbe4}
</style>
<main>
<h1>Orbital Rendezvous Planner</h1>
<p>Educational model. Circular coplanar orbits, impulsive burns, no drag or plane change.
The big idea: to catch a target ahead of you, do not speed up. Speeding up raises your orbit,
a higher orbit takes longer per lap, and you fall behind. Drop lower instead, gain angle every
orbit, then burn back up with a Hohmann transfer.</p>

<section class="card">
<div>
<button class="preset" onclick="preset(420,120,-40)">ISS rendezvous</button>
<button class="preset" onclick="preset(35786,25,-120)">GEO satellite servicing</button>
<button class="preset" onclick="preset(540,200,-60)">Hubble style</button>
</div>
<label>Target altitude km <input id="targetAlt" type="number" value="420" min="150" max="40000"></label>
<label>Target ahead by degrees <input id="phaseGap" type="number" value="120" step="1"></label>
<label>Chaser altitude offset km <input id="offset" type="number" value="-40" step="5"></label>
<button onclick="load()">Plan rendezvous</button>
<span id="status"></span>
<p class="small">Negative offset means the chaser flies lower than the target. Try a positive offset and watch the catch-up rate go negative.</p>
</section>

<section class="card">
<canvas id="orbit" width="1050" height="560"></canvas>
<p class="small">Yellow is the chaser, red is the target, dashed line is the Hohmann transfer ellipse. Diagram not to scale for GEO.</p>
<div class="cards" id="stats"></div>
<p id="note"></p>
</section>
</main>
<script>
let data=null, startTime=performance.now();
function preset(alt,gap,off){
  document.getElementById('targetAlt').value=alt;
  document.getElementById('phaseGap').value=gap;
  document.getElementById('offset').value=off;
  load();
}
async function load(){
  const status=document.getElementById('status');
  status.textContent='Planning...';
  const q=new URLSearchParams({
    target_alt_km:document.getElementById('targetAlt').value,
    phase_gap_deg:document.getElementById('phaseGap').value,
    offset_km:document.getElementById('offset').value
  });
  const res=await fetch('/api/plan?'+q);
  data=await res.json();
  if(!res.ok){status.textContent=data.error||'Error';return;}
  status.textContent='';
  startTime=performance.now();
  render();
}
function render(){
  const d=data;
  const items=[
    ['Burn 1', d.burn1_m_s+' m/s'],
    ['Burn 2', d.burn2_m_s+' m/s'],
    ['Total delta-v', d.total_delta_v_m_s+' m/s'],
    ['Transfer time', d.transfer_time_min+' min'],
    ['Catch-up rate', d.catch_up_deg_per_orbit+' deg/orbit'],
    ['Orbits to rendezvous', d.orbits_to_rendezvous===null?'never':d.orbits_to_rendezvous],
    ['Total time', d.total_time_hours===null?'never':d.total_time_hours+' h'],
    ['Required lead at burn 1', d.required_lead_deg+' deg'],
    ['Target speed', d.target_speed_km_s+' km/s'],
    ['Chaser speed', d.chaser_speed_km_s+' km/s']
  ];
  document.getElementById('stats').innerHTML=items.map(function(pair){
    return '<div class="card"><div class="stat">'+pair[1]+'</div>'+pair[0]+'</div>';
  }).join('');
  document.getElementById('note').textContent=d.note;
}
function draw(){
  requestAnimationFrame(draw);
  const c=document.getElementById('orbit'),x=c.getContext('2d');
  const cx=525,cy=280;
  x.fillStyle='#050b16';x.fillRect(0,0,1050,560);
  // stars
  x.fillStyle='rgba(255,255,255,.55)';
  for(let i=0;i<90;i++){const sx=(i*137)%1050,sy=(i*89)%560;x.fillRect(sx,sy,2,2);}
  // Earth
  x.fillStyle='#1d5fa8';x.beginPath();x.arc(cx,cy,54,0,7);x.fill();
  x.fillStyle='#2e8b57';x.beginPath();x.arc(cx-18,cy-12,20,0,7);x.fill();
  x.beginPath();x.arc(cx+22,cy+16,15,0,7);x.fill();
  if(!data)return;
  // scale radii for display, compressed so GEO still fits
  function dispR(alt){return 90+150*Math.log10(1+alt/300);}
  const rT=dispR(data.target_alt_km), rC=dispR(data.chaser_alt_km);
  x.strokeStyle='rgba(255,82,82,.75)';x.lineWidth=2;
  x.beginPath();x.arc(cx,cy,rT,0,7);x.stroke();
  x.strokeStyle='rgba(245,197,24,.85)';
  x.beginPath();x.arc(cx,cy,rC,0,7);x.stroke();
  // transfer ellipse, half of it, from chaser radius to target radius
  x.strokeStyle='rgba(255,255,255,.65)';x.setLineDash([6,6]);
  x.beginPath();x.ellipse(cx,cy,(rC+rT)/2,(rC+rT)/2,0,Math.PI,0);x.stroke();
  x.setLineDash([]);
  // animated positions, sped up so the gain is visible
  const t=(performance.now()-startTime)/1000;
  const wT=2*Math.PI/(data.target_period_min*60)*240;
  const wC=2*Math.PI/(data.chaser_period_min*60)*240;
  const gap=data.phase_gap_deg*Math.PI/180;
  const aC=-Math.PI/2+wC*t, aT=-Math.PI/2+gap+wT*t;
  function dot(r,a,color,label){
    const px=cx+r*Math.cos(a),py=cy+r*Math.sin(a);
    x.fillStyle=color;x.beginPath();x.arc(px,py,9,0,7);x.fill();
    x.fillStyle='#fff';x.font='bold 15px Arial';x.fillText(label,px+13,py+5);
  }
  dot(rC,aC,'#f5c518','CHASER');
  dot(rT,aT,'#ff5252','TARGET');
}
load();draw();
</script>
"""

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5014)
