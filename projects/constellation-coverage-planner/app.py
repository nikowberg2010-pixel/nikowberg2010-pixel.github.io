"""Constellation Coverage Planner. Run python app.py, open http://127.0.0.1:5016

How many satellites, at what altitude and inclination, does it take to keep
a place on Earth covered? This tool computes each satellite footprint from
spherical geometry, then estimates instant Earth coverage, whether a ground
site can expect continuous coverage, and the typical revisit gap.

Honest limits: instant coverage from adding up footprint areas is an upper
bound. Real constellations lose coverage to footprint overlap, and whether
a specific site is covered at a specific minute depends on orbital phasing,
which this planner does not simulate. Treat the numbers as trade study
estimates, the same first pass an engineer makes before a full simulation.
"""
import math
from flask import Flask, jsonify, request

app = Flask(__name__)
RE = 6371.0            # Earth radius, km
MU = 398600.4418       # Earth gravitational parameter, km^3/s^2

PRESETS = {
    "GPS like":        {"alt_km": 20200, "incl_deg": 55.0, "sats": 24,  "planes": 6,  "min_el_deg": 10},
    "Iridium like":    {"alt_km": 780,   "incl_deg": 86.4, "sats": 66,  "planes": 6,  "min_el_deg": 10},
    "Starlink like":   {"alt_km": 550,   "incl_deg": 53.0, "sats": 1584, "planes": 72, "min_el_deg": 25},
    "Missile warning LEO": {"alt_km": 1200, "incl_deg": 87.0, "sats": 28, "planes": 7, "min_el_deg": 5},
}


def footprint(alt_km, min_el_deg):
    """Central angle and ground radius of one satellite footprint.

    lambda = acos( (Re/(Re+h)) * cos(E) ) - E, where E is the minimum
    elevation angle a ground user needs. Below that elevation the satellite
    is too close to the horizon to use.
    """
    e = math.radians(min_el_deg)
    lam = math.acos(max(-1.0, min(1.0, RE / (RE + alt_km) * math.cos(e)))) - e
    return lam, RE * lam


def period_min(alt_km):
    a = RE + alt_km
    return 2 * math.pi * math.sqrt(a ** 3 / MU) / 60.0


def cap_fraction(lam):
    """Fraction of Earth surface inside one footprint (spherical cap)."""
    return (1 - math.cos(lam)) / 2.0


