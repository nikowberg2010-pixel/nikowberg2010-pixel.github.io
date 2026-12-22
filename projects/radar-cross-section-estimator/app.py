"""Radar Cross Section Estimator. Run python app.py, open http://127.0.0.1:5015

Educational estimator only. Uses basic physical optics approximations for
simple shapes (sphere, flat plate, cone, cylinder, corner reflector).
Real aircraft RCS depends on exact shaping, materials, edge treatment,
frequency, polarization, and aspect, and measured values for military
aircraft are not public. Comparison figures in this app are rough public
estimates from open sources, not classified data.
"""
import math
from flask import Flask, jsonify, request

app = Flask(__name__)
C = 299792458.0  # speed of light, m/s

BANDS = {"L": 1.3, "S": 3.0, "X": 10.0, "Ku": 15.0}  # GHz, representative center

# Rough public estimates, order of magnitude only, from open literature.
COMPARISONS = [
    ("Bird / large insect swarm", 0.01),
    ("Stealth aircraft class (public estimates)", 0.001),
    ("Cruise missile class (public estimates)", 0.1),
    ("Cessna class small aircraft", 1.0),
    ("F-16 class fighter (public estimates)", 5.0),
    ("Large airliner", 100.0),
]


def wavelength(freq_ghz):
    return C / (freq_ghz * 1e9)


def dbsm(sigma):
    return 10 * math.log10(max(sigma, 1e-12))


def detection_factor(sigma, reference=1.0):
    """Radar range scales with the fourth root of RCS (radar equation)."""
    return (sigma / reference) ** 0.25


def rcs(shape, size, freq_ghz, angle_deg):
    """RCS in m^2. size meaning depends on shape:
    sphere radius, plate side length, cone base radius,
    cylinder length (radius fixed at size/6), corner reflector edge length.
    angle_deg is measured from the shape's reference direction
    (plate normal, cone nose, cylinder broadside)."""
    lam = wavelength(freq_ghz)
    theta = math.radians(max(0.0, min(90.0, angle_deg)))
    if shape == "sphere":
        return math.pi * size ** 2  # optical region, independent of angle
    if shape == "plate":
        area = size ** 2
        sigma0 = 4 * math.pi * area ** 2 / lam ** 2
        x = (2 * math.pi / lam) * size * math.sin(theta)
        sinc = 1.0 if abs(x) < 1e-9 else math.sin(x) / x
        return sigma0 * math.cos(theta) ** 2 * sinc ** 2
    if shape == "cone":
        alpha = math.radians(20)  # half angle
        nose = math.pi * size ** 2 * math.tan(alpha) ** 4
        # grows toward broadside where the base rim dominates
        broad = math.pi * size ** 2 * 0.5
        return nose + (broad - nose) * math.sin(theta) ** 4
    if shape == "cylinder":
        radius = size / 6.0
        sigma0 = 2 * math.pi * radius * size ** 2 / lam  # broadside
        x = (2 * math.pi / lam) * size * math.sin(theta) / 2
        sinc = 1.0 if abs(x) < 1e-9 else math.sin(x) / x
        return sigma0 * sinc ** 2
    if shape == "corner":
        sigma0 = 4 * math.pi * size ** 4 / (3 * lam ** 2)  # trihedral peak
        return sigma0 * max(0.0, math.cos(theta)) ** 4
    raise ValueError("Unknown shape")


def validity_note(shape, size, freq_ghz):
    lam = wavelength(freq_ghz)
    ka = 2 * math.pi * size / lam
    if ka < 1:
        return ("Warning: object is small compared with the wavelength "
                "(Rayleigh region), so these optical formulas overestimate.")
    if ka < 10:
        return ("Note: object is near the resonance region, so real RCS "
                "oscillates around these estimates.")
    return "Object is large compared with the wavelength (optical region), where these formulas apply best."


def sweep(shape, size, freq_ghz):
    points = []
    for angle in range(0, 91, 2):
        sigma = rcs(shape, size, freq_ghz, angle)
        points.append({"angle": angle, "sigma_m2": sigma, "dbsm": round(dbsm(sigma), 2)})
    peak = max(points, key=lambda p: p["sigma_m2"])
    return {
        "shape": shape, "size_m": size, "freq_ghz": freq_ghz,
        "wavelength_m": round(wavelength(freq_ghz), 4),
        "points": points,
        "peak": {"angle": peak["angle"], "sigma_m2": peak["sigma_m2"], "dbsm": peak["dbsm"]},
        "at_0_deg": points[0], "at_30_deg": points[15], "at_60_deg": points[30],
        "detection_factor_vs_1m2": round(detection_factor(peak["sigma_m2"]), 3),
        "validity": validity_note(shape, size, freq_ghz),
        "comparisons": [{"name": n, "sigma_m2": s, "dbsm": round(dbsm(s), 1),
                         "detection_factor_vs_1m2": round(detection_factor(s), 2)}
                        for n, s in COMPARISONS],
        "note": "Educational estimator. Comparison values are rough public estimates, not classified data.",
    }


@app.get("/")
def index():
    return HTML


@app.get("/api/rcs")
def api():
    shape = request.args.get("shape", "sphere")
    if shape not in ("sphere", "plate", "cone", "cylinder", "corner"):
        return jsonify(error="Unknown shape"), 400
    try:
        size = float(request.args.get("size", 1.0))
        freq = float(request.args.get("freq_ghz", 10.0))
    except ValueError:
        return jsonify(error="Size and frequency must be numbers"), 400
    if size <= 0 or freq <= 0:
        return jsonify(error="Size and frequency must be positive"), 400
    return jsonify(sweep(shape, size, freq))


