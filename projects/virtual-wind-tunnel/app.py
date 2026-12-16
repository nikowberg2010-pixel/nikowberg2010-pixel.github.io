"""Virtual Wind Tunnel: educational airflow visualizer and force estimator.
Not CFD. Uses standard drag coefficients and thin airfoil theory for estimates.
"""
import csv, io, math
from flask import Flask, request, jsonify, Response

app = Flask(__name__)
SHAPES = {
    "airfoil": {"name": "Airfoil wing", "cd0": 0.012, "area": 0.60, "length": 1.0},
    "sphere": {"name": "Sphere / ball", "cd0": 0.47, "area": 0.20, "length": 0.5},
    "cylinder": {"name": "Cylinder", "cd0": 1.10, "area": 0.30, "length": 0.5},
    "box": {"name": "Box / brick", "cd0": 1.05, "area": 0.35, "length": 0.6},
    "car": {"name": "Car", "cd0": 0.30, "area": 2.20, "length": 4.5},
    "jet": {"name": "F/A-18 style jet", "cd0": 0.025, "area": 37.0, "length": 17.0},
}

def simulate(shape="airfoil", speed_kmh=120, angle=6, scale=1.0, altitude_m=0):
    if shape not in SHAPES: shape = "airfoil"
    cfg = SHAPES[shape]
    speed = max(1.0, min(1200.0, float(speed_kmh))) / 3.6
    angle = max(-20.0, min(30.0, float(angle)))
    scale = max(0.2, min(3.0, float(scale)))
    altitude_m = max(0.0, min(12000.0, float(altitude_m)))
    rho = 1.225 * math.exp(-altitude_m / 8500.0)
    area = cfg["area"] * scale * scale
    length = cfg["length"] * scale
    q = 0.5 * rho * speed * speed
    alpha = math.radians(angle)
    if shape == "airfoil":
        cl = 2 * math.pi * alpha if angle <= 15 else max(0.2, 1.65 - 0.06 * (angle - 15))
        cd = cfg["cd0"] + 0.045 * cl * cl + (0.02 * max(0, angle - 15) ** 1.5)
    elif shape == "jet":
        cl = 0.08 * angle if angle <= 18 else max(0.3, 1.44 - 0.05 * (angle - 18))
        cd = cfg["cd0"] + 0.08 * cl * cl
    elif shape == "car":
        cl = -0.02 * angle
        cd = cfg["cd0"] * (1 + 0.01 * abs(angle))
    else:
        cl = 0.0
        cd = cfg["cd0"] * (1 + 0.005 * abs(angle))
    drag = q * area * cd
    lift = q * area * cl
    reynolds = rho * speed * length / 1.81e-5
    return {
        "shape": shape, "name": cfg["name"], "speed_kmh": round(speed * 3.6, 1),
        "speed_ms": round(speed, 2), "angle_deg": angle, "scale": scale,
        "altitude_m": altitude_m, "air_density": round(rho, 3),
        "dynamic_pressure_pa": round(q, 1), "reference_area_m2": round(area, 3),
        "cd": round(cd, 4), "cl": round(cl, 3),
        "drag_n": round(drag, 1), "lift_n": round(lift, 1),
        "drag_kgf": round(drag / 9.81, 1), "lift_kgf": round(lift / 9.81, 1),
        "reynolds": int(reynolds),
        "stall_warning": bool(shape in ("airfoil", "jet") and angle > 15),
        "note": "Educational estimate using standard coefficients, not CFD.",
    }