def coverage(alt_km, incl_deg, sats, planes, min_el_deg, site_lat_deg):
    if not (150 <= alt_km <= 40000):
        raise ValueError("Altitude must be between 150 and 40000 km")
    if not (0 <= incl_deg <= 90):
        raise ValueError("Inclination must be between 0 and 90 degrees")
    if not (1 <= sats <= 20000):
        raise ValueError("Satellites must be between 1 and 20000")
    if not (1 <= planes <= sats):
        raise ValueError("Planes must be between 1 and the satellite count")
    if not (0 <= min_el_deg <= 60):
        raise ValueError("Minimum elevation must be between 0 and 60 degrees")
    if not (-90 <= site_lat_deg <= 90):
        raise ValueError("Site latitude must be between -90 and 90 degrees")

    lam, radius_km = footprint(alt_km, min_el_deg)
    lam_deg = math.degrees(lam)
    frac = cap_fraction(lam)
    upper = min(1.0, sats * frac)
    # Overlap adjusted estimate: if footprints were scattered at random,
    # the covered fraction follows 1 - exp(-N * cap fraction). Real Walker
    # constellations phase satellites to beat random, so truth sits between
    # this estimate and the upper bound.
    adjusted = 1 - math.exp(-sats * frac)
    overlap = sats * frac > 1.0

    per_plane = sats / planes
    along_spacing = 360.0 / per_plane          # degrees between sats in a plane
    plane_spacing = 360.0 / planes             # degrees of longitude between planes
    # Longitude degrees shrink toward the poles, so cross track spacing at
    # the site latitude is tighter than at the equator.
    cross_spacing = plane_spacing * math.cos(math.radians(site_lat_deg))
    reachable = abs(site_lat_deg) <= incl_deg + lam_deg
    diameter = 2 * lam_deg
    continuous = bool(reachable and diameter >= along_spacing and diameter >= cross_spacing)

    # Site coverage fraction estimate. Satellites spend more time near their
    # inclination latitude, so density rises there. Weight capped at 3x.
    if not reachable:
        site_fraction = 0.0
    else:
        s = math.sin(math.radians(site_lat_deg)) / max(0.05, math.sin(math.radians(incl_deg)))
        weight = min(3.0, 1.0 / math.sqrt(max(0.05, 1 - min(0.99, s * s)))) if incl_deg > 1 else 1.0
        site_fraction = 1 - math.exp(-sats * frac * weight)
        if continuous:
            site_fraction = max(site_fraction, 0.99)

    period = period_min(alt_km)
    if site_fraction >= 0.99:
        gap_min = 0.0
    elif site_fraction <= 0.001:
        gap_min = None
    else:
        # Rough mean gap: uncovered share of each orbital period, spread
        # across the passes the constellation makes over the site.
        passes_per_day = max(1.0, sats * (1440.0 / period) * (diameter / 360.0))
        gap_min = round((1 - site_fraction) * 1440.0 / passes_per_day, 1)

    trade = []
    for n in (1, 3, 6, 12, 24, 48, 66, 100, 200, 500, 1000, 2000):
        trade.append({
            "sats": n,
            "upper_pct": round(100 * min(1.0, n * frac), 2),
            "adjusted_pct": round(100 * (1 - math.exp(-n * frac)), 2),
        })

    warnings = []
    if overlap:
        warnings.append("Footprints overlap at this satellite count, so the instant coverage upper bound overstates reality. Use the overlap adjusted estimate as the floor.")
    if not reachable:
        warnings.append("Site latitude is beyond inclination plus footprint reach. This constellation never sees the site. Raise inclination or altitude.")
    if reachable and not continuous:
        warnings.append("Coverage at the site is intermittent. Footprint diameter does not yet bridge the along track and cross track spacing.")
    if incl_deg < abs(site_lat_deg):
        warnings.append("Inclination is below the site latitude, so passes only happen near the edge of the footprint where elevation is lowest.")

    return {
        "inputs": {"alt_km": alt_km, "incl_deg": incl_deg, "sats": sats, "planes": planes,
                   "min_el_deg": min_el_deg, "site_lat_deg": site_lat_deg},
        "footprint_central_angle_deg": round(lam_deg, 2),
        "footprint_radius_km": round(radius_km),
        "footprint_diameter_km": round(2 * radius_km),
        "period_min": round(period, 1),
        "orbits_per_day": round(1440.0 / period, 2),
        "one_sat_earth_pct": round(100 * frac, 3),
        "instant_coverage_upper_pct": round(100 * upper, 2),
        "instant_coverage_adjusted_pct": round(100 * adjusted, 2),
        "overlap_warning": overlap,
        "sats_per_plane": round(per_plane, 1),
        "along_track_spacing_deg": round(along_spacing, 1),
        "cross_track_spacing_deg": round(cross_spacing, 1),
        "site_reachable": reachable,
        "continuous_coverage_estimate": continuous,
        "site_coverage_pct_estimate": round(100 * site_fraction, 1),
        "revisit_gap_min_estimate": gap_min,
        "trade_table": trade,
        "warnings": warnings,
        "limits": "Instant coverage is an upper bound before overlap. Continuous coverage and revisit gap are geometry estimates, not a phasing simulation.",
    }


@app.get("/")
def index():
    return HTML


@app.get("/api/coverage")
def api():
    try:
        return jsonify(coverage(
            float(request.args.get("alt_km", 20200)),
            float(request.args.get("incl_deg", 55)),
            int(request.args.get("sats", 24)),
            int(request.args.get("planes", 6)),
            float(request.args.get("min_el_deg", 10)),
            float(request.args.get("site_lat_deg", 38.9)),
        ))
    except (ValueError, TypeError) as exc:
        return jsonify(error=str(exc)), 400


@app.get("/api/presets")
def presets():
    return jsonify(PRESETS)