HTML = r'''<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Radar Cross Section Estimator</title>
<style>body{font-family:Arial;background:#08111d;color:#eef5ff;margin:0}main{max-width:1100px;margin:auto;padding:20px}.card{background:#102038;border:1px solid #28466e;border-radius:14px;padding:16px;margin:14px 0}
button{background:#f5c518;border:0;border-radius:9px;padding:11px 15px;font-weight:700;cursor:pointer}select,input{padding:10px;border-radius:8px}canvas{width:100%;max-width:560px;background:#0a1a30;border-radius:10px;display:block;margin:auto}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:10px}.stat{font-size:26px;font-weight:800}table{width:100%;border-collapse:collapse}td,th{padding:8px;border-bottom:1px solid #28466e;text-align:left}</style>
<main><h1>Radar Cross Section Estimator</h1>
<p>Educational estimator using basic physical optics for simple shapes. It shows why shaping and angle matter more than raw size: a flat plate facing a radar is a giant mirror, while the same plate edge on nearly vanishes. Comparison values are rough public estimates, not classified data.</p>
<section class="card">
<label>Shape <select id="shape"><option value="sphere">Sphere (size = radius)</option><option value="plate">Flat plate (size = side)</option><option value="cone">Cone (size = base radius)</option><option value="cylinder">Cylinder (size = length)</option><option value="corner">Corner reflector (size = edge)</option></select></label>
<label>Size (m) <input id="size" type="number" step="0.1" min="0.01" value="1"></label>
<label>Band <select id="band"><option value="1.3">L band 1.3 GHz</option><option value="3">S band 3 GHz</option><option value="10" selected>X band 10 GHz</option><option value="15">Ku band 15 GHz</option></select></label>
<label>Frequency (GHz) <input id="freq" type="number" step="0.1" min="0.1" value="10"></label>
<button onclick="load()">Estimate RCS</button> <span id="status"></span></section>
<section class="card"><canvas id="polar" width="560" height="560"></canvas>
<p>Polar plot of RCS in dBsm versus angle. 0 degrees is the reference direction (plate normal, cone nose, cylinder broadside). Further from center means a bigger radar return.</p>
<div class="cards" id="stats"></div><p id="validity"></p></section>
<section class="card"><h2>Rough public comparison estimates</h2><div id="comp"></div>
<p>Detection range scales with the fourth root of RCS, so cutting RCS by 10,000 only halves the range at which a radar first sees you. That is why stealth shaping is worth so much effort for what looks like a small range gain.</p></section></main>
<script>
let data=null;
band.onchange=()=>{freq.value=band.value};
async function load(){status.textContent='Calculating...';
 const q=new URLSearchParams({shape:shape.value,size:size.value,freq_ghz:freq.value});
 data=await(await fetch('/api/rcs?'+q)).json();status.textContent='';draw();render();}
function draw(){const c=document.getElementById('polar'),x=c.getContext('2d');const cx=280,cy=280,R=240;
 x.clearRect(0,0,560,560);x.strokeStyle='rgba(255,255,255,.25)';x.fillStyle='#9db0cc';x.font='13px Arial';
 const lo=-40,hi=Math.max(20,Math.ceil(data.peak.dbsm/10)*10);
 for(let db=lo;db<=hi;db+=20){const r=R*(db-lo)/(hi-lo);x.beginPath();x.arc(cx,cy,r,0,7);x.stroke();x.fillText(db+' dBsm',cx+4,cy-r+14);}
 for(let a=0;a<360;a+=30){const t=a*Math.PI/180;x.beginPath();x.moveTo(cx,cy);x.lineTo(cx+R*Math.sin(t),cy-R*Math.cos(t));x.stroke();
  x.fillText(a+'°',cx+(R+8)*Math.sin(t)-10,cy-(R+8)*Math.cos(t)+4);}
 x.strokeStyle='#f5c518';x.lineWidth=3;x.beginPath();
 const pts=data.points.concat(data.points.slice().reverse().map(p=>({angle:360-p.angle,dbsm:p.dbsm})));
 pts.forEach((p,i)=>{const r=R*Math.max(0,(p.dbsm-lo)/(hi-lo));const t=p.angle*Math.PI/180;
  const px=cx+r*Math.sin(t),py=cy-r*Math.cos(t);i?x.lineTo(px,py):x.moveTo(px,py);});
 x.closePath();x.stroke();}
function fmt(s){return s>=100?s.toFixed(0):s>=1?s.toFixed(2):s.toFixed(4)}
function render(){const p=data.peak;
 stats.innerHTML=[['Peak RCS',fmt(p.sigma_m2)+' m²'],['Peak',p.dbsm+' dBsm at '+p.angle+'°'],
 ['At 30 degrees',fmt(data.at_30_deg.sigma_m2)+' m²'],['At 60 degrees',fmt(data.at_60_deg.sigma_m2)+' m²'],
 ['Detection range vs 1 m²',data.detection_factor_vs_1m2+'x'],['Wavelength',data.wavelength_m+' m']]
 .map(([k,v])=>`<div class="card"><div class="stat">${v}</div>${k}</div>`).join('');
 validity.textContent=data.validity+' '+data.note;
 comp.innerHTML='<table><tr><th>Object</th><th>RCS (m²)</th><th>dBsm</th><th>Detection range vs 1 m²</th></tr>'+
 data.comparisons.map(c=>`<tr><td>${c.name}</td><td>${c.sigma_m2}</td><td>${c.dbsm}</td><td>${c.detection_factor_vs_1m2}x</td></tr>`).join('')+'</table>';}
load();
</script>'''

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5015)
