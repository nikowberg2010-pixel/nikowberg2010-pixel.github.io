"""Rocket Flight Simulator. Run python app.py, open http://127.0.0.1:5001"""
import csv, io, math
from flask import Flask, jsonify, request, send_file
app = Flask(__name__)

def simulate(p):
    dt=0.02; t=x=y=vx=vy=0.0; angle=math.radians(p['angle']); mass=p['dry_mass']+p['prop_mass']
    rows=[]; apogee=max_speed=0; phase='powered'
    while t < 300:
        thrust=p['thrust'] if t < p['burn_time'] else 0
        if thrust==0 and phase=='powered': phase='coast'
        if vy<0 and y>1: phase='descent'
        speed=math.hypot(vx,vy); area=math.pi*(p['diameter']/2)**2
        rho=1.225*math.exp(-max(y,0)/8500)
        cd=p['cd'] if phase!='descent' else p['parachute_cd']
        ref_area=area if phase!='descent' else p['parachute_area']
        drag=0.5*rho*speed*speed*cd*ref_area
        ux,uy=(vx/speed,vy/speed) if speed>0.1 else (math.cos(angle),math.sin(angle))
        # Thrust follows launch direction early, then velocity direction.
        tx,ty=(math.cos(angle),math.sin(angle)) if speed<20 else (ux,uy)
        ax=(thrust*tx-drag*ux)/mass; ay=(thrust*ty-drag*uy)/mass-9.81
        vx+=ax*dt; vy+=ay*dt; x+=vx*dt; y=max(0,y+vy*dt); t+=dt
        if t<p['burn_time']: mass=max(p['dry_mass'],mass-p['prop_mass']/p['burn_time']*dt)
        apogee=max(apogee,y); max_speed=max(max_speed,speed)
        if len(rows)==0 or t-rows[-1]['t']>=0.1:
            rows.append({'t':round(t,2),'x':round(x,2),'y':round(y,2),'vx':round(vx,2),'vy':round(vy,2),'speed':round(speed,2),'phase':phase})
        if t>1 and y<=0 and vy<0:
            rows.append({'t':round(t,2),'x':round(x,2),'y':0,'vx':round(vx,2),'vy':round(vy,2),'speed':round(speed,2),'phase':'landed'})
            break
    return {'rows':rows,'summary':{'apogee_m':round(apogee,1),'max_speed_ms':round(max_speed,1),
      'max_speed_kmh':round(max_speed*3.6),'flight_time_s':round(t,1),'range_m':round(x,1),
      'thrust_to_weight':round(p['thrust']/((p['dry_mass']+p['prop_mass'])*9.81),2)}}

DEFAULTS={'dry_mass':0.45,'prop_mass':0.08,'thrust':28,'burn_time':1.6,'diameter':0.066,'cd':0.55,
          'angle':88,'parachute_cd':1.4,'parachute_area':0.12}
@app.get('/')
def index(): return HTML
@app.post('/api/simulate')
def api():
    p={**DEFAULTS,**request.get_json(force=True)}
    p={k:float(v) for k,v in p.items()}
    if p['thrust']/((p['dry_mass']+p['prop_mass'])*9.81)<=1:
        return jsonify(error='Thrust to weight is 1 or less, so this rocket will not lift off. Increase thrust or reduce mass.'),400
    return jsonify(simulate(p))
@app.post('/api/export')
def export():
    rows=request.get_json(force=True)['rows']; out=io.StringIO(); w=csv.DictWriter(out,fieldnames=rows[0].keys());w.writeheader();w.writerows(rows)
    return send_file(io.BytesIO(out.getvalue().encode()),mimetype='text/csv',as_attachment=True,download_name='rocket-flight.csv')
HTML=r'''<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Rocket Flight Simulator</title>
<style>body{font-family:Arial;background:#0d1512;color:#eef5ef;margin:0}main{max-width:1100px;margin:auto;padding:20px}.card{background:#16241c;border:1px solid #2b4636;border-radius:14px;padding:16px;margin:14px 0}
.grid{display:grid;grid-template-columns:320px 1fr;gap:14px}@media(max-width:800px){.grid{grid-template-columns:1fr}}label{display:block;margin:10px 0}input{width:100%;padding:9px;border-radius:8px}
button{background:#f5c518;border:0;border-radius:9px;padding:11px 15px;font-weight:700;cursor:pointer}canvas{width:100%;background:#08110d;border-radius:10px}.stat{font-size:28px;font-weight:800}.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px}</style>
<main><h1>Rocket Flight Simulator</h1><p>Change the rocket, launch it, and see apogee, speed, range and the flight path. The model includes thrust, gravity, air density changing with altitude, drag and parachute descent.</p>
<div class="grid"><section class="card"><h2>Rocket settings</h2><div id="fields"></div><button onclick="run()">Launch simulation</button> <button onclick="exportCsv()">Export CSV</button><p id="err"></p></section>
<section class="card"><h2>Flight path</h2><canvas id="chart" width="900" height="560"></canvas><div class="cards" id="stats"></div></section></div></main>
<script>
const defaults={dry_mass:['Dry mass kg',0.45],prop_mass:['Propellant mass kg',0.08],thrust:['Average thrust N',28],burn_time:['Burn time s',1.6],diameter:['Body diameter m',0.066],cd:['Drag coefficient',0.55],angle:['Launch angle degrees',88],parachute_cd:['Parachute drag coefficient',1.4],parachute_area:['Parachute area m2',0.12]};
let result=null;document.getElementById('fields').innerHTML=Object.entries(defaults).map(([k,[label,v]])=>`<label>${label}<input id="${k}" type="number" step="any" value="${v}"></label>`).join('');
async function run(){const body={};Object.keys(defaults).forEach(k=>body[k]=+document.getElementById(k).value);
 const r=await fetch('/api/simulate',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});result=await r.json();
 if(result.error){document.getElementById('err').textContent=result.error;return}document.getElementById('err').textContent='';draw();stats();}
function stats(){const s=result.summary;document.getElementById('stats').innerHTML=[['Apogee',s.apogee_m+' m'],['Max speed',s.max_speed_kmh+' km/h'],['Flight time',s.flight_time_s+' s'],['Range',s.range_m+' m'],['Thrust to weight',s.thrust_to_weight]].map(([k,v])=>`<div class="card"><div class="stat">${v}</div>${k}</div>`).join('');}
function draw(){const c=document.getElementById('chart'),x=c.getContext('2d');x.clearRect(0,0,900,560);const rows=result.rows;
 const maxX=Math.max(...rows.map(r=>r.x),10),maxY=Math.max(...rows.map(r=>r.y),10);x.strokeStyle='#466653';x.strokeRect(50,30,810,480);
 x.strokeStyle='#f5c518';x.lineWidth=4;x.beginPath();rows.forEach((r,i)=>{const px=50+r.x/maxX*810,py=510-r.y/maxY*480;i?x.lineTo(px,py):x.moveTo(px,py)});x.stroke();
 x.fillStyle='white';x.font='18px Arial';x.fillText('Range '+maxX.toFixed(0)+' m',650,545);x.fillText('Altitude '+maxY.toFixed(0)+' m',55,25);}
async function exportCsv(){const r=await fetch('/api/export',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(result)});
 const a=document.createElement('a');a.href=URL.createObjectURL(await r.blob());a.download='rocket-flight.csv';a.click();}
run();
</script>'''
if __name__=='__main__': app.run(host='127.0.0.1',port=5001)