HTML = r"""<!doctype html><html><head><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>
<title>Virtual Wind Tunnel</title><style>
body{margin:0;font-family:Arial,sans-serif;background:#0b1220;color:#eef4ff}header{padding:20px;background:#101c33}
main{max-width:1180px;margin:auto;padding:18px}.grid{display:grid;grid-template-columns:300px 1fr;gap:16px}
.card{background:#13213c;border:1px solid #29456f;border-radius:14px;padding:16px}label{display:block;margin:14px 0 5px}
input,select{width:100%;padding:10px;border-radius:8px;border:1px solid #385985;background:#0b1220;color:white}
button{background:#f5c518;border:0;padding:12px 16px;border-radius:9px;font-weight:700;cursor:pointer;margin-top:14px}
canvas{width:100%;background:linear-gradient(#10294d,#0a1830);border-radius:12px}.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin-top:14px}
.stat{background:#0e1a30;border-radius:10px;padding:12px}.big{font-size:26px;font-weight:800}.muted{color:#a9bdd8}
@media(max-width:760px){.grid{grid-template-columns:1fr}}
</style></head><body><header><h1>Virtual Wind Tunnel</h1><p class=muted>Pick a shape, change the airflow, and see streamlines, lift, drag, and stall behavior. Educational estimates, not CFD.</p></header>
<main><div class=grid><section class=card>
<label>Object</label><select id=shape>
<option value=airfoil>Airfoil wing</option><option value=jet>F/A-18 style jet</option><option value=car>Car</option>
<option value=sphere>Sphere / ball</option><option value=cylinder>Cylinder</option><option value=box>Box / brick</option></select>
<label>Wind speed <span id=speedVal></span> km/h</label><input id=speed type=range min=10 max=900 value=180>
<label>Angle of attack <span id=angleVal></span> degrees</label><input id=angle type=range min=-10 max=30 value=6>
<label>Object scale <span id=scaleVal></span>x</label><input id=scale type=range min=0.4 max=2 step=0.1 value=1>
<label>Altitude <span id=altVal></span> m</label><input id=altitude type=range min=0 max=10000 step=250 value=0>
<button onclick=run()>Run wind tunnel</button> <button onclick=downloadCsv()>Export CSV</button>
<p id=warning class=muted></p></section>
<section class=card><canvas id=view width=820 height=430></canvas><div class=stats id=stats></div></section>
</div></main><script>
let result=null,particles=[];
for(let i=0;i<220;i++)particles.push({x:Math.random()*820,y:Math.random()*430});
function vals(){return{shape:shapeEl.value,speed_kmh:+speedEl.value,angle:+angleEl.value,scale:+scaleEl.value,altitude_m:+altitudeEl.value}}
const shapeEl=document.getElementById('shape'),speedEl=document.getElementById('speed'),angleEl=document.getElementById('angle'),scaleEl=document.getElementById('scale'),altitudeEl=document.getElementById('altitude');
function labels(){speedVal.textContent=speedEl.value;angleVal.textContent=angleEl.value;scaleVal.textContent=scaleEl.value;altVal.textContent=altitudeEl.value}
async function run(){labels();result=await(await fetch('/api/simulate',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(vals())})).json();
stats.innerHTML=[['Drag',result.drag_n+' N'],['Lift',result.lift_n+' N'],['Drag coefficient',result.cd],['Lift coefficient',result.cl],['Dynamic pressure',result.dynamic_pressure_pa+' Pa'],['Reynolds number',result.reynolds.toLocaleString()]].map(x=>`<div class=stat><div class=big>${x[1]}</div>${x[0]}</div>`).join('');
warning.textContent=result.stall_warning?'Stall warning: angle is high, lift stops growing cleanly and drag rises fast.':result.note;draw();}
function downloadCsv(){const v=vals();location='/api/export.csv?'+new URLSearchParams(v)}
function drawShape(ctx){const s=shapeEl.value,a=+angleEl.value*Math.PI/180;ctx.save();ctx.translate(410,215);ctx.rotate(-a);ctx.fillStyle='#d7e6ff';ctx.strokeStyle='#f5c518';ctx.lineWidth=3;
if(s==='sphere'){ctx.beginPath();ctx.arc(0,0,70,0,7);ctx.fill()}
else if(s==='cylinder'){ctx.fillRect(-45,-95,90,190)}
else if(s==='box'){ctx.fillRect(-95,-65,190,130)}
else if(s==='car'){ctx.beginPath();ctx.moveTo(-150,45);ctx.lineTo(-110,-5);ctx.lineTo(-45,-45);ctx.lineTo(70,-45);ctx.lineTo(130,5);ctx.lineTo(155,45);ctx.closePath();ctx.fill();ctx.fillStyle='#0b1220';[-90,90].forEach(x=>{ctx.beginPath();ctx.arc(x,55,28,0,7);ctx.fill()})}
else if(s==='jet'){ctx.beginPath();ctx.moveTo(190,0);ctx.lineTo(60,-28);ctx.lineTo(-35,-95);ctx.lineTo(-75,-30);ctx.lineTo(-165,-75);ctx.lineTo(-145,0);ctx.lineTo(-165,75);ctx.lineTo(-75,30);ctx.lineTo(-35,95);ctx.lineTo(60,28);ctx.closePath();ctx.fill()}
else{ctx.beginPath();ctx.moveTo(-170,18);ctx.quadraticCurveTo(-40,-58,175,-4);ctx.quadraticCurveTo(30,34,-170,18);ctx.fill()}
ctx.restore()}
function frame(){const c=document.getElementById('view'),ctx=c.getContext('2d');ctx.clearRect(0,0,820,430);
ctx.strokeStyle='rgba(120,190,255,.18)';for(let y=35;y<430;y+=45){ctx.beginPath();ctx.moveTo(0,y);ctx.lineTo(820,y);ctx.stroke()}
const speed=1+ +speedEl.value/90,ang=+angleEl.value;
particles.forEach(p=>{const dx=p.x-410,dy=p.y-215,d=Math.hypot(dx,dy);let vy=0;
if(d<190)vy=(dy<0?-1:1)*(190-d)/28+(shapeEl.value==='airfoil'||shapeEl.value==='jet'?-ang/8:0);
if(result&&result.stall_warning&&dx>0&&Math.abs(dy)<110)vy+=(Math.random()-0.5)*7;
ctx.strokeStyle='rgba(140,220,255,.85)';ctx.beginPath();ctx.moveTo(p.x,p.y);ctx.lineTo(p.x+18,p.y+vy);ctx.stroke();
p.x+=speed;p.y+=vy;if(p.x>835){p.x=-10;p.y=Math.random()*430}if(p.y<0)p.y=425;if(p.y>430)p.y=5});
drawShape(ctx);requestAnimationFrame(frame)}
[shapeEl,speedEl,angleEl,scaleEl,altitudeEl].forEach(e=>e.addEventListener('input',run));run();frame();
</script></body></html>"""

@app.get("/")
def index(): return HTML

@app.post("/api/simulate")
def api_simulate():
    b = request.get_json(force=True)
    return jsonify(simulate(b.get("shape", "airfoil"), b.get("speed_kmh", 120),
                            b.get("angle", 6), b.get("scale", 1), b.get("altitude_m", 0)))

@app.get("/api/export.csv")
def export_csv():
    r = simulate(request.args.get("shape", "airfoil"), request.args.get("speed_kmh", 120),
                 request.args.get("angle", 6), request.args.get("scale", 1), request.args.get("altitude_m", 0))
    out = io.StringIO(); w = csv.writer(out); w.writerow(r.keys()); w.writerow(r.values())
    return Response(out.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=wind_tunnel_result.csv"})

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5006)