HTML = r'''<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Constellation Coverage Planner</title>
<style>body{font-family:Arial;background:#08111d;color:#eef5ff;margin:0}main{max-width:1100px;margin:auto;padding:20px}
.card{background:#102038;border:1px solid #28466e;border-radius:14px;padding:16px;margin:14px 0}
button{background:#f5c518;border:0;border-radius:9px;padding:11px 15px;font-weight:700;cursor:pointer;margin:2px}
button.preset{background:#1d3a63;color:#eef5ff;border:1px solid #35507a}
input{padding:9px;border-radius:8px;width:110px}label{display:inline-block;margin:6px 12px 6px 0}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:10px}.stat{font-size:26px;font-weight:800}
table{width:100%;border-collapse:collapse}td,th{padding:7px;border-bottom:1px solid #28466e;text-align:right}
td:first-child,th:first-child{text-align:left}.warn{color:#ffd166}</style>
<main><h1>Constellation Coverage Planner</h1>
<p>How many satellites, at what altitude and inclination, to keep a place covered?
Footprints come from spherical geometry. Instant coverage is an upper bound before
overlap, and continuous coverage is a geometry estimate, not a phasing simulation.</p>
<section class="card"><div id="presets"></div>
<div style="margin-top:10px">
<label>Altitude km <input id="alt_km" type="number" value="20200"></label>
<label>Inclination deg <input id="incl_deg" type="number" value="55"></label>
<label>Satellites <input id="sats" type="number" value="24"></label>
<label>Planes <input id="planes" type="number" value="6"></label>
<label>Min elevation deg <input id="min_el_deg" type="number" value="10"></label>
<label>Site latitude <input id="site_lat_deg" type="number" value="38.9"></label>
<button onclick="load()">Plan coverage</button></div><p id="status"></p></section>
<section class="card"><div class="cards" id="stats"></div><div id="warnings"></div></section>
<section class="card"><h2>Trade table: satellites vs Earth coverage</h2><div id="trade"></div>
<p>Upper bound adds footprint areas with no overlap. Adjusted assumes random placement.
A well phased constellation lands between the two.</p></section></main>
<script>
const FIELDS=['alt_km','incl_deg','sats','planes','min_el_deg','site_lat_deg'];
async function load(){
  const q=new URLSearchParams(); FIELDS.forEach(f=>q.set(f,document.getElementById(f).value));
  const r=await fetch('/api/coverage?'+q); const d=await r.json();
  if(d.error){document.getElementById('status').textContent=d.error;return;}
  document.getElementById('status').textContent='';
  const gap=d.revisit_gap_min_estimate===null?'never':(d.revisit_gap_min_estimate===0?'none, continuous':'about '+d.revisit_gap_min_estimate+' min');
  const rows=[['Footprint radius',d.footprint_radius_km.toLocaleString()+' km'],
   ['Footprint angle',d.footprint_central_angle_deg+' deg'],
   ['Orbital period',d.period_min+' min'],
   ['One satellite covers',d.one_sat_earth_pct+'% of Earth'],
   ['Instant coverage upper bound',d.instant_coverage_upper_pct+'%'],
   ['Overlap adjusted estimate',d.instant_coverage_adjusted_pct+'%'],
   ['Continuous at site?',d.continuous_coverage_estimate?'Yes, estimated':'No'],
   ['Site coverage estimate',d.site_coverage_pct_estimate+'% of the time'],
   ['Revisit gap estimate',gap]];
  document.getElementById('stats').innerHTML=rows.map(([k,v])=>`<div class="card"><div class="stat">${v}</div>${k}</div>`).join('');
  document.getElementById('warnings').innerHTML=d.warnings.map(w=>`<p class="warn">${w}</p>`).join('')+`<p>${d.limits}</p>`;
  document.getElementById('trade').innerHTML='<table><tr><th>Satellites</th><th>Upper bound %</th><th>Adjusted %</th></tr>'+
   d.trade_table.map(t=>`<tr><td>${t.sats}</td><td>${t.upper_pct}</td><td>${t.adjusted_pct}</td></tr>`).join('')+'</table>';
}
fetch('/api/presets').then(r=>r.json()).then(p=>{
  document.getElementById('presets').innerHTML=Object.keys(p).map(name=>
   `<button class="preset" onclick="preset('${name}')">${name}</button>`).join('');
  window._presets=p;
});
function preset(name){const p=window._presets[name];
  ['alt_km','incl_deg','sats','planes','min_el_deg'].forEach(f=>document.getElementById(f).value=p[f]); load();}
load();
</script>'''

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5016)
