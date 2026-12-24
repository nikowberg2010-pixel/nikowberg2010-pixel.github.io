"""Satellite Tracker. Run python app.py, open http://127.0.0.1:5002

Uses current two line element data from CelesTrak and the SGP4 orbit model.
If live data is unavailable it reports an error instead of showing a
stale position as if it were current, because old orbital data becomes
inaccurate within days.
"""
import json, math, time, urllib.request
from datetime import datetime, timedelta, timezone
from flask import Flask, jsonify, request
from sgp4.api import Satrec, jday
app=Flask(__name__)
SATELLITES={'ISS (ZARYA)':25544,'NOAA 19':33591,'TERRA':25994,'AQUA':27424,'SUOMI NPP':37849}
SAMPLE_TLE=("1 25544U 98067A   24001.50000000  .00016717  00000-0  10270-3 0  9009",
            "2 25544  51.6400 208.9163 0006703  69.9862  25.2906 15.49560532    18")

CACHE={}
def _get(url):
    req=urllib.request.Request(url,headers={'User-Agent':'SatelliteTracker/1.1 (student portfolio project)'})
    with urllib.request.urlopen(req,timeout=15) as response:
        return response.read().decode()
def fetch_tle(norad):
    # CelesTrak asks clients not to refetch unchanged elements, so cache 2 hours.
    hit=CACHE.get(norad)
    if hit and time.time()-hit[0]<7200: return hit[1],hit[2],hit[3]
    errors=[]
    try:
        lines=[line.strip() for line in _get(f"https://celestrak.org/NORAD/elements/gp.php?CATNR={norad}&FORMAT=TLE").splitlines() if line.strip()]
        tle=[line for line in lines if line.startswith(('1 ','2 '))]
        if len(tle)!=2 or int(tle[0][2:7])!=norad: raise ValueError('CelesTrak did not return a matching TLE')
        result=(tle[0],tle[1],'Live CelesTrak TLE')
    except Exception as exc:
        errors.append(str(exc))
        if norad!=25544: raise RuntimeError('Live orbital data unavailable for this satellite. Try again later.') from exc
        # ISS only backup source, verified against its own position feed.
        data=json.loads(_get('https://api.wheretheiss.at/v1/satellites/25544/tles'))
        if int(data['line1'][2:7])!=25544: raise ValueError('Backup TLE did not match the ISS')
        result=(data['line1'],data['line2'],'Live backup TLE (wheretheiss.at), CelesTrak unreachable')
    CACHE[norad]=(time.time(),*result)
    return result

def gmst(dt):
    jd=dt.timestamp()/86400+2440587.5; t=(jd-2451545)/36525
    return math.radians((280.46061837+360.98564736629*(jd-2451545)+0.000387933*t*t)%360)

def position(sat,dt):
    jd,fr=jday(dt.year,dt.month,dt.day,dt.hour,dt.minute,dt.second+dt.microsecond/1e6)
    err,r,v=sat.sgp4(jd,fr)
    if err: raise ValueError(f'SGP4 error {err}')
    theta=gmst(dt); x=math.cos(theta)*r[0]+math.sin(theta)*r[1]; y=-math.sin(theta)*r[0]+math.cos(theta)*r[1]; z=r[2]
    lon=math.degrees(math.atan2(y,x)); p=math.hypot(x,y); lat=math.atan2(z,p); 
    for _ in range(5):
        n=6378.137/math.sqrt(1-0.00669438*math.sin(lat)**2); lat=math.atan2(z+0.00669438*n*math.sin(lat),p)
    alt=p/math.cos(lat)-6378.137/math.sqrt(1-0.00669438*math.sin(lat)**2)
    return {'lat':round(math.degrees(lat),3),'lon':round(lon,3),'alt_km':round(alt,1),
            'speed_kmh':round(math.sqrt(sum(c*c for c in v))*3600)}

VERSION='2026-12-24 topocentric parallax angle'
REPEAT_TOLERANCE_DEG=1.0
REPEAT_MAX_CYCLE_DAYS=30
# ISS amateur voice downlink. Used as the reference frequency for every
# satellite unless the caller picks another, so the shift stays comparable.
DEFAULT_DOWNLINK_MHZ=145.8
SPEED_OF_LIGHT_KM_S=299792.458
COMPASS_POINTS=['N','NNE','NE','ENE','E','ESE','SE','SSE','S','SSW','SW','WSW','W','WNW','NW','NNW']

def azimuth_deg(pos,obs_lat,obs_lon):
    """Initial great circle bearing from observer to the sub satellite point,
    in degrees clockwise from north. This is the compass direction to look,
    to the accuracy of the spherical Earth model used for elevation here."""
    lat1,lon1,lat2,lon2=map(math.radians,[obs_lat,obs_lon,pos['lat'],pos['lon']])
    dlon=lon2-lon1
    y=math.sin(dlon)*math.cos(lat2)
    x=math.cos(lat1)*math.sin(lat2)-math.sin(lat1)*math.cos(lat2)*math.cos(dlon)
    return round(math.degrees(math.atan2(y,x))%360,1)

def compass_point(azimuth):
    return COMPASS_POINTS[int((azimuth%360)/22.5+0.5)%16]

def direction(pos,obs_lat,obs_lon):
    az=azimuth_deg(pos,obs_lat,obs_lon)
    return {'azimuth_deg':az,'compass':compass_point(az)}

def slant_range_km(pos,obs_lat,obs_lon):
    """Straight line distance from observer to satellite, in km, on the
    same spherical Earth model as elevation. Overhead it equals the
    altitude; near the horizon it is several times the altitude, which is
    why a low pass looks dimmer and moves slower across the sky."""
    lat1,lon1,lat2,lon2=map(math.radians,[obs_lat,obs_lon,pos['lat'],pos['lon']])
    central=math.acos(max(-1,min(1,math.sin(lat1)*math.sin(lat2)+math.cos(lat1)*math.cos(lat2)*math.cos(lon2-lon1))))
    re=6371; rs=re+pos['alt_km']
    return round(math.sqrt(re*re+rs*rs-2*re*rs*math.cos(central)),1)

def elevation(pos,obs_lat,obs_lon):
    lat1,lon1,lat2,lon2=map(math.radians,[obs_lat,obs_lon,pos['lat'],pos['lon']])
    central=math.acos(max(-1,min(1,math.sin(lat1)*math.sin(lat2)+math.cos(lat1)*math.cos(lat2)*math.cos(lon2-lon1))))
    re=6371; rs=re+pos['alt_km']
    return math.degrees(math.atan2(math.cos(central)-re/rs,math.sin(central))) if central>1e-6 else 90

def doppler_shift_khz(downlink_mhz, range_rate_km_s):
    """Doppler shift of a downlink, in kHz, from range rate in km/s.

    Range rate is how fast the slant range changes. Negative means the
    satellite is approaching, so the received frequency is higher than
    transmitted, the same effect as an ambulance siren rising as it nears.
    Shift is minus frequency times range rate over the speed of light.
    At 145.8 MHz a fast ISS approach shifts the signal up by roughly
    3.4 kHz, enough that radio operators tune high at the start of a
    pass and low at the end.
    """
    if not 1<=downlink_mhz<=10000:
        raise ValueError('Downlink frequency must be between 1 and 10000 MHz.')
    return round(-downlink_mhz*1e6*range_rate_km_s/SPEED_OF_LIGHT_KM_S/1000,2)

def doppler_estimate(downlink_mhz, range_rate_km_s):
    shift=doppler_shift_khz(downlink_mhz, range_rate_km_s)
    direction=('approaching, tune high' if range_rate_km_s<-0.1 else
               'receding, tune low' if range_rate_km_s>0.1 else
               'near closest approach, shift near zero')
    return {'downlink_mhz':downlink_mhz,'range_rate_km_s':round(range_rate_km_s,2),
            'doppler_shift_khz':shift,
            'received_mhz':round(downlink_mhz+shift/1000,5),
            'doppler_direction':direction}

def range_rate_km_s(sat,dt,obs_lat,obs_lon):
    """Central difference of slant range over 60 seconds around dt."""
    before=slant_range_km(position(sat,dt-timedelta(seconds=30)),obs_lat,obs_lon)
    after=slant_range_km(position(sat,dt+timedelta(seconds=30)),obs_lat,obs_lon)
    return (after-before)/60

def signal_light_time(slant_range_km_value):
    """How long a radio signal takes to reach the satellite, in ms.

    Radio travels at the speed of light, so the delay is slant range
    over c. For a low orbit satellite overhead that is barely a
    millisecond, which is why ISS voice contacts feel instant. The
    same math at geostationary distance gives about a quarter second
    round trip, which is why satellite phone and internet links from
    geostationary orbit have that noticeable pause. It also means
    the position you see is always slightly in the past, by exactly
    this much. One way and round trip are both reported, because
    round trip is what a conversation or a ping actually feels.
    """
    if not math.isfinite(slant_range_km_value) or slant_range_km_value<0:
        raise ValueError('Slant range must be a finite number at or above zero.')
    one_way_ms=slant_range_km_value/SPEED_OF_LIGHT_KM_S*1000
    verdict=('effectively instant, a low orbit pass overhead'
             if one_way_ms<2 else
             'a few milliseconds, still instant to a human ear'
             if one_way_ms<15 else
             'a noticeable lag on a voice link'
             if one_way_ms<60 else
             'geostationary scale lag, the pause is the speed of light, not the equipment')
    return {'signal_one_way_ms':round(one_way_ms,2),
            'signal_round_trip_ms':round(2*one_way_ms,2),
            'signal_delay_verdict':verdict}

def horizon_footprint(alt_km):
    """How much of Earth is in view from this altitude, spherical Earth.

    The horizon is where the line of sight is tangent to the Earth, so
    the central angle from the sub satellite point to the horizon is
    acos(Re / (Re + alt)). The footprint radius is that angle as a
    ground arc, and the visible share of the surface is the spherical
    cap fraction (1 - cos(angle)) / 2. From ISS altitude that is only
    about 3 percent of the surface, which is why one satellite cannot
    watch the whole planet and constellations need many satellites.
    Assumes a spherical Earth of radius 6371 km, same as elevation and
    slant range here, and ignores terrain and refraction.
    """
    if not math.isfinite(alt_km) or alt_km < 0:
        raise ValueError('Altitude must be a finite number at or above zero.')
    re = 6371
    central = math.acos(re / (re + alt_km))
    return {'horizon_central_angle_deg': round(math.degrees(central), 1),
            'horizon_footprint_radius_km': round(re * central),
            'visible_earth_fraction_pct': round(100 * (1 - math.cos(central)) / 2, 2)}

def orbital_period_estimate(alt_km):
    """Orbital period from altitude alone, assuming a circular orbit.

    Kepler third law with Earth gravitational parameter 398600 km3/s2:
    period is 2 pi sqrt(a cubed over mu), where a is Earth radius plus
    altitude on the same spherical Earth model as the rest of this app.
    Real orbits here are near circular, so the estimate is close, but
    it is still an estimate from one altitude snapshot, not the exact
    period in the TLE. Orbits per day uses a 1440 minute day. The
    ground track shift uses the 1436 minute sidereal day, because
    Earth rotates once relative to the stars in that time, which is
    why each ISS orbit passes about 23 degrees farther west and the
    same pass times do not repeat the next day.
    """
    if not math.isfinite(alt_km) or alt_km < 0:
        raise ValueError('Altitude must be a finite number at or above zero.')
    period_min = 2 * math.pi * math.sqrt((6371 + alt_km) ** 3 / 398600.4418) / 60
    return {'orbital_period_min': round(period_min, 1),
            'orbits_per_day': round(1440 / period_min, 2),
            'ground_track_shift_deg_per_orbit': round(360 * period_min / 1436.07, 1)}

def orbital_velocity_energy(alt_km):
    """Circular orbit speed and specific orbital energy from altitude.

    Speed is sqrt(mu over r) and specific orbital energy, energy per
    kilogram, is minus mu over 2 r, with r Earth radius plus altitude
    on the same spherical Earth model as the period estimate. Energy
    per kilogram in km2/s2 is the same number in megajoules per
    kilogram. The total is negative because the orbit is bound: that
    many megajoules per kilogram would have to be added to escape
    Earth entirely. Kinetic energy per kilogram is exactly the
    positive mirror of the total for a circular orbit, and potential
    energy is twice the total, which is why a higher orbit is slower
    yet closer to escaping. Its kinetic energy fell, but its
    potential energy rose by more. This is a circular orbit estimate
    from one altitude, labeled as such, and sits beside the SGP4
    speed rather than replacing it. Real orbits here are near
    circular, so the two speeds should agree closely, and any gap is
    the orbit not being a perfect circle.
    """
    if not math.isfinite(alt_km) or alt_km < 0:
        raise ValueError('Altitude must be a finite number at or above zero.')
    mu=398600.4418; radius=6371+alt_km
    speed_km_s=math.sqrt(mu/radius)
    specific_energy=-mu/(2*radius)
    verdict=('low orbit speed, most of the energy is kinetic and escape is far away'
             if speed_km_s>=7 else
             'higher and slower, but total energy is closer to zero, so escape takes less added energy'
             if speed_km_s>=3.5 else
             'slow high orbit, total energy only just below zero, a small push per kilogram escapes Earth')
    return {'orbital_velocity_km_s':round(speed_km_s,2),
            'orbital_velocity_kmh':round(speed_km_s*3600),
            'kinetic_energy_mj_per_kg':round(speed_km_s**2/2,2),
            'potential_energy_mj_per_kg':round(-mu/radius,2),
            'specific_orbital_energy_mj_per_kg':round(specific_energy,2),
            'orbital_energy_verdict':verdict}

def sun_direction_eci(dt):
    """Unit vector toward the Sun in Earth centred inertial coordinates.

    Low precision solar position (mean longitude plus the two largest
    equation of centre terms, fixed obliquity). That is accurate to
    roughly a hundredth of a degree, far finer than the shadow edge
    uncertainty from the spherical Earth model used here, and it needs
    no ephemeris file or network call.
    """
    n=dt.timestamp()/86400-10957.5  # days since J2000.0
    mean_lon=(280.460+0.9856474*n)%360
    anomaly=math.radians((357.528+0.9856003*n)%360)
    ecliptic_lon=math.radians(mean_lon+1.915*math.sin(anomaly)+0.020*math.sin(2*anomaly))
    obliquity=math.radians(23.439-0.0000004*n)
    return (math.cos(ecliptic_lon),
            math.cos(obliquity)*math.sin(ecliptic_lon),
            math.sin(obliquity)*math.sin(ecliptic_lon))

def eclipse_status(pos,dt):
    """Is the satellite inside Earth shadow at time dt?

    A satellite is only visible to the naked eye when sunlight hits it
    while the observer is in darkness, so a pass can be overhead and
    still invisible because the satellite is eclipsed. The check uses
    a cylindrical shadow on the same spherical Earth (radius 6371 km)
    as elevation and slant range: behind Earth relative to the Sun,
    with perpendicular distance from the Sun line under one Earth
    radius. The real shadow tapers slightly and has a penumbra, so
    results within 50 km of the edge are reported as near the edge
    instead of a confident yes or no. Position is rebuilt from the
    latitude, longitude and altitude already computed, rotated by
    GMST into inertial coordinates to compare with the Sun direction.
    """
    if not all(math.isfinite(pos[k]) for k in ('lat','lon','alt_km')) or pos['alt_km']<0:
        raise ValueError('Position latitude, longitude and altitude must be finite, altitude at or above zero.')
    re=6371; radius=re+pos['alt_km']
    lat,lon=math.radians(pos['lat']),math.radians(pos['lon'])
    ecef=(radius*math.cos(lat)*math.cos(lon),
          radius*math.cos(lat)*math.sin(lon),
          radius*math.sin(lat))
    theta=gmst(dt)
    eci=(math.cos(theta)*ecef[0]-math.sin(theta)*ecef[1],
         math.sin(theta)*ecef[0]+math.cos(theta)*ecef[1],
         ecef[2])
    sun=sun_direction_eci(dt)
    along=sum(a*b for a,b in zip(eci,sun))  # positive toward the Sun
    perp=math.sqrt(max(0.0,radius*radius-along*along))
    # Signed margin in km: positive is depth inside the shadow
    # cylinder, negative is clearance from it, so a satellite over
    # the noon point never reports a positive margin.
    if along<0:
        margin=round(re-perp)
    elif perp<=re:
        margin=round(-along)
    else:
        margin=round(-math.hypot(along,perp-re))
    if along>=0:
        status='sunlit'
        verdict='sunlit, on the day side of Earth'
    elif abs(margin)<=50:
        status='near shadow edge'
        verdict='near the shadow edge, too close to call with this model'
    elif margin>0:
        status='in earth shadow'
        verdict='in Earth shadow, sunlight blocked, not visible even overhead'
    else:
        status='sunlit'
        verdict='sunlit, past the edge of Earth shadow'
    return {'eclipse_status':status,'sunlit':status=='sunlit',
            'shadow_margin_km':margin,'eclipse_verdict':verdict}

def observer_sun_elevation_deg(obs_lat,obs_lon,dt):
    """Sun elevation above the observer horizon, in degrees.

    Negative means the Sun is below the horizon. The observer unit
    vector is rotated by GMST into the same inertial frame as the
    low precision Sun direction used for the shadow check, and the
    elevation is the angle between that vector and the Sun. This is
    the missing half of pass visibility: a sunlit satellite against
    a bright daytime sky is still not a naked eye sighting, while
    the same satellite in twilight, with the Sun 6 to 12 degrees
    down, stands out because the ground is dark and the satellite
    is still catching sunlight.
    """
    if not (-90<=obs_lat<=90 and -180<=obs_lon<=180):
        raise ValueError('Observer latitude must be -90 to 90 and longitude -180 to 180.')
    lat,lon=math.radians(obs_lat),math.radians(obs_lon)
    ecef=(math.cos(lat)*math.cos(lon),math.cos(lat)*math.sin(lon),math.sin(lat))
    theta=gmst(dt)
    eci=(math.cos(theta)*ecef[0]-math.sin(theta)*ecef[1],
         math.sin(theta)*ecef[0]+math.cos(theta)*ecef[1],ecef[2])
    sun=sun_direction_eci(dt)
    return round(math.degrees(math.asin(max(-1,min(1,sum(a*b for a,b in zip(eci,sun)))))),1)

def sky_darkness(sun_elevation_deg):
    """Standard twilight bands from Sun elevation in degrees."""
    if sun_elevation_deg>0: return 'daylight'
    if sun_elevation_deg>-6: return 'civil twilight'
    if sun_elevation_deg>-12: return 'nautical twilight'
    if sun_elevation_deg>-18: return 'astronomical twilight'
    return 'night'

def visibility_assessment(pos,dt,obs_lat,obs_lon,elevation_deg=None):
    """Can the observer plausibly see this satellite with the naked eye?

    Combines the three geometry conditions that decide it: above the
    observer horizon, sunlit rather than in Earth shadow, and a sky
    dark enough for contrast, taken here as the Sun at least 6
    degrees below the horizon (end of civil twilight). Estimate
    only: clouds, haze, satellite size and orientation, and light
    pollution still decide a real sighting, and a radio pass works
    fine in full daylight even when this verdict says not visible.
    """
    if elevation_deg is not None and not math.isfinite(elevation_deg):
        raise ValueError('Elevation must be a finite number of degrees.')
    sun_el=observer_sun_elevation_deg(obs_lat,obs_lon,dt)
    darkness=sky_darkness(sun_el)
    eclipse=eclipse_status(pos,dt)
    if elevation_deg is not None and elevation_deg<=0:
        likely=False
        verdict='not visible, below your horizon'
    elif eclipse['eclipse_status']=='in earth shadow':
        likely=False
        verdict='not visible, satellite is in Earth shadow even though your sky is '+darkness
    elif eclipse['eclipse_status']=='near shadow edge':
        likely=False
        verdict='uncertain, satellite is near the shadow edge, so it may fade in or out'
    elif sun_el>-6:
        likely=False
        verdict='unlikely to see, satellite is sunlit but your sky is '+darkness+', too bright for contrast'
    elif sun_el>-12:
        likely=True
        verdict='likely visible, sunlit satellite against a '+darkness+' sky, the classic pass window'
    else:
        likely=True
        verdict='likely visible if clear, sunlit satellite against a dark '+darkness+' sky'
    return {'observer_sun_elevation_deg':sun_el,'sky_darkness':darkness,
            'likely_visible':likely,'visibility_verdict':verdict}

def orbit_beta_angle_deg(line2,dt):
    """Angle between the Sun direction and the orbit plane, in degrees.

    Beta angle decides eclipse season. When the Sun lies in the orbit
    plane (beta near zero) the satellite passes through the deepest
    part of Earth shadow every orbit. When beta is large the orbit
    plane is tilted away from the Sun and the satellite can miss the
    shadow entirely, staying in sunlight all the way around, which
    matters for solar power and heating on real spacecraft. Inclination
    and right ascension come from TLE line 2 fixed columns, and the
    orbit normal is built from them in inertial coordinates to compare
    with the same low precision Sun direction as the shadow check.
    """
    try:
        inclination=float(line2[8:16]); raan=float(line2[17:25])
    except (TypeError,ValueError,IndexError) as exc:
        raise ValueError('TLE line 2 does not carry readable inclination and node.') from exc
    if not (0<=inclination<=180 and 0<=raan<360):
        raise ValueError('TLE inclination must be 0 to 180 and node 0 to 360 degrees.')
    inc,node=math.radians(inclination),math.radians(raan)
    normal=(math.sin(inc)*math.sin(node),-math.sin(inc)*math.cos(node),math.cos(inc))
    sun=sun_direction_eci(dt)
    return round(math.degrees(math.asin(max(-1,min(1,sum(a*b for a,b in zip(normal,sun)))))),1)

def eclipse_fraction_estimate(alt_km,beta_deg=None):
    """Share of each orbit spent in Earth shadow, cylindrical shadow.

    The eclipse status check says whether the satellite is in shadow
    right now. This says how much of every orbit is shadow, which is
    the number that sets battery sizing and how often a pass can be
    sunlit at all. For a circular orbit the shadow arc depends on
    altitude and on beta angle, the Sun angle out of the orbit plane:
    fraction is arccos of sqrt(r squared minus Re squared) over r cos
    beta, divided by pi, on the same spherical Earth as the rest of
    this app. At ISS altitude with beta near zero that is about 39
    percent of a 93 minute orbit, roughly 36 minutes of darkness every
    orbit. Past a beta of about 70 degrees at that altitude the
    argument passes 1 and there is no eclipse at all. Without a beta
    angle it reports the maximum possible for the altitude, labeled
    as such. Estimate only: it assumes a circular orbit and a
    cylindrical shadow with no penumbra, same as the shadow check.
    """
    if not math.isfinite(alt_km) or alt_km<0:
        raise ValueError('Altitude must be a finite number at or above zero.')
    if beta_deg is not None and not -90<=beta_deg<=90:
        raise ValueError('Beta angle must be between -90 and 90 degrees.')
    re=6371; radius=re+alt_km
    shadow_term=math.sqrt(max(0.0,radius*radius-re*re))/radius
    max_fraction=math.acos(min(1.0,shadow_term))/math.pi
    if beta_deg is None:
        fraction=max_fraction
        verdict='maximum possible for this altitude, when the Sun lies in the orbit plane'
    else:
        argument=shadow_term/math.cos(math.radians(beta_deg))
        fraction=0.0 if argument>=1 else math.acos(argument)/math.pi
        if fraction==0:
            verdict='no eclipse at this beta angle, the satellite stays in sunlight all the way around'
        elif fraction>=0.9*max_fraction:
            verdict='near maximum eclipse season, the Sun is nearly in the orbit plane'
        else:
            verdict='partial eclipse season, the Sun angled out of the orbit plane shortens each eclipse'
    period_min=orbital_period_estimate(alt_km)['orbital_period_min']
    return {'eclipse_fraction_pct':round(100*fraction,1),
            'eclipse_minutes_per_orbit':round(fraction*period_min,1),
            'max_eclipse_fraction_pct':round(100*max_fraction,1),
            'orbit_beta_angle_deg':beta_deg,
            'eclipse_season_verdict':verdict}

def nodal_regression_estimate(line2):
    """How fast Earth oblateness rotates the orbit plane, in deg per day.

    Earth bulges at the equator, and that extra equatorial mass torques
    an inclined orbit so its plane slowly swivels, the ascending node
    regressing westward for a prograde orbit. This is the J2 effect,
    the largest perturbation on a low orbit, and it is why the ISS
    orbit plane makes a full turn in about 73 days instead of staying
    fixed while Earth rotates under it. The rate is minus 1.5 J2 times
    (Re over p) squared times mean motion times cos(inclination),
    with inclination, eccentricity and mean motion read from TLE line 2
    fixed columns and the semi major axis from Kepler third law. A
    retrograde orbit near 98 degrees flips the sign to about plus
    0.986 degrees per day eastward, matching Earth motion around the
    Sun, which is the whole trick behind sun synchronous weather
    satellites passing at the same local time every day. Estimate
    only: first order J2 secular rate, no drag, no Moon or Sun
    gravity, and the TLE elements are mean elements, so treat the
    second decimal as indicative, not exact.
    """
    try:
        inclination=float(line2[8:16])
        eccentricity=float('0.'+line2[26:33].strip())
        mean_motion_rev_day=float(line2[52:63])
    except (TypeError,ValueError,IndexError) as exc:
        raise ValueError('TLE line 2 does not carry readable inclination, eccentricity and mean motion.') from exc
    if not (0<=inclination<=180 and 0<=eccentricity<1 and mean_motion_rev_day>0):
        raise ValueError('TLE inclination must be 0 to 180, eccentricity below 1, mean motion above zero.')
    mu=398600.4418; j2=1.08263e-3; re=6378.137
    n_rad_s=mean_motion_rev_day*2*math.pi/86400
    semi_major_km=(mu/n_rad_s**2)**(1/3)
    semi_latus_km=semi_major_km*(1-eccentricity**2)
    rate_deg_day=math.degrees(
        -1.5*j2*(re/semi_latus_km)**2*n_rad_s
        *math.cos(math.radians(inclination)))*86400
    sun_sync_target=0.9856
    if abs(rate_deg_day-sun_sync_target)<0.05:
        direction='eastward'
        verdict=('near sun synchronous, the plane precesses east at about '
                 'the rate Earth orbits the Sun, so passes keep the same '
                 'local time of day')
    elif rate_deg_day<-0.1:
        direction='westward'
        verdict=('westward nodal regression, Earth equatorial bulge '
                 'swivels the prograde orbit plane backward, so the '
                 'ground track pattern keeps shifting')
    elif rate_deg_day>0.1:
        direction='eastward'
        verdict=('eastward nodal precession, the retrograde orbit plane '
                 'swivels forward, faster than the sun synchronous rate')
    else:
        direction='nearly fixed'
        verdict=('near polar orbit, cos(inclination) is near zero so the '
                 'orbit plane stays nearly fixed in inertial space')
    return {'nodal_regression_deg_per_day':round(rate_deg_day,2),
            'orbit_plane_direction':direction,
            'orbit_plane_rotation_days':(None if abs(rate_deg_day)<0.01
                                         else round(360/abs(rate_deg_day),1)),
            'sun_sync_target_deg_per_day':sun_sync_target,
            'nodal_regression_verdict':verdict}

def orbit_shape_estimate(line2):
    """Apogee and perigee altitude from the TLE eccentricity.

    The current altitude is one point on the orbit, and the circular
    estimates elsewhere in this app quietly assume it stays there.
    Eccentricity from TLE line 2 says how far the orbit is from a
    circle, and mean motion gives the semi major axis through Kepler
    third law, so apogee radius is a times (1 plus e) and perigee
    radius is a times (1 minus e), with altitudes measured from the
    equatorial radius. For the ISS the swing is only about 9 km, which
    is why the circular estimates work. For a Molniya style orbit
    with eccentricity near 0.72 the satellite dives to about 1000 km
    and climbs past 39000 km, spending most of its time near apogee,
    which is the whole point of that orbit. Estimate only: TLE
    elements are mean elements, Earth is not a sphere, and drag and
    gravity perturbations slowly reshape real orbits, so treat the
    last few km as indicative.
    """
    try:
        eccentricity=float('0.'+line2[26:33].strip())
        mean_motion_rev_day=float(line2[52:63])
    except (TypeError,ValueError,IndexError) as exc:
        raise ValueError('TLE line 2 does not carry readable eccentricity and mean motion.') from exc
    if not (0<=eccentricity<1 and mean_motion_rev_day>0):
        raise ValueError('TLE eccentricity must be below 1 and mean motion above zero.')
    mu=398600.4418; re=6378.137
    n_rad_s=mean_motion_rev_day*2*math.pi/86400
    semi_major_km=(mu/n_rad_s**2)**(1/3)
    apogee_km=semi_major_km*(1+eccentricity)-re
    perigee_km=semi_major_km*(1-eccentricity)-re
    if eccentricity<0.01:
        verdict=('near circular orbit, altitude barely changes around the orbit, '
                 'so the circular estimates in this app are a good fit')
    elif eccentricity<0.1:
        verdict=('mildly elliptical orbit, altitude and speed vary a little '
                 'between perigee and apogee')
    elif eccentricity<0.4:
        verdict=('elliptical orbit, the satellite runs faster and lower at '
                 'perigee and slower and higher at apogee')
    else:
        verdict=('highly elliptical orbit, most of each period is spent '
                 'lingering near apogee, the Molniya trick for covering '
                 'high latitudes')
    return {'eccentricity':round(eccentricity,6),
            'semi_major_axis_km':round(semi_major_km,1),
            'apogee_altitude_km':round(apogee_km,1),
            'perigee_altitude_km':round(perigee_km,1),
            'altitude_swing_km':round(apogee_km-perigee_km,1),
            'orbit_shape_verdict':verdict}

def orbit_phase_estimate(line1,line2,dt):
    """Where the satellite is in its orbit right now, perigee timing.

    Apogee and perigee altitudes say how high and low the orbit gets,
    but not where along that swing the satellite is at this moment.
    The TLE carries mean anomaly at its epoch, which is a clock that
    runs at a steady rate: zero at perigee, 180 degrees at apogee.
    Propagating it forward at the TLE mean motion gives the current
    mean anomaly, and solving Kepler equation turns that into true
    anomaly, the actual angle from perigee, which runs fast near
    perigee and slow near apogee on an elliptical orbit. Minutes
    since perigee and to the next apogee and perigee follow from the
    period. For a near circular orbit like the ISS this is mostly
    bookkeeping, because altitude barely changes with phase, and the
    verdict says so. For a Molniya style orbit it is the whole story,
    since the satellite spends most of each period crawling near
    apogee. Estimate only: mean elements propagated at a constant
    rate, no drag or perturbation update, so the phase drifts as the
    TLE ages, which is why the TLE age is reported beside it. A naive
    datetime is read as UTC.
    """
    try:
        epoch_year_2digit=int(line1[18:20]); epoch_day=float(line1[20:32])
        eccentricity=float('0.'+line2[26:33].strip())
        argument_of_perigee=float(line2[34:42])
        mean_anomaly_epoch=float(line2[43:51])
        mean_motion_rev_day=float(line2[52:63])
    except (TypeError,ValueError,IndexError) as exc:
        raise ValueError('TLE does not carry readable epoch, eccentricity, argument of perigee, mean anomaly and mean motion.') from exc
    if not (1<=epoch_day<367 and 0<=eccentricity<1
            and 0<=argument_of_perigee<360
            and 0<=mean_anomaly_epoch<360 and mean_motion_rev_day>0):
        raise ValueError('TLE epoch day, eccentricity, angles and mean motion are out of range.')
    # Two digit epoch year pivot used by the TLE format: 57 to 99 is
    # 1957 to 1999, 00 to 56 is 2000 to 2056.
    epoch_year=1900+epoch_year_2digit if epoch_year_2digit>=57 else 2000+epoch_year_2digit
    epoch=datetime(epoch_year,1,1,tzinfo=timezone.utc)+timedelta(days=epoch_day-1)
    if dt.tzinfo is None:
        dt=dt.replace(tzinfo=timezone.utc)
    age_days=(dt-epoch).total_seconds()/86400
    mean_anomaly=(mean_anomaly_epoch+360*mean_motion_rev_day*age_days)%360
    period_min=1440/mean_motion_rev_day
    minutes_since_perigee=mean_anomaly/360*period_min
    minutes_to_apogee=((180-mean_anomaly)%360)/360*period_min
    minutes_to_perigee=((360-mean_anomaly)%360)/360*period_min
    # At the exact event the next one is a full period away, not zero.
    if minutes_to_apogee==0: minutes_to_apogee=period_min
    if minutes_to_perigee==0: minutes_to_perigee=period_min
    # Kepler equation by Newton iteration: mean anomaly equals
    # eccentric anomaly minus e sin(eccentric anomaly).
    mean_rad=math.radians(mean_anomaly); eccentric_anomaly=mean_rad
    for _ in range(8):
        eccentric_anomaly-=(eccentric_anomaly
            -eccentricity*math.sin(eccentric_anomaly)-mean_rad)/(
            1-eccentricity*math.cos(eccentric_anomaly))
    true_anomaly=math.degrees(2*math.atan2(
        math.sqrt(1+eccentricity)*math.sin(eccentric_anomaly/2),
        math.sqrt(1-eccentricity)*math.cos(eccentric_anomaly/2)))%360
    near=0.05*period_min
    if eccentricity<0.01:
        verdict=('near circular orbit, phase barely changes altitude, '
                 'so perigee timing is mostly bookkeeping here')
    elif minutes_since_perigee<=near or minutes_to_perigee<=near:
        verdict=('near perigee, the lowest and fastest point of the orbit, '
                 'and it does not linger there')
    elif minutes_to_apogee<=near or period_min-minutes_to_apogee<=near:
        verdict=('near apogee, the highest and slowest point of the orbit, '
                 'where an elliptical orbit spends most of its time')
    elif true_anomaly<180:
        verdict='climbing toward apogee, slowing down as altitude rises'
    else:
        verdict='falling toward perigee, speeding up as altitude drops'
    return {'tle_age_days':round(age_days,2),
            'mean_anomaly_deg':round(mean_anomaly,1),
            'true_anomaly_deg':round(true_anomaly,1),
            'argument_of_perigee_deg':round(argument_of_perigee,1),
            'minutes_since_perigee':round(minutes_since_perigee,1),
            'minutes_to_next_apogee':round(minutes_to_apogee,1),
            'minutes_to_next_perigee':round(minutes_to_perigee,1),
            'orbit_phase_verdict':verdict}

def apsidal_precession_estimate(line2):
    """How fast Earth oblateness rotates perigee inside the orbit plane.

    Nodal regression swivels the whole plane. The same equatorial
    bulge also twists the ellipse within its plane, so the argument
    of perigee drifts and the low point of the orbit moves around.
    The first order J2 rate is 0.75 J2 times (Re over p) squared
    times mean motion times (5 cos squared inclination minus 1),
    with inclination, eccentricity and mean motion read from TLE
    line 2. That last factor is the interesting part: it crosses
    zero at the critical inclination near 63.4 degrees, where the
    perigee freezes in place. Molniya orbits sit there on purpose,
    so apogee stays parked over the northern hemisphere instead of
    wandering. Below that inclination perigee advances in the
    direction of travel, above it perigee retreats. For a near
    circular orbit like the ISS the rate is real but perigee is
    barely a place, since altitude hardly changes, and the verdict
    says so. Estimate only: first order J2, no drag or lunar
    gravity, TLE mean elements.
    """
    try:
        inclination=float(line2[8:16])
        eccentricity=float('0.'+line2[26:33].strip())
        mean_motion_rev_day=float(line2[52:63])
    except (TypeError,ValueError,IndexError) as exc:
        raise ValueError('TLE line 2 does not carry readable inclination, eccentricity and mean motion.') from exc
    if not (0<=inclination<=180 and 0<=eccentricity<1 and mean_motion_rev_day>0):
        raise ValueError('TLE inclination must be 0 to 180, eccentricity below 1, mean motion above zero.')
    mu=398600.4418; j2=1.08263e-3; re=6378.137
    n_rad_s=mean_motion_rev_day*2*math.pi/86400
    semi_major_km=(mu/n_rad_s**2)**(1/3)
    semi_latus_km=semi_major_km*(1-eccentricity**2)
    rate_deg_day=math.degrees(
        0.75*j2*(re/semi_latus_km)**2*n_rad_s
        *(5*math.cos(math.radians(inclination))**2-1))*86400
    if abs(rate_deg_day)<0.1:
        direction='nearly frozen'
        verdict=('perigee nearly frozen, this inclination is near the '
                 'critical 63.4 degrees where the J2 twist cancels, the '
                 'Molniya trick for parking apogee over one hemisphere')
    elif rate_deg_day>0:
        direction='advancing'
        verdict=('perigee advancing in the direction of travel, Earth '
                 'equatorial bulge twists the ellipse forward inside '
                 'its plane')
    else:
        direction='retreating'
        verdict=('perigee retreating against the direction of travel, '
                 'past the critical inclination the J2 twist runs '
                 'backward')
    if eccentricity<0.01:
        verdict+=(', though on this near circular orbit perigee is '
                  'barely a place since altitude hardly changes')
    return {'apsidal_precession_deg_per_day':round(rate_deg_day,2),
            'perigee_drift_direction':direction,
            'perigee_full_rotation_days':(None if abs(rate_deg_day)<0.01
                                           else round(360/abs(rate_deg_day),1)),
            'critical_inclination_deg':63.4,
            'apsidal_precession_verdict':verdict}

def drag_decay_estimate(line1,line2):
    """Atmospheric drag decay rate and rough orbital lifetime from the TLE.

    Drag removes orbital energy, so the orbit shrinks, and a smaller
    orbit is a faster one, which is why the mean motion in revolutions
    per day slowly rises even though drag is slowing the satellite
    down in energy terms. TLE line 1 carries that rise as the first
    derivative of mean motion divided by 2, in rev per day squared,
    so the actual rate is twice the printed field. Kepler third law
    turns it into a semi major axis decay rate, da/dt equals minus
    two thirds times a over n times dn/dt, with a from the mean
    motion on line 2. For the sample ISS TLE that gives about 98 m of
    altitude lost per day, close to the roughly 100 m per day the
    station is reported to lose near solar maximum, and about 3 km
    per month, which is why it needs regular reboosts.

    The lifetime is only an order of magnitude timescale. Air density
    falls off roughly exponentially with altitude, so as the orbit
    sinks the decay accelerates and most of the remaining life is
    spent near the current altitude. With an assumed density scale
    height H for the altitude band, that timescale is about H divided
    by the current decay rate. Estimate only, and a rough one: solar
    activity can change upper atmosphere density by a large factor,
    the printed derivative is a fitted legacy field that SGP4 itself
    does not use for propagation (it uses the B star drag term), and
    reboosts, manoeuvres and attitude changes are not in this math at
    all. Read it as years versus decades versus centuries, never as a
    reentry date. A zero or negative derivative carries no positive
    drag signal, often a manoeuvre or a fit artefact, so it reports
    unavailable instead of a fake lifetime.
    """
    try:
        ndot_half=float(line1[33:43])
        mean_motion_rev_day=float(line2[52:63])
    except (TypeError,ValueError,IndexError) as exc:
        raise ValueError('TLE does not carry readable mean motion derivative and mean motion.') from exc
    if not (math.isfinite(ndot_half) and mean_motion_rev_day>0):
        raise ValueError('TLE mean motion must be above zero and its derivative finite.')
    unavailable={'mean_motion_increase_rev_per_day_per_day':None,
                 'altitude_loss_m_per_day':None,
                 'altitude_loss_km_per_month':None,
                 'period_shortening_s_per_day':None,
                 'assumed_scale_height_km':None,
                 'rough_lifetime_years':None}
    if ndot_half<=0:
        unavailable['drag_decay_verdict']=(
            'unavailable, the TLE mean motion derivative is not positive, '
            'so it carries no drag decay signal to estimate from')
        return unavailable
    mu=398600.4418; re=6378.137
    n_rad_s=mean_motion_rev_day*2*math.pi/86400
    semi_major_km=(mu/n_rad_s**2)**(1/3)
    mean_altitude_km=semi_major_km-re
    dn_dt=2*ndot_half  # rev per day, per day; the TLE prints half of this
    decay_km_per_day=(2/3)*(semi_major_km/mean_motion_rev_day)*dn_dt
    # Rough density scale height by altitude band, stated in the output
    # so the lifetime assumption is visible rather than hidden.
    if mean_altitude_km<350: scale_height_km=45
    elif mean_altitude_km<500: scale_height_km=55
    elif mean_altitude_km<700: scale_height_km=65
    elif mean_altitude_km<1000: scale_height_km=80
    else: scale_height_km=100
    lifetime_years=scale_height_km/decay_km_per_day/365.25
    if lifetime_years<0.5:
        verdict=('drag is winning fast, months scale lifetime without '
                 'reboost at the current decay rate')
    elif lifetime_years<3:
        verdict=('a few years at most without reboost, drag at this '
                 'altitude is strong enough to need regular station '
                 'keeping, the ISS situation')
    elif lifetime_years<25:
        verdict=('years to a couple of decades of rough lifetime, '
                 'drag is slow but it is still the clock that ends '
                 'the orbit')
    elif lifetime_years<200:
        verdict=('decades scale rough lifetime, drag up here is thin '
                 'enough that the satellite will likely outlast its '
                 'mission')
    else:
        verdict=('centuries scale rough lifetime, drag is not what '
                 'ends this orbit on any mission timescale')
    return {'mean_motion_increase_rev_per_day_per_day':round(dn_dt,8),
            'altitude_loss_m_per_day':round(decay_km_per_day*1000,1),
            'altitude_loss_km_per_month':round(decay_km_per_day*30.44,2),
            'period_shortening_s_per_day':round(
                1440/mean_motion_rev_day**2*dn_dt*60,4),
            'assumed_scale_height_km':scale_height_km,
            'rough_lifetime_years':round(lifetime_years,2),
            'drag_decay_verdict':verdict}

def vis_viva_speed_estimate(line2):
    """Speed at perigee and apogee from the vis viva equation.

    Circular speed from altitude says how fast a satellite moves if
    its orbit were a circle. A real elliptical orbit trades height
    for speed: fastest at perigee, slowest at apogee, with total
    orbital energy fixed. Vis viva gives speed at any radius r as
    sqrt(mu times (2 over r minus 1 over a)), with semi major axis a
    from TLE mean motion and perigee and apogee radii a(1 minus e)
    and a(1 plus e) from TLE eccentricity. For the sample ISS TLE
    the swing is only about 10 m/s, which is another way of seeing
    how near circular that orbit is. For a Molniya style orbit with
    eccentricity 0.72 it is about 9.60 km/s at perigee against about
    1.56 km/s at apogee, a ratio above 6, which is why that satellite
    sprints through perigee and lingers near apogee. The ratio also
    equals (1 plus e) over (1 minus e) by conservation of angular
    momentum, a handy cross check. Estimate only: TLE mean elements,
    two body gravity, no drag or J2 speed variation.
    """
    try:
        eccentricity=float('0.'+line2[26:33].strip())
        mean_motion_rev_day=float(line2[52:63])
    except (TypeError,ValueError,IndexError) as exc:
        raise ValueError('TLE line 2 does not carry readable eccentricity and mean motion.') from exc
    if not (0<=eccentricity<1 and mean_motion_rev_day>0):
        raise ValueError('TLE eccentricity must be below 1 and mean motion above zero.')
    mu=398600.4418
    n_rad_s=mean_motion_rev_day*2*math.pi/86400
    semi_major_km=(mu/n_rad_s**2)**(1/3)
    perigee_radius_km=semi_major_km*(1-eccentricity)
    apogee_radius_km=semi_major_km*(1+eccentricity)
    perigee_speed=math.sqrt(mu*(2/perigee_radius_km-1/semi_major_km))
    apogee_speed=math.sqrt(mu*(2/apogee_radius_km-1/semi_major_km))
    swing_m_s=(perigee_speed-apogee_speed)*1000
    if eccentricity<0.01:
        verdict=('near circular orbit, speed barely changes between perigee '
                 'and apogee, so one circular speed describes it well')
    elif eccentricity<0.1:
        verdict=('mildly elliptical orbit, a modest speed swing between '
                 'the fast low point and the slow high point')
    elif eccentricity<0.4:
        verdict=('elliptical orbit, clearly faster at perigee and slower '
                 'at apogee as height trades for speed')
    else:
        verdict=('highly elliptical orbit, it sprints through perigee and '
                 'crawls near apogee, spending most of each period up high')
    return {'perigee_speed_km_s':round(perigee_speed,3),
            'apogee_speed_km_s':round(apogee_speed,3),
            'perigee_speed_kmh':round(perigee_speed*3600),
            'apogee_speed_kmh':round(apogee_speed*3600),
            'speed_swing_m_per_s':round(swing_m_s,1),
            'perigee_to_apogee_speed_ratio':round(perigee_speed/apogee_speed,3),
            'vis_viva_speed_verdict':verdict}

def angular_momentum_estimate(line2):
    """Specific angular momentum and areal velocity from TLE line 2.

    Specific angular momentum h is angular momentum per kilogram,
    sqrt(mu times a times (1 minus e squared)), with semi major axis
    a from TLE mean motion and eccentricity e from TLE line 2. The
    term a(1 minus e squared) is the semi latus rectum p, so h is
    also sqrt(mu p). Kepler second law says the line from Earth to
    the satellite sweeps equal areas in equal times, and that areal
    velocity is exactly h over 2. That one conserved number explains
    the vis viva speed swing without any new force: at perigee the
    radius is small, so the satellite must move fast to sweep the
    same area per second, and at apogee the radius is large, so it
    moves slow. For the sample ISS TLE h is about 52047.5 km2/s and
    the areal velocity about 26023.8 km2/s. A Molniya style orbit
    has a larger h, about 71400.7 km2/s, even though its apogee
    speed is far slower, because its orbit is so much bigger.
    Cross check: perigee radius times perigee speed and apogee
    radius times apogee speed both equal h, and areal velocity
    times the orbital period equals the ellipse area pi a b.
    Estimate only: TLE mean elements, two body gravity, and h here
    is per kilogram, so it needs no satellite mass.
    """
    try:
        eccentricity=float('0.'+line2[26:33].strip())
        mean_motion_rev_day=float(line2[52:63])
    except (TypeError,ValueError,IndexError) as exc:
        raise ValueError('TLE line 2 does not carry readable eccentricity and mean motion.') from exc
    if not (0<=eccentricity<1 and mean_motion_rev_day>0):
        raise ValueError('TLE eccentricity must be below 1 and mean motion above zero.')
    mu=398600.4418
    n_rad_s=mean_motion_rev_day*2*math.pi/86400
    semi_major_km=(mu/n_rad_s**2)**(1/3)
    semi_latus_km=semi_major_km*(1-eccentricity**2)
    h_km2_s=math.sqrt(mu*semi_latus_km)
    ellipse_area_km2=math.pi*semi_major_km**2*math.sqrt(1-eccentricity**2)
    if eccentricity<0.01:
        verdict=('near circular orbit, radius barely changes, so a constant '
                 'areal velocity means a nearly steady angular rate too')
    elif eccentricity<0.1:
        verdict=('mildly elliptical orbit, the same areal velocity each '
                 'second forces a modest speed up near perigee')
    elif eccentricity<0.4:
        verdict=('elliptical orbit, equal areas in equal times means '
                 'clearly faster angular motion near perigee than apogee')
    else:
        verdict=('highly elliptical orbit, one constant areal velocity '
                 'forces the perigee sprint and the long slow apogee '
                 'linger, Kepler second law in action')
    return {'specific_angular_momentum_km2_s':round(h_km2_s,1),
            'areal_velocity_km2_s':round(h_km2_s/2,1),
            'semi_latus_rectum_km':round(semi_latus_km,1),
            'orbit_ellipse_area_million_km2':round(ellipse_area_km2/1e6,1),
            'angular_momentum_verdict':verdict}

def ground_track_longitude_shift_estimate(line2):
    """How far west each successive ground track sits, in degrees.

    The orbit plane stays nearly fixed in inertial space over one
    orbit while Earth rotates eastward underneath it, so the next
    ascending node crossing happens over a longitude farther west.
    That is why consecutive passes appear west of the previous
    ground track instead of retracing it. The shift from Earth
    rotation alone is minus 360 degrees times the orbital period
    over the sidereal day, 1436.068 minutes, because Earth turns
    once relative to the stars in that time, not in 1440 minutes.
    Period comes from the TLE mean motion, 1440 minutes per day
    divided by revolutions per day. For the sample ISS TLE that is
    about 92.93 minutes and about minus 23.296 degrees per orbit.
    The J2 nodal regression estimate adds a smaller term, its
    degrees per day divided by revolutions per day, about minus
    0.319 degrees per orbit for the ISS, giving a total near minus
    23.615 degrees per orbit.

    After one day the unwrapped total is the per orbit shift times
    revolutions per day. Earth rotation alone contributes about
    minus 360.986 degrees, one full sidereal rotation plus the
    extra roughly 0.986 degrees Earth turns in a solar day, so
    with integer rotations removed the daily remainder is near
    minus 0.986 degrees plus the nodal regression for the day,
    about minus 5.94 degrees for the sample ISS TLE. That remainder
    is why the ground track pattern does not repeat at the same
    clock time tomorrow. A sun synchronous orbit is the designed
    exception: nodal precession near plus 0.986 degrees per day
    cancels the remainder, so the pattern nearly repeats daily.

    Estimate only: two body period from mean motion plus the first
    order J2 nodal term, TLE mean elements, drag and eccentricity
    ignored. The longitude shift is for the ascending node ground
    track, not a pass prediction for a specific observer, whose
    visible passes also depend on latitude, horizon and timing.
    """
    try:
        mean_motion_rev_day=float(line2[52:63])
    except (TypeError,ValueError,IndexError) as exc:
        raise ValueError('TLE line 2 does not carry readable mean motion.') from exc
    if not mean_motion_rev_day>0:
        raise ValueError('TLE mean motion must be above zero.')
    sidereal_day_min=1436.068
    period_min=1440/mean_motion_rev_day
    earth_shift_deg=-360*period_min/sidereal_day_min
    nodal_shift_deg=(nodal_regression_estimate(line2)
                     ['nodal_regression_deg_per_day']/mean_motion_rev_day)
    total_shift_deg=earth_shift_deg+nodal_shift_deg
    daily_shift_deg=total_shift_deg*mean_motion_rev_day
    # Remove integer rotations so the daily remainder can be read as
    # a longitude change on the map, between minus 180 and plus 180.
    daily_wrapped_deg=((daily_shift_deg+180)%360)-180
    if period_min>1000 and abs(((total_shift_deg+180)%360)-180)<1:
        verdict=('nearly fixed longitude, one orbit takes about one '
                 'sidereal day so Earth rotation brings the same '
                 'longitude back under the satellite each orbit')
    elif abs(daily_wrapped_deg)<0.1:
        verdict=('daily pattern nearly repeats, nodal precession '
                 'cancels the extra sidereal rotation each day, the '
                 'sun synchronous design, though each single orbit '
                 'still shifts west')
    elif total_shift_deg<-1:
        verdict=('each successive ascending node ground track sits '
                 'west of the previous one, Earth rotating east '
                 'under a nearly fixed orbit plane, with nodal '
                 'regression adding its smaller share')
    else:
        verdict=('small longitude shift per orbit, the period is '
                 'short or the nodal term partly offsets Earth '
                 'rotation under the orbit plane')
    return {'mean_motion_rev_per_day':round(mean_motion_rev_day,5),
            'tle_orbital_period_min':round(period_min,2),
            'sidereal_day_min':sidereal_day_min,
            'earth_rotation_shift_deg_per_orbit':round(earth_shift_deg,3),
            'nodal_shift_deg_per_orbit':round(nodal_shift_deg,3),
            'total_ground_track_shift_deg_per_orbit':round(total_shift_deg,3),
            'ground_track_shift_deg_per_day_unwrapped':round(daily_shift_deg,2),
            'ground_track_shift_deg_per_day_wrapped':round(daily_wrapped_deg,2),
            'ground_track_shift_verdict':verdict}

def sun_synchronous_inclination_estimate(line2):
    """Check whether this orbit is sun synchronous, and what tilt would be.

    A sun synchronous orbit uses Earth equatorial bulge on purpose.
    The J2 nodal regression rate is minus 1.5 J2 times (Re over p)
    squared times mean motion times cos(inclination), where p is the
    semi latus rectum from the semi major axis and eccentricity in
    TLE line 2. For a prograde orbit that rate is negative, the plane
    regressing west. Tilt the orbit past polar into a retrograde
    inclination near 98 degrees and cos(inclination) turns negative,
    so the plane precesses east instead. Sun synchronous means that
    eastward precession matches Earth mean motion around the Sun,
    plus 0.98564736 degrees per day, which is 360 degrees over the
    365.2422 day tropical year, so the orbit plane keeps the same
    angle to the Sun and passes happen at about the same local time
    every day, which is why weather and Earth imaging satellites use
    it for consistent lighting.

    Setting the J2 rate equal to that target and solving for the
    inclination gives cos(required inclination) equals minus the
    target rate divided by 1.5 J2 (Re over p) squared times mean
    motion in degrees per day. The required tilt grows with altitude:
    about 97.1 degrees at ISS altitude near 420 km, about 98.2
    degrees near 700 km, because a higher orbit feels a weaker J2
    torque and needs more retrograde tilt to precess as fast. If the
    solved cosine falls outside minus 1 to 1, no inclination works
    and sun synchronous flight is impossible at that altitude and
    eccentricity under J2 alone, which is the case for high orbits
    such as GPS and geostationary altitude, where the bulge torque
    is far too weak.

    Estimate only: two body orbit plus the first order J2 secular
    rate, mean elements from the TLE, higher order gravity and drag
    ignored. Drag lowers the orbit over time, and the required
    inclination shifts as the altitude decays, so a real sun
    synchronous satellite needs occasional correction burns. This
    is a check on the geometry, not a precision mission design tool.
    """
    try:
        inclination=float(line2[8:16])
        eccentricity=float('0.'+line2[26:33].strip())
        mean_motion_rev_day=float(line2[52:63])
    except (TypeError,ValueError,IndexError) as exc:
        raise ValueError('TLE line 2 does not carry readable inclination, eccentricity and mean motion.') from exc
    if not (0<=inclination<=180 and 0<=eccentricity<1 and mean_motion_rev_day>0):
        raise ValueError('TLE inclination must be 0 to 180, eccentricity below 1, mean motion above zero.')
    mu=398600.4418; j2=1.08262668e-3; re=6378.137
    required_rate_deg_day=0.98564736
    n_rad_s=mean_motion_rev_day*2*math.pi/86400
    semi_major_km=(mu/n_rad_s**2)**(1/3)
    semi_latus_km=semi_major_km*(1-eccentricity**2)
    # Rate at cos(inclination) of 1, in degrees per day. The actual
    # rate is minus this coefficient times cos(actual inclination).
    coefficient_deg_day=math.degrees(
        1.5*j2*(re/semi_latus_km)**2*n_rad_s)*86400
    actual_rate_deg_day=-coefficient_deg_day*math.cos(math.radians(inclination))
    cos_required=-required_rate_deg_day/coefficient_deg_day
    if abs(cos_required)>1:
        required_inclination=None
        difference=None
        near=False
        verdict=('sun synchronous orbit impossible at this altitude and '
                 'eccentricity, even a fully retrograde orbit cannot '
                 'precess east fast enough under J2 alone')
    else:
        required_inclination=math.degrees(math.acos(cos_required))
        difference=inclination-required_inclination
        near=abs(difference)<=0.5
        if near:
            verdict=('near sun synchronous, actual inclination is within '
                     '0.5 degrees of the required inclination, so the '
                     'plane precesses east with Earth motion around the '
                     'Sun and passes keep about the same local time')
        else:
            verdict=('not sun synchronous, actual inclination is more '
                     'than 0.5 degrees from the required inclination, '
                     'so pass local time drifts through the year')
    return {'actual_inclination_deg':round(inclination,2),
            'required_sun_sync_inclination_deg':(None if required_inclination is None
                                                 else round(required_inclination,2)),
            'sun_sync_inclination_difference_deg':(None if difference is None
                                                   else round(difference,2)),
            'sun_sync_actual_nodal_rate_deg_per_day':round(actual_rate_deg_day,4),
            'sun_sync_required_nodal_rate_deg_per_day':round(required_rate_deg_day,6),
            'is_near_sun_synchronous':near,
            'sun_sync_verdict':verdict}

def repeat_ground_track_estimate(line2):
    """Best small integer repeat ratio for the ascending node pattern.

    A repeat ground track happens when a whole number of orbits N
    takes the same time as a whole number of Earth rotations D
    relative to the ascending node, so the node crosses the same
    longitude again and the ground track pattern nearly retraces.
    Earth rotates eastward 360.985647 degrees per solar day, one
    full turn plus the extra 0.986 degrees from Earth motion around
    the Sun, while the node itself precesses at the J2 nodal
    regression rate from the estimate above. The relative rate is
    therefore 360.985647 minus the nodal rate, in degrees per solar
    day. Dividing the TLE mean motion, orbits per solar day, by
    that relative rotation in turns per solar day gives an effective
    rate in orbits per nodal day, where one nodal day is one Earth
    rotation relative to the node. That adjustment is the whole
    point: a geostationary satellite flies about 1.0027 orbits per
    solar day, yet its effective rate is about 1.0000 orbits per
    nodal day, which is why it hangs over one longitude, and the
    sample ISS TLE drops from 15.49561 orbits per solar day to an
    effective 15.24426 once its minus 4.95 degrees per day of nodal
    regression is counted.

    The search tries every cycle length D from 1 to 30 nodal days,
    takes the nearest whole number of orbits N for each, and keeps
    the pair with the smallest residual longitude shift per cycle,
    360 times (D minus N over effective rate) degrees, with ties
    going to the shortest cycle. For the sample ISS TLE the best
    pair is 61 orbits in 4 nodal days, about 3.937 solar days,
    leaving about minus 0.542 degrees per cycle, inside the stated
    near repeat tolerance of 1.0 degrees per cycle. A synthetic
    polar line with mean motion 15.04106864 rev per day has an
    effective rate of exactly 15.0, so 15 orbits in 1 nodal day
    leaves zero residual. The cycle length in solar days is
    reported beside the nodal day count, because the two are not
    the same day and calling 61 orbits in 4 nodal days a 4 solar
    day repeat would be wrong by about an hour and a half.

    Estimate only: TLE mean elements, a two body period from mean
    motion with no separate J2 nodal period correction, and the
    first order J2 nodal rate as the only perturbation. Drag lowers
    the orbit and raises the mean motion, and maneuvers and
    reboosts change it on purpose, so either one breaks a repeat
    that looks clean on paper, faster at low altitude. A longer
    search can also find closer ratios for almost any orbit, so a
    near repeat inside this 30 nodal day search is a statement
    about the current elements, not proof the orbit was designed
    as a resonance. This is the ascending node pattern only, not a
    pass prediction for a specific observer.
    """
    try:
        mean_motion_rev_day=float(line2[52:63])
    except (TypeError,ValueError,IndexError) as exc:
        raise ValueError('TLE line 2 does not carry readable mean motion.') from exc
    if not mean_motion_rev_day>0:
        raise ValueError('TLE mean motion must be above zero.')
    # Same rounded J2 rate the ground track shift estimate uses, so
    # the two estimates agree with each other inside this app.
    nodal_rate_deg_day=(nodal_regression_estimate(line2)
                        ['nodal_regression_deg_per_day'])
    if nodal_rate_deg_day==0: nodal_rate_deg_day=0.0  # avoid minus zero
    earth_rotation_deg_day=360.98564736
    relative_rotation_deg_day=earth_rotation_deg_day-nodal_rate_deg_day
    if not relative_rotation_deg_day>0:
        raise ValueError('Nodal rate leaves no positive Earth rotation relative to the node.')
    effective_orbits_per_day=mean_motion_rev_day*360/relative_rotation_deg_day
    best=None
    for cycle_days in range(1,REPEAT_MAX_CYCLE_DAYS+1):
        orbits=max(1,round(effective_orbits_per_day*cycle_days))
        residual_deg=360*(cycle_days-orbits/effective_orbits_per_day)
        # Strict improvement beyond a tiny epsilon, so exact ties
        # such as 15 orbits in 1 day against 30 in 2 keep the
        # shortest cycle instead of the longest equivalent one.
        if best is None or abs(residual_deg)<abs(best[2])-1e-9:
            best=(orbits,cycle_days,residual_deg)
    orbits,cycle_days,residual_deg=best
    near=abs(residual_deg)<=REPEAT_TOLERANCE_DEG
    if near:
        verdict=('near repeat ground track within 1.0 degrees per cycle '
                 'in the 1 to 30 nodal day search, the ascending node '
                 'pattern nearly retraces after this cycle, though drag '
                 'and maneuvers will move it off the repeat')
    else:
        verdict=('not a near repeat ground track within 1.0 degrees per '
                 'cycle in the 1 to 30 nodal day search, even the best '
                 'small integer ratio leaves a larger longitude '
                 'mismatch each cycle')
    return {'repeat_orbits_per_day':round(mean_motion_rev_day,5),
            'repeat_effective_orbits_per_day':round(effective_orbits_per_day,5),
            'repeat_nodal_regression_deg_per_day':nodal_rate_deg_day,
            'repeat_earth_rotation_deg_per_day':round(earth_rotation_deg_day,6),
            'repeat_orbits':orbits,
            'repeat_cycle_days':cycle_days,
            'repeat_cycle_solar_days':round(orbits/mean_motion_rev_day,3),
            'repeat_ratio_orbits_per_day':round(orbits/cycle_days,5),
            'repeat_residual_longitude_shift_deg_per_cycle':round(residual_deg,3),
            'repeat_residual_longitude_shift_deg_per_day':round(residual_deg/cycle_days,3),
            'repeat_tolerance_deg':REPEAT_TOLERANCE_DEG,
            'repeat_search_max_cycle_days':REPEAT_MAX_CYCLE_DAYS,
            'is_near_repeat_ground_track':near,
            'repeat_ground_track_verdict':verdict}

def tle_freshness_estimate(line1,now=None):
    """Age of the TLE epoch and an honest freshness band for it.

    A TLE is a fitted snapshot of an orbit at one epoch, printed on
    line 1 as a two digit year and a fractional day of year. SGP4
    propagates that snapshot forward, but drag, maneuvers and every
    perturbation the fit did not capture pull the real satellite
    away from it, so position error grows with TLE age and predicted
    pass times drift. That growth depends on altitude, solar
    activity and the satellite itself, so this estimate reports the
    age and a plain freshness band only. It does not invent a precise
    error distance from the age alone, because no such honest number
    exists without tracking data to compare against.

    Bands are a stated rule of thumb, not a physical threshold:
    fresh under 24 hours, aging from 24 to 72 hours, stale over 72
    hours. A future dated epoch, age below zero, is flagged instead
    of being called fresh, because it points at a clock or source
    problem, or at propagation backward from the epoch, where error
    also grows away from the fitted moment. The two digit year uses
    the TLE pivot, 57 to 99 is 1957 to 1999 and 00 to 56 is 2000 to
    2056. Day of year is 1 based, so day 1.5 is noon on January 1,
    and day 366 exists only in a leap year. A naive now is read as
    UTC, and now defaults to the current UTC time.
    """
    try:
        epoch_year_2digit=int(line1[18:20]); epoch_day=float(line1[20:32])
    except (TypeError,ValueError,IndexError) as exc:
        raise ValueError('TLE line 1 does not carry a readable epoch year and day.') from exc
    epoch_year=1900+epoch_year_2digit if epoch_year_2digit>=57 else 2000+epoch_year_2digit
    leap_year=epoch_year%4==0 and (epoch_year%100!=0 or epoch_year%400==0)
    days_in_year=366 if leap_year else 365
    if not math.isfinite(epoch_day) or not 1<=epoch_day<days_in_year+1:
        raise ValueError('TLE epoch day is outside the days in its epoch year.')
    epoch=datetime(epoch_year,1,1,tzinfo=timezone.utc)+timedelta(days=epoch_day-1)
    if now is None:
        now=datetime.now(timezone.utc)
    elif now.tzinfo is None:
        now=now.replace(tzinfo=timezone.utc)
    age_hours=(now-epoch).total_seconds()/3600
    note=('SGP4 position error grows with TLE age and predicted pass '
          'times drift, by an amount that depends on the orbit and '
          'conditions, so no precise error distance is claimed here')
    if age_hours<0:
        band='future-dated'
        verdict=('future-dated TLE epoch, flagged rather than called '
                 'fresh, check the clock and the data source, since '
                 'error also grows when propagating backward from '
                 'the epoch')
    elif age_hours<24:
        band='fresh'
        verdict=('fresh TLE, under 24 hours from its epoch, the '
                 'window where SGP4 propagation is most trustworthy')
    elif age_hours<=72:
        band='aging'
        verdict=('aging TLE, 24 to 72 hours from its epoch, still '
                 'usable but the position and pass times are '
                 'drifting away from the fitted snapshot')
    else:
        band='stale'
        verdict=('stale TLE, over 72 hours from its epoch, treat the '
                 'position and pass times as rough until fresher '
                 'elements arrive')
    return {'tle_epoch_utc':epoch.isoformat(),
            'tle_epoch_year':epoch_year,
            'tle_epoch_day_of_year':round(epoch_day,8),
            'tle_age_hours':round(age_hours,2),
            'tle_freshness_age_days':round(age_hours/24,3),
            'tle_freshness_band':band,
            'is_tle_future_dated':age_hours<0,
            'tle_freshness_verdict':verdict,
            'tle_freshness_note':note}

def tle_integrity_estimate(line1,line2):
    """Structural integrity check of a two line element set.

    Every other estimate in this app trusts the TLE columns it reads.
    This checks the container first. A standard TLE line is 69
    characters, starts with its line number (1 or 2), carries the
    satellite catalog number in columns 3 to 7, and ends with a
    checksum digit in column 69. The checksum is the sum of every
    digit in the first 68 characters, plus 1 for each minus sign,
    taken modulo 10. Letters, spaces, periods and plus signs count
    as zero. Both lines must also carry the same catalog number, or
    the pair mixes elements from two different satellites.

    Malformed input never raises here. Short lines, swapped lines,
    non text values and unreadable catalog numbers all come back as
    entries in the problems list with the affected fields set to
    None, because a corrupted element set is exactly the case this
    check exists to report, not a reason to crash the tracker.

    Honest limits: a checksum catches transcription corruption, a
    digit changed, dropped or mistyped while copying. It does not
    catch stale elements, and it does not catch a clean copy of the
    wrong satellite, since both lines of a wrong but intact TLE
    still checksum and match each other. Freshness is reported
    separately by the epoch age estimate, and matching the catalog
    number against the satellite actually requested happens when
    the TLE is fetched. Even as corruption detection it is weak by
    design: it is one digit modulo 10, so swapping two digits, or
    two errors that cancel, can still pass. It is a copying check,
    not a proof that the orbit is right.
    """
    problems=[]
    lines=[]
    for label,line,expected_number in (('line 1',line1,'1'),('line 2',line2,'2')):
        info={'length':None,'catalog_number':None,
              'checksum_expected':None,'checksum_actual':None,
              'checksum_ok':False}
        if not isinstance(line,str):
            problems.append(f'TLE {label} is not text, so it cannot be checked')
            lines.append(info); continue
        info['length']=len(line)
        if len(line)!=69:
            problems.append(
                f'TLE {label} is {len(line)} characters, a standard TLE line is 69')
        if not line or line[0]!=expected_number:
            problems.append(
                f'TLE {label} does not start with line number {expected_number}')
        elif len(line)>1 and line[1]!=' ':
            problems.append(
                f'TLE {label} has no space after its line number')
        catalog=line[2:7].strip() if len(line)>=7 else ''
        if catalog.isdigit():
            info['catalog_number']=int(catalog)
        else:
            problems.append(
                f'TLE {label} catalog number in columns 3 to 7 is not readable')
        if len(line)>=69:
            info['checksum_expected']=sum(
                int(char) if char.isdigit() else 1 if char=='-' else 0
                for char in line[:68])%10
            if line[68].isdigit():
                info['checksum_actual']=int(line[68])
            else:
                problems.append(
                    f'TLE {label} checksum in column 69 is not a digit')
            info['checksum_ok']=(info['checksum_actual'] is not None
                                  and info['checksum_expected']==info['checksum_actual'])
            if info['checksum_actual'] is not None and not info['checksum_ok']:
                problems.append(
                    f"TLE {label} checksum mismatch, computed "
                    f"{info['checksum_expected']} from the first 68 characters "
                    f"but column 69 says {info['checksum_actual']}, "
                    f"so a character was likely corrupted in copying")
        lines.append(info)
    catalog1,catalog2=lines[0]['catalog_number'],lines[1]['catalog_number']
    catalog_match=catalog1 is not None and catalog1==catalog2
    if catalog1 is not None and catalog2 is not None and catalog1!=catalog2:
        problems.append(
            f'TLE catalog numbers do not match, line 1 says {catalog1} '
            f'and line 2 says {catalog2}, so the pair mixes two satellites')
    valid=not problems
    if valid:
        verdict=('TLE integrity check passed, both lines are 69 characters, '
                 'line numbers and catalog numbers match, and both checksums '
                 'agree with the line contents')
    else:
        verdict=('TLE integrity check failed, treat every number derived '
                 'from these elements as suspect until a clean copy arrives')
    note=('the checksum catches transcription corruption, a character '
          'changed or dropped while copying, not stale elements and not '
          'a clean copy of the wrong satellite, whose two lines still '
          'checksum and match each other; freshness is reported '
          'separately by the TLE epoch age estimate, and one modulo 10 '
          'digit cannot catch swapped digits or errors that cancel')
    return {'tle_integrity_valid':valid,
            'tle_line1_length':lines[0]['length'],
            'tle_line2_length':lines[1]['length'],
            'tle_catalog_number_line1':catalog1,
            'tle_catalog_number_line2':catalog2,
            'tle_catalog_numbers_match':catalog_match,
            'tle_line1_checksum_expected':lines[0]['checksum_expected'],
            'tle_line1_checksum_actual':lines[0]['checksum_actual'],
            'tle_line1_checksum_ok':lines[0]['checksum_ok'],
            'tle_line2_checksum_expected':lines[1]['checksum_expected'],
            'tle_line2_checksum_actual':lines[1]['checksum_actual'],
            'tle_line2_checksum_ok':lines[1]['checksum_ok'],
            'tle_integrity_problems':problems,
            'tle_integrity_verdict':verdict,
            'tle_integrity_note':note}

def sub_satellite_point(pos,obs_lat,obs_lon):
    """The point on Earth directly below the satellite, and how far it is.

    Latitude and longitude alone are just coordinates. Formatting them
    with hemispheres says where on the planet the satellite is over,
    and the great circle ground distance from the observer to that
    point says how far away the overhead point is on the surface,
    which is different from slant range through space. A satellite can
    be 420 km up but its ground point 2000 km away, which is why it
    sits low on the horizon. Spherical Earth, radius 6371 km, same
    model as elevation and slant range here.
    """
    if not (-90<=pos['lat']<=90 and -180<=pos['lon']<=180):
        raise ValueError('Satellite latitude must be -90 to 90 and longitude -180 to 180.')
    if not (-90<=obs_lat<=90 and -180<=obs_lon<=180):
        raise ValueError('Observer latitude must be -90 to 90 and longitude -180 to 180.')
    lat1,lon1,lat2,lon2=map(math.radians,[obs_lat,obs_lon,pos['lat'],pos['lon']])
    central=math.acos(max(-1,min(1,math.sin(lat1)*math.sin(lat2)+math.cos(lat1)*math.cos(lat2)*math.cos(lon2-lon1))))
    ground_km=round(6371*central)
    formatted=(f"{abs(pos['lat']):.1f}° {'N' if pos['lat']>=0 else 'S'}, "
               f"{abs(pos['lon']):.1f}° {'E' if pos['lon']>=0 else 'W'}")
    return {'subpoint_lat':pos['lat'],'subpoint_lon':pos['lon'],
            'subpoint_formatted':formatted,
            'ground_distance_to_subpoint_km':ground_km,
            'nearly_overhead':ground_km<100}

def pass_quality(max_elevation_deg, duration_minutes):
    """Rate how good a pass is to watch, from peak height and duration.

    A high pass stays in clear sky longer and the satellite is closer,
    so it looks brighter and crosses more of the sky. A low pass can
    hide behind trees and houses even when the times are right. This
    rates geometry only. It says nothing about clouds or sunlight,
    which decide whether you actually see it.
    """
    if max_elevation_deg >= 60 and duration_minutes >= 5:
        return 'excellent, high and long, the one to go outside for'
    if max_elevation_deg >= 40:
        return 'good, well clear of most rooftops and trees'
    if max_elevation_deg >= 25:
        return 'fair, check your horizon in that direction first'
    return 'low, easy to lose behind trees and houses'

def refine_pass_timing(pre_sample,samples,end_sample,threshold_deg=10):
    """Refine pass rise, peak and set times between the sampled grid.

    Passes are found by sampling elevation every 2 minutes, so the
    sampled rise and set times can each be up to 2 minutes late or
    early and the sampled peak can miss the true top of the pass.
    This interpolates between the samples already taken, with no
    extra propagation. Rise and set use linear interpolation of
    elevation between the last sample at or below the threshold and
    the first above it, and the mirror pair at set. The peak uses
    the parabola through the highest sample and its two neighbours,
    whose vertex is the refined peak time and elevation.

    Honest limits: elevation does not really change in a straight
    line between samples, and a real pass peak is not exactly a
    parabola, so the refined times are estimates that remove most
    of the 2 minute grid error, not times exact to the second. TLE
    age error, reported separately, can move a whole pass by more
    than this refinement. When a bracket is missing, because the
    pass was already up when the window opened or still up when it
    closed, that refined time is None instead of a guess, and the
    sampled time stands with the note saying why.
    """
    def crossing(before,after):
        # Linear interpolation of the threshold crossing, or None
        # when the pair does not bracket the threshold.
        if before is None or after is None: return None
        (t0,el0),(t1,el1)=before,after
        if el1==el0 or not (min(el0,el1)<=threshold_deg<=max(el0,el1)):
            return None
        fraction=(threshold_deg-el0)/(el1-el0)
        return t0+timedelta(seconds=fraction*(t1-t0).total_seconds())
    refined_start=crossing(pre_sample,samples[0]) if samples else None
    refined_end=crossing(samples[-1],end_sample) if samples else None
    refined_peak=None; refined_max_el=None
    sequence=(([pre_sample] if pre_sample else [])+list(samples)
              +([end_sample] if end_sample else []))
    if samples and len(sequence)>=3:
        peak_index=max(range(len(sequence)),key=lambda i:sequence[i][1])
        if 0<peak_index<len(sequence)-1:
            (t_prev,el_prev),(t_peak,el_peak),(t_next,el_next)=(
                sequence[peak_index-1],sequence[peak_index],
                sequence[peak_index+1])
            step_prev=(t_peak-t_prev).total_seconds()
            step_next=(t_next-t_peak).total_seconds()
            # Parabola vertex for equally spaced samples. A zero or
            # positive second difference means the three points do
            # not form a peak, so no vertex is claimed.
            second=el_prev-2*el_peak+el_next
            if step_prev>0 and step_prev==step_next and second<0:
                offset=0.5*(el_prev-el_next)/second
                if -1<=offset<=1:
                    refined_peak=t_peak+timedelta(seconds=offset*step_prev)
                    refined_max_el=el_peak-0.25*(el_prev-el_next)*offset
    missing=[]
    if refined_start is None: missing.append('rise')
    if refined_peak is None: missing.append('peak')
    if refined_end is None: missing.append('set')
    if missing:
        note=('refined '+' and '.join(missing)+' unavailable, the pass '
              'was already up or still up at the edge of the sampled '
              'window, so the sampled time stands; refined times that '
              'are shown interpolate between 2 minute samples and are '
              'estimates, not exact to the second')
    else:
        note=('rise and set linearly interpolated and peak fitted with '
              'a parabola between the 2 minute samples, estimates that '
              'remove most of the sampling grid error, not exact to '
              'the second, and TLE age can still shift the whole pass')
    duration=None
    if refined_start is not None and refined_end is not None:
        duration=round((refined_end-refined_start).total_seconds()/60,2)
    return {'refined_start':refined_start.isoformat() if refined_start else None,
            'refined_peak':refined_peak.isoformat() if refined_peak else None,
            'refined_end':refined_end.isoformat() if refined_end else None,
            'refined_max_elevation_deg':(round(refined_max_el,2)
                                         if refined_max_el is not None else None),
            'refined_duration_minutes':duration,
            'pass_timing_note':note}

def pass_direction_summary(rise_azimuth_deg,peak_azimuth_deg,set_azimuth_deg):
    """Wrap safe summary of where to look during a pass.

    Azimuth is circular, so plain subtraction lies at the north wrap:
    a pass rising at 350 degrees and setting at 10 degrees swept 20
    degrees clockwise across north, not minus 340 degrees. Each leg,
    rise to peak and peak to set, therefore uses the signed smallest
    turn, ((end minus start plus 180) mod 360) minus 180, and the two
    legs add to the total sweep. Going through the peak matters: a
    west to east pass through north, 270 to 0 to 90 degrees, is two
    plus 90 degree legs totalling plus 180 clockwise, which the
    endpoints alone cannot distinguish from the counterclockwise way
    through south. Positive sweep is clockwise on the compass, since
    azimuth grows clockwise from north.

    Honest limits: these are the sampled rise, peak and set azimuths
    on the 2 minute grid, so this is a sampled summary, not the
    continuous track. Near an overhead peak azimuth can swing fast
    between samples. A leg of exactly 180 degrees is genuinely
    ambiguous, clockwise and counterclockwise are equally short, so
    the sweep is reported unavailable rather than guessed. Bad input
    also returns unavailable fields instead of raising.
    """
    note=('sampled rise, peak and set azimuths on the 2 minute grid, '
          'not the continuous track, and azimuth can swing fast near '
          'an overhead peak')
    unavailable={'rise_azimuth_deg':None,'peak_azimuth_deg':None,
                 'set_azimuth_deg':None,'rise_compass':None,
                 'peak_compass':None,'set_compass':None,
                 'rise_to_peak_turn_deg':None,
                 'peak_to_set_turn_deg':None,'total_sweep_deg':None,
                 'sweep_magnitude_deg':None,'sweep_direction':None,
                 'crosses_north':None,
                 'pass_direction_verdict':'unavailable, pass azimuths could not be read',
                 'pass_direction_note':note}
    values=(rise_azimuth_deg,peak_azimuth_deg,set_azimuth_deg)
    if any(isinstance(v,bool) or not isinstance(v,(int,float))
           or not math.isfinite(v) for v in values):
        return unavailable
    rise,peak,set_az=(round(float(v)%360,1)%360 for v in values)
    def signed_turn(start,end):
        return ((end-start+180)%360)-180
    legs=(signed_turn(rise,peak),signed_turn(peak,set_az))
    base={'rise_azimuth_deg':rise,'peak_azimuth_deg':peak,
          'set_azimuth_deg':set_az,'rise_compass':compass_point(rise),
          'peak_compass':compass_point(peak),
          'set_compass':compass_point(set_az)}
    if any(abs(leg)==180 for leg in legs):
        return {**base,'rise_to_peak_turn_deg':None,
                'peak_to_set_turn_deg':None,'total_sweep_deg':None,
                'sweep_magnitude_deg':None,'sweep_direction':'ambiguous',
                'crosses_north':None,
                'pass_direction_verdict':('look '+base['rise_compass']+
                    ' at rise, '+base['peak_compass']+' at peak, '+
                    base['set_compass']+' at set, sweep direction '
                    'ambiguous because one leg is exactly 180 degrees'),
                'pass_direction_note':note}
    total=round(sum(legs),1)
    # Unwrapped path, so crossing north is a multiple of 360 passed
    # through on a leg or sat on at the peak, not a wrap artifact.
    path=[rise,rise+legs[0],rise+legs[0]+legs[1]]
    crosses=path[1]%360==0
    for start,end in zip(path,path[1:]):
        low,high=min(start,end),max(start,end)
        if math.floor(low/360)<math.ceil(high/360) and any(
                low<360*k<high for k in range(math.floor(low/360),
                                              math.ceil(high/360)+1)):
            crosses=True
    if abs(total)<5:
        direction='nearly straight'
    elif total>0:
        direction='clockwise'
    else:
        direction='counterclockwise'
    verdict=('look '+base['rise_compass']+' at rise, '+
             base['peak_compass']+' at peak, '+base['set_compass']+
             ' at set, sweeping '+str(abs(total))+' degrees '+
             direction+(' across north' if crosses else ''))
    return {**base,'rise_to_peak_turn_deg':round(legs[0],1),
            'peak_to_set_turn_deg':round(legs[1],1),
            'total_sweep_deg':total,
            'sweep_magnitude_deg':abs(total),
            'sweep_direction':direction,'crosses_north':crosses,
            'pass_direction_verdict':verdict,
            'pass_direction_note':note}

ELEVATION_DURATION_THRESHOLDS_DEG=(10,20,30)

def pass_elevation_durations(pre_sample,samples,end_sample):
    """Minutes above 10, 20 and 30 degrees elevation during a pass.

    Peak elevation alone does not say how long the good part of a
    pass lasts. A pass peaking at 35 degrees might spend only a
    minute above 30 degrees, while a slower overhead pass gives
    several minutes of clear sky, and that difference decides how
    long you actually have to see or hear it. This integrates the
    sampled elevation series already collected for the pass, the
    same 2 minute grid refine_pass_timing uses, with no extra
    propagation: between consecutive samples elevation is treated
    as a straight line, each threshold crossing is placed by
    linear interpolation, and the minutes above each threshold add
    up segment by segment. The 10 degree figure therefore matches
    the refined duration, and the 20 and 30 degree figures are
    nested inside it.

    Honest limits: sampled grid interpolation is an estimate, not
    exact. Elevation does not really change in a straight line
    between samples, and a brief excursion above a threshold
    between two samples below it would be missed entirely, so a
    reported 0.0 means the sampled series never reached that
    threshold, within grid resolution. TLE age error, reported
    separately, can shift the whole pass in time, moving every
    crossing with it. A pass truncated at the edge of the sampled
    window, already up when it opened or still up when it closed,
    has an unobserved part, so every duration is None with the
    reason stated, never invented, and in particular a threshold
    the observed samples never reach is not reported as 0.0,
    because the unobserved part might have reached it. The same
    unavailable treatment applies to missing, unreadable or out of
    order samples and to a gap over 3 minutes between samples,
    which on this grid means a sample is missing and interpolating
    across it would invent the pass shape.
    """
    note=('minutes above each threshold linearly interpolated '
          'between the 2 minute elevation samples, with no extra '
          'propagation; sampled grid interpolation is an estimate, '
          'not exact, and TLE age can shift the whole pass')
    def unavailable(reason):
        return {'minutes_above_10_deg':None,
                'minutes_above_20_deg':None,
                'minutes_above_30_deg':None,
                'elevation_duration_thresholds_deg':list(
                    ELEVATION_DURATION_THRESHOLDS_DEG),
                'elevation_durations_available':False,
                'elevation_duration_verdict':'unavailable, '+reason,
                'elevation_duration_note':note}
    def parse(sample):
        if not isinstance(sample,(tuple,list)) or len(sample)!=2:
            return None
        when,elevation_deg=sample
        if not isinstance(when,datetime):
            return None
        if isinstance(elevation_deg,bool) or not isinstance(
                elevation_deg,(int,float)) or not math.isfinite(
                elevation_deg):
            return None
        return (when,float(elevation_deg))
    if not isinstance(samples,(tuple,list)) or not samples:
        return unavailable('the elevation samples for this pass are '
                           'missing, so no threshold duration is claimed')
    parsed=[parse(sample) for sample in samples]
    if any(sample is None for sample in parsed):
        return unavailable('the elevation samples for this pass could '
                           'not be read, so no threshold duration is claimed')
    if pre_sample is None or end_sample is None:
        return unavailable('the pass is truncated at the edge of the '
                           'sampled window, so part of it was not '
                           'observed and no threshold duration is '
                           'claimed, not even zero for a threshold '
                           'the observed samples never reach')
    pre=parse(pre_sample); end=parse(end_sample)
    if pre is None or end is None:
        return unavailable('the bracketing elevation samples for this '
                           'pass could not be read, so no threshold '
                           'duration is claimed')
    lowest=min(ELEVATION_DURATION_THRESHOLDS_DEG)
    if pre[1]>lowest or end[1]>lowest:
        return unavailable('the pass has no sampled bracket at or '
                           'below 10 degrees on both sides, so it is '
                           'truncated or unbracketed and no threshold '
                           'duration is claimed')
    sequence=[pre]+parsed+[end]
    for (t0,el0),(t1,el1) in zip(sequence,sequence[1:]):
        step_minutes=(t1-t0).total_seconds()/60
        if step_minutes<=0:
            return unavailable('the elevation samples for this pass '
                               'are out of order, so no threshold '
                               'duration is claimed')
        if step_minutes>3:
            return unavailable('a gap over 3 minutes between samples '
                               'means samples are missing, so '
                               'interpolating across it would invent '
                               'the pass shape')
    durations={}
    for threshold in ELEVATION_DURATION_THRESHOLDS_DEG:
        total=0.0
        for (t0,el0),(t1,el1) in zip(sequence,sequence[1:]):
            step_minutes=(t1-t0).total_seconds()/60
            if el0>=threshold and el1>=threshold:
                total+=step_minutes
            elif el0>=threshold>el1:
                # Falling crossing: the share of the segment before
                # the interpolated crossing sits above threshold.
                total+=step_minutes*(el0-threshold)/(el0-el1)
            elif el0<threshold<=el1:
                # Rising crossing: only the share after the
                # interpolated crossing sits above threshold.
                total+=step_minutes*(1-(threshold-el0)/(el1-el0))
        durations[threshold]=round(total,2)
    verdict=', '.join(
        'above '+str(threshold)+' degrees for '
        +str(durations[threshold])+' minutes'
        for threshold in ELEVATION_DURATION_THRESHOLDS_DEG)
    return {'minutes_above_10_deg':durations[10],
            'minutes_above_20_deg':durations[20],
            'minutes_above_30_deg':durations[30],
            'elevation_duration_thresholds_deg':list(
                ELEVATION_DURATION_THRESHOLDS_DEG),
            'elevation_durations_available':True,
            'elevation_duration_verdict':verdict,
            'elevation_duration_note':note}

def pass_closest_approach(samples,peak_time,complete=True):
    """Sampled closest approach summary for one predicted pass.

    Each in pass sample already has a position, so its slant range
    is recorded beside its elevation on the same 2 minute grid, with
    no extra propagation. Samples are (time, elevation_deg,
    slant_range_km) triples for the samples above 10 degrees. This
    reports the minimum sampled slant range, when that sample fell
    relative to the peak elevation sample, the range at the peak
    elevation sample, and the ranges at the first (rise) and last
    (set) samples above 10 degrees. Peak elevation and closest
    approach usually land close together, but they are different
    quantities: altitude changes along the orbit and both are read
    off a coarse grid, so the closest sample can sit one step
    before or after the highest sample, and the range difference
    between them says how much that offset matters.

    Honest limits: the sampled minimum is an upper bound on the
    true closest approach, never the exact value, because the
    satellite keeps moving between samples and the real minimum
    can only be the same or smaller. It also need not coincide
    with the peak elevation sample. A pass truncated at the edge
    of the sampled window has an unobserved part that could hold
    a closer sample, so it reports unavailable instead of claiming
    the observed minimum is the pass minimum. Missing, unreadable,
    out of order or gapped samples, and a peak time that is not
    the highest elevation sample, get the same unavailable
    treatment. Bad input never raises.
    """
    note=('sampled minimum slant range on the 2 minute grid is an '
          'upper bound on the true closest approach, which can only '
          'be the same or smaller between samples, and it may not '
          'coincide with the peak elevation sample')
    def unavailable(reason):
        return {'sampled_closest_range_km':None,
                'closest_approach_time':None,
                'closest_offset_from_peak_elevation_minutes':None,
                'range_at_peak_elevation_sample_km':None,
                'peak_sample_range_minus_closest_km':None,
                'rise_sample_range_km':None,
                'set_sample_range_km':None,
                'closest_approach_sample_count':None,
                'closest_approach_tie_count':None,
                'closest_approach_available':False,
                'closest_approach_verdict':'unavailable, '+reason,
                'closest_approach_note':note}
    if complete is not True:
        return unavailable('the pass is truncated at the edge of the '
                           'sampled window, so an unobserved part '
                           'could hold a closer sample and no closest '
                           'approach is claimed')
    if not isinstance(samples,(tuple,list)) or not samples:
        return unavailable('the slant range samples for this pass are '
                           'missing, so no closest approach is claimed')
    parsed=[]
    for sample in samples:
        if not isinstance(sample,(tuple,list)) or len(sample)!=3:
            return unavailable('the slant range samples for this pass '
                               'could not be read, so no closest '
                               'approach is claimed')
        when,elevation_deg,range_km=sample
        if not isinstance(when,datetime):
            return unavailable('the slant range samples for this pass '
                               'could not be read, so no closest '
                               'approach is claimed')
        if any(isinstance(v,bool) or not isinstance(v,(int,float))
               or not math.isfinite(v)
               for v in (elevation_deg,range_km)):
            return unavailable('the slant range samples for this pass '
                               'could not be read, so no closest '
                               'approach is claimed')
        if not 10<float(elevation_deg)<=90 or float(range_km)<=0:
            return unavailable('a slant range sample for this pass is '
                               'outside the above 10 degrees pass or '
                               'has no positive range, so no closest '
                               'approach is claimed')
        parsed.append((when,float(elevation_deg),float(range_km)))
    for (t0,_,_),(t1,_,_) in zip(parsed,parsed[1:]):
        step_minutes=(t1-t0).total_seconds()/60
        if step_minutes<=0:
            return unavailable('the slant range samples for this pass '
                               'are out of order, so no closest '
                               'approach is claimed')
        if step_minutes>3:
            return unavailable('a gap over 3 minutes between samples '
                               'means samples are missing, so the '
                               'observed minimum is not claimed as '
                               'the pass minimum')
    peak_index=max(range(len(parsed)),key=lambda i:parsed[i][1])
    if not isinstance(peak_time,datetime) or parsed[peak_index][0]!=peak_time:
        return unavailable('the peak elevation time does not match '
                           'the highest elevation sample, so no '
                           'closest approach offset is claimed')
    closest_range=min(sample[2] for sample in parsed)
    tie_count=sum(1 for sample in parsed if sample[2]==closest_range)
    closest_index=next(i for i,sample in enumerate(parsed)
                       if sample[2]==closest_range)
    closest_time=parsed[closest_index][0]
    offset_minutes=round(
        (closest_time-peak_time).total_seconds()/60,2)
    peak_range=parsed[peak_index][2]
    if offset_minutes>0:
        timing=str(offset_minutes)+' minutes after the peak elevation sample'
    elif offset_minutes<0:
        timing=str(abs(offset_minutes))+' minutes before the peak elevation sample'
    else:
        timing='at the peak elevation sample'
    verdict=('sampled closest approach '+str(round(closest_range,1))+
             ' km '+timing+', range at the peak elevation sample '+
             str(round(peak_range,1))+' km, rise sample range '+
             str(round(parsed[0][2],1))+' km, set sample range '+
             str(round(parsed[-1][2],1))+' km')
    if tie_count>1:
        verdict+=(', earliest of '+str(tie_count)+
                  ' tied closest samples')
    return {'sampled_closest_range_km':round(closest_range,1),
            'closest_approach_time':closest_time.isoformat(),
            'closest_offset_from_peak_elevation_minutes':offset_minutes,
            'range_at_peak_elevation_sample_km':round(peak_range,1),
            'peak_sample_range_minus_closest_km':round(
                peak_range-closest_range,1),
            'rise_sample_range_km':round(parsed[0][2],1),
            'set_sample_range_km':round(parsed[-1][2],1),
            'closest_approach_sample_count':len(parsed),
            'closest_approach_tie_count':tie_count,
            'closest_approach_available':True,
            'closest_approach_verdict':verdict,
            'closest_approach_note':note}

def pass_mean_elevation(pre_sample,samples,end_sample,threshold_deg=10):
    """Time weighted mean elevation while a pass is above threshold.

    Peak elevation says how high a pass gets and the threshold
    durations say how long it stays above fixed heights, but
    neither says how high it sits on average during the usable
    part. A pass that spikes briefly to 50 degrees and one that
    cruises near 40 degrees can share a duration while looking
    very different. This integrates elevation over time, in
    degree minutes, over exactly the part of the pass above the
    threshold and divides by the minutes above it, using the
    sampled elevation series already collected for the pass on
    the same 2 minute grid as the timing refinement, with no
    extra propagation. Between samples elevation is treated as a
    straight line, so each segment contributes a trapezoid, and
    the rise and set segments are clipped at the interpolated
    threshold crossing. It is a time weighted mean, not a plain
    average of the sample values, which would overweight the
    samples near the edges relative to the time they represent.

    Honest limits: sampled grid interpolation is an estimate, not
    exact. Elevation does not really change in a straight line
    between samples, so a brief spike between two samples would
    be missed and the mean would read low, and TLE age error,
    reported separately, can shift the whole pass in time. A pass
    truncated at the edge of the sampled window has an unobserved
    part that could raise or lower the true mean, so it reports
    unavailable instead of averaging only the observed part and
    calling that the pass mean. Missing, unreadable, out of
    order or gapped samples, samples outside the above threshold
    pass, and brackets that do not sit at or below the threshold
    get the same unavailable treatment. Bad input never raises.
    """
    note=('time weighted mean of elevation while above '
          +str(threshold_deg)+' degrees, integrated with straight '
          'line interpolation between the 2 minute samples and '
          'clipped at the interpolated crossings, with no extra '
          'propagation; sampled grid interpolation is an estimate, '
          'not exact, a brief spike between samples would be '
          'missed, and TLE age can shift the whole pass')
    def unavailable(reason):
        return {'mean_elevation_above_10_deg':None,
                'mean_excess_above_10_deg':None,
                'peak_minus_mean_elevation_deg':None,
                'mean_elevation_duration_minutes':None,
                'mean_elevation_threshold_deg':threshold_deg,
                'mean_elevation_sample_count':None,
                'mean_elevation_available':False,
                'mean_elevation_verdict':'unavailable, '+reason,
                'mean_elevation_note':note}
    def parse(sample):
        if not isinstance(sample,(tuple,list)) or len(sample)!=2:
            return None
        when,elevation_deg=sample
        if not isinstance(when,datetime):
            return None
        if isinstance(elevation_deg,bool) or not isinstance(
                elevation_deg,(int,float)) or not math.isfinite(
                elevation_deg):
            return None
        return (when,float(elevation_deg))
    if isinstance(threshold_deg,bool) or not isinstance(
            threshold_deg,(int,float)) or not math.isfinite(
            threshold_deg) or not 0<=threshold_deg<90:
        return unavailable('the elevation threshold could not be '
                           'read, so no mean elevation is claimed')
    if not isinstance(samples,(tuple,list)) or not samples:
        return unavailable('the elevation samples for this pass are '
                           'missing, so no mean elevation is claimed')
    parsed=[parse(sample) for sample in samples]
    if any(sample is None for sample in parsed):
        return unavailable('the elevation samples for this pass could '
                           'not be read, so no mean elevation is claimed')
    if any(not threshold_deg<sample[1]<=90 for sample in parsed):
        return unavailable('an elevation sample for this pass is '
                           'outside the above threshold pass, so no '
                           'mean elevation is claimed')
    if pre_sample is None or end_sample is None:
        return unavailable('the pass is truncated at the edge of the '
                           'sampled window, so an unobserved part '
                           'could raise or lower the true mean and '
                           'no mean elevation is claimed')
    pre=parse(pre_sample); end=parse(end_sample)
    if pre is None or end is None:
        return unavailable('the bracketing elevation samples for this '
                           'pass could not be read, so no mean '
                           'elevation is claimed')
    if pre[1]>threshold_deg or end[1]>threshold_deg:
        return unavailable('the pass has no sampled bracket at or '
                           'below the threshold on both sides, so it '
                           'is truncated or unbracketed and no mean '
                           'elevation is claimed')
    sequence=[pre]+parsed+[end]
    integral_deg_minutes=0.0; duration_minutes=0.0
    for (t0,el0),(t1,el1) in zip(sequence,sequence[1:]):
        step_minutes=(t1-t0).total_seconds()/60
        if step_minutes<=0:
            return unavailable('the elevation samples for this pass '
                               'are out of order, so no mean '
                               'elevation is claimed')
        if step_minutes>3:
            return unavailable('a gap over 3 minutes between samples '
                               'means samples are missing, so '
                               'interpolating across it would invent '
                               'the pass shape')
        # Clip the straight line segment to the part at or above
        # the threshold, then add its trapezoid area. A segment
        # entirely below the threshold cannot occur here because
        # every in pass sample is above it and only the two
        # bracket segments touch it, but the clip stays general.
        if el0<threshold_deg and el1<threshold_deg:
            continue
        if el0>=threshold_deg and el1>=threshold_deg:
            start_el,end_el,span=el0,el1,step_minutes
        elif el0<threshold_deg<=el1:
            fraction=(threshold_deg-el0)/(el1-el0)
            start_el,end_el=threshold_deg,el1
            span=step_minutes*(1-fraction)
        else:
            fraction=(el0-threshold_deg)/(el0-el1)
            start_el,end_el=el0,threshold_deg
            span=step_minutes*fraction
        integral_deg_minutes+=span*(start_el+end_el)/2
        duration_minutes+=span
    if duration_minutes<=0:
        return unavailable('the pass spends no sampled time above '
                           'the threshold, so no mean elevation is '
                           'claimed')
    mean_deg=integral_deg_minutes/duration_minutes
    peak_deg=max(sample[1] for sample in parsed)
    verdict=('mean elevation while above '+str(threshold_deg)+
             ' degrees is '+str(round(mean_deg,1))+' degrees, '+
             str(round(mean_deg-threshold_deg,1))+
             ' degrees above the threshold on average over '+
             str(round(duration_minutes,2))+' minutes, against a '+
             'sampled peak of '+str(round(peak_deg,1))+' degrees')
    return {'mean_elevation_above_10_deg':round(mean_deg,2),
            'mean_excess_above_10_deg':round(mean_deg-threshold_deg,2),
            'peak_minus_mean_elevation_deg':round(peak_deg-mean_deg,2),
            'mean_elevation_duration_minutes':round(duration_minutes,2),
            'mean_elevation_threshold_deg':threshold_deg,
            'mean_elevation_sample_count':len(parsed),
            'mean_elevation_available':True,
            'mean_elevation_verdict':verdict,
            'mean_elevation_note':note}

def pass_elevation_rates(pre_sample,samples,end_sample,threshold_deg=10):
    """Sampled elevation climb and descent rates for one pass.

    Peak elevation, threshold durations and mean elevation say how
    high a pass gets and how long it stays up, but not how fast it
    moves through the sky. That pace decides how quickly an
    observer or a hand aimed antenna has to follow it, and a high
    overhead pass can sweep through tens of degrees in a couple of
    minutes while a low pass barely creeps. This reads the slopes
    of the sampled elevation series already collected for the
    pass, the same 2 minute grid the timing refinement uses, with
    no extra propagation. It reports the steepest sampled climb
    segment and the steepest sampled descent segment in degrees
    per minute, with the segment times, plus the average climb
    rate from the interpolated threshold crossing up to the peak
    sample and the average descent rate from the peak sample down
    to the interpolated set crossing. The fastest sampled change
    is also given as seconds per degree, the pace a tracker has
    to match at the steepest sampled point.

    Honest limits: each segment slope is an average over its
    2 minutes, not an instantaneous rate. Elevation changes
    smoothly, so somewhere inside a segment the true rate equals
    that segment average, which makes the steepest sampled
    segment a lower bound on the true peak rate, never the exact
    value: a faster burst between samples would be smoothed away
    and the real peak can only be the same or faster. The average
    climb and descent rates use the interpolated crossings and
    the sampled peak, so they inherit the grid estimate, and TLE
    age error, reported separately, can shift the whole pass. A
    pass truncated at the edge of the sampled window has an
    unobserved part that could hold a steeper segment, so it
    reports unavailable instead of claiming the observed slopes
    are the pass slopes. Missing, unreadable, out of order or
    gapped samples, samples outside the above threshold pass, and
    brackets that do not sit at or below the threshold get the
    same unavailable treatment. Bad input never raises.
    """
    note=('segment slopes of the 2 minute elevation samples, with '
          'no extra propagation; each slope is a segment average, '
          'so the steepest sampled segment is a lower bound on '
          'the true peak elevation rate, which can only be the '
          'same or faster between samples, and TLE age can shift '
          'the whole pass')
    def unavailable(reason):
        return {'steepest_climb_deg_per_min':None,
                'steepest_climb_segment_start':None,
                'steepest_climb_segment_end':None,
                'steepest_climb_tie_count':None,
                'steepest_descent_deg_per_min':None,
                'steepest_descent_segment_start':None,
                'steepest_descent_segment_end':None,
                'steepest_descent_tie_count':None,
                'average_climb_deg_per_min':None,
                'average_descent_deg_per_min':None,
                'fastest_sampled_change_deg_per_min':None,
                'fastest_sampled_seconds_per_degree':None,
                'elevation_rate_threshold_deg':threshold_deg,
                'elevation_rate_sample_count':None,
                'elevation_rates_available':False,
                'elevation_rate_verdict':'unavailable, '+reason,
                'elevation_rate_note':note}
    def parse(sample):
        if not isinstance(sample,(tuple,list)) or len(sample)!=2:
            return None
        when,elevation_deg=sample
        if not isinstance(when,datetime):
            return None
        if isinstance(elevation_deg,bool) or not isinstance(
                elevation_deg,(int,float)) or not math.isfinite(
                elevation_deg):
            return None
        return (when,float(elevation_deg))
    if isinstance(threshold_deg,bool) or not isinstance(
            threshold_deg,(int,float)) or not math.isfinite(
            threshold_deg) or not 0<=threshold_deg<90:
        return unavailable('the elevation threshold could not be '
                           'read, so no elevation rate is claimed')
    if not isinstance(samples,(tuple,list)) or not samples:
        return unavailable('the elevation samples for this pass are '
                           'missing, so no elevation rate is claimed')
    parsed=[parse(sample) for sample in samples]
    if any(sample is None for sample in parsed):
        return unavailable('the elevation samples for this pass could '
                           'not be read, so no elevation rate is claimed')
    if any(not threshold_deg<sample[1]<=90 for sample in parsed):
        return unavailable('an elevation sample for this pass is '
                           'outside the above threshold pass, so no '
                           'elevation rate is claimed')
    if pre_sample is None or end_sample is None:
        return unavailable('the pass is truncated at the edge of the '
                           'sampled window, so an unobserved part '
                           'could hold a steeper segment and no '
                           'elevation rate is claimed')
    pre=parse(pre_sample); end=parse(end_sample)
    if pre is None or end is None:
        return unavailable('the bracketing elevation samples for this '
                           'pass could not be read, so no elevation '
                           'rate is claimed')
    if pre[1]>threshold_deg or end[1]>threshold_deg:
        return unavailable('the pass has no sampled bracket at or '
                           'below the threshold on both sides, so it '
                           'is truncated or unbracketed and no '
                           'elevation rate is claimed')
    sequence=[pre]+parsed+[end]
    segments=[]
    for (t0,el0),(t1,el1) in zip(sequence,sequence[1:]):
        step_minutes=(t1-t0).total_seconds()/60
        if step_minutes<=0:
            return unavailable('the elevation samples for this pass '
                               'are out of order, so no elevation '
                               'rate is claimed')
        if step_minutes>3:
            return unavailable('a gap over 3 minutes between samples '
                               'means samples are missing, so the '
                               'observed slopes are not claimed as '
                               'the pass slopes')
        segments.append((t0,t1,(el1-el0)/step_minutes))
    # The rise segment climbs from at or below the threshold to
    # above it and the set segment falls back, so both a positive
    # and a negative slope always exist in a bracketed pass.
    climb_rate=max(segment[2] for segment in segments)
    descent_rate=-min(segment[2] for segment in segments)
    climb_segment=next(segment for segment in segments
                       if segment[2]==climb_rate)
    descent_segment=next(segment for segment in segments
                         if segment[2]==-descent_rate)
    climb_ties=sum(1 for segment in segments
                   if segment[2]==climb_rate)
    descent_ties=sum(1 for segment in segments
                     if segment[2]==-descent_rate)
    # Average rates between the interpolated threshold crossings
    # and the highest sample, first one if the peak ties. The
    # crossing times come from the same straight line segments.
    peak_index=max(range(len(parsed)),key=lambda i:parsed[i][1])
    peak_time,peak_deg=parsed[peak_index]
    (rise_t0,rise_el0),(rise_t1,rise_el1)=sequence[0],sequence[1]
    rise_crossing=rise_t0+timedelta(
        minutes=(rise_t1-rise_t0).total_seconds()/60
        *(threshold_deg-rise_el0)/(rise_el1-rise_el0))
    (set_t0,set_el0),(set_t1,set_el1)=sequence[-2],sequence[-1]
    set_crossing=set_t0+timedelta(
        minutes=(set_t1-set_t0).total_seconds()/60
        *(set_el0-threshold_deg)/(set_el0-set_el1))
    average_climb=((peak_deg-threshold_deg)
                   /((peak_time-rise_crossing).total_seconds()/60))
    average_descent=((peak_deg-threshold_deg)
                     /((set_crossing-peak_time).total_seconds()/60))
    fastest=max(climb_rate,descent_rate)
    verdict=('steepest sampled climb '
             +str(round(climb_rate,1))+' degrees per minute, '
             'steepest sampled descent '
             +str(round(descent_rate,1))+' degrees per minute, '
             'average climb from the '+str(threshold_deg)+' degree '
             'crossing to the peak sample '
             +str(round(average_climb,1))+' degrees per minute and '
             'average descent back to '+str(threshold_deg)+' degrees '
             +str(round(average_descent,1))+' degrees per minute, '
             'so at the steepest sampled segment elevation changes '
             'by one degree every '
             +str(round(60/fastest,2))+' seconds')
    if climb_ties>1 or descent_ties>1:
        verdict+=(', earliest segment shown where '
                   +str(max(climb_ties,descent_ties))
                   +' sampled segments tie for steepest')
    return {'steepest_climb_deg_per_min':round(climb_rate,2),
            'steepest_climb_segment_start':climb_segment[0].isoformat(),
            'steepest_climb_segment_end':climb_segment[1].isoformat(),
            'steepest_climb_tie_count':climb_ties,
            'steepest_descent_deg_per_min':round(descent_rate,2),
            'steepest_descent_segment_start':descent_segment[0].isoformat(),
            'steepest_descent_segment_end':descent_segment[1].isoformat(),
            'steepest_descent_tie_count':descent_ties,
            'average_climb_deg_per_min':round(average_climb,2),
            'average_descent_deg_per_min':round(average_descent,2),
            'fastest_sampled_change_deg_per_min':round(fastest,2),
            'fastest_sampled_seconds_per_degree':round(60/fastest,2),
            'elevation_rate_threshold_deg':threshold_deg,
            'elevation_rate_sample_count':len(parsed),
            'elevation_rates_available':True,
            'elevation_rate_verdict':verdict,
            'elevation_rate_note':note}

def pass_azimuth_sweep(samples,complete=True):
    """Sampled azimuth sweep and sweep rate for one pass.

    The direction summary reports rise, peak and set bearings, and
    the elevation rates report how fast the pass climbs, but
    neither says how fast the bearing itself swings, which is how
    fast an observer has to turn to follow the pass. Azimuth is
    recorded beside elevation and slant range for each in pass
    sample from the position already propagated, on the same
    2 minute grid, with no extra propagation. Samples are
    (time, elevation_deg, azimuth_deg) triples for the samples
    above 10 degrees. Each consecutive segment uses the signed
    smallest turn, ((end minus start plus 180) mod 360) minus 180,
    so a segment from 350 to 10 degrees is plus 20 degrees across
    north, not minus 340. The total azimuth change is the sum of
    those unwrapped segment turns from the first to the last
    sample above 10 degrees, signed positive clockwise on the
    compass rose viewed from above, meaning the bearing grows
    from north toward east, and negative counterclockwise. The
    gross sampled travel, the sum of the segment turn magnitudes,
    is reported beside the net total so turns that cancel do not
    read as a pass that never moved. The steepest sampled segment
    is the largest segment turn magnitude over its minutes, in
    degrees per minute, with its segment times, its start and end
    azimuths, its direction and its tie count, earliest segment
    shown on a tie.

    Honest limits: the total covers the first to the last sample
    above 10 degrees, not the exact rise and set crossings, and
    each segment rate is an average over its 2 minutes, not an
    instantaneous rate. Where azimuth changes smoothly and the
    true turn inside a segment is under 180 degrees, that average
    is a lower bound on the true peak azimuth rate, which can
    only be the same or faster between samples. Azimuth rate
    grows without bound as a pass approaches the zenith, where a
    small position change swings the bearing a long way, and at
    exactly 90 degrees elevation azimuth is undefined, so a
    sample there reports unavailable instead of the arbitrary
    bearing the formula would return. A segment of exactly
    180 degrees is genuinely ambiguous, clockwise and
    counterclockwise are equally short, so it also reports
    unavailable rather than guessing a direction, and a true
    turn over 180 degrees inside one segment near the zenith
    would alias to the smaller turn and cannot be detected from
    these samples alone. A pass truncated at the edge of the
    sampled window has an unobserved part that could add sweep
    or hold a steeper segment, so it reports unavailable instead
    of claiming the observed part. Missing, unreadable, out of
    order or gapped samples, samples outside the above threshold
    pass, and a single sample pass with no segment to measure
    get the same unavailable treatment. Bad input never raises.
    """
    note=('unwrapped segment turns of the 2 minute azimuth samples '
          'above 10 degrees, first to last sample, with no extra '
          'propagation; each segment rate is a segment average, so '
          'the steepest sampled segment is a lower bound on the '
          'true peak azimuth rate where the bearing changes '
          'smoothly, azimuth rate grows without bound near the '
          'zenith, and TLE age can shift the whole pass')
    def unavailable(reason):
        return {'azimuth_total_change_deg':None,
                'azimuth_sweep_magnitude_deg':None,
                'azimuth_gross_travel_deg':None,
                'azimuth_sweep_direction':None,
                'azimuth_crosses_north':None,
                'azimuth_average_net_rate_deg_per_min':None,
                'steepest_azimuth_rate_deg_per_min':None,
                'steepest_azimuth_signed_rate_deg_per_min':None,
                'steepest_azimuth_segment_start':None,
                'steepest_azimuth_segment_end':None,
                'steepest_azimuth_segment_start_azimuth_deg':None,
                'steepest_azimuth_segment_end_azimuth_deg':None,
                'steepest_azimuth_direction':None,
                'steepest_azimuth_tie_count':None,
                'azimuth_sweep_duration_minutes':None,
                'azimuth_sweep_sample_count':None,
                'azimuth_sweep_available':False,
                'azimuth_sweep_verdict':'unavailable, '+reason,
                'azimuth_sweep_note':note}
    if not complete:
        return unavailable('the pass is truncated at the edge of the '
                           'sampled window, so an unobserved part '
                           'could add sweep or hold a steeper '
                           'segment and no azimuth sweep is claimed')
    if not isinstance(samples,(tuple,list)) or not samples:
        return unavailable('the azimuth samples for this pass are '
                           'missing, so no azimuth sweep is claimed')
    parsed=[]
    for sample in samples:
        if not isinstance(sample,(tuple,list)) or len(sample)!=3:
            return unavailable('the azimuth samples for this pass '
                               'could not be read, so no azimuth '
                               'sweep is claimed')
        when,elevation_deg,azimuth=sample
        if not isinstance(when,datetime) or any(
                isinstance(v,bool) or not isinstance(v,(int,float))
                or not math.isfinite(v)
                for v in (elevation_deg,azimuth)):
            return unavailable('the azimuth samples for this pass '
                               'could not be read, so no azimuth '
                               'sweep is claimed')
        if not 10<float(elevation_deg)<=90:
            return unavailable('an azimuth sample for this pass is '
                               'outside the above threshold pass, so '
                               'no azimuth sweep is claimed')
        if float(elevation_deg)==90:
            return unavailable('a sample sits at exactly 90 degrees '
                               'elevation, where azimuth is '
                               'undefined, so no azimuth sweep is '
                               'claimed')
        parsed.append((when,float(elevation_deg),
                       float(azimuth)%360))
    if len(parsed)<2:
        return unavailable('the pass has only one sample above '
                           '10 degrees, so there is no segment to '
                           'measure an azimuth sweep from')
    segments=[]
    for (t0,el0,az0),(t1,el1,az1) in zip(parsed,parsed[1:]):
        step_minutes=(t1-t0).total_seconds()/60
        if step_minutes<=0:
            return unavailable('the azimuth samples for this pass '
                               'are out of order, so no azimuth '
                               'sweep is claimed')
        if step_minutes>3:
            return unavailable('a gap over 3 minutes between samples '
                               'means samples are missing, so the '
                               'observed sweep is not claimed as '
                               'the pass sweep')
        turn=((az1-az0+180)%360)-180
        if abs(turn)==180:
            return unavailable('one sampled azimuth segment turns '
                               'exactly 180 degrees, where clockwise '
                               'and counterclockwise are equally '
                               'short, so the sweep direction is '
                               'ambiguous and no azimuth sweep is '
                               'claimed')
        segments.append((t0,t1,az0,az1,turn,turn/step_minutes))
    total=sum(segment[4] for segment in segments)
    gross=sum(abs(segment[4]) for segment in segments)
    duration=(parsed[-1][0]-parsed[0][0]).total_seconds()/60
    # Unwrapped path, so crossing north is a multiple of 360 passed
    # through inside a segment or sat on at a sample, not a wrap
    # artifact of plain subtraction.
    path=[parsed[0][2]]
    for segment in segments:
        path.append(path[-1]+segment[4])
    crosses=any(value%360==0 for value in path)
    for start,end in zip(path,path[1:]):
        low,high=min(start,end),max(start,end)
        if any(low<360*k<high for k in range(
                math.floor(low/360),math.ceil(high/360)+1)):
            crosses=True
    if total>0:
        direction='clockwise'
    elif total<0:
        direction='counterclockwise'
    else:
        direction='net zero'
    steepest_rate=max(abs(segment[5]) for segment in segments)
    steepest=next(segment for segment in segments
                  if abs(segment[5])==steepest_rate)
    ties=sum(1 for segment in segments
             if abs(segment[5])==steepest_rate)
    if steepest[5]>0:
        steepest_direction='clockwise'
    elif steepest[5]<0:
        steepest_direction='counterclockwise'
    else:
        steepest_direction='stationary'
    def clock(when):
        return when.strftime('%H:%M')
    verdict=('azimuth changes by '+str(round(total,1))+
             ' degrees net '+direction+
             (' across north' if crosses else '')+
             ' from the first to the last sample above 10 degrees '
             'over '+str(round(duration,1))+' minutes, gross '
             'sampled travel '+str(round(gross,1))+' degrees, '
             'average net rate '+
             str(round(total/duration,1))+' degrees per minute, '
             'steepest sampled segment '+
             str(round(steepest_rate,1))+' degrees per minute '+
             steepest_direction+' from '+
             str(round(steepest[2],1))+' to '+
             str(round(steepest[3],1))+' degrees between '+
             clock(steepest[0])+' and '+clock(steepest[1])+
             ' sample times')
    if ties>1:
        verdict+=(', earliest segment shown where '+str(ties)+
                   ' sampled segments tie for steepest')
    return {'azimuth_total_change_deg':round(total,1),
            'azimuth_sweep_magnitude_deg':round(abs(total),1),
            'azimuth_gross_travel_deg':round(gross,1),
            'azimuth_sweep_direction':direction,
            'azimuth_crosses_north':crosses,
            'azimuth_average_net_rate_deg_per_min':round(
                total/duration,2),
            'steepest_azimuth_rate_deg_per_min':round(
                steepest_rate,2),
            'steepest_azimuth_signed_rate_deg_per_min':round(
                steepest[5],2),
            'steepest_azimuth_segment_start':steepest[0].isoformat(),
            'steepest_azimuth_segment_end':steepest[1].isoformat(),
            'steepest_azimuth_segment_start_azimuth_deg':round(
                steepest[2],1),
            'steepest_azimuth_segment_end_azimuth_deg':round(
                steepest[3],1),
            'steepest_azimuth_direction':steepest_direction,
            'steepest_azimuth_tie_count':ties,
            'azimuth_sweep_duration_minutes':round(duration,2),
            'azimuth_sweep_sample_count':len(parsed),
            'azimuth_sweep_available':True,
            'azimuth_sweep_verdict':verdict,
            'azimuth_sweep_note':note}

def pass_azimuth_continuity_audit(samples,complete=True):
    """Continuity audit of the sampled azimuth series for one pass.

    The azimuth sweep reports the net turn and steepest segment,
    but it does not audit the series itself: whether the bearing
    wraps across north, whether it ever reverses direction, how
    large the biggest single step is, or how much of the motion
    agrees with the overall direction. This reads the same
    (time, elevation_deg, azimuth_deg) samples above 10 degrees
    on the 2 minute grid, with no extra propagation. Each step
    is unwrapped with the signed smallest turn, ((end minus
    start plus 180) mod 360) minus 180, so 355 to 10 degrees is
    plus 15 across north, not minus 345, and the unwrapped path
    can run past 360 or below 0. Signed travel is the sum of
    the unwrapped steps, absolute travel is its magnitude, and
    gross travel is the sum of the step magnitudes, so turns
    that cancel still show. A wrap crossing is a step whose raw
    recorded azimuth difference is over 180 degrees in
    magnitude, which is exactly where plain subtraction would
    jump across the 0/360 seam. Direction reversals use a
    stated deadband: only steps larger than 0.1 degrees count,
    steps at or below 0.1 degrees are ignored entirely and
    neither count as a reversal nor reset the direction, and a
    reversal is each retained step whose sign differs from the
    previous retained step. The largest single step is the
    biggest unwrapped step magnitude, earliest on a tie, with
    its interval. Mean absolute azimuth rate is gross travel
    divided by the actual elapsed minutes from the first to
    the last sample time, so irregular spacing is weighted by
    real time, not an assumed cadence. Monotonic share is the
    fraction of retained steps whose sign agrees with the sign
    of the signed travel; if the signed travel is zero there
    is no overall direction, so the share is None rather than
    an invented number. Hand check: azimuths 350, 355, 10, 30,
    50 degrees at 2 minute steps unwrap to 350, 355, 370, 390,
    410, signed and gross travel plus 60 degrees, one wrap
    crossing on the 355 to 10 step, no reversals, largest step
    20 degrees tied on two steps, mean absolute rate 60 over
    8 minutes equals 7.5 degrees per minute, and all four
    retained steps agree with the clockwise direction.

    Honest limits: azimuth swings fast near an overhead pass
    and is ill defined near the zenith, where a small position
    change swings the bearing a long way, and at exactly 90
    degrees elevation azimuth is undefined, so a sample there
    reports unavailable. The 2 minute sampling smooths the
    true rate, so the mean absolute rate and the largest step
    describe the sampled series, not the fastest true swing
    between samples. A wrap crossing is normal geometry for a
    pass through north, not an error, and this audit counts it
    rather than flagging it. A reversal can be a sampling or
    geometry artifact near culmination, especially on a high
    pass, so a reversal count alone does not mean the satellite
    turned around. A step of exactly 180 degrees is ambiguous,
    clockwise and counterclockwise are equally short, and a
    true turn over 180 degrees inside one step near the zenith
    would alias to the smaller turn and cannot be detected
    from these samples alone. The audit covers the first to
    the last sample above 10 degrees, not the exact rise and
    set crossings, and TLE age can shift the whole pass. A
    pass truncated at the edge of the sampled window has an
    unobserved part that could add travel, a wrap crossing or
    a reversal, so it reports unavailable instead of auditing
    only the observed part. Missing, unreadable, out of order
    or gapped samples, samples outside the above threshold
    pass, and a single sample pass with no step to audit get
    the same unavailable treatment. Bad input never raises.
    """
    note=('continuity audit of the unwrapped 2 minute azimuth '
          'samples above 10 degrees, first to last sample, with '
          'no extra propagation; a wrap crossing across north '
          'is normal geometry, not an error, reversals use a '
          '0.1 degree deadband and can be sampling or geometry '
          'artifacts near culmination, azimuth swings fast near '
          'overhead passes and is ill defined near the zenith, '
          '2 minute sampling smooths the true rate so the mean '
          'absolute rate describes the sampled series, and TLE '
          'age can shift the whole pass')
    def unavailable(reason):
        return {'azimuth_continuity_sample_count':None,
                'azimuth_continuity_step_count':None,
                'azimuth_continuity_signed_travel_deg':None,
                'azimuth_continuity_absolute_travel_deg':None,
                'azimuth_continuity_gross_travel_deg':None,
                'azimuth_continuity_direction':None,
                'azimuth_continuity_unwrapped_start_deg':None,
                'azimuth_continuity_unwrapped_end_deg':None,
                'azimuth_continuity_wrap_crossing_count':None,
                'azimuth_continuity_reversal_count':None,
                'azimuth_continuity_reversal_deadband_deg':None,
                'azimuth_continuity_retained_step_count':None,
                'azimuth_continuity_ignored_step_count':None,
                'azimuth_continuity_largest_step_deg':None,
                'azimuth_continuity_largest_step_signed_deg':None,
                'azimuth_continuity_largest_step_start':None,
                'azimuth_continuity_largest_step_end':None,
                'azimuth_continuity_largest_step_start_azimuth_deg':None,
                'azimuth_continuity_largest_step_end_azimuth_deg':None,
                'azimuth_continuity_largest_step_tie_count':None,
                'azimuth_continuity_mean_abs_rate_deg_per_min':None,
                'azimuth_continuity_duration_minutes':None,
                'azimuth_continuity_monotonic_agreeing_step_count':None,
                'azimuth_continuity_monotonic_share':None,
                'azimuth_continuity_monotonic_share_pct':None,
                'azimuth_continuity_available':False,
                'azimuth_continuity_verdict':'unavailable, '+reason,
                'azimuth_continuity_note':note}
    if complete is not True:
        return unavailable('the pass is truncated at the edge of '
                           'the sampled window, so an unobserved '
                           'part could add travel, a wrap crossing '
                           'or a reversal and no azimuth continuity '
                           'audit is claimed')
    if not isinstance(samples,(tuple,list)) or not samples:
        return unavailable('the azimuth samples for this pass are '
                           'missing, so no azimuth continuity audit '
                           'is claimed')
    parsed=[]
    for sample in samples:
        if not isinstance(sample,(tuple,list)) or len(sample)!=3:
            return unavailable('the azimuth samples for this pass '
                               'could not be read, so no azimuth '
                               'continuity audit is claimed')
        when,elevation_deg,azimuth=sample
        if not isinstance(when,datetime) or any(
                isinstance(v,bool) or not isinstance(v,(int,float))
                or not math.isfinite(v)
                for v in (elevation_deg,azimuth)):
            return unavailable('the azimuth samples for this pass '
                               'could not be read, so no azimuth '
                               'continuity audit is claimed')
        if not 10<float(elevation_deg)<=90:
            return unavailable('an azimuth sample for this pass is '
                               'outside the above threshold pass, so '
                               'no azimuth continuity audit is '
                               'claimed')
        if float(elevation_deg)==90:
            return unavailable('a sample sits at exactly 90 degrees '
                               'elevation, where azimuth is '
                               'undefined, so no azimuth continuity '
                               'audit is claimed')
        parsed.append((when,float(elevation_deg),
                       float(azimuth)%360))
    if len(parsed)<2:
        return unavailable('the pass has only one sample above '
                           '10 degrees, so there is no step to '
                           'audit azimuth continuity from')
    steps=[]
    for (t0,el0,az0),(t1,el1,az1) in zip(parsed,parsed[1:]):
        try:
            step_minutes=(t1-t0).total_seconds()/60
        except TypeError:
            return unavailable('the azimuth samples for this pass '
                               'could not be read, so no azimuth '
                               'continuity audit is claimed')
        if step_minutes<=0:
            return unavailable('the azimuth samples for this pass '
                               'are out of order, so no azimuth '
                               'continuity audit is claimed')
        if step_minutes>3:
            return unavailable('a gap over 3 minutes between '
                               'samples means samples are missing, '
                               'so the observed azimuth series is '
                               'not audited as the pass series')
        turn=((az1-az0+180)%360)-180
        if abs(turn)==180:
            return unavailable('one sampled azimuth step turns '
                               'exactly 180 degrees, where clockwise '
                               'and counterclockwise are equally '
                               'short, so the step direction is '
                               'ambiguous and no azimuth continuity '
                               'audit is claimed')
        steps.append((t0,t1,az0,az1,turn,abs(az1-az0)>180))
    signed=sum(step[4] for step in steps)
    gross=sum(abs(step[4]) for step in steps)
    duration=(parsed[-1][0]-parsed[0][0]).total_seconds()/60
    wrap_crossings=sum(1 for step in steps if step[5])
    deadband=0.1
    retained=[step[4] for step in steps
              if abs(step[4])>deadband+1e-9]
    reversals=sum(1 for before,after in zip(retained,retained[1:])
                  if (before<0)!=(after<0))
    largest_size=max(abs(step[4]) for step in steps)
    largest=next(step for step in steps
                 if abs(step[4])==largest_size)
    largest_ties=sum(1 for step in steps
                     if abs(step[4])==largest_size)
    if signed>0:
        direction='clockwise'
    elif signed<0:
        direction='counterclockwise'
    else:
        direction='net zero'
    if signed==0 or not retained:
        agreeing=None; share=None
    else:
        agreeing=sum(1 for turn in retained
                     if (turn<0)==(signed<0))
        share=agreeing/len(retained)
    def clock(when):
        return when.strftime('%H:%M')
    verdict=('azimuth continuity audit over '+str(len(parsed))+
             ' samples: signed unwrapped travel '+
             str(round(signed,1))+' degrees '+direction+
             ', gross travel '+str(round(gross,1))+' degrees, '+
             str(wrap_crossings)+' wrap '+
             ('crossing' if wrap_crossings==1 else 'crossings')+
             ' across north, '+str(reversals)+' direction '+
             ('reversal' if reversals==1 else 'reversals')+
             ' outside the 0.1 degree deadband, largest single '
             'step '+str(round(largest_size,1))+' degrees from '+
             str(round(largest[2],1))+' to '+
             str(round(largest[3],1))+' degrees between '+
             clock(largest[0])+' and '+clock(largest[1])+
             ' sample times, mean absolute azimuth rate '+
             str(round(gross/duration,2))+' degrees per minute '
             'over '+str(round(duration,1))+' minutes')
    if share is None:
        verdict+=(', monotonic share not claimed because '+
                  ('the signed travel is zero, so there is no '
                   'overall direction' if signed==0 else
                   'no step clears the 0.1 degree deadband'))
    else:
        verdict+=(', '+str(agreeing)+' of '+str(len(retained))+
                  ' retained steps agree with the overall '
                  'direction, a monotonic share of '+
                  str(round(share*100,1))+' percent')
    if largest_ties>1:
        verdict+=(', earliest step shown where '+
                  str(largest_ties)+' sampled steps tie for '
                  'largest')
    return {'azimuth_continuity_sample_count':len(parsed),
            'azimuth_continuity_step_count':len(steps),
            'azimuth_continuity_signed_travel_deg':round(signed,1),
            'azimuth_continuity_absolute_travel_deg':round(
                abs(signed),1),
            'azimuth_continuity_gross_travel_deg':round(gross,1),
            'azimuth_continuity_direction':direction,
            'azimuth_continuity_unwrapped_start_deg':round(
                parsed[0][2],1),
            'azimuth_continuity_unwrapped_end_deg':round(
                parsed[0][2]+signed,1),
            'azimuth_continuity_wrap_crossing_count':wrap_crossings,
            'azimuth_continuity_reversal_count':reversals,
            'azimuth_continuity_reversal_deadband_deg':deadband,
            'azimuth_continuity_retained_step_count':len(retained),
            'azimuth_continuity_ignored_step_count':(
                len(steps)-len(retained)),
            'azimuth_continuity_largest_step_deg':round(
                largest_size,1),
            'azimuth_continuity_largest_step_signed_deg':round(
                largest[4],1),
            'azimuth_continuity_largest_step_start':
                largest[0].isoformat(),
            'azimuth_continuity_largest_step_end':
                largest[1].isoformat(),
            'azimuth_continuity_largest_step_start_azimuth_deg':
                round(largest[2],1),
            'azimuth_continuity_largest_step_end_azimuth_deg':
                round(largest[3],1),
            'azimuth_continuity_largest_step_tie_count':
                largest_ties,
            'azimuth_continuity_mean_abs_rate_deg_per_min':round(
                gross/duration,2),
            'azimuth_continuity_duration_minutes':round(
                duration,2),
            'azimuth_continuity_monotonic_agreeing_step_count':
                agreeing,
            'azimuth_continuity_monotonic_share':(
                None if share is None else round(share,3)),
            'azimuth_continuity_monotonic_share_pct':(
                None if share is None else round(share*100,1)),
            'azimuth_continuity_available':True,
            'azimuth_continuity_verdict':verdict,
            'azimuth_continuity_note':note}

def pass_angular_speed(samples,complete=True):
    """Apparent angular speed across the sky for one pass.

    Elevation rate and azimuth sweep rate each describe one axis
    of the motion, and neither is how fast the satellite actually
    crosses the sky. Adding them overstates it, because an
    azimuth swing at high elevation covers less sky than the
    same swing near the horizon: lines of constant azimuth
    converge at the zenith, just as lines of longitude converge
    at the poles. The honest measure is the angular separation
    between consecutive look directions, from the spherical law
    of cosines, cos(separation) equals sin(el1) sin(el2) plus
    cos(el1) cos(el2) cos(azimuth difference), using the
    elevation and azimuth already recorded for each in pass
    sample on the 2 minute grid, with no extra propagation.
    Hand check: at a steady 60 degrees elevation an azimuth
    swing from 0 to 60 degrees gives cos(separation) equals
    0.75 plus 0.25 times 0.5 equals 0.875, a separation of
    about 28.96 degrees, not 60, and not even the 30 degrees a
    flat cos(elevation) times azimuth difference shortcut
    gives. The total sampled angular path is the sum of the
    segment separations, the average rate is that total over
    the first to last sample minutes, the fastest sampled
    segment is the largest separation over its minutes, and
    the direct first to last separation is reported beside the
    path so a pass that curves across the sky is not read as a
    straight hop. Seconds per degree at the fastest segment is
    the pace an observer actually feels.

    Honest limits: each segment separation is the shortest arc
    between two sampled directions, so by the triangle
    inequality the summed path is a lower bound on the true
    angular path, and each segment rate is a segment average,
    so the fastest sampled segment is a lower bound on the
    true peak angular speed where the motion is smooth. The
    total covers the first to the last sample above 10
    degrees, not the exact rise and set crossings. Unlike raw
    azimuth rate, angular separation stays finite near the
    zenith, but azimuth itself is undefined at exactly 90
    degrees elevation, so a sample there reports unavailable
    instead of trusting an arbitrary bearing. A pass truncated
    at the edge of the sampled window has an unobserved part
    that could add path or hold a faster segment, so it
    reports unavailable instead of claiming the observed part.
    Missing, unreadable, out of order or gapped samples,
    samples outside the above threshold pass, and a single
    sample pass with no segment to measure get the same
    unavailable treatment. Bad input never raises.
    """
    note=('angular separation between the 2 minute sampled '
          'look directions above 10 degrees, first to last '
          'sample, with no extra propagation; the summed path '
          'and the fastest segment rate are lower bounds on '
          'the true angular path and peak angular speed, '
          'azimuth swings cover less sky at high elevation, '
          'and TLE age can shift the whole pass')
    def unavailable(reason):
        return {'angular_path_deg':None,
                'angular_direct_separation_deg':None,
                'angular_average_rate_deg_per_min':None,
                'fastest_angular_rate_deg_per_min':None,
                'fastest_angular_seconds_per_degree':None,
                'fastest_angular_segment_start':None,
                'fastest_angular_segment_end':None,
                'fastest_angular_segment_start_elevation_deg':None,
                'fastest_angular_segment_end_elevation_deg':None,
                'fastest_angular_segment_start_azimuth_deg':None,
                'fastest_angular_segment_end_azimuth_deg':None,
                'fastest_angular_segment_separation_deg':None,
                'fastest_angular_tie_count':None,
                'angular_speed_duration_minutes':None,
                'angular_speed_sample_count':None,
                'angular_speed_available':False,
                'angular_speed_verdict':'unavailable, '+reason,
                'angular_speed_note':note}
    if not complete:
        return unavailable('the pass is truncated at the edge of '
                           'the sampled window, so an unobserved '
                           'part could add angular path or hold '
                           'a faster segment and no angular '
                           'speed is claimed')
    if not isinstance(samples,(tuple,list)) or not samples:
        return unavailable('the elevation and azimuth samples '
                           'for this pass are missing, so no '
                           'angular speed is claimed')
    parsed=[]
    for sample in samples:
        if not isinstance(sample,(tuple,list)) or len(sample)!=3:
            return unavailable('the elevation and azimuth '
                               'samples for this pass could not '
                               'be read, so no angular speed is '
                               'claimed')
        when,elevation_deg,azimuth=sample
        if not isinstance(when,datetime) or any(
                isinstance(v,bool) or not isinstance(v,(int,float))
                or not math.isfinite(v)
                for v in (elevation_deg,azimuth)):
            return unavailable('the elevation and azimuth '
                               'samples for this pass could not '
                               'be read, so no angular speed is '
                               'claimed')
        if not 10<float(elevation_deg)<=90:
            return unavailable('a sample for this pass is '
                               'outside the above threshold pass, '
                               'so no angular speed is claimed')
        if float(elevation_deg)==90:
            return unavailable('a sample sits at exactly 90 '
                               'degrees elevation, where azimuth '
                               'is undefined, so no angular '
                               'speed is claimed')
        parsed.append((when,float(elevation_deg),
                       float(azimuth)%360))
    if len(parsed)<2:
        return unavailable('the pass has only one sample above '
                           '10 degrees, so there is no segment '
                           'to measure an angular speed from')
    def separation(first,second):
        el1,az1=math.radians(first[1]),math.radians(first[2])
        el2,az2=math.radians(second[1]),math.radians(second[2])
        cosine=(math.sin(el1)*math.sin(el2)
                +math.cos(el1)*math.cos(el2)*math.cos(az2-az1))
        return math.degrees(math.acos(max(-1,min(1,cosine))))
    segments=[]
    for first,second in zip(parsed,parsed[1:]):
        step_minutes=(second[0]-first[0]).total_seconds()/60
        if step_minutes<=0:
            return unavailable('the samples for this pass are '
                               'out of order, so no angular '
                               'speed is claimed')
        if step_minutes>3:
            return unavailable('a gap over 3 minutes between '
                               'samples means samples are '
                               'missing, so the observed angular '
                               'path is not claimed as the pass '
                               'path')
        arc=separation(first,second)
        segments.append((first,second,arc,arc/step_minutes))
    path=sum(segment[2] for segment in segments)
    direct=separation(parsed[0],parsed[-1])
    duration=(parsed[-1][0]-parsed[0][0]).total_seconds()/60
    fastest_rate=max(segment[3] for segment in segments)
    fastest=next(segment for segment in segments
                 if segment[3]==fastest_rate)
    ties=sum(1 for segment in segments
             if segment[3]==fastest_rate)
    def clock(when):
        return when.strftime('%H:%M')
    verdict=('sampled angular path '+str(round(path,1))+
             ' degrees across the sky from the first to the '
             'last sample above 10 degrees over '+
             str(round(duration,1))+' minutes, average '+
             str(round(path/duration,1))+' degrees per minute, '
             'direct first to last separation '+
             str(round(direct,1))+' degrees, fastest sampled '
             'segment '+str(round(fastest_rate,1))+' degrees '
             'per minute')
    if fastest_rate>0:
        verdict+=(' (one degree every '+
                  str(round(60/fastest_rate,2))+' seconds)')
    verdict+=(' between '+clock(fastest[0][0])+' and '+
              clock(fastest[1][0])+' sample times')
    if ties>1:
        verdict+=(', earliest segment shown where '+str(ties)+
                   ' sampled segments tie for fastest')
    return {'angular_path_deg':round(path,1),
            'angular_direct_separation_deg':round(direct,1),
            'angular_average_rate_deg_per_min':round(
                path/duration,2),
            'fastest_angular_rate_deg_per_min':round(
                fastest_rate,2),
            'fastest_angular_seconds_per_degree':(
                None if fastest_rate==0
                else round(60/fastest_rate,2)),
            'fastest_angular_segment_start':
                fastest[0][0].isoformat(),
            'fastest_angular_segment_end':
                fastest[1][0].isoformat(),
            'fastest_angular_segment_start_elevation_deg':round(
                fastest[0][1],1),
            'fastest_angular_segment_end_elevation_deg':round(
                fastest[1][1],1),
            'fastest_angular_segment_start_azimuth_deg':round(
                fastest[0][2],1),
            'fastest_angular_segment_end_azimuth_deg':round(
                fastest[1][2],1),
            'fastest_angular_segment_separation_deg':round(
                fastest[2],1),
            'fastest_angular_tie_count':ties,
            'angular_speed_duration_minutes':round(duration,2),
            'angular_speed_sample_count':len(parsed),
            'angular_speed_available':True,
            'angular_speed_verdict':verdict,
            'angular_speed_note':note}

def pass_culmination_symmetry(pre_sample,samples,end_sample,
                              threshold_deg=10):
    """How symmetric a pass is in time around its culmination.

    Peak elevation, durations and mean elevation say how high a
    pass gets and how long it lasts, but not whether the top of
    the pass sits near the middle of the usable window or off to
    one side. That decides how much warning you get: a pass that
    culminates late climbs for most of its window and then drops
    away quickly, so the best part arrives near the end. This
    compares the minutes from the interpolated threshold rise
    crossing to culmination against culmination to the set
    crossing, using the sampled elevation series already
    collected on the 2 minute grid with no extra propagation.
    Culmination is the parabola vertex through the highest
    sample and its neighbours when that peak is unique and
    equally spaced, the same fit refine_pass_timing uses. A tied
    peak uses the midpoint of the tied samples and an irregularly
    spaced peak uses the highest sample itself, both flagged as
    not refined. As a shape check beside the timing, each sample
    before culmination is mirrored to the same offset after it
    and the interpolated elevation there is compared, where the
    mirror time still falls inside the pass.

    Hand check: samples 16, 40, 50, 44, 16 degrees between
    brackets of 4 degrees cross 10 degrees at minus 1 and plus
    9 minutes, the parabola through 40, 50, 44 peaks 0.25
    minutes after the highest sample, so the rise side is 5.25
    minutes and the fall side 4.75, an asymmetry of 5.0 percent
    of the 10 minute window, and the three mirrored samples
    differ by 3, 3 and 1.5 degrees, a mean of 2.5 degrees.

    Honest limits: crossings and mirrored elevations use
    straight line interpolation between 2 minute samples and the
    culmination parabola is an estimate, so the split is not
    exact to the second. Symmetry in time does not mean the
    pass looks symmetric: range, azimuth swing and brightness
    follow their own geometry, and a brief spike between
    samples would be missed. The nearly symmetric label uses a
    stated rule of thumb, asymmetry at or below 10 percent of
    the window. TLE age can shift the whole pass. A pass
    truncated at the edge of the sampled window has an
    unobserved side, so it reports unavailable instead of
    splitting only the observed part. Missing, unreadable, out
    of order or gapped samples get the same treatment. Bad
    input never raises.
    """
    note=('rise and set crossings linearly interpolated and '
          'culmination fitted with a parabola between the 2 '
          'minute samples where the peak is unique and equally '
          'spaced, otherwise the sampled peak or tied peak '
          'midpoint, with no extra propagation; mirrored '
          'elevations use straight line interpolation, symmetry '
          'in time does not mean symmetric range, azimuth or '
          'brightness, nearly symmetric means asymmetry at or '
          'below 10 percent of the window as a rule of thumb, '
          'and TLE age can shift the whole pass')
    def unavailable(reason):
        return {'culmination_time':None,
                'culmination_elevation_deg':None,
                'culmination_refined':None,
                'culmination_peak_tie_count':None,
                'symmetry_rise_minutes':None,
                'symmetry_fall_minutes':None,
                'symmetry_total_minutes':None,
                'symmetry_fall_minus_rise_minutes':None,
                'symmetry_peak_fraction':None,
                'symmetry_asymmetry_pct':None,
                'symmetry_fall_to_rise_ratio':None,
                'symmetry_mirror_pair_count':None,
                'symmetry_mirror_mean_abs_difference_deg':None,
                'symmetry_mirror_max_abs_difference_deg':None,
                'symmetry_classification':None,
                'symmetry_threshold_deg':threshold_deg,
                'symmetry_sample_count':None,
                'symmetry_available':False,
                'symmetry_verdict':'unavailable, '+reason,
                'symmetry_note':note}
    def parse(sample):
        if not isinstance(sample,(tuple,list)) or len(sample)!=2:
            return None
        when,elevation_deg=sample
        if not isinstance(when,datetime):
            return None
        if isinstance(elevation_deg,bool) or not isinstance(
                elevation_deg,(int,float)) or not math.isfinite(
                elevation_deg):
            return None
        return (when,float(elevation_deg))
    if isinstance(threshold_deg,bool) or not isinstance(
            threshold_deg,(int,float)) or not math.isfinite(
            threshold_deg) or not 0<=threshold_deg<90:
        return unavailable('the elevation threshold could not be '
                           'read, so no culmination symmetry is '
                           'claimed')
    if not isinstance(samples,(tuple,list)) or not samples:
        return unavailable('the elevation samples for this pass '
                           'are missing, so no culmination '
                           'symmetry is claimed')
    parsed=[parse(sample) for sample in samples]
    if any(sample is None for sample in parsed):
        return unavailable('the elevation samples for this pass '
                           'could not be read, so no culmination '
                           'symmetry is claimed')
    if any(not threshold_deg<sample[1]<=90 for sample in parsed):
        return unavailable('an elevation sample for this pass is '
                           'outside the above threshold pass, so '
                           'no culmination symmetry is claimed')
    if pre_sample is None or end_sample is None:
        return unavailable('the pass is truncated at the edge of '
                           'the sampled window, so an unobserved '
                           'side could hold part of the rise or '
                           'fall and no culmination symmetry is '
                           'claimed')
    pre=parse(pre_sample); end=parse(end_sample)
    if pre is None or end is None:
        return unavailable('the bracketing elevation samples for '
                           'this pass could not be read, so no '
                           'culmination symmetry is claimed')
    if pre[1]>threshold_deg or end[1]>threshold_deg:
        return unavailable('the pass has no sampled bracket at or '
                           'below the threshold on both sides, so '
                           'it is truncated or unbracketed and no '
                           'culmination symmetry is claimed')
    sequence=[pre]+parsed+[end]
    for (t0,el0),(t1,el1) in zip(sequence,sequence[1:]):
        step_minutes=(t1-t0).total_seconds()/60
        if step_minutes<=0:
            return unavailable('the elevation samples for this '
                               'pass are out of order, so no '
                               'culmination symmetry is claimed')
        if step_minutes>3:
            return unavailable('a gap over 3 minutes between '
                               'samples means samples are missing, '
                               'so interpolating across it would '
                               'invent the pass shape')
    def crossing(before,after):
        (t0,el0),(t1,el1)=before,after
        fraction=(threshold_deg-el0)/(el1-el0)
        return t0+timedelta(
            seconds=fraction*(t1-t0).total_seconds())
    rise_time=crossing(pre,parsed[0])
    set_time=crossing(parsed[-1],end)
    peak_deg=max(sample[1] for sample in parsed)
    tied=[sample for sample in parsed if sample[1]==peak_deg]
    refined=False; culmination_el=peak_deg
    if len(tied)>1:
        culmination=tied[0][0]+(tied[-1][0]-tied[0][0])/2
    else:
        peak_index=parsed.index(tied[0])+1
        (t_prev,el_prev),(t_peak,el_peak),(t_next,el_next)=(
            sequence[peak_index-1],sequence[peak_index],
            sequence[peak_index+1])
        step_prev=(t_peak-t_prev).total_seconds()
        step_next=(t_next-t_peak).total_seconds()
        second=el_prev-2*el_peak+el_next
        culmination=t_peak
        if step_prev==step_next and second<0:
            offset=0.5*(el_prev-el_next)/second
            if -1<=offset<=1:
                culmination=t_peak+timedelta(
                    seconds=offset*step_prev)
                culmination_el=el_peak-0.25*(el_prev-el_next)*offset
                refined=True
    rise_minutes=(culmination-rise_time).total_seconds()/60
    fall_minutes=(set_time-culmination).total_seconds()/60
    if rise_minutes<=0 or fall_minutes<=0:
        return unavailable('the culmination does not fall between '
                           'the interpolated crossings, so no '
                           'culmination symmetry is claimed')
    total_minutes=rise_minutes+fall_minutes
    asymmetry_pct=100*abs(fall_minutes-rise_minutes)/total_minutes
    if asymmetry_pct<=10:
        classification='nearly symmetric in time'
    elif rise_minutes>fall_minutes:
        classification='longer rise than fall'
    else:
        classification='longer fall than rise'
    def elevation_at(when):
        for (t0,el0),(t1,el1) in zip(sequence,sequence[1:]):
            if t0<=when<=t1:
                fraction=((when-t0).total_seconds()
                          /(t1-t0).total_seconds())
                return el0+fraction*(el1-el0)
        return None
    mirror_differences=[]
    for when,el in parsed:
        if when>=culmination:
            continue
        mirror=culmination+(culmination-when)
        if mirror>set_time:
            continue
        mirror_el=elevation_at(mirror)
        if mirror_el is not None:
            mirror_differences.append(abs(el-mirror_el))
    verdict=('culmination at '+culmination.strftime('%H:%M')+', '+
             str(round(rise_minutes,2))+' minutes after the '
             'interpolated rise crossing and '+
             str(round(fall_minutes,2))+' minutes before the set '
             'crossing, peak at '+
             str(round(100*rise_minutes/total_minutes,1))+
             ' percent of the pass above '+str(threshold_deg)+
             ' degrees, asymmetry '+str(round(asymmetry_pct,1))+
             ' percent, '+classification)
    if mirror_differences:
        verdict+=('; mirrored elevation differs by '+
                  str(round(sum(mirror_differences)
                            /len(mirror_differences),1))+
                  ' degrees on average across '+
                  str(len(mirror_differences))+' sampled '+
                  ('pair' if len(mirror_differences)==1
                   else 'pairs'))
    else:
        verdict+=('; no sampled mirror pair fits inside the pass, '
                  'so no mirrored elevation difference is claimed')
    return {'culmination_time':culmination.isoformat(),
            'culmination_elevation_deg':round(culmination_el,2),
            'culmination_refined':refined,
            'culmination_peak_tie_count':len(tied),
            'symmetry_rise_minutes':round(rise_minutes,2),
            'symmetry_fall_minutes':round(fall_minutes,2),
            'symmetry_total_minutes':round(total_minutes,2),
            'symmetry_fall_minus_rise_minutes':round(
                fall_minutes-rise_minutes,2),
            'symmetry_peak_fraction':round(
                rise_minutes/total_minutes,3),
            'symmetry_asymmetry_pct':round(asymmetry_pct,1),
            'symmetry_fall_to_rise_ratio':round(
                fall_minutes/rise_minutes,2),
            'symmetry_mirror_pair_count':len(mirror_differences),
            'symmetry_mirror_mean_abs_difference_deg':(
                round(sum(mirror_differences)
                      /len(mirror_differences),2)
                if mirror_differences else None),
            'symmetry_mirror_max_abs_difference_deg':(
                round(max(mirror_differences),2)
                if mirror_differences else None),
            'symmetry_classification':classification,
            'symmetry_threshold_deg':threshold_deg,
            'symmetry_sample_count':len(parsed),
            'symmetry_available':True,
            'symmetry_verdict':verdict,
            'symmetry_note':note}

def pass_range_rate_profile(range_samples,complete=True):
    """Sampled range rate profile for one predicted pass.

    Closest approach says how near the satellite gets and the
    Doppler estimates give an instantaneous range rate at the
    rise, peak and set samples only. This fills in the shape
    between them from the slant range already recorded beside
    each in pass sample on the 2 minute grid, with no extra
    propagation. Samples are (time, elevation_deg,
    slant_range_km) triples above 10 degrees. Each interval
    rate is a finite difference, range change over elapsed
    seconds between consecutive samples, in km/s. Negative
    means the range is shrinking (approaching), positive
    means it is growing (receding), the same sign convention
    as doppler_estimate. This reports the fastest sampled
    approach (most negative interval) and fastest sampled
    recession (most positive interval) with their interval
    times, the mean absolute sampled rate, how many times the
    sign flips between nonzero intervals, whether approach
    flips to recession exactly once, the time bracket that
    flip falls in, and the total range change from the first
    to the last sample. Zero rate intervals are ignored for
    sign flips, so a flat minimum between tied closest
    samples still counts as one flip across the flat stretch.
    Hand check: ranges 1800, 1200, 900, 1100, 1700 km on the
    2 minute grid give interval rates -600/120, -300/120,
    +200/120 and +600/120, that is -5.0, -2.5, +1.67 and
    +5.0 km/s. The mean absolute rate is 14.17/4, about
    3.54 km/s, the sign flips once from approach to recession
    at the 900 km closest sample, and the total range change
    is 1700 minus 1800, -100 km.

    Honest limits: each rate is an average over its whole
    interval, not an instantaneous rate, so 2 minute finite
    differences smooth the true peak rate and the fastest
    sampled approach or recession can understate the true
    peak magnitude. These sampled rates do not replace the
    instantaneous doppler_estimate values at rise, peak and
    set, which use a 60 second central difference around one
    moment. The profile covers the first to the last sample
    above 10 degrees, not the exact rise and set crossings,
    and TLE age can shift the whole pass. A pass truncated at
    the edge of the sampled window has an unobserved part
    that could hold a faster interval or another sign flip,
    so it reports unavailable instead of claiming the
    observed part. Missing, unreadable, out of order or
    gapped samples, samples outside the above 10 degrees
    pass, and fewer than three samples (no two intervals to
    compare or flip between) get the same unavailable
    treatment. Bad input never raises.
    """
    note=('sampled finite difference range rates between '
          'consecutive slant range samples above 10 degrees, '
          'negative while approaching and positive while '
          'receding, first to last sample; each rate is an '
          'interval average, so 2 minute differences smooth '
          'the true peak rate and can understate its '
          'magnitude, these sampled rates do not replace the '
          'instantaneous doppler_estimate at rise, peak and '
          'set, and TLE age can shift the whole pass')
    def unavailable(reason):
        return {'range_rate_min_km_s':None,
                'range_rate_min_interval_start':None,
                'range_rate_min_interval_end':None,
                'range_rate_min_tie_count':None,
                'range_rate_max_km_s':None,
                'range_rate_max_interval_start':None,
                'range_rate_max_interval_end':None,
                'range_rate_max_tie_count':None,
                'range_rate_mean_abs_km_s':None,
                'range_rate_sign_change_count':None,
                'range_rate_single_approach_to_recession_flip':None,
                'range_rate_flip_start':None,
                'range_rate_flip_end':None,
                'range_rate_min_range_sample_time':None,
                'range_rate_total_range_change_km':None,
                'range_rate_first_sample_range_km':None,
                'range_rate_last_sample_range_km':None,
                'range_rate_duration_minutes':None,
                'range_rate_interval_count':None,
                'range_rate_sample_count':None,
                'range_rate_available':False,
                'range_rate_verdict':'unavailable, '+reason,
                'range_rate_note':note}
    if complete is not True:
        return unavailable('the pass is truncated at the edge of the '
                           'sampled window, so an unobserved part '
                           'could hold a faster interval or another '
                           'sign flip and no range rate profile is '
                           'claimed')
    if not isinstance(range_samples,(tuple,list)) or not range_samples:
        return unavailable('the slant range samples for this pass are '
                           'missing, so no range rate profile is '
                           'claimed')
    parsed=[]
    for sample in range_samples:
        if not isinstance(sample,(tuple,list)) or len(sample)!=3:
            return unavailable('the slant range samples for this pass '
                               'could not be read, so no range rate '
                               'profile is claimed')
        when,elevation_deg,range_km=sample
        if not isinstance(when,datetime):
            return unavailable('the slant range samples for this pass '
                               'could not be read, so no range rate '
                               'profile is claimed')
        if any(isinstance(v,bool) or not isinstance(v,(int,float))
               or not math.isfinite(v)
               for v in (elevation_deg,range_km)):
            return unavailable('the slant range samples for this pass '
                               'could not be read, so no range rate '
                               'profile is claimed')
        if not 10<float(elevation_deg)<=90 or float(range_km)<=0:
            return unavailable('a slant range sample for this pass is '
                               'outside the above 10 degrees pass or '
                               'has no positive range, so no range '
                               'rate profile is claimed')
        parsed.append((when,float(elevation_deg),float(range_km)))
    if len(parsed)<3:
        return unavailable('the pass has fewer than three samples '
                           'above 10 degrees, so there are not two '
                           'intervals to profile a range rate from')
    intervals=[]
    for first,second in zip(parsed,parsed[1:]):
        try:
            step_seconds=(second[0]-first[0]).total_seconds()
        except TypeError:
            return unavailable('the slant range samples for this '
                               'pass could not be read, so no range '
                               'rate profile is claimed')
        if step_seconds<=0:
            return unavailable('the slant range samples for this '
                               'pass are out of order, so no range '
                               'rate profile is claimed')
        if step_seconds>180:
            return unavailable('a gap over 3 minutes between samples '
                               'means samples are missing, so the '
                               'observed range rates are not claimed '
                               'as the pass profile')
        intervals.append((first,second,
                          (second[2]-first[2])/step_seconds))
    rates=[interval[2] for interval in intervals]
    min_rate=min(rates); max_rate=max(rates)
    min_interval=next(interval for interval in intervals
                      if interval[2]==min_rate)
    max_interval=next(interval for interval in intervals
                      if interval[2]==max_rate)
    min_ties=sum(1 for rate in rates if rate==min_rate)
    max_ties=sum(1 for rate in rates if rate==max_rate)
    mean_abs=sum(abs(rate) for rate in rates)/len(rates)
    nonzero=[(index,rate) for index,rate in enumerate(rates)
             if rate!=0]
    sign_changes=sum(
        1 for (_,before),(_,after) in zip(nonzero,nonzero[1:])
        if (before<0)!=(after<0))
    single_flip=(sign_changes==1 and nonzero
                 and nonzero[0][1]<0 and nonzero[-1][1]>0)
    flip_start=flip_end=None
    if single_flip:
        last_negative=max(index for index,rate in nonzero if rate<0)
        first_positive=min(index for index,rate in nonzero
                           if rate>0 and index>last_negative)
        flip_start=intervals[last_negative][1][0]
        flip_end=intervals[first_positive][0][0]
    min_range=min(sample[2] for sample in parsed)
    min_range_time=next(sample[0] for sample in parsed
                        if sample[2]==min_range)
    total_change=parsed[-1][2]-parsed[0][2]
    duration=(parsed[-1][0]-parsed[0][0]).total_seconds()/60
    def clock(when):
        return when.strftime('%H:%M')
    def signed(value):
        return ('+' if value>0 else '')+str(round(value,2))
    parts=[]
    if min_rate<0:
        parts.append('fastest sampled approach '+signed(min_rate)+
                     ' km/s between '+clock(min_interval[0][0])+
                     ' and '+clock(min_interval[1][0])+
                     ' sample times')
    else:
        parts.append('no sampled approach interval, the most '
                     'negative sampled rate is '+signed(min_rate)+
                     ' km/s between '+clock(min_interval[0][0])+
                     ' and '+clock(min_interval[1][0])+
                     ' sample times')
    if max_rate>0:
        parts.append('fastest sampled recession '+signed(max_rate)+
                     ' km/s between '+clock(max_interval[0][0])+
                     ' and '+clock(max_interval[1][0])+
                     ' sample times')
    else:
        parts.append('no sampled recession interval, the most '
                     'positive sampled rate is '+signed(max_rate)+
                     ' km/s between '+clock(max_interval[0][0])+
                     ' and '+clock(max_interval[1][0])+
                     ' sample times')
    parts.append('mean absolute sampled rate '+
                 str(round(mean_abs,2))+' km/s over '+
                 str(len(intervals))+' intervals')
    if single_flip:
        if flip_start==flip_end:
            parts.append('approach flips to recession once, at the '+
                         clock(flip_start)+' closest sample')
        else:
            parts.append('approach flips to recession once, across '
                         'the flat stretch from '+clock(flip_start)+
                         ' to '+clock(flip_end)+' around the closest '
                         'samples')
    elif sign_changes==0:
        parts.append('the sampled rate never changes sign')
    else:
        parts.append('the sampled rate changes sign '+
                     str(sign_changes)+' times, so there is no '
                     'single approach to recession flip')
    parts.append('total range change '+signed(total_change)+
                 ' km from the first to the last sample above 10 '
                 'degrees')
    verdict='sampled range rate profile: '+', '.join(parts)
    if min_ties>1 or max_ties>1:
        verdict+=(' (earliest interval shown where sampled rates '
                  'tie)')
    return {'range_rate_min_km_s':round(min_rate,2),
            'range_rate_min_interval_start':
                min_interval[0][0].isoformat(),
            'range_rate_min_interval_end':
                min_interval[1][0].isoformat(),
            'range_rate_min_tie_count':min_ties,
            'range_rate_max_km_s':round(max_rate,2),
            'range_rate_max_interval_start':
                max_interval[0][0].isoformat(),
            'range_rate_max_interval_end':
                max_interval[1][0].isoformat(),
            'range_rate_max_tie_count':max_ties,
            'range_rate_mean_abs_km_s':round(mean_abs,2),
            'range_rate_sign_change_count':sign_changes,
            'range_rate_single_approach_to_recession_flip':
                bool(single_flip),
            'range_rate_flip_start':(flip_start.isoformat()
                                     if flip_start else None),
            'range_rate_flip_end':(flip_end.isoformat()
                                   if flip_end else None),
            'range_rate_min_range_sample_time':
                min_range_time.isoformat(),
            'range_rate_total_range_change_km':round(total_change,1),
            'range_rate_first_sample_range_km':round(parsed[0][2],1),
            'range_rate_last_sample_range_km':round(parsed[-1][2],1),
            'range_rate_duration_minutes':round(duration,2),
            'range_rate_interval_count':len(intervals),
            'range_rate_sample_count':len(parsed),
            'range_rate_available':True,
            'range_rate_verdict':verdict,
            'range_rate_note':note}

def pass_crossing_timing_sensitivity(pre_sample,samples,end_sample,
                                     threshold_deg=10):
    """Timing sensitivity of the interpolated rise and set crossings.

    Refined timing interpolates the 10 degree rise and set
    crossings between the 2 minute samples, but it never said how
    much trust each interpolated time deserves. That depends on
    how steeply elevation is changing inside the crossing bracket:
    a steep crossing pins the time down, while a shallow grazing
    crossing slides a long way for a small elevation error. This
    reads the same bracket pairs refine_pass_timing uses, the last
    sample at or below the threshold with the first above it and
    the mirror pair at set, with no extra propagation. Each
    bracket slope is elevation change over elapsed minutes, and
    the sensitivity is its reciprocal in seconds per degree: how
    far the interpolated crossing time moves for each 1 degree of
    elevation error, plus the same figure per 0.1 degree. It also
    reports each bracket width, where inside the bracket the
    crossing falls as a fraction, which crossing is more
    sensitive, and the ratio between the two sensitivities.
    Hand check: brackets from 4 to 16 degrees and back over
    2 minutes give slopes of plus 6 and minus 6 degrees per
    minute, so each crossing moves 60 over 6 equals 10.0 seconds
    per degree of elevation error, 1.0 seconds per 0.1 degree,
    with both crossings halfway through their brackets and
    neither more sensitive than the other. A shallow rise from
    7 to 13 degrees over 2 minutes has slope plus 3 and moves
    20.0 seconds per degree, four times the 5.0 seconds per
    degree of a steep set from 16 to minus 8 degrees.

    Honest limits: this is a sensitivity per degree, not an error
    estimate, because the actual elevation error is not known
    here, so no total timing error is claimed. Each slope is the
    average over its bracket, not the instantaneous rate at the
    crossing, and the reciprocal assumes the same straight line
    interpolation as the refined times, while real elevation
    curves between samples. A shallow slope can also mean the
    satellite only grazes the threshold, where a small change
    could erase the pass above 10 degrees entirely, which no
    seconds per degree figure captures. TLE age can shift the
    whole pass, both crossings together, by more than this
    local sensitivity suggests. A pass truncated at the edge of
    the sampled window has no bracket on that side, so it
    reports unavailable instead of rating only one crossing, and
    missing, unreadable, out of order or gapped samples get the
    same treatment. Bad input never raises.
    """
    note=('crossing timing sensitivity from the rise and set '
          'bracket slopes on the 2 minute grid, with no extra '
          'propagation; seconds per degree is a sensitivity, '
          'not an error estimate, because the actual elevation '
          'error is not known here, each slope is a bracket '
          'average under the same straight line interpolation '
          'as the refined times, and TLE age can shift the '
          'whole pass')
    def unavailable(reason):
        return {'crossing_timing_threshold_deg':None,
                'crossing_timing_rise_slope_deg_per_min':None,
                'crossing_timing_set_slope_deg_per_min':None,
                'crossing_timing_rise_seconds_per_degree':None,
                'crossing_timing_set_seconds_per_degree':None,
                'crossing_timing_rise_seconds_per_tenth_degree':None,
                'crossing_timing_set_seconds_per_tenth_degree':None,
                'crossing_timing_rise_bracket_minutes':None,
                'crossing_timing_set_bracket_minutes':None,
                'crossing_timing_rise_crossing_fraction':None,
                'crossing_timing_set_crossing_fraction':None,
                'crossing_timing_more_sensitive_crossing':None,
                'crossing_timing_sensitivity_ratio':None,
                'crossing_timing_worst_seconds_per_degree':None,
                'crossing_timing_best_seconds_per_degree':None,
                'crossing_timing_available':False,
                'crossing_timing_verdict':'unavailable, '+reason,
                'crossing_timing_note':note}
    if (isinstance(threshold_deg,bool)
            or not isinstance(threshold_deg,(int,float))
            or not math.isfinite(threshold_deg)
            or not 0<=float(threshold_deg)<90):
        return unavailable('the crossing threshold could not be '
                           'read, so no crossing timing '
                           'sensitivity is claimed')
    threshold=float(threshold_deg)
    def parse(sample):
        if not isinstance(sample,(tuple,list)) or len(sample)!=2:
            return None
        when,elevation_deg=sample
        if not isinstance(when,datetime):
            return None
        if (isinstance(elevation_deg,bool)
                or not isinstance(elevation_deg,(int,float))
                or not math.isfinite(elevation_deg)):
            return None
        return (when,float(elevation_deg))
    if not isinstance(samples,(tuple,list)) or not samples:
        return unavailable('the elevation samples for this pass '
                           'are missing, so no crossing timing '
                           'sensitivity is claimed')
    parsed=[parse(sample) for sample in samples]
    if any(sample is None for sample in parsed):
        return unavailable('the elevation samples for this pass '
                           'could not be read, so no crossing '
                           'timing sensitivity is claimed')
    if pre_sample is None or end_sample is None:
        return unavailable('the pass is truncated at the edge of '
                           'the sampled window, so one crossing '
                           'has no bracket and no crossing timing '
                           'sensitivity is claimed for only the '
                           'other crossing')
    pre=parse(pre_sample); end=parse(end_sample)
    if pre is None or end is None:
        return unavailable('the bracketing elevation samples for '
                           'this pass could not be read, so no '
                           'crossing timing sensitivity is claimed')
    if pre[1]>threshold or end[1]>threshold:
        return unavailable('the pass has no sampled bracket at or '
                           'below the threshold on both sides, so '
                           'it is truncated or unbracketed and no '
                           'crossing timing sensitivity is claimed')
    if any(not threshold<el<=90 for when,el in parsed):
        return unavailable('an elevation sample for this pass is '
                           'outside the above threshold pass, so '
                           'no crossing timing sensitivity is '
                           'claimed')
    sequence=[pre]+parsed+[end]
    for (t0,el0),(t1,el1) in zip(sequence,sequence[1:]):
        try:
            step_minutes=(t1-t0).total_seconds()/60
        except TypeError:
            return unavailable('the elevation samples for this '
                               'pass could not be read, so no '
                               'crossing timing sensitivity is '
                               'claimed')
        if step_minutes<=0:
            return unavailable('the elevation samples for this '
                               'pass are out of order, so no '
                               'crossing timing sensitivity is '
                               'claimed')
        if step_minutes>3:
            return unavailable('a gap over 3 minutes between '
                               'samples means samples are missing, '
                               'so the crossing brackets are not '
                               'rated as the pass brackets')
    def bracket(before,after):
        minutes=(after[0]-before[0]).total_seconds()/60
        slope=(after[1]-before[1])/minutes
        fraction=(threshold-before[1])/(after[1]-before[1])
        return minutes,slope,60/abs(slope),fraction
    (rise_minutes,rise_slope,rise_seconds,
     rise_fraction)=bracket(pre,parsed[0])
    (set_minutes,set_slope,set_seconds,
     set_fraction)=bracket(parsed[-1],end)
    if rise_seconds>set_seconds:
        more_sensitive='rise'
    elif set_seconds>rise_seconds:
        more_sensitive='set'
    else:
        more_sensitive='equal'
    ratio=max(rise_seconds,set_seconds)/min(rise_seconds,
                                             set_seconds)
    verdict=('crossing timing sensitivity at '+
             str(round(threshold,1))+' degrees: rise bracket '+
             'slope '+str(round(rise_slope,2))+' degrees per '+
             'minute over '+str(round(rise_minutes,2))+
             ' minutes, so each 1 degree of elevation error '+
             'moves the interpolated rise time by about '+
             str(round(rise_seconds,2))+' seconds ('+
             str(round(rise_seconds/10,2))+' seconds per 0.1 '+
             'degree); set bracket slope '+
             str(round(set_slope,2))+' degrees per minute over '+
             str(round(set_minutes,2))+' minutes, about '+
             str(round(set_seconds,2))+' seconds per degree ('+
             str(round(set_seconds/10,2))+' seconds per 0.1 '+
             'degree)')
    if more_sensitive=='equal':
        verdict+=('; the two crossings are equally sensitive, '+
                  'so neither interpolated time is more fragile '+
                  'than the other')
    else:
        other='set' if more_sensitive=='rise' else 'rise'
        verdict+=('; the '+more_sensitive+' crossing is more '+
                  'sensitive, '+str(round(ratio,2))+' times the '+
                  other+' crossing, so its interpolated time '+
                  'is the more fragile of the two')
    return {'crossing_timing_threshold_deg':round(threshold,1),
            'crossing_timing_rise_slope_deg_per_min':round(
                rise_slope,2),
            'crossing_timing_set_slope_deg_per_min':round(
                set_slope,2),
            'crossing_timing_rise_seconds_per_degree':round(
                rise_seconds,2),
            'crossing_timing_set_seconds_per_degree':round(
                set_seconds,2),
            'crossing_timing_rise_seconds_per_tenth_degree':round(
                rise_seconds/10,2),
            'crossing_timing_set_seconds_per_tenth_degree':round(
                set_seconds/10,2),
            'crossing_timing_rise_bracket_minutes':round(
                rise_minutes,2),
            'crossing_timing_set_bracket_minutes':round(
                set_minutes,2),
            'crossing_timing_rise_crossing_fraction':round(
                rise_fraction,3),
            'crossing_timing_set_crossing_fraction':round(
                set_fraction,3),
            'crossing_timing_more_sensitive_crossing':
                more_sensitive,
            'crossing_timing_sensitivity_ratio':round(ratio,2),
            'crossing_timing_worst_seconds_per_degree':round(
                max(rise_seconds,set_seconds),2),
            'crossing_timing_best_seconds_per_degree':round(
                min(rise_seconds,set_seconds),2),
            'crossing_timing_available':True,
            'crossing_timing_verdict':verdict,
            'crossing_timing_note':note}

def pass_elevation_profile_shape(pre_sample,samples,end_sample,
                                 threshold_deg=10):
    """Shape of the elevation profile relative to its sampled peak.

    Peak elevation and duration say how high and how long a pass
    is, but not whether it is a brief spike through the peak or a
    broad topped pass that stays near culmination. This reads the
    same bracketed 2 minute elevation series as the refined times,
    with no extra propagation. It takes the highest sampled
    elevation as the peak, forms levels at 50, 75 and 90 percent
    of that peak, and finds the minutes and fraction of the
    interpolated pass duration spent at or above each level by
    straight line interpolation on every segment. The 90 percent
    fraction doubles as a culmination flatness figure, and a
    descriptive label follows from it alone: broad topped at
    0.35 or more, rounded from 0.15, otherwise pointed. Hand
    check: samples 20, 40, 60, 40, 20 degrees at 2 minute steps
    between brackets at 0 degrees give a 10 minute pass above
    10 degrees, 6 minutes above 30 degrees (50 percent of the
    60 degree peak, fraction 0.60), 3 minutes above 45 degrees
    (fraction 0.30) and 1.2 minutes above 54 degrees (fraction
    0.12), so the label is pointed. A plateau at 40 degrees
    instead gives fractions 0.80, 0.60 and 0.48, broad topped.

    Honest limits: the peak is the highest sample, not the
    refined culmination, so a true peak between samples would
    raise every level and could lower each fraction. Straight
    lines between samples stand in for a curved elevation
    profile. On a low pass the 50 percent level can fall below
    the 10 degree pass threshold; that level is then clipped to
    the pass itself, so its fraction is 1.0 by construction and
    says nothing about shape, which the verdict states when it
    happens. Fractions describe shape only, not visibility or
    pass quality, and the label cutoffs are descriptive
    shorthand, not a rating. A pass truncated at the edge of the
    sampled window has an unobserved side that could hold the
    real peak, so it reports unavailable, and missing,
    unreadable, out of order or gapped samples get the same
    treatment. Bad input never raises.
    """
    note=('elevation profile shape from the bracketed 2 minute '
          'samples with no extra propagation; levels are '
          'percentages of the highest sampled elevation, not '
          'the refined peak, straight line interpolation '
          'stands in for the curved profile between samples, '
          'a level below the pass threshold is clipped to '
          'the pass itself, and fractions describe shape '
          'only, not visibility or pass quality')
    def unavailable(reason):
        return {'profile_shape_threshold_deg':None,
                'profile_shape_peak_elevation_deg':None,
                'profile_shape_peak_sample_time':None,
                'profile_shape_pass_duration_minutes':None,
                'profile_shape_level_50pct_deg':None,
                'profile_shape_level_75pct_deg':None,
                'profile_shape_level_90pct_deg':None,
                'profile_shape_minutes_above_50pct_peak':None,
                'profile_shape_minutes_above_75pct_peak':None,
                'profile_shape_minutes_above_90pct_peak':None,
                'profile_shape_fraction_above_50pct_peak':None,
                'profile_shape_fraction_above_75pct_peak':None,
                'profile_shape_fraction_above_90pct_peak':None,
                'profile_shape_culmination_flatness':None,
                'profile_shape_label':None,
                'profile_shape_level_50pct_clipped':None,
                'profile_shape_sample_count':None,
                'profile_shape_available':False,
                'profile_shape_verdict':'unavailable, '+reason,
                'profile_shape_note':note}
    if (isinstance(threshold_deg,bool)
            or not isinstance(threshold_deg,(int,float))
            or not math.isfinite(threshold_deg)
            or not 0<=float(threshold_deg)<90):
        return unavailable('the pass threshold could not be '
                           'read, so no elevation profile '
                           'shape is claimed')
    threshold=float(threshold_deg)
    def parse(sample):
        if not isinstance(sample,(tuple,list)) or len(sample)!=2:
            return None
        when,elevation_deg=sample
        if not isinstance(when,datetime):
            return None
        if (isinstance(elevation_deg,bool)
                or not isinstance(elevation_deg,(int,float))
                or not math.isfinite(elevation_deg)):
            return None
        return (when,float(elevation_deg))
    if not isinstance(samples,(tuple,list)) or not samples:
        return unavailable('the elevation samples for this pass '
                           'are missing, so no elevation '
                           'profile shape is claimed')
    parsed=[parse(sample) for sample in samples]
    if any(sample is None for sample in parsed):
        return unavailable('the elevation samples for this pass '
                           'could not be read, so no elevation '
                           'profile shape is claimed')
    if pre_sample is None or end_sample is None:
        return unavailable('the pass is truncated at the edge of '
                           'the sampled window, so an '
                           'unobserved side could hold the '
                           'real peak and no elevation profile '
                           'shape is claimed')
    pre=parse(pre_sample); end=parse(end_sample)
    if pre is None or end is None:
        return unavailable('the bracketing elevation samples '
                           'for this pass could not be read, '
                           'so no elevation profile shape is '
                           'claimed')
    if pre[1]>threshold or end[1]>threshold:
        return unavailable('the pass has no sampled bracket at '
                           'or below the threshold on both '
                           'sides, so it is truncated or '
                           'unbracketed and no elevation '
                           'profile shape is claimed')
    if any(not threshold<el<=90 for when,el in parsed):
        return unavailable('an elevation sample for this pass '
                           'is outside the above threshold '
                           'pass, so no elevation profile '
                           'shape is claimed')
    sequence=[pre]+parsed+[end]
    segments=[]
    for (t0,el0),(t1,el1) in zip(sequence,sequence[1:]):
        try:
            step_minutes=(t1-t0).total_seconds()/60
        except TypeError:
            return unavailable('the elevation samples for this '
                               'pass could not be read, so no '
                               'elevation profile shape is '
                               'claimed')
        if step_minutes<=0:
            return unavailable('the elevation samples for this '
                               'pass are out of order, so no '
                               'elevation profile shape is '
                               'claimed')
        if step_minutes>3:
            return unavailable('a gap over 3 minutes between '
                               'samples means samples are '
                               'missing, so the profile shape '
                               'is not rated from a partial '
                               'series')
        segments.append((step_minutes,el0,el1))
    def minutes_above(level):
        total=0.0
        for step,el0,el1 in segments:
            if el0>=level and el1>=level:
                total+=step
            elif el0<level and el1<level:
                continue
            else:
                fraction=(level-el0)/(el1-el0)
                total+=step*((1-fraction) if el1>el0
                             else fraction)
        return total
    peak_time,peak=max(parsed,key=lambda sample:sample[1])
    duration=minutes_above(threshold)
    levels={50:0.5*peak,75:0.75*peak,90:0.9*peak}
    # Time above a level inside the pass equals time above the
    # higher of that level and the pass threshold on the whole
    # bracketed series, which clips a below threshold level to
    # the pass itself instead of counting time outside it.
    minutes={pct:minutes_above(max(level,threshold))
             for pct,level in levels.items()}
    fractions={pct:minutes[pct]/duration for pct in levels}
    flatness=fractions[90]
    if flatness>=0.35:
        label='broad topped'
    elif flatness>=0.15:
        label='rounded'
    else:
        label='pointed'
    clipped=levels[50]<threshold
    verdict=('elevation profile shape: sampled peak '+
             str(round(peak,1))+' degrees over a '+
             str(round(duration,2))+' minute pass above '+
             str(round(threshold,1))+' degrees; '+
             str(round(minutes[50],2))+' minutes ('+
             str(round(100*fractions[50],1))+' percent) at or '
             'above 50 percent of peak ('+
             str(round(levels[50],1))+' degrees), '+
             str(round(minutes[75],2))+' minutes ('+
             str(round(100*fractions[75],1))+' percent) at or '
             'above 75 percent ('+str(round(levels[75],1))+
             ' degrees), and '+str(round(minutes[90],2))+
             ' minutes ('+str(round(100*fractions[90],1))+
             ' percent) at or above 90 percent ('+
             str(round(levels[90],1))+' degrees), so '
             'culmination flatness is '+
             str(round(flatness,3))+' and the profile is '+
             label)
    if clipped:
        verdict+=('; the 50 percent level sits below the pass '
                  'threshold, so it is clipped to the pass '
                  'itself and its 100 percent fraction says '
                  'nothing about shape')
    return {'profile_shape_threshold_deg':round(threshold,1),
            'profile_shape_peak_elevation_deg':round(peak,1),
            'profile_shape_peak_sample_time':
                peak_time.isoformat(),
            'profile_shape_pass_duration_minutes':round(
                duration,2),
            'profile_shape_level_50pct_deg':round(levels[50],1),
            'profile_shape_level_75pct_deg':round(levels[75],1),
            'profile_shape_level_90pct_deg':round(levels[90],1),
            'profile_shape_minutes_above_50pct_peak':round(
                minutes[50],2),
            'profile_shape_minutes_above_75pct_peak':round(
                minutes[75],2),
            'profile_shape_minutes_above_90pct_peak':round(
                minutes[90],2),
            'profile_shape_fraction_above_50pct_peak':round(
                fractions[50],3),
            'profile_shape_fraction_above_75pct_peak':round(
                fractions[75],3),
            'profile_shape_fraction_above_90pct_peak':round(
                fractions[90],3),
            'profile_shape_culmination_flatness':round(
                flatness,3),
            'profile_shape_label':label,
            'profile_shape_level_50pct_clipped':bool(clipped),
            'profile_shape_sample_count':len(parsed),
            'profile_shape_available':True,
            'profile_shape_verdict':verdict,
            'profile_shape_note':note}

def pass_free_space_path_loss(samples,
                              downlink_mhz=DEFAULT_DOWNLINK_MHZ,
                              complete=True):
    """Free space path loss across one predicted pass, in dB.

    Doppler said how far the received frequency shifts and
    closest approach said how near the satellite gets, but
    neither said how much weaker the signal is at the ends of
    the pass than near culmination, which is what decides
    whether a radio pass is copyable at rise or only near the
    top. This reads the slant range already recorded beside
    each in pass sample on the 2 minute grid, with no extra
    propagation, and applies the free space formula at the
    chosen downlink frequency: loss in dB is 20 log10 of
    4 pi times range over wavelength, with wavelength from
    the speed of light over frequency. It reports the loss
    at the first and last samples above 10 degrees, the
    sampled minimum and maximum loss with their ranges and
    times, the swing between them, how far the rise and set
    samples sit above the minimum, and the weakest to
    strongest received power ratio, which is 10 to the
    swing over 10 and also the squared range ratio. Hand
    check at the default 145.8 MHz, wavelength about
    2.06 m: ranges 1680, 840, 420, 840, 1680 km give losses
    about 140.23, 134.21, 128.19, 134.21, 140.23 dB, so
    each doubling of range adds 6.02 dB, the swing is
    12.04 dB and the ends receive one sixteenth the power
    of the closest sample. Doubling the frequency at the
    same range also adds 6.02 dB, which is why higher bands
    need better antennas for the same link.

    Honest limits: free space loss is one term of a link
    budget, not a received signal strength. Transmit power,
    antenna gains and pointing, polarization mismatch,
    cable loss, atmospheric absorption and local noise are
    all left out, so the absolute dB figure compares points
    in the pass and frequencies, it does not promise a
    copyable signal. The sampled minimum loss is an upper
    bound on the true minimum and the sampled maximum a
    lower bound on the true maximum, so the sampled swing
    understates the true swing between samples, and the
    figures cover the first to last samples above
    10 degrees, not the exact rise and set crossings where
    range is larger still. A single sample pass reports
    that one loss with a sampled swing of zero, which says
    nothing about the true swing. A pass truncated at the
    edge of the sampled window has an unobserved part that
    could hold a weaker or stronger point, so it reports
    unavailable, and missing, unreadable, out of order or
    gapped samples and an unreadable frequency get the
    same treatment. Bad input never raises.
    """
    note=('free space path loss only, one term of a link '
          'budget, not a received signal strength: transmit '
          'power, antenna gain and pointing, polarization, '
          'cable loss, atmospheric absorption and local '
          'noise are left out, the sampled swing understates '
          'the true swing between samples, and the figures '
          'cover the first to last samples above 10 degrees, '
          'not the exact rise and set crossings')
    def unavailable(reason):
        return {'path_loss_downlink_mhz':None,
                'path_loss_wavelength_m':None,
                'path_loss_rise_sample_db':None,
                'path_loss_set_sample_db':None,
                'path_loss_minimum_db':None,
                'path_loss_minimum_time':None,
                'path_loss_minimum_range_km':None,
                'path_loss_maximum_db':None,
                'path_loss_maximum_time':None,
                'path_loss_maximum_range_km':None,
                'path_loss_swing_db':None,
                'path_loss_rise_excess_db':None,
                'path_loss_set_excess_db':None,
                'path_loss_weakest_to_strongest_power_ratio':None,
                'path_loss_minimum_tie_count':None,
                'path_loss_maximum_tie_count':None,
                'path_loss_sample_count':None,
                'path_loss_available':False,
                'path_loss_verdict':'unavailable, '+reason,
                'path_loss_note':note}
    if (isinstance(downlink_mhz,bool)
            or not isinstance(downlink_mhz,(int,float))
            or not math.isfinite(downlink_mhz)
            or not 1<=float(downlink_mhz)<=10000):
        return unavailable('the downlink frequency could not '
                           'be read, so no path loss is '
                           'claimed')
    frequency_mhz=float(downlink_mhz)
    if complete is not True:
        return unavailable('the pass is truncated at the edge '
                           'of the sampled window, so an '
                           'unobserved part could hold a '
                           'weaker or stronger point and no '
                           'path loss swing is claimed')
    if not isinstance(samples,(tuple,list)) or not samples:
        return unavailable('the slant range samples for this '
                           'pass are missing, so no path loss '
                           'is claimed')
    parsed=[]
    for sample in samples:
        if not isinstance(sample,(tuple,list)) or len(sample)!=3:
            return unavailable('the slant range samples for '
                               'this pass could not be read, '
                               'so no path loss is claimed')
        when,elevation_deg,range_km=sample
        if not isinstance(when,datetime):
            return unavailable('the slant range samples for '
                               'this pass could not be read, '
                               'so no path loss is claimed')
        if any(isinstance(v,bool)
               or not isinstance(v,(int,float))
               or not math.isfinite(v)
               for v in (elevation_deg,range_km)):
            return unavailable('the slant range samples for '
                               'this pass could not be read, '
                               'so no path loss is claimed')
        if not 10<float(elevation_deg)<=90 or float(range_km)<=0:
            return unavailable('a slant range sample for this '
                               'pass is outside the above '
                               '10 degrees pass or has no '
                               'positive range, so no path '
                               'loss is claimed')
        parsed.append((when,float(elevation_deg),
                       float(range_km)))
    for (t0,_,_),(t1,_,_) in zip(parsed,parsed[1:]):
        try:
            step_minutes=(t1-t0).total_seconds()/60
        except TypeError:
            return unavailable('the slant range samples for '
                               'this pass could not be read, '
                               'so no path loss is claimed')
        if step_minutes<=0:
            return unavailable('the slant range samples for '
                               'this pass are out of order, '
                               'so no path loss is claimed')
        if step_minutes>3:
            return unavailable('a gap over 3 minutes between '
                               'samples means samples are '
                               'missing, so the observed '
                               'losses are not claimed as '
                               'the pass extremes')
    wavelength_m=(SPEED_OF_LIGHT_KM_S*1000
                  /(frequency_mhz*1e6))
    def loss_db(range_km):
        return 20*math.log10(4*math.pi*range_km*1000
                             /wavelength_m)
    losses=[loss_db(range_km) for _,_,range_km in parsed]
    minimum=min(losses); maximum=max(losses)
    minimum_index=losses.index(minimum)
    maximum_index=losses.index(maximum)
    swing=maximum-minimum
    ratio=10**(swing/10)
    verdict=('free space path loss at '+
             str(round(frequency_mhz,3))+' MHz: sampled '
             'minimum '+str(round(minimum,2))+' dB at '+
             str(round(parsed[minimum_index][2],1))+' km, '
             'sampled maximum '+str(round(maximum,2))+
             ' dB at '+str(round(parsed[maximum_index][2],1))+
             ' km, swing '+str(round(swing,2))+' dB, so the '
             'weakest sampled point receives about 1/'+
             str(round(ratio,2))+' the power of the '
             'strongest; rise sample '+
             str(round(losses[0],2))+' dB ('+
             str(round(losses[0]-minimum,2))+' dB above the '
             'minimum), set sample '+
             str(round(losses[-1],2))+' dB ('+
             str(round(losses[-1]-minimum,2))+' dB above '
             'the minimum)')
    if len(parsed)==1:
        verdict+=('; a single sample pass, so the sampled '
                  'swing of zero says nothing about the '
                  'true swing')
    return {'path_loss_downlink_mhz':round(frequency_mhz,3),
            'path_loss_wavelength_m':round(wavelength_m,3),
            'path_loss_rise_sample_db':round(losses[0],2),
            'path_loss_set_sample_db':round(losses[-1],2),
            'path_loss_minimum_db':round(minimum,2),
            'path_loss_minimum_time':
                parsed[minimum_index][0].isoformat(),
            'path_loss_minimum_range_km':round(
                parsed[minimum_index][2],1),
            'path_loss_maximum_db':round(maximum,2),
            'path_loss_maximum_time':
                parsed[maximum_index][0].isoformat(),
            'path_loss_maximum_range_km':round(
                parsed[maximum_index][2],1),
            'path_loss_swing_db':round(swing,2),
            'path_loss_rise_excess_db':round(
                losses[0]-minimum,2),
            'path_loss_set_excess_db':round(
                losses[-1]-minimum,2),
            'path_loss_weakest_to_strongest_power_ratio':
                round(ratio,2),
            'path_loss_minimum_tie_count':sum(
                1 for loss in losses if loss==minimum),
            'path_loss_maximum_tie_count':sum(
                1 for loss in losses if loss==maximum),
            'path_loss_sample_count':len(parsed),
            'path_loss_available':True,
            'path_loss_verdict':verdict,
            'path_loss_note':note}

def pass_air_mass(samples,complete=True):
    """Relative air mass across one predicted pass.

    Peak elevation and free space path loss said how high
    the pass gets and how distance weakens a signal, but
    neither said how much atmosphere the line of sight
    crosses. Low in the sky that path is several times the
    straight up path, which is part of why a satellite
    looks dimmer and hazier near rise and set even before
    range is counted. This reads the elevation already
    recorded for each in pass sample on the 2 minute grid,
    with no extra propagation, and applies the Kasten and
    Young (1989) relative optical air mass fit: with
    zenith angle z in degrees, air mass is 1 over
    (cos z plus 0.50572 times (96.07995 minus z) to the
    minus 1.6364). The correction term keeps the curved
    atmosphere finite near the horizon where the flat slab
    secant would run away. It reports air mass at the
    first and last samples above 10 degrees, the sampled
    minimum and maximum with their elevations and times,
    their ratio, and the time weighted mean over the
    first to last sampled span by trapezoids. Hand check:
    elevations 16, 40, 50, 44 and 16 degrees give air
    masses about 3.586, 1.553, 1.304, 1.438 and 3.586, a
    maximum to minimum ratio of about 2.750 and a mean of
    about 1.970, so the ends look through about 2.75
    times as much air as culmination. At the 10 degree
    threshold itself the fit gives about 5.586, below the
    flat slab secant of about 5.759, and overhead it gives
    about 1.000, as it should.

    Honest limits: relative air mass is a path ratio, not
    an extinction in magnitudes or decibels. Turning it
    into dimming needs an extinction coefficient for the
    night and the wavelength, and haze, clouds, observer
    altitude and pressure and refraction are all left
    out, so it compares points in the pass and does not
    promise how bright the satellite will look. The
    sampled minimum is an upper bound on the true minimum
    and the sampled maximum a lower bound on the true
    maximum, so the sampled ratio understates the ratio
    across the full above 10 degrees window, and the mean
    covers the first to last samples, not the exact rise
    and set crossings where air mass is higher still. A
    single sample pass reports its one air mass with a
    sampled ratio of one, which says nothing about the
    true ratio. A pass truncated at the edge of the
    sampled window has an unobserved part that could hold
    a lower or higher point, so it reports unavailable,
    and missing, unreadable, out of order or gapped
    samples get the same treatment. Bad input never
    raises.
    """
    note=('relative air mass only, a path ratio and not an '
          'extinction in magnitudes or decibels: no '
          'extinction coefficient, haze, clouds, observer '
          'altitude or pressure or refraction is included, '
          'the sampled ratio understates the ratio across '
          'the full above 10 degrees window, and the mean '
          'covers the first to last samples, not the exact '
          'rise and set crossings')
    def unavailable(reason):
        return {'air_mass_rise_sample':None,
                'air_mass_set_sample':None,
                'air_mass_minimum':None,
                'air_mass_minimum_time':None,
                'air_mass_minimum_elevation_deg':None,
                'air_mass_maximum':None,
                'air_mass_maximum_time':None,
                'air_mass_maximum_elevation_deg':None,
                'air_mass_maximum_to_minimum_ratio':None,
                'air_mass_time_weighted_mean':None,
                'air_mass_minimum_tie_count':None,
                'air_mass_maximum_tie_count':None,
                'air_mass_sample_count':None,
                'air_mass_available':False,
                'air_mass_verdict':'unavailable, '+reason,
                'air_mass_note':note}
    if complete is not True:
        return unavailable('the pass is truncated at the edge '
                           'of the sampled window, so an '
                           'unobserved part could hold a '
                           'lower or higher point and no '
                           'air mass ratio is claimed')
    if not isinstance(samples,(tuple,list)) or not samples:
        return unavailable('the elevation samples for this '
                           'pass are missing, so no air '
                           'mass is claimed')
    parsed=[]
    for sample in samples:
        if not isinstance(sample,(tuple,list)) or len(sample)!=2:
            return unavailable('the elevation samples for '
                               'this pass could not be read, '
                               'so no air mass is claimed')
        when,elevation_deg=sample
        if not isinstance(when,datetime):
            return unavailable('the elevation samples for '
                               'this pass could not be read, '
                               'so no air mass is claimed')
        if (isinstance(elevation_deg,bool)
                or not isinstance(elevation_deg,(int,float))
                or not math.isfinite(elevation_deg)):
            return unavailable('the elevation samples for '
                               'this pass could not be read, '
                               'so no air mass is claimed')
        if not 10<float(elevation_deg)<=90:
            return unavailable('an elevation sample for this '
                               'pass is outside the above '
                               '10 degrees pass, so no air '
                               'mass is claimed')
        parsed.append((when,float(elevation_deg)))
    steps=[]
    for (t0,_),(t1,_) in zip(parsed,parsed[1:]):
        try:
            step_minutes=(t1-t0).total_seconds()/60
        except TypeError:
            return unavailable('the elevation samples for '
                               'this pass could not be read, '
                               'so no air mass is claimed')
        if step_minutes<=0:
            return unavailable('the elevation samples for '
                               'this pass are out of order, '
                               'so no air mass is claimed')
        if step_minutes>3:
            return unavailable('a gap over 3 minutes between '
                               'samples means samples are '
                               'missing, so the observed air '
                               'masses are not claimed as '
                               'the pass extremes')
        steps.append(step_minutes)
    def air_mass(elevation_deg):
        zenith_deg=90-elevation_deg
        return 1/(math.cos(math.radians(zenith_deg))
                  +0.50572*(96.07995-zenith_deg)**-1.6364)
    values=[air_mass(elevation_deg)
            for _,elevation_deg in parsed]
    minimum=min(values); maximum=max(values)
    minimum_index=values.index(minimum)
    maximum_index=values.index(maximum)
    ratio=maximum/minimum
    if len(parsed)==1:
        mean=values[0]
    else:
        mean=(sum((a+b)/2*step
                  for (a,b),step in zip(
                      zip(values,values[1:]),steps))
              /sum(steps))
    verdict=('relative air mass across the sampled pass: '
             'minimum '+str(round(minimum,3))+' at '+
             str(round(parsed[minimum_index][1],1))+
             ' degrees elevation, maximum '+
             str(round(maximum,3))+' at '+
             str(round(parsed[maximum_index][1],1))+
             ' degrees, ratio '+str(round(ratio,3))+
             ', so the lowest sampled point looks through '
             'about '+str(round(ratio,3))+' times as much '
             'air as the highest; rise sample '+
             str(round(values[0],3))+', set sample '+
             str(round(values[-1],3))+
             ', time weighted mean '+str(round(mean,3))+
             ' over the first to last samples')
    if len(parsed)==1:
        verdict+=('; a single sample pass, so the sampled '
                  'ratio of one says nothing about the '
                  'true ratio')
    return {'air_mass_rise_sample':round(values[0],3),
            'air_mass_set_sample':round(values[-1],3),
            'air_mass_minimum':round(minimum,3),
            'air_mass_minimum_time':
                parsed[minimum_index][0].isoformat(),
            'air_mass_minimum_elevation_deg':round(
                parsed[minimum_index][1],1),
            'air_mass_maximum':round(maximum,3),
            'air_mass_maximum_time':
                parsed[maximum_index][0].isoformat(),
            'air_mass_maximum_elevation_deg':round(
                parsed[maximum_index][1],1),
            'air_mass_maximum_to_minimum_ratio':round(ratio,3),
            'air_mass_time_weighted_mean':round(mean,3),
            'air_mass_minimum_tie_count':sum(
                1 for value in values if value==minimum),
            'air_mass_maximum_tie_count':sum(
                1 for value in values if value==maximum),
            'air_mass_sample_count':len(parsed),
            'air_mass_available':True,
            'air_mass_verdict':verdict,
            'air_mass_note':note}

def pass_doppler_profile(range_samples,
                         downlink_mhz=DEFAULT_DOWNLINK_MHZ,
                         complete=True):
    """Sampled Doppler shift profile for one predicted pass.

    The instantaneous Doppler estimates give the shift at
    rise, peak and set only, and the sampled range rate
    profile gives the interval rates in km/s, but neither
    said in tuning terms how far the received frequency
    travels across the whole pass or where it crosses the
    transmitted frequency. This reads the slant range
    already recorded beside each in pass sample on the
    2 minute grid, with no extra propagation. Each interval
    range rate is a finite difference, range change over
    elapsed seconds between consecutive samples, and the
    shift for that interval at the chosen downlink
    frequency is minus frequency times range rate over the
    speed of light, the same formula as doppler_shift_khz.
    Positive shift means approaching, tune high; negative
    means receding, tune low. It reports the first and
    last interval shifts, the largest approaching and
    largest receding sampled shifts with their interval
    times, range rates and tie counts, the total sampled
    swing between them, the mean absolute sampled shift,
    the highest and lowest received frequencies those
    extremes imply, how many times the shift sign flips
    between nonzero intervals, whether it crosses zero
    exactly once from approach to recession and the time
    bracket that crossing falls in. Zero shift intervals
    are ignored for sign flips, so a flat minimum between
    tied closest samples still counts as one crossing
    across the flat stretch. Hand check at the default
    145.8 MHz: ranges 1800, 1200, 900, 1100 and 1700 km on
    the 2 minute grid give interval rates -5.0, -2.5,
    +1.67 and +5.0 km/s, so shifts are about +2.43, +1.22,
    -0.81 and -2.43 kHz, a total sampled swing of about
    4.86 kHz, tuning from about 145.80243 MHz down to
    about 145.79757 MHz, crossing zero once at the 900 km
    closest sample. Doubling the downlink frequency
    doubles every shift and the swing, which is why
    higher bands need faster retuning across a pass.

    Honest limits: each shift is an average over its whole
    interval, not an instantaneous shift, so 2 minute
    finite differences smooth the true peak shift and the
    sampled extremes can understate its magnitude, and the
    sampled swing understates the true swing. These
    sampled shifts do not replace the instantaneous
    doppler_estimate values at rise, peak and set, which
    use a 60 second central difference around one moment.
    The profile covers the first to the last sample above
    10 degrees, not the exact rise and set crossings where
    the shift magnitude is larger still, it is one chosen
    downlink frequency only, and transmitter or receiver
    frequency drift and oscillator error are left out, so
    it is a tuning guide, not a measured received
    frequency. TLE age can shift the whole pass. A pass
    truncated at the edge of the sampled window has an
    unobserved part that could hold a larger shift or
    another sign flip, so it reports unavailable instead
    of claiming the observed part. Missing, unreadable,
    out of order or gapped samples, samples outside the
    above 10 degrees pass, an unreadable frequency, and
    fewer than three samples (no two intervals to compare
    or cross between) get the same unavailable treatment.
    Bad input never raises.
    """
    note=('sampled Doppler shifts from finite difference '
          'range rates between consecutive slant range '
          'samples above 10 degrees at one chosen downlink '
          'frequency, positive while approaching and '
          'negative while receding, first to last sample; '
          'each shift is an interval average, so 2 minute '
          'differences smooth the true peak shift and can '
          'understate its magnitude and the total swing, '
          'these sampled shifts do not replace the '
          'instantaneous doppler_estimate at rise, peak '
          'and set, transmitter and receiver frequency '
          'drift is left out, and TLE age can shift the '
          'whole pass')
    def unavailable(reason):
        return {'doppler_profile_downlink_mhz':None,
                'doppler_profile_first_interval_shift_khz':None,
                'doppler_profile_last_interval_shift_khz':None,
                'doppler_profile_maximum_shift_khz':None,
                'doppler_profile_maximum_interval_start':None,
                'doppler_profile_maximum_interval_end':None,
                'doppler_profile_maximum_range_rate_km_s':None,
                'doppler_profile_maximum_tie_count':None,
                'doppler_profile_minimum_shift_khz':None,
                'doppler_profile_minimum_interval_start':None,
                'doppler_profile_minimum_interval_end':None,
                'doppler_profile_minimum_range_rate_km_s':None,
                'doppler_profile_minimum_tie_count':None,
                'doppler_profile_total_swing_khz':None,
                'doppler_profile_mean_abs_shift_khz':None,
                'doppler_profile_highest_received_mhz':None,
                'doppler_profile_lowest_received_mhz':None,
                'doppler_profile_sign_change_count':None,
                'doppler_profile_single_zero_crossing':None,
                'doppler_profile_crossing_start':None,
                'doppler_profile_crossing_end':None,
                'doppler_profile_closest_sample_time':None,
                'doppler_profile_interval_count':None,
                'doppler_profile_sample_count':None,
                'doppler_profile_available':False,
                'doppler_profile_verdict':'unavailable, '+reason,
                'doppler_profile_note':note}
    if (isinstance(downlink_mhz,bool)
            or not isinstance(downlink_mhz,(int,float))
            or not math.isfinite(downlink_mhz)
            or not 1<=float(downlink_mhz)<=10000):
        return unavailable('the downlink frequency could '
                           'not be read, so no Doppler '
                           'profile is claimed')
    frequency_mhz=float(downlink_mhz)
    if complete is not True:
        return unavailable('the pass is truncated at the '
                           'edge of the sampled window, so '
                           'an unobserved part could hold '
                           'a larger shift or another sign '
                           'flip and no Doppler profile is '
                           'claimed')
    if not isinstance(range_samples,(tuple,list)) \
            or not range_samples:
        return unavailable('the slant range samples for '
                           'this pass are missing, so no '
                           'Doppler profile is claimed')
    parsed=[]
    for sample in range_samples:
        if not isinstance(sample,(tuple,list)) \
                or len(sample)!=3:
            return unavailable('the slant range samples '
                               'for this pass could not be '
                               'read, so no Doppler profile '
                               'is claimed')
        when,elevation_deg,range_km=sample
        if not isinstance(when,datetime):
            return unavailable('the slant range samples '
                               'for this pass could not be '
                               'read, so no Doppler profile '
                               'is claimed')
        if any(isinstance(v,bool)
               or not isinstance(v,(int,float))
               or not math.isfinite(v)
               for v in (elevation_deg,range_km)):
            return unavailable('the slant range samples '
                               'for this pass could not be '
                               'read, so no Doppler profile '
                               'is claimed')
        if not 10<float(elevation_deg)<=90 \
                or float(range_km)<=0:
            return unavailable('a slant range sample for '
                               'this pass is outside the '
                               'above 10 degrees pass or has '
                               'no positive range, so no '
                               'Doppler profile is claimed')
        parsed.append((when,float(elevation_deg),
                       float(range_km)))
    if len(parsed)<3:
        return unavailable('the pass has fewer than three '
                           'samples above 10 degrees, so '
                           'there are not two intervals to '
                           'profile a Doppler shift from')
    intervals=[]
    for first,second in zip(parsed,parsed[1:]):
        try:
            step_seconds=(second[0]-first[0]).total_seconds()
        except TypeError:
            return unavailable('the slant range samples '
                               'for this pass could not be '
                               'read, so no Doppler profile '
                               'is claimed')
        if step_seconds<=0:
            return unavailable('the slant range samples '
                               'for this pass are out of '
                               'order, so no Doppler profile '
                               'is claimed')
        if step_seconds>180:
            return unavailable('a gap over 3 minutes '
                               'between samples means '
                               'samples are missing, so the '
                               'observed shifts are not '
                               'claimed as the pass profile')
        rate=(second[2]-first[2])/step_seconds
        shift=-frequency_mhz*1000*rate/SPEED_OF_LIGHT_KM_S
        intervals.append((first,second,rate,shift))
    shifts=[interval[3] for interval in intervals]
    maximum=max(shifts); minimum=min(shifts)
    maximum_interval=next(interval for interval in intervals
                          if interval[3]==maximum)
    minimum_interval=next(interval for interval in intervals
                          if interval[3]==minimum)
    maximum_ties=sum(1 for shift in shifts
                     if shift==maximum)
    minimum_ties=sum(1 for shift in shifts
                     if shift==minimum)
    swing=maximum-minimum
    mean_abs=sum(abs(shift) for shift in shifts)/len(shifts)
    nonzero=[(index,shift) for index,shift in
             enumerate(shifts) if shift!=0]
    sign_changes=sum(
        1 for (_,before),(_,after) in zip(nonzero,nonzero[1:])
        if (before<0)!=(after<0))
    single_crossing=(sign_changes==1 and nonzero
                     and nonzero[0][1]>0
                     and nonzero[-1][1]<0)
    crossing_start=crossing_end=None
    if single_crossing:
        last_positive=max(index for index,shift in nonzero
                          if shift>0)
        first_negative=min(index for index,shift in nonzero
                           if shift<0
                           and index>last_positive)
        crossing_start=intervals[last_positive][1][0]
        crossing_end=intervals[first_negative][0][0]
    closest_range=min(sample[2] for sample in parsed)
    closest_time=next(sample[0] for sample in parsed
                      if sample[2]==closest_range)
    def clock(when):
        return when.strftime('%H:%M')
    def signed(value):
        return ('+' if value>0 else '')+str(round(value,2))
    parts=[]
    if maximum>0:
        parts.append('largest sampled approaching shift '
                     +signed(maximum)+' kHz between '
                     +clock(maximum_interval[0][0])+' and '
                     +clock(maximum_interval[1][0])
                     +' sample times')
    else:
        parts.append('no sampled approaching interval, the '
                     'largest sampled shift is '
                     +signed(maximum)+' kHz between '
                     +clock(maximum_interval[0][0])+' and '
                     +clock(maximum_interval[1][0])
                     +' sample times')
    if minimum<0:
        parts.append('largest sampled receding shift '
                     +signed(minimum)+' kHz between '
                     +clock(minimum_interval[0][0])+' and '
                     +clock(minimum_interval[1][0])
                     +' sample times')
    else:
        parts.append('no sampled receding interval, the '
                     'smallest sampled shift is '
                     +signed(minimum)+' kHz between '
                     +clock(minimum_interval[0][0])+' and '
                     +clock(minimum_interval[1][0])
                     +' sample times')
    parts.append('total sampled swing '+str(round(swing,2))
                 +' kHz, tune from about '
                 +str(round(frequency_mhz+maximum/1000,5))
                 +' MHz down to about '
                 +str(round(frequency_mhz+minimum/1000,5))
                 +' MHz')
    if single_crossing:
        if crossing_start==crossing_end:
            parts.append('the shift crosses zero once, at '
                         'the '+clock(crossing_start)
                         +' closest sample')
        else:
            parts.append('the shift crosses zero once, '
                         'across the flat stretch from '
                         +clock(crossing_start)+' to '
                         +clock(crossing_end)+' around the '
                         'closest samples')
    elif sign_changes==0:
        parts.append('the sampled shift never changes sign')
    else:
        parts.append('the sampled shift changes sign '
                     +str(sign_changes)+' times, so there '
                     'is no single zero crossing')
    parts.append('first interval shift '+signed(shifts[0])
                 +' kHz, last interval shift '
                 +signed(shifts[-1])+' kHz, mean absolute '
                 'sampled shift '+str(round(mean_abs,2))
                 +' kHz over '+str(len(intervals))
                 +' intervals')
    verdict=('sampled Doppler profile at '
             +str(round(frequency_mhz,3))+' MHz: '
             +', '.join(parts))
    if maximum_ties>1 or minimum_ties>1:
        verdict+=(' (earliest interval shown where sampled '
                  'shifts tie)')
    return {'doppler_profile_downlink_mhz':
                round(frequency_mhz,3),
            'doppler_profile_first_interval_shift_khz':
                round(shifts[0],2),
            'doppler_profile_last_interval_shift_khz':
                round(shifts[-1],2),
            'doppler_profile_maximum_shift_khz':
                round(maximum,2),
            'doppler_profile_maximum_interval_start':
                maximum_interval[0][0].isoformat(),
            'doppler_profile_maximum_interval_end':
                maximum_interval[1][0].isoformat(),
            'doppler_profile_maximum_range_rate_km_s':
                round(maximum_interval[2],2),
            'doppler_profile_maximum_tie_count':
                maximum_ties,
            'doppler_profile_minimum_shift_khz':
                round(minimum,2),
            'doppler_profile_minimum_interval_start':
                minimum_interval[0][0].isoformat(),
            'doppler_profile_minimum_interval_end':
                minimum_interval[1][0].isoformat(),
            'doppler_profile_minimum_range_rate_km_s':
                round(minimum_interval[2],2),
            'doppler_profile_minimum_tie_count':
                minimum_ties,
            'doppler_profile_total_swing_khz':
                round(swing,2),
            'doppler_profile_mean_abs_shift_khz':
                round(mean_abs,2),
            'doppler_profile_highest_received_mhz':
                round(frequency_mhz+maximum/1000,5),
            'doppler_profile_lowest_received_mhz':
                round(frequency_mhz+minimum/1000,5),
            'doppler_profile_sign_change_count':
                sign_changes,
            'doppler_profile_single_zero_crossing':
                bool(single_crossing),
            'doppler_profile_crossing_start':
                (crossing_start.isoformat()
                 if crossing_start else None),
            'doppler_profile_crossing_end':
                (crossing_end.isoformat()
                 if crossing_end else None),
            'doppler_profile_closest_sample_time':
                closest_time.isoformat(),
            'doppler_profile_interval_count':
                len(intervals),
            'doppler_profile_sample_count':len(parsed),
            'doppler_profile_available':True,
            'doppler_profile_verdict':verdict,
            'doppler_profile_note':note}

def _solar_phase_from_vectors(sun_direction,satellite_eci,observer_eci):
    """Phase geometry from explicit vectors, split out for hand checks.

    The phase angle is the Sun, satellite, observer angle, measured
    at the satellite between the direction to the Sun and the
    direction to the observer. Zero degrees is full, with the sunlit
    face turned toward the observer. Ninety degrees is half. One
    hundred eighty degrees is backlit, with the dark face toward the
    observer. For a sphere the lit share of the visible disk is
    (1 plus cos(phase)) over 2. A diffuse Lambert sphere dims faster
    than that share suggests, by the phase factor ((pi minus phase)
    cos(phase) plus sin(phase)) over pi, so at 90 degrees half the
    disk is lit but the brightness factor is only about 0.318 of
    full, a penalty of about 1.24 magnitudes. At 180 degrees that
    factor is zero and the magnitude penalty is reported as None
    rather than a meaningless huge number from floating point dust.
    """
    def checked(vector,label):
        if (not isinstance(vector,(tuple,list)) or len(vector)!=3
                or any(isinstance(c,bool)
                       or not isinstance(c,(int,float))
                       or not math.isfinite(c) for c in vector)):
            raise ValueError(label+' must be three finite numbers.')
        return tuple(float(c) for c in vector)
    sun=checked(sun_direction,'Sun direction')
    satellite=checked(satellite_eci,'Satellite position')
    observer=checked(observer_eci,'Observer position')
    sun_norm=math.sqrt(sum(c*c for c in sun))
    to_observer=tuple(o-s for o,s in zip(observer,satellite))
    observer_norm=math.sqrt(sum(c*c for c in to_observer))
    if sun_norm==0 or observer_norm==0:
        raise ValueError('Sun direction and observer offset must be nonzero.')
    cos_phase=max(-1,min(1,sum(a*b for a,b in zip(sun,to_observer))
                         /(sun_norm*observer_norm)))
    phase_rad=math.acos(cos_phase)
    lambert=max(0.0,((math.pi-phase_rad)*cos_phase
                     +math.sin(phase_rad))/math.pi)
    return {'solar_phase_angle_deg':round(math.degrees(phase_rad),1),
            'solar_phase_illuminated_fraction_pct':
                round(100*(1+cos_phase)/2,1),
            'solar_phase_lambert_factor':round(lambert,4),
            'solar_phase_magnitude_penalty_vs_full':
                (None if lambert<=1e-12
                 else round(-2.5*math.log10(lambert),3)+0.0)}

def solar_phase_estimate(pos,dt,obs_lat,obs_lon):
    """How much of the sunlit side faces the observer, and phase dimming.

    The eclipse check says whether sunlight reaches the satellite
    and the twilight verdict says whether the sky is dark enough,
    but neither says which face the observer is looking at. A pass
    can be sunlit against a dark sky and still be faint because the
    observer mostly sees the dark side, the same reason a crescent
    Moon is dimmer than a full Moon. This reports the phase angle,
    the lit share of the visible disk for a sphere, a Lambert
    diffuse sphere brightness factor relative to full phase, and
    that factor as a magnitude penalty. Hand checks: 0 degrees is
    100 percent lit with factor 1.0 and no penalty, 60 degrees is
    75 percent lit with factor about 0.609 and a penalty of about
    0.538 magnitudes, 90 degrees is 50 percent lit with factor
    about 0.318 and a penalty of about 1.243 magnitudes, and 180
    degrees is 0 percent lit with factor 0 and no finite penalty.

    Estimate only, and the limits matter. A real satellite is not a
    diffuse sphere: flat solar panels and polished surfaces throw
    specular glints that can briefly outshine this model, while
    orientation, size, surface reflectivity, slant range and air
    mass are all left out, so this is a relative phase penalty and
    never an apparent magnitude or a promise of brightness. The Sun
    direction is the same low precision direction as the shadow
    check and positions sit on the same spherical Earth. Phase
    alone does not make a pass visible: the satellite also has to
    be above the horizon, out of Earth shadow, and against a dark
    enough sky. In Earth shadow the geometric phase is still
    reported, but the verdict says plainly that no sunlight is
    reaching the satellite, so the lit share is not actual light.
    """
    values=[pos.get(k) if isinstance(pos,dict) else None
            for k in ('lat','lon','alt_km')]
    if (any(isinstance(v,bool) or not isinstance(v,(int,float))
            or not math.isfinite(v) for v in values)
            or not -90<=values[0]<=90 or not -180<=values[1]<=180
            or values[2]<0):
        raise ValueError('Position latitude, longitude and altitude must be finite and in range, altitude at or above zero.')
    if (any(isinstance(v,bool) or not isinstance(v,(int,float))
            or not math.isfinite(v) for v in (obs_lat,obs_lon))
            or not -90<=obs_lat<=90 or not -180<=obs_lon<=180):
        raise ValueError('Observer latitude must be -90 to 90 and longitude -180 to 180.')
    re=6371
    def eci(lat_deg,lon_deg,radius):
        lat,lon=math.radians(lat_deg),math.radians(lon_deg)
        ecef=(radius*math.cos(lat)*math.cos(lon),
              radius*math.cos(lat)*math.sin(lon),
              radius*math.sin(lat))
        theta=gmst(dt)
        return (math.cos(theta)*ecef[0]-math.sin(theta)*ecef[1],
                math.sin(theta)*ecef[0]+math.cos(theta)*ecef[1],
                ecef[2])
    result=_solar_phase_from_vectors(
        sun_direction_eci(dt),
        eci(values[0],values[1],re+values[2]),
        eci(obs_lat,obs_lon,re))
    eclipse=eclipse_status(pos,dt)
    phase=result['solar_phase_angle_deg']
    if eclipse['eclipse_status']=='in earth shadow':
        verdict=('in Earth shadow, so the geometric phase lights '
                 'nothing right now and the satellite is dark '
                 'whatever face points at you')
    elif eclipse['eclipse_status']=='near shadow edge':
        verdict=('near the shadow edge, so sunlight itself is '
                 'uncertain and the phase figures may not apply '
                 'until it clears the edge')
    elif phase<=45:
        verdict=('mostly sunlit face toward you, a bright phase '
                 'for a sunlit pass')
    elif phase<=90:
        verdict=('more than half the visible disk lit, a '
                 'favourable phase though dimmer than full')
    elif phase<=135:
        verdict=('less than half the visible disk lit, a '
                 'crescent like phase that dims the pass')
    else:
        verdict=('mostly the dark side toward you, backlit and '
                 'faint even though the satellite is sunlit')
    result['solar_phase_eclipse_status']=eclipse['eclipse_status']
    result['solar_phase_verdict']=verdict
    result['solar_phase_note']=(
        'relative phase penalty for a diffuse sphere only, not an '
        'apparent magnitude: real panels glint specularly and '
        'orientation, size, reflectivity, range and air mass are '
        'left out, and visibility still needs the satellite above '
        'the horizon, out of shadow and against a dark sky')
    return result


def atmospheric_refraction_estimate(elevation_deg):
    """Apparent elevation lift from atmospheric refraction.

    Every elevation in this app is geometric, the straight
    line direction to the satellite, but air bends light
    downward so the satellite appears higher than that
    direction, most near the horizon. Air mass said how
    much atmosphere the line of sight crosses, this says
    where the bent line of sight actually points. It
    applies the Saemundsson (1986) fit for refraction from
    true altitude h in degrees, R in arcminutes equals
    1.02 over tan(h plus 10.3 over (h plus 5.11)), the
    true altitude companion to the Bennett apparent
    altitude fit, chosen because the app elevation is the
    true geometric one. Apparent elevation is h plus R
    over 60. Hand checks: at the geometric horizon R is
    about 28.98 arcminutes, so a satellite geometrically
    on the horizon appears about 0.483 degrees up, nearly
    one Moon diameter (taken as about 31 arcminutes); at
    the 10 degree pass threshold R is about 5.41
    arcminutes and apparent elevation about 10.090
    degrees; at 45 degrees R is about 1.01 arcminutes;
    overhead it is zero, as it must be, since the light
    arrives straight down through symmetric air.

    Honest limits: the fit assumes standard conditions of
    about 1010 hPa and 10 degrees C, and real refraction
    scales roughly with pressure over absolute
    temperature, so a cold high pressure night lifts
    more and a hot low pressure one less, and near the
    horizon the temperature profile can shift the lift
    by arcminutes from any formula. It is a pointing
    correction only: pass timing and the above 10 degrees
    threshold in this app stay geometric and are not
    recomputed with refraction, terrain and haze still
    decide whether a low satellite can be seen at all,
    and the Moon diameter comparison is a rough scale
    since the Moon apparent size varies with its
    distance. Below the geometric horizon no apparent
    elevation is claimed, rather than extrapolating the
    fit where the satellite is not visible anyway.
    """
    note=('standard conditions fit only, about 1010 hPa '
          'and 10 degrees C: real lift scales roughly '
          'with pressure over absolute temperature and '
          'near the horizon the temperature profile can '
          'shift it by arcminutes, pass timing and the '
          'above 10 degrees threshold stay geometric, '
          'and terrain and haze still decide whether a '
          'low satellite can be seen')
    if (isinstance(elevation_deg,bool)
            or not isinstance(elevation_deg,(int,float))
            or not math.isfinite(elevation_deg)
            or elevation_deg>90):
        raise ValueError('Elevation must be a finite number at or below 90 degrees.')
    geometric=float(elevation_deg)
    if geometric<0:
        return {'refraction_geometric_elevation_deg':
                    round(geometric,3),
                'refraction_arcmin':None,
                'refraction_deg':None,
                'refraction_apparent_elevation_deg':None,
                'refraction_moon_diameters':None,
                'refraction_available':False,
                'refraction_verdict':(
                    'below the geometric horizon, so no '
                    'apparent elevation is claimed'),
                'refraction_note':note}
    arcmin=max(0.0,1.02/math.tan(math.radians(
        geometric+10.3/(geometric+5.11))))
    # Apparent is built from the displayed geometric value
    # so rounding can never show apparent below geometric
    # near the zenith, where the lift is tiny.
    apparent=round(geometric,3)+arcmin/60
    if arcmin>=5:
        verdict=('noticeable lift of about '
                 +str(round(arcmin,2))+' arcminutes, so '
                 'look about that much above the '
                 'geometric elevation')
    elif arcmin>=1:
        verdict=('small lift of about '
                 +str(round(arcmin,2))+' arcminutes '
                 'above the geometric elevation')
    else:
        verdict=('negligible lift of about '
                 +str(round(arcmin,2))+' arcminutes, '
                 'inside pointing by eye error')
    return {'refraction_geometric_elevation_deg':
                round(geometric,3),
            'refraction_arcmin':round(arcmin,2),
            'refraction_deg':round(arcmin/60,4),
            'refraction_apparent_elevation_deg':
                round(apparent,4),
            'refraction_moon_diameters':round(arcmin/31,3),
            'refraction_available':True,
            'refraction_verdict':verdict,
            'refraction_note':note}

def _format_ra_hours(hours):
    total_seconds=int(round((hours%24)*3600))%86400
    h,rem=divmod(total_seconds,3600); m,s=divmod(rem,60)
    return f'{h}h {m:02d}m {s:02d}s'

def _format_declination_deg(degrees):
    sign='+' if degrees>=0 else '-'
    total_seconds=min(324000,int(round(abs(degrees)*3600)))
    d,rem=divmod(total_seconds,3600); m,s=divmod(rem,60)
    return f"{sign}{d} deg {m:02d} arcmin {s:02d} arcsec"

def _equatorial_look_from_vector(vector,lst_deg):
    """Equatorial coordinates from an explicit topocentric vector.

    Split out for hand checks. The vector points from observer to
    satellite in an Earth centred inertial frame, so right
    ascension is atan2(y, x), declination is asin(z over length),
    and hour angle is local sidereal time minus right ascension,
    wrapped to minus 180 degrees up to but not including plus 180.
    Hand checks: vector (1, 0, 0) at LST 0 gives RA 0h, Dec 0 and
    hour angle 0; (0, 1, 0) gives RA 6h and hour angle minus 6h,
    meaning it crosses the meridian in six sidereal hours; and
    (1, 0, 1) gives Dec plus 45 degrees. At a celestial pole the
    horizontal component vanishes and right ascension and hour
    angle are genuinely undefined, so they return None rather
    than whatever atan2 makes of floating point dust.
    """
    if (not isinstance(vector,(tuple,list)) or len(vector)!=3
            or any(isinstance(c,bool)
                   or not isinstance(c,(int,float))
                   or not math.isfinite(c) for c in vector)):
        raise ValueError('Look vector must be three finite numbers.')
    if (isinstance(lst_deg,bool)
            or not isinstance(lst_deg,(int,float))
            or not math.isfinite(lst_deg)):
        raise ValueError('Local sidereal time must be a finite number of degrees.')
    x,y,z=(float(c) for c in vector)
    length=math.sqrt(x*x+y*y+z*z)
    if length==0:
        raise ValueError('Look vector must be nonzero.')
    lst=float(lst_deg)%360
    declination=math.degrees(math.asin(max(-1,min(1,z/length))))
    if math.hypot(x,y)<=1e-9*length:
        return {'look_right_ascension_deg':None,
                'look_right_ascension_hours':None,
                'look_right_ascension_formatted':None,
                'look_declination_deg':round(declination,3),
                'look_declination_formatted':
                    _format_declination_deg(declination),
                'look_hour_angle_deg':None,
                'look_hour_angle_hours':None,
                'look_local_sidereal_time_deg':round(lst,3),
                'look_local_sidereal_time_hours':round(lst/15,4),
                'look_local_sidereal_time_formatted':
                    _format_ra_hours(lst/15)}
    ra=math.degrees(math.atan2(y,x))%360
    hour_angle=((lst-ra+180)%360)-180
    return {'look_right_ascension_deg':round(ra,3),
            'look_right_ascension_hours':round(ra/15,4),
            'look_right_ascension_formatted':_format_ra_hours(ra/15),
            'look_declination_deg':round(declination,3),
            'look_declination_formatted':
                _format_declination_deg(declination),
            'look_hour_angle_deg':round(hour_angle,3)+0.0,
            'look_hour_angle_hours':round(hour_angle/15,4)+0.0,
            'look_local_sidereal_time_deg':round(lst,3),
            'look_local_sidereal_time_hours':round(lst/15,4),
            'look_local_sidereal_time_formatted':
                _format_ra_hours(lst/15)}

def equatorial_look_coordinates(pos,dt,obs_lat,obs_lon):
    """Topocentric right ascension, declination and hour angle.

    Azimuth and elevation say where to look from this yard, but
    star charts, telescope mounts and planetarium software speak
    equatorial coordinates. This converts the observer to
    satellite direction itself, not the geocentric direction, so
    topocentric parallax is included: a low satellite is hundreds
    of km away, not at Earth centre, and the two directions differ
    by degrees. It reuses the spherical Earth positions and the
    GMST rotation already in this app, with local sidereal time
    equal to GMST plus observer longitude. Hand check that needs
    no clock at all: a satellite directly overhead has declination
    equal to observer latitude, right ascension equal to local
    sidereal time and hour angle zero, because the zenith crosses
    the meridian by definition, so overhead Chantilly at 420 km
    gives Dec plus 38.894 degrees and hour angle 0 at any time.

    Honest limits: these are geometric coordinates of the date,
    not J2000 catalogue coordinates, and precession, nutation,
    aberration and refraction are left out, so they can sit a
    fraction of a degree from a J2000 chart position. They are
    also an instant snapshot of a target crossing the sky in
    minutes, so the right ascension and declination of a pass
    peak describe that peak second only and go stale at once,
    unlike a star. Below the horizon the direction still exists
    mathematically and is reported, but the verdict says plainly
    that it is not observable from here. A naive datetime with no
    timezone is rejected instead of being silently read as local
    time, which would rotate every coordinate by hours.
    """
    values=[pos.get(k) if isinstance(pos,dict) else None
            for k in ('lat','lon','alt_km')]
    if (any(isinstance(v,bool) or not isinstance(v,(int,float))
            or not math.isfinite(v) for v in values)
            or not -90<=values[0]<=90 or not -180<=values[1]<=180
            or values[2]<0):
        raise ValueError('Position latitude, longitude and altitude must be finite and in range, altitude at or above zero.')
    if (any(isinstance(v,bool) or not isinstance(v,(int,float))
            or not math.isfinite(v) for v in (obs_lat,obs_lon))
            or not -90<=obs_lat<=90 or not -180<=obs_lon<=180):
        raise ValueError('Observer latitude must be -90 to 90 and longitude -180 to 180.')
    if (not isinstance(dt,datetime) or dt.tzinfo is None
            or dt.utcoffset() is None):
        raise ValueError('Time must be a timezone aware datetime.')
    re=6371
    def eci(lat_deg,lon_deg,radius):
        lat,lon=math.radians(lat_deg),math.radians(lon_deg)
        ecef=(radius*math.cos(lat)*math.cos(lon),
              radius*math.cos(lat)*math.sin(lon),
              radius*math.sin(lat))
        theta=gmst(dt)
        return (math.cos(theta)*ecef[0]-math.sin(theta)*ecef[1],
                math.sin(theta)*ecef[0]+math.cos(theta)*ecef[1],
                ecef[2])
    satellite=eci(values[0],values[1],re+values[2])
    observer=eci(obs_lat,obs_lon,re)
    vector=tuple(s-o for s,o in zip(satellite,observer))
    lst_deg=math.degrees(gmst(dt))+obs_lon
    result=_equatorial_look_from_vector(vector,lst_deg)
    el=elevation(pos,obs_lat,obs_lon)
    result['look_elevation_deg']=round(el,3)
    result['look_above_horizon']=el>=0
    if result['look_right_ascension_deg'] is None:
        verdict=('look direction is at a celestial pole, so '
                 'right ascension and hour angle are undefined '
                 'there and only declination is claimed')
    elif el<0:
        verdict=('below your horizon, so these coordinates are '
                 'the geometric direction only and the satellite '
                 'is not observable from here right now')
    elif abs(result['look_hour_angle_deg'])<1:
        verdict=('above your horizon and within a degree of '
                 'your meridian, crossing from east to west '
                 'about now')
    elif result['look_hour_angle_deg']<0:
        verdict=('above your horizon and still east of your '
                 'meridian, hour angle negative, moving toward '
                 'meridian crossing')
    else:
        verdict=('above your horizon and west of your meridian, '
                 'hour angle positive, moving away from '
                 'meridian crossing')
    result['look_coordinates_verdict']=verdict
    result['look_coordinates_note']=(
        'geometric topocentric coordinates of the date for this '
        'instant only, spherical Earth model: precession, '
        'nutation, aberration and refraction are left out, so '
        'they are not J2000 catalogue coordinates, and a '
        'satellite crosses the sky in minutes so they go stale '
        'at once unlike a star')
    return result

def _solar_elongation_from_vectors(sun_direction,satellite_eci,observer_eci):
    """Elongation from explicit vectors, split out for hand checks.

    Elongation is the angle at the observer between the direction
    to the Sun and the direction to the satellite. Zero degrees
    puts the satellite in the Sun direction, 90 degrees puts it a
    quarter turn away across the sky, and 180 degrees puts it
    opposite the Sun. The signed value is the right ascension
    difference, satellite minus Sun, wrapped to minus 180 up to
    but not including plus 180: positive means the satellite sits
    east of the Sun, the evening side, and negative west, the
    morning side. Near alignment or opposition the east or west
    label stops meaning anything, and at a celestial pole right
    ascension is undefined, so the signed value and side say so
    instead of reporting floating point dust as a side.
    """
    def checked(vector,label):
        if (not isinstance(vector,(tuple,list)) or len(vector)!=3
                or any(isinstance(c,bool)
                       or not isinstance(c,(int,float))
                       or not math.isfinite(c) for c in vector)):
            raise ValueError(label+' must be three finite numbers.')
        return tuple(float(c) for c in vector)
    sun=checked(sun_direction,'Sun direction')
    satellite=checked(satellite_eci,'Satellite position')
    observer=checked(observer_eci,'Observer position')
    sun_norm=math.sqrt(sum(c*c for c in sun))
    look=tuple(s-o for s,o in zip(satellite,observer))
    look_norm=math.sqrt(sum(c*c for c in look))
    if sun_norm==0 or look_norm==0:
        raise ValueError('Sun direction and look direction must be nonzero.')
    cos_elongation=max(-1,min(1,sum(a*b for a,b in zip(sun,look))
                              /(sun_norm*look_norm)))
    elongation=math.degrees(math.acos(cos_elongation))
    if math.hypot(look[0],look[1])<=1e-9*look_norm:
        signed=None
        side='undefined at a celestial pole'
    else:
        signed=((math.degrees(math.atan2(look[1],look[0])
                              -math.atan2(sun[1],sun[0]))+180)%360)-180
        if elongation<1:
            side='aligned with the Sun direction'
        elif elongation>179:
            side='opposite the Sun'
        elif signed>0:
            side='east of the Sun'
        elif signed<0:
            side='west of the Sun'
        else:
            side='aligned with the Sun direction'
    return {'solar_elongation_deg':round(elongation,1),
            'solar_elongation_signed_deg':
                (None if signed is None else round(signed,1)+0.0),
            'solar_elongation_side':side}

def solar_elongation_estimate(pos,dt,obs_lat,obs_lon):
    """Angular separation from the Sun in the observer sky.

    Phase angle is measured at the satellite and says which face
    is lit. Elongation is measured at the observer and says where
    the satellite sits relative to the Sun in your sky, which is
    the glare question: a pass 10 degrees from a Sun that is up
    is lost in glare and is not a target for binoculars or a
    telescope, while a pass opposite the Sun sits in the darkest
    part of a twilight sky. Hand check that needs no clock: a
    satellite directly overhead has elongation 90 degrees minus
    the Sun elevation, because the look direction is vertical and
    its dot product with the Sun direction is sin(Sun elevation).
    Overhead Chantilly at 420 km on Dec 23 gives about 62.4
    degrees at noon Eastern with the Sun 27.6 degrees up, about
    102.8 degrees at 6 PM with the Sun 12.8 degrees down, and
    about 164.4 degrees at midnight, near opposition, where the
    eclipse check separately says the satellite is in shadow.

    Honest limits: this is geometric separation from the same low
    precision Sun direction and spherical Earth positions as the
    shadow check, with refraction left out, so it is not a glare
    measurement. Haze, clouds and how bright the sky actually is
    still decide what can be seen, and elongation alone says
    nothing about brightness: phase, eclipse, sky darkness, range
    and air mass are reported separately. When the Sun is below
    the horizon a small elongation means the bright twilight glow
    near the sunset or sunrise point, not direct glare. A naive
    datetime is rejected instead of being silently read as local
    time, which would swing the Sun direction by hours.
    """
    values=[pos.get(k) if isinstance(pos,dict) else None
            for k in ('lat','lon','alt_km')]
    if (any(isinstance(v,bool) or not isinstance(v,(int,float))
            or not math.isfinite(v) for v in values)
            or not -90<=values[0]<=90 or not -180<=values[1]<=180
            or values[2]<0):
        raise ValueError('Position latitude, longitude and altitude must be finite and in range, altitude at or above zero.')
    if (any(isinstance(v,bool) or not isinstance(v,(int,float))
            or not math.isfinite(v) for v in (obs_lat,obs_lon))
            or not -90<=obs_lat<=90 or not -180<=obs_lon<=180):
        raise ValueError('Observer latitude must be -90 to 90 and longitude -180 to 180.')
    if (not isinstance(dt,datetime) or dt.tzinfo is None
            or dt.utcoffset() is None):
        raise ValueError('Time must be a timezone aware datetime.')
    re=6371
    def eci(lat_deg,lon_deg,radius):
        lat,lon=math.radians(lat_deg),math.radians(lon_deg)
        ecef=(radius*math.cos(lat)*math.cos(lon),
              radius*math.cos(lat)*math.sin(lon),
              radius*math.sin(lat))
        theta=gmst(dt)
        return (math.cos(theta)*ecef[0]-math.sin(theta)*ecef[1],
                math.sin(theta)*ecef[0]+math.cos(theta)*ecef[1],
                ecef[2])
    result=_solar_elongation_from_vectors(
        sun_direction_eci(dt),
        eci(values[0],values[1],re+values[2]),
        eci(obs_lat,obs_lon,re))
    elongation=result['solar_elongation_deg']
    sun_el=observer_sun_elevation_deg(obs_lat,obs_lon,dt)
    sat_el=elevation(pos,obs_lat,obs_lon)
    result['solar_elongation_sun_elevation_deg']=sun_el
    result['solar_elongation_satellite_elevation_deg']=round(sat_el,1)
    result['solar_elongation_above_horizon']=sat_el>=0
    if sat_el<0:
        verdict=('below your horizon, so this separation from '
                 'the Sun is the geometric direction only and '
                 'the satellite is not observable from here')
    elif elongation<15 and sun_el>0:
        verdict=('very close to the Sun in your sky, lost in '
                 'glare, and not a target for binoculars or a '
                 'telescope while the Sun is up')
    elif elongation<15:
        verdict=('very close to the Sun direction with the Sun '
                 'below your horizon, so it sits in the bright '
                 'twilight glow near the sunset or sunrise point')
    elif elongation<45 and sun_el>0:
        verdict=('in the same general part of the sky as the '
                 'Sun, so glare and bright sky work against '
                 'seeing it')
    elif elongation<45:
        verdict=('on the Sun side of your sky with the Sun '
                 'below your horizon, so that side stays '
                 'brighter in twilight')
    elif elongation<=135:
        verdict=('well separated from the Sun in your sky, so '
                 'glare from the Sun direction is not the '
                 'problem, whatever the sky brightness is')
    else:
        verdict=('roughly opposite the Sun in your sky, the '
                 'darkest direction in twilight, though eclipse '
                 'and phase still decide whether it is lit')
    result['solar_elongation_verdict']=verdict
    result['solar_elongation_note']=(
        'geometric separation only, low precision Sun direction '
        'and spherical Earth, refraction left out: not a glare '
        'or brightness measurement, and phase, eclipse, sky '
        'darkness, range and air mass are reported separately')
    return result

def _parallax_from_vectors(satellite,observer):
    """Parallax angle from explicit vectors, split out for hand checks.

    The angle between the geocentric direction (Earth centre to
    satellite) and the topocentric look direction (observer to
    satellite). Overhead the two directions coincide and the
    angle is zero. At the horizon it reaches its maximum for
    that altitude, asin(Re over (Re plus altitude)) by the law
    of sines in the centre, observer, satellite triangle, whose
    general form is sin(parallax) equals Re cos(elevation) over
    (Re plus altitude).
    """
    def checked(vector,label):
        if (not isinstance(vector,(tuple,list)) or len(vector)!=3
                or any(isinstance(c,bool)
                       or not isinstance(c,(int,float))
                       or not math.isfinite(c) for c in vector)):
            raise ValueError(label+' must be three finite numbers.')
        return tuple(float(c) for c in vector)
    sat=checked(satellite,'Satellite position')
    obs=checked(observer,'Observer position')
    look=tuple(s-o for s,o in zip(sat,obs))
    sat_norm=math.sqrt(sum(c*c for c in sat))
    look_norm=math.sqrt(sum(c*c for c in look))
    if sat_norm==0 or look_norm==0:
        raise ValueError('Satellite and look directions must be nonzero.')
    cos_angle=max(-1,min(1,sum(a*b for a,b in zip(sat,look))
                         /(sat_norm*look_norm)))
    return round(math.degrees(math.acos(cos_angle)),3)

def topocentric_parallax_estimate(pos,obs_lat,obs_lon):
    """How far your look direction sits from the geocentric one.

    Equatorial look coordinates already include this shift, but
    never said how big it is. For a star it is effectively zero,
    which is why one catalogue position serves the whole Earth.
    For a satellite a few hundred km up it is tens of degrees,
    so a geocentric right ascension and declination would point
    a telescope at empty sky and two observers under the same
    pass honestly see it against different stars. Hand checks
    at 420 km altitude: overhead the parallax is 0 degrees, at
    45 degrees elevation asin(6371 cos45 over 6791) is about
    41.558 degrees, at the 10 degree pass threshold about
    67.503 degrees, and at the horizon the maximum for that
    altitude, asin(6371 over 6791), about 69.744 degrees. At
    geostationary altitude the horizon maximum falls to about
    8.692 degrees, still far from star like.

    Honest limits: spherical Earth radius 6371 km, same model
    as elevation and slant range, so observer altitude above
    sea level and Earth oblateness are left out and the last
    fraction of a degree is indicative. It is a direction
    difference only: it says nothing about brightness, timing
    or whether the satellite is observable, and below the
    horizon it is the geometric angle for a direction you
    cannot look along, flagged as such. No clock is needed,
    because rotating both vectors together leaves the angle
    between them unchanged.
    """
    values=[pos.get(k) if isinstance(pos,dict) else None
            for k in ('lat','lon','alt_km')]
    if (any(isinstance(v,bool) or not isinstance(v,(int,float))
            or not math.isfinite(v) for v in values)
            or not -90<=values[0]<=90 or not -180<=values[1]<=180
            or values[2]<0):
        raise ValueError('Position latitude, longitude and altitude must be finite and in range, altitude at or above zero.')
    if (any(isinstance(v,bool) or not isinstance(v,(int,float))
            or not math.isfinite(v) for v in (obs_lat,obs_lon))
            or not -90<=obs_lat<=90 or not -180<=obs_lon<=180):
        raise ValueError('Observer latitude must be -90 to 90 and longitude -180 to 180.')
    re=6371
    def ecef(lat_deg,lon_deg,radius):
        lat,lon=math.radians(lat_deg),math.radians(lon_deg)
        return (radius*math.cos(lat)*math.cos(lon),
                radius*math.cos(lat)*math.sin(lon),
                radius*math.sin(lat))
    parallax=_parallax_from_vectors(
        ecef(values[0],values[1],re+values[2]),
        ecef(obs_lat,obs_lon,re))
    sat_el=elevation(pos,obs_lat,obs_lon)
    if sat_el<0:
        verdict=('below your horizon, so this is the geometric '
                 'direction difference only and the satellite '
                 'is not observable from here')
    elif parallax<1:
        verdict=('nearly overhead, so your look direction and '
                 'the geocentric direction nearly coincide')
    elif parallax<10:
        verdict=('a modest shift from the geocentric direction, '
                 'small beside a low Earth orbit pass but far '
                 'larger than any star parallax')
    else:
        verdict=('tens of degrees from the geocentric direction, '
                 'so Earth centre coordinates would point at '
                 'empty sky and observers elsewhere see it '
                 'against different stars')
    return {'parallax_deg':parallax,
            'parallax_horizontal_max_deg':round(math.degrees(
                math.asin(re/(re+values[2]))),3),
            'parallax_satellite_elevation_deg':round(sat_el,1),
            'parallax_above_horizon':sat_el>=0,
            'parallax_verdict':verdict,
            'parallax_note':(
                'spherical Earth direction difference only, '
                'observer altitude and oblateness left out: '
                'not a brightness, timing or observability '
                'measure, and the equatorial look coordinates '
                'already include this shift')}

def track(name,obs_lat,obs_lon,downlink_mhz=DEFAULT_DOWNLINK_MHZ):
    if not (-90<=obs_lat<=90 and -180<=obs_lon<=180):
        raise ValueError('Observer latitude must be -90 to 90 and longitude -180 to 180.')
    if not 1<=downlink_mhz<=10000:
        raise ValueError('Downlink frequency must be between 1 and 10000 MHz.')
    norad=SATELLITES[name]
    # No stale fallback: a 2024 sample TLE propagated to today gives a
    # confidently wrong position. Fail loudly instead.
    line1,line2,source=fetch_tle(norad)
    sat=Satrec.twoline2rv(line1,line2); now=datetime.now(timezone.utc)
    current=position(sat,now); current['elevation_deg']=round(elevation(current,obs_lat,obs_lon),1)
    current['slant_range_km']=slant_range_km(current,obs_lat,obs_lon)
    current.update(signal_light_time(current['slant_range_km']))
    current.update(direction(current,obs_lat,obs_lon))
    current.update(doppler_estimate(downlink_mhz,range_rate_km_s(sat,now,obs_lat,obs_lon)))
    current.update(horizon_footprint(current['alt_km']))
    current.update(orbital_period_estimate(current['alt_km']))
    current.update(orbital_velocity_energy(current['alt_km']))
    current.update(eclipse_status(current,now))
    current.update(visibility_assessment(current,now,obs_lat,obs_lon,current['elevation_deg']))
    # Which face is lit toward the observer: a sunlit satellite can
    # still be faint at a crescent like phase.
    current.update(solar_phase_estimate(current,now,obs_lat,obs_lon))
    # Apparent elevation: refraction lifts the satellite above
    # its geometric elevation, most near the horizon. Below
    # the horizon the estimate reports unavailable.
    current.update(atmospheric_refraction_estimate(
        current['elevation_deg']))
    # Equatorial look direction for star charts and mounts,
    # topocentric so parallax is included. Below the horizon
    # the verdict says not observable instead of hiding it.
    current.update(equatorial_look_coordinates(
        current,now,obs_lat,obs_lon))
    # Separation from the Sun in the observer sky: the glare
    # question, distinct from phase angle at the satellite.
    current.update(solar_elongation_estimate(
        current,now,obs_lat,obs_lon))
    # Parallax: how far the look direction sits from the
    # geocentric direction, the size of the shift the
    # equatorial coordinates already include.
    current.update(topocentric_parallax_estimate(
        current,obs_lat,obs_lon))
    try:
        beta_deg=orbit_beta_angle_deg(line2,now)
    except ValueError:
        # A TLE whose plane cannot be read still gives a position, so
        # report the labeled maximum eclipse share instead of failing.
        beta_deg=None
    current.update(eclipse_fraction_estimate(current['alt_km'],beta_deg))
    try:
        current.update(nodal_regression_estimate(line2))
    except ValueError:
        # Same honesty rule as beta: unreadable plane, no fake rate.
        current.update({'nodal_regression_deg_per_day':None,
                        'orbit_plane_direction':None,
                        'orbit_plane_rotation_days':None,
                        'sun_sync_target_deg_per_day':0.9856,
                        'nodal_regression_verdict':'unavailable, TLE plane could not be read'})
    try:
        current.update(orbit_shape_estimate(line2))
    except ValueError:
        current.update({'eccentricity':None,'semi_major_axis_km':None,
                        'apogee_altitude_km':None,'perigee_altitude_km':None,
                        'altitude_swing_km':None,
                        'orbit_shape_verdict':'unavailable, TLE eccentricity could not be read'})
    try:
        current.update(orbit_phase_estimate(line1,line2,now))
    except ValueError:
        current.update({'tle_age_days':None,'mean_anomaly_deg':None,
                        'true_anomaly_deg':None,
                        'argument_of_perigee_deg':None,
                        'minutes_since_perigee':None,
                        'minutes_to_next_apogee':None,
                        'minutes_to_next_perigee':None,
                        'orbit_phase_verdict':'unavailable, TLE epoch and phase could not be read'})
    try:
        current.update(apsidal_precession_estimate(line2))
    except ValueError:
        current.update({'apsidal_precession_deg_per_day':None,
                        'perigee_drift_direction':None,
                        'perigee_full_rotation_days':None,
                        'critical_inclination_deg':63.4,
                        'apsidal_precession_verdict':'unavailable, TLE plane could not be read'})
    try:
        current.update(drag_decay_estimate(line1,line2))
    except ValueError:
        current.update({'mean_motion_increase_rev_per_day_per_day':None,
                        'altitude_loss_m_per_day':None,
                        'altitude_loss_km_per_month':None,
                        'period_shortening_s_per_day':None,
                        'assumed_scale_height_km':None,
                        'rough_lifetime_years':None,
                        'drag_decay_verdict':'unavailable, TLE drag fields could not be read'})
    try:
        current.update(vis_viva_speed_estimate(line2))
    except ValueError:
        current.update({'perigee_speed_km_s':None,'apogee_speed_km_s':None,
                        'perigee_speed_kmh':None,'apogee_speed_kmh':None,
                        'speed_swing_m_per_s':None,
                        'perigee_to_apogee_speed_ratio':None,
                        'vis_viva_speed_verdict':'unavailable, TLE eccentricity could not be read'})
    try:
        current.update(angular_momentum_estimate(line2))
    except ValueError:
        current.update({'specific_angular_momentum_km2_s':None,
                        'areal_velocity_km2_s':None,
                        'semi_latus_rectum_km':None,
                        'orbit_ellipse_area_million_km2':None,
                        'angular_momentum_verdict':'unavailable, TLE eccentricity could not be read'})
    try:
        current.update(ground_track_longitude_shift_estimate(line2))
    except ValueError:
        current.update({'mean_motion_rev_per_day':None,
                        'tle_orbital_period_min':None,
                        'sidereal_day_min':1436.068,
                        'earth_rotation_shift_deg_per_orbit':None,
                        'nodal_shift_deg_per_orbit':None,
                        'total_ground_track_shift_deg_per_orbit':None,
                        'ground_track_shift_deg_per_day_unwrapped':None,
                        'ground_track_shift_deg_per_day_wrapped':None,
                        'ground_track_shift_verdict':'unavailable, TLE mean motion could not be read'})
    try:
        current.update(sun_synchronous_inclination_estimate(line2))
    except ValueError:
        current.update({'actual_inclination_deg':None,
                        'required_sun_sync_inclination_deg':None,
                        'sun_sync_inclination_difference_deg':None,
                        'sun_sync_actual_nodal_rate_deg_per_day':None,
                        'sun_sync_required_nodal_rate_deg_per_day':0.985647,
                        'is_near_sun_synchronous':False,
                        'sun_sync_verdict':'unavailable, TLE plane could not be read'})
    try:
        current.update(repeat_ground_track_estimate(line2))
    except ValueError:
        current.update({'repeat_orbits_per_day':None,
                        'repeat_effective_orbits_per_day':None,
                        'repeat_nodal_regression_deg_per_day':None,
                        'repeat_earth_rotation_deg_per_day':360.985647,
                        'repeat_orbits':None,
                        'repeat_cycle_days':None,
                        'repeat_cycle_solar_days':None,
                        'repeat_ratio_orbits_per_day':None,
                        'repeat_residual_longitude_shift_deg_per_cycle':None,
                        'repeat_residual_longitude_shift_deg_per_day':None,
                        'repeat_tolerance_deg':REPEAT_TOLERANCE_DEG,
                        'repeat_search_max_cycle_days':REPEAT_MAX_CYCLE_DAYS,
                        'is_near_repeat_ground_track':False,
                        'repeat_ground_track_verdict':'unavailable, TLE mean motion or plane could not be read'})
    try:
        current.update(tle_freshness_estimate(line1,now))
    except ValueError:
        current.update({'tle_epoch_utc':None,'tle_epoch_year':None,
                        'tle_epoch_day_of_year':None,'tle_age_hours':None,
                        'tle_freshness_age_days':None,
                        'tle_freshness_band':None,
                        'is_tle_future_dated':False,
                        'tle_freshness_verdict':'unavailable, TLE epoch could not be read',
                        'tle_freshness_note':'SGP4 position error grows with TLE age and predicted pass times drift, so an unreadable epoch means the age behind this position is unknown'})
    # Integrity of the container itself, beside freshness: checksum
    # and catalog agreement say the lines were copied cleanly, the
    # epoch age above says whether they are still current. Neither
    # one substitutes for the other. Never raises on bad lines.
    current.update(tle_integrity_estimate(line1,line2))
    current.update(sub_satellite_point(current,obs_lat,obs_lon))
    def pass_record(p,end_dt,end_pos,end_is_crossing=True):
        # Compass directions tell the observer where to look: where the pass
        # rises above 10 degrees, where it peaks, and where it sets.
        # Refined times interpolate between the 2 minute samples. A
        # pass still running at the window end has no set bracket, so
        # its refined set time stays None rather than being invented.
        end_sample=((end_dt,elevation(end_pos,obs_lat,obs_lon))
                    if end_is_crossing else None)
        timing=refine_pass_timing(p['pre_sample'],p['samples'],end_sample)
        # Minutes above 10, 20 and 30 degrees from the same sampled
        # series. A truncated pass reports them unavailable, never
        # a guessed duration or a zero it did not observe.
        durations=pass_elevation_durations(
            p['pre_sample'],p['samples'],end_sample)
        # Sampled closest approach from the slant range recorded
        # beside each in pass elevation sample. Truncated at either
        # window edge means an unobserved part could be closer, so
        # the summary reports unavailable there.
        closest=pass_closest_approach(
            p.get('range_samples'),p['max_time'],
            complete=(p['pre_sample'] is not None and end_is_crossing))
        # Time weighted mean elevation above 10 degrees from the
        # same sampled series. A truncated pass reports it
        # unavailable, never an average of only the observed part.
        mean_elevation=pass_mean_elevation(
            p['pre_sample'],p['samples'],end_sample)
        # Sampled elevation climb and descent rates from the same
        # series. A truncated pass reports them unavailable, never
        # the observed slopes dressed as the pass slopes.
        elevation_rates=pass_elevation_rates(
            p['pre_sample'],p['samples'],end_sample)
        # Sampled azimuth sweep and sweep rate from the azimuth
        # recorded beside each in pass sample. Truncated at either
        # window edge means an unobserved part could add sweep, so
        # the summary reports unavailable there.
        azimuth_sweep=pass_azimuth_sweep(
            p.get('azimuth_samples'),
            complete=(p['pre_sample'] is not None and end_is_crossing))
        # Continuity audit of the same azimuth series: wrap
        # crossings, reversals outside a stated deadband,
        # largest step and monotonic share. Truncated at either
        # window edge means an unobserved part could add a
        # crossing or reversal, so it reports unavailable there.
        azimuth_continuity=pass_azimuth_continuity_audit(
            p.get('azimuth_samples'),
            complete=(p['pre_sample'] is not None and end_is_crossing))
        # Apparent angular speed across the sky from the same
        # elevation and azimuth samples. Truncated at either
        # window edge means an unobserved part could add path,
        # so the summary reports unavailable there.
        angular_speed=pass_angular_speed(
            p.get('azimuth_samples'),
            complete=(p['pre_sample'] is not None and end_is_crossing))
        # Culmination symmetry from the same sampled elevation
        # series. A missing bracket means a truncated side, so
        # the summary reports unavailable there.
        symmetry=pass_culmination_symmetry(
            p['pre_sample'],p['samples'],end_sample)
        # Sampled range rate profile from the same slant range
        # samples as closest approach. Truncated at either
        # window edge means an unobserved part could hold a
        # faster interval, so it reports unavailable there.
        # It sits beside, and does not replace, the
        # instantaneous Doppler estimates below.
        range_rate_profile=pass_range_rate_profile(
            p.get('range_samples'),
            complete=(p['pre_sample'] is not None and end_is_crossing))
        # Crossing timing sensitivity from the same rise and set
        # brackets as the refined times. A missing bracket means
        # a truncated side, so it reports unavailable instead of
        # rating only one crossing. It is seconds per degree of
        # elevation error, not a claimed timing error.
        crossing_timing=pass_crossing_timing_sensitivity(
            p['pre_sample'],p['samples'],end_sample)
        # Elevation profile shape from the same bracketed
        # series. A missing bracket means a truncated side
        # that could hold the real peak, so it reports
        # unavailable there. Fractions are of the sampled
        # peak and describe shape only, not quality.
        profile_shape=pass_elevation_profile_shape(
            p['pre_sample'],p['samples'],end_sample)
        # Free space path loss across the pass at the chosen
        # downlink frequency, from the same slant range
        # samples as closest approach. Truncated at either
        # window edge means an unobserved part could hold a
        # weaker or stronger point, so it reports
        # unavailable there. One link budget term only, not
        # a received signal strength.
        path_loss=pass_free_space_path_loss(
            p.get('range_samples'),downlink_mhz,
            complete=(p['pre_sample'] is not None
                      and end_is_crossing))
        # Relative air mass across the pass from the same
        # sampled elevation series. Truncated at either
        # window edge means an unobserved part could hold a
        # lower or higher point, so it reports unavailable
        # there. A path ratio only, not an extinction.
        air_mass=pass_air_mass(
            p['samples'],
            complete=(p['pre_sample'] is not None
                      and end_is_crossing))
        # Sampled Doppler profile across the pass at the
        # chosen downlink frequency, from the same slant
        # range samples as closest approach. Truncated at
        # either window edge means an unobserved part could
        # hold a larger shift, so it reports unavailable
        # there. It sits beside, and does not replace, the
        # instantaneous Doppler estimates below.
        doppler_profile=pass_doppler_profile(
            p.get('range_samples'),downlink_mhz,
            complete=(p['pre_sample'] is not None
                      and end_is_crossing))
        start_dir=direction(p['start_pos'],obs_lat,obs_lon)
        peak_dir=direction(p['max_pos'],obs_lat,obs_lon)
        end_dir=direction(end_pos,obs_lat,obs_lon)
        return {'start':p['start'].isoformat(),'end':end_dt.isoformat(),
                **timing,**durations,**closest,**mean_elevation,
                **elevation_rates,**azimuth_sweep,**azimuth_continuity,
                **angular_speed,
                **symmetry,**range_rate_profile,**crossing_timing,
                **profile_shape,**path_loss,**air_mass,
                **doppler_profile,
                'max_elevation_deg':round(p['max_el'],1),'peak':p['max_time'].isoformat(),
                'peak_slant_range_km':slant_range_km(p['max_pos'],obs_lat,obs_lon),
                'peak_signal':signal_light_time(slant_range_km(p['max_pos'],obs_lat,obs_lon)),
                'peak_subpoint':sub_satellite_point(p['max_pos'],obs_lat,obs_lon),
                'start_direction':start_dir,
                'peak_direction':peak_dir,
                'duration_minutes':round((end_dt-p['start']).total_seconds()/60,1),
                'quality':pass_quality(p['max_el'],(end_dt-p['start']).total_seconds()/60),
                # Sunlit at peak is what makes a pass actually visible.
                'peak_eclipse':eclipse_status(p['max_pos'],p['max_time']),
                # Geometry quality is not visibility: the peak verdict
                # also needs a sunlit satellite and a dark enough sky.
                'peak_visibility':visibility_assessment(p['max_pos'],p['max_time'],obs_lat,obs_lon,p['max_el']),
                # Phase at peak: sunlit and dark sky can still be
                # faint if the dark side faces the observer.
                'peak_solar_phase':solar_phase_estimate(p['max_pos'],p['max_time'],obs_lat,obs_lon),
                # Refraction lift at peak elevation, where it is
                # smallest in the pass; rise and set lift more.
                'peak_refraction':atmospheric_refraction_estimate(p['max_el']),
                # Equatorial coordinates at the peak instant
                # only; they go stale as the pass moves on.
                'peak_equatorial':equatorial_look_coordinates(
                    p['max_pos'],p['max_time'],obs_lat,obs_lon),
                # Elongation at peak: how far from the Sun the
                # pass culminates in the observer sky.
                'peak_solar_elongation':solar_elongation_estimate(
                    p['max_pos'],p['max_time'],obs_lat,obs_lon),
                # Parallax at peak, smallest in the pass since
                # elevation is highest there; rise and set
                # shift further from geocentric.
                'peak_parallax':topocentric_parallax_estimate(
                    p['max_pos'],obs_lat,obs_lon),
                # Doppler swings from positive while approaching, through
                # near zero at closest approach, to negative while receding.
                'doppler_start':doppler_estimate(downlink_mhz,range_rate_km_s(sat,p['start'],obs_lat,obs_lon)),
                'doppler_peak':doppler_estimate(downlink_mhz,range_rate_km_s(sat,p['max_time'],obs_lat,obs_lon)),
                'doppler_end':doppler_estimate(downlink_mhz,range_rate_km_s(sat,end_dt,obs_lat,obs_lon)),
                'end_direction':end_dir,
                'direction_summary':pass_direction_summary(
                    start_dir['azimuth_deg'],peak_dir['azimuth_deg'],
                    end_dir['azimuth_deg'])}
    ground=[]; passes=[]; in_pass=None; prev_sample=None
    for minute in range(0,24*60,2):
        dt=now+timedelta(minutes=minute); pos=position(sat,dt); el=elevation(pos,obs_lat,obs_lon)
        if minute<=180: ground.append({'t':dt.isoformat(),'lat':pos['lat'],'lon':pos['lon'],'alt_km':pos['alt_km']})
        if el>10 and in_pass is None:
            in_pass={'start':dt,'max_el':el,'max_time':dt,'start_pos':pos,
                     'max_pos':pos,'pre_sample':prev_sample,
                     'samples':[(dt,el)],
                     'range_samples':[(dt,el,slant_range_km(
                         pos,obs_lat,obs_lon))],
                     'azimuth_samples':[(dt,el,azimuth_deg(
                         pos,obs_lat,obs_lon))]}
        elif in_pass and el>10:
            in_pass['samples'].append((dt,el))
            in_pass['range_samples'].append(
                (dt,el,slant_range_km(pos,obs_lat,obs_lon)))
            in_pass['azimuth_samples'].append(
                (dt,el,azimuth_deg(pos,obs_lat,obs_lon)))
            if el>in_pass['max_el']: in_pass.update(max_el=el,max_time=dt,max_pos=pos)
        elif in_pass and el<=10:
            passes.append(pass_record(in_pass,dt,pos)); in_pass=None
            if len(passes)>=5: break
        prev_sample=(dt,el)
    if in_pass and len(passes)<5:
        # Pass still running at the end of the 24 hour window: report it
        # with the window end rather than dropping it silently. Its
        # refined set time stays unavailable, there is no bracket.
        end=now+timedelta(minutes=24*60)
        passes.append(pass_record(in_pass,end,position(sat,end),
                                  end_is_crossing=False))
    return {'name':name,'norad':norad,'source':source,'tle_epoch':line1[18:32].strip(),
            'observer':{'lat':obs_lat,'lon':obs_lon},'current':current,'ground_track':ground,'passes':passes}

@app.get('/')
def index(): return HTML
@app.get('/api/track')
def api():
    name=request.args.get('satellite','ISS (ZARYA)')
    if name not in SATELLITES: return jsonify(error='Unknown satellite'),400
    try: return jsonify(track(name,float(request.args.get('lat',38.8943)),float(request.args.get('lon',-77.4311)),float(request.args.get('downlink_mhz',DEFAULT_DOWNLINK_MHZ))))
    except Exception as exc: return jsonify(error=str(exc)),502
HTML=r'''<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Satellite Tracker</title>
<style>body{font-family:Arial;background:#08111d;color:#eef5ff;margin:0}main{max-width:1100px;margin:auto;padding:20px}.card{background:#102038;border:1px solid #28466e;border-radius:14px;padding:16px;margin:14px 0}
button{background:#f5c518;border:0;border-radius:9px;padding:11px 15px;font-weight:700;cursor:pointer}select,input{padding:10px;border-radius:8px}canvas{width:100%;background:#0a2a4a;border-radius:10px}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:10px}.stat{font-size:28px;font-weight:800}</style>
<main><h1>Satellite Tracker</h1><p>Live orbital data from CelesTrak, propagated with SGP4. Default observer is Chantilly, Virginia.</p>
<section class="card"><label>Satellite <select id="sat"><option>ISS (ZARYA)</option><option>NOAA 19</option><option>TERRA</option><option>AQUA</option><option>SUOMI NPP</option></select></label>
<label>Latitude <input id="lat" value="38.8943"></label><label>Longitude <input id="lon" value="-77.4311"></label>
<button onclick="load()">Track satellite</button> <span id="status"></span></section>
<section class="card"><canvas id="map" width="1050" height="525"></canvas><div class="cards" id="stats"></div></section>
<section class="card"><h2>Next passes above 10 degrees</h2><div id="passes"></div><p id="source"></p></section></main>
<script>
let data=null;
async function load(){document.getElementById('status').textContent='Loading orbital data...';
 const q=new URLSearchParams({satellite:sat.value,lat:lat.value,lon:lon.value});
 data=await(await fetch('/api/track?'+q)).json();
 if(data.error){document.getElementById('status').textContent='Live orbital data unavailable: '+data.error;return}
 document.getElementById('status').textContent='';draw();render();}
function xy(lat,lon){return [(lon+180)/360*1050,(90-lat)/180*525]}
function draw(){const c=document.getElementById('map'),x=c.getContext('2d');x.fillStyle='#0a2a4a';x.fillRect(0,0,1050,525);
 x.strokeStyle='rgba(255,255,255,.25)';for(let lon=-180;lon<=180;lon+=30){let [px]=xy(0,lon);x.beginPath();x.moveTo(px,0);x.lineTo(px,525);x.stroke()}
 for(let lat=-60;lat<=60;lat+=30){let [,py]=xy(lat,0);x.beginPath();x.moveTo(0,py);x.lineTo(1050,py);x.stroke()}
 x.strokeStyle='#f5c518';x.lineWidth=3;x.beginPath();let last=null;
 data.ground_track.forEach(p=>{const [px,py]=xy(p.lat,p.lon);if(last===null||Math.abs(px-last)>500)x.moveTo(px,py);else x.lineTo(px,py);last=px});x.stroke();
 let [px,py]=xy(data.current.lat,data.current.lon);x.fillStyle='#ff5252';x.beginPath();x.arc(px,py,10,0,7);x.fill();
 [px,py]=xy(data.observer.lat,data.observer.lon);x.fillStyle='white';x.beginPath();x.arc(px,py,7,0,7);x.fill();}
function render(){const c=data.current;document.getElementById('stats').innerHTML=[
 ['Latitude',c.lat+'°'],['Longitude',c.lon+'°'],['Altitude',c.alt_km+' km'],['Speed',c.speed_kmh.toLocaleString()+' km/h'],['Elevation from you',c.elevation_deg+'°'],['Direction from you',c.compass+' ('+c.azimuth_deg+'°)'],['Distance from you',c.slant_range_km.toLocaleString()+' km'],['Signal light time',c.signal_one_way_ms+' ms one way, '+c.signal_round_trip_ms+' ms round trip, '+c.signal_delay_verdict],['Doppler at '+c.downlink_mhz+' MHz',(c.doppler_shift_khz>0?'+':'')+c.doppler_shift_khz+' kHz, '+c.doppler_direction],['Horizon footprint radius',c.horizon_footprint_radius_km.toLocaleString()+' km'],['Earth surface in view',c.visible_earth_fraction_pct+'% (spherical Earth)'],['Sunlight',c.eclipse_verdict],['Your sky',c.sky_darkness+', Sun '+c.observer_sun_elevation_deg+'° (negative is below your horizon)'],['Visibility estimate',c.visibility_verdict+' (geometry only, clouds and haze still decide)'],['Solar phase estimate','phase angle '+c.solar_phase_angle_deg+'°, '+c.solar_phase_illuminated_fraction_pct+'% of the visible disk lit, Lambert factor '+c.solar_phase_lambert_factor+(c.solar_phase_magnitude_penalty_vs_full===null?', no finite magnitude penalty at backlit phase':', about '+c.solar_phase_magnitude_penalty_vs_full+' magnitudes dimmer than full phase')+', '+c.solar_phase_verdict+' ('+c.solar_phase_note+')'],['Apparent elevation (refraction estimate)',c.refraction_available?'geometric '+c.refraction_geometric_elevation_deg+'°, lifted about '+c.refraction_arcmin+' arcminutes ('+c.refraction_moon_diameters+' Moon diameters) to apparent '+c.refraction_apparent_elevation_deg+'°, '+c.refraction_verdict+' ('+c.refraction_note+')':'geometric '+c.refraction_geometric_elevation_deg+'°, '+c.refraction_verdict+' ('+c.refraction_note+')'],['Equatorial look coordinates',c.look_right_ascension_formatted===null?c.look_coordinates_verdict+' (Dec '+c.look_declination_formatted+', local sidereal time '+c.look_local_sidereal_time_formatted+')':'RA '+c.look_right_ascension_formatted+', Dec '+c.look_declination_formatted+', hour angle '+c.look_hour_angle_hours+' h, local sidereal time '+c.look_local_sidereal_time_formatted+', '+c.look_coordinates_verdict+' ('+c.look_coordinates_note+')'],['Solar elongation from you',c.solar_elongation_deg+'° from the Sun, '+c.solar_elongation_side+(c.solar_elongation_signed_deg===null?'':' (signed '+c.solar_elongation_signed_deg+'°)')+', Sun elevation '+c.solar_elongation_sun_elevation_deg+'°, '+c.solar_elongation_verdict+' ('+c.solar_elongation_note+')'],['Topocentric parallax angle',c.parallax_deg+'° from the geocentric direction (horizon maximum at this altitude '+c.parallax_horizontal_max_deg+'°), '+c.parallax_verdict+' ('+c.parallax_note+')'],['Orbital period estimate',c.orbital_period_min+' min per orbit, '+c.orbits_per_day+' orbits per day (circular orbit estimate from altitude)'],['Ground track shift',c.ground_track_shift_deg_per_orbit+'° west each orbit as Earth rotates under it'],['Ground track longitude shift per orbit (TLE estimate)',c.total_ground_track_shift_deg_per_orbit===null?c.ground_track_shift_verdict:c.total_ground_track_shift_deg_per_orbit+'° per orbit (Earth rotation '+c.earth_rotation_shift_deg_per_orbit+'°, nodal regression '+c.nodal_shift_deg_per_orbit+'°, period '+c.tle_orbital_period_min+' min from TLE mean motion '+c.mean_motion_rev_per_day+' rev per day), after one day '+c.ground_track_shift_deg_per_day_wrapped+'° with integer rotations removed ('+c.ground_track_shift_deg_per_day_unwrapped+'° unwrapped), '+c.ground_track_shift_verdict+' (ascending node ground track estimate, not a pass prediction for a specific observer)'],['Sun synchronous inclination check (J2 estimate)',c.actual_inclination_deg===null?c.sun_sync_verdict:'actual inclination '+c.actual_inclination_deg+'°, '+(c.required_sun_sync_inclination_deg===null?'no inclination at this altitude and eccentricity can be sun synchronous':'required sun synchronous inclination '+c.required_sun_sync_inclination_deg+'°, difference '+c.sun_sync_inclination_difference_deg+'°')+', nodal rate '+c.sun_sync_actual_nodal_rate_deg_per_day+'° per day against required +'+c.sun_sync_required_nodal_rate_deg_per_day+'° per day, '+c.sun_sync_verdict+' (two body plus first order J2 secular estimate from TLE mean elements, higher order gravity and drag ignored, required inclination shifts as the orbit decays, not a precision mission design tool)'],['Repeat ground track resonance estimate',c.repeat_orbits===null?c.repeat_ground_track_verdict:c.repeat_orbits+' orbits in '+c.repeat_cycle_days+' Earth rotations relative to the ascending node (about '+c.repeat_cycle_solar_days+' solar days), best ratio '+c.repeat_ratio_orbits_per_day+' orbits per nodal day against an effective '+c.repeat_effective_orbits_per_day+' (TLE mean motion '+c.repeat_orbits_per_day+' rev per solar day adjusted for nodal regression '+c.repeat_nodal_regression_deg_per_day+'° per day), residual longitude shift '+c.repeat_residual_longitude_shift_deg_per_cycle+'° per cycle, '+c.repeat_ground_track_verdict+' (search 1 to '+c.repeat_search_max_cycle_days+' nodal days, near repeat tolerance '+c.repeat_tolerance_deg+'° per cycle, mean elements, two body period plus first order J2 nodal regression only, drag and maneuvers break the repeat, ascending node pattern estimate, not a pass prediction)'],['Circular orbit speed at this altitude',c.orbital_velocity_km_s+' km/s ('+c.orbital_velocity_kmh.toLocaleString()+' km/h, circular orbit estimate from altitude, compare the SGP4 speed above)'],['Specific orbital energy',c.specific_orbital_energy_mj_per_kg+' MJ per kg total (kinetic '+c.kinetic_energy_mj_per_kg+', potential '+c.potential_energy_mj_per_kg+'), negative because the orbit is bound, '+c.orbital_energy_verdict+' (circular orbit estimate)'],['Eclipse per orbit estimate',c.eclipse_minutes_per_orbit+' min in Earth shadow each orbit ('+c.eclipse_fraction_pct+'% of the orbit'+(c.orbit_beta_angle_deg===null?', maximum for this altitude':', beta angle '+c.orbit_beta_angle_deg+'°')+'), '+c.eclipse_season_verdict+' (circular orbit, cylindrical shadow estimate)'],['Orbit plane precession (J2 nodal regression estimate)',c.nodal_regression_deg_per_day===null?c.nodal_regression_verdict:c.nodal_regression_deg_per_day+'° per day '+c.orbit_plane_direction+(c.orbit_plane_rotation_days===null?'':', full plane rotation in about '+c.orbit_plane_rotation_days+' days')+', '+c.nodal_regression_verdict+' (sun synchronous target is +'+c.sun_sync_target_deg_per_day+'° per day eastward, first order J2 estimate from the TLE)'],['Apogee and perigee estimate',c.apogee_altitude_km===null?c.orbit_shape_verdict:'apogee '+c.apogee_altitude_km.toLocaleString()+' km, perigee '+c.perigee_altitude_km.toLocaleString()+' km, altitude swing '+c.altitude_swing_km.toLocaleString()+' km, eccentricity '+c.eccentricity+', '+c.orbit_shape_verdict+' (from TLE mean elements, estimate)'],['Orbit phase estimate',c.mean_anomaly_deg===null?c.orbit_phase_verdict:'mean anomaly '+c.mean_anomaly_deg+'°, true anomaly '+c.true_anomaly_deg+'° from perigee, '+c.minutes_since_perigee+' min since perigee, next apogee in '+c.minutes_to_next_apogee+' min, next perigee in '+c.minutes_to_next_perigee+' min, '+c.orbit_phase_verdict+' (mean anomaly propagated from a TLE '+c.tle_age_days+' days old, estimate)'],['Perigee drift (J2 apsidal precession estimate)',c.apsidal_precession_deg_per_day===null?c.apsidal_precession_verdict:c.apsidal_precession_deg_per_day+'° per day, perigee '+c.perigee_drift_direction+(c.perigee_full_rotation_days===null?'':', full rotation inside the orbit plane in about '+c.perigee_full_rotation_days+' days')+', '+c.apsidal_precession_verdict+' (critical inclination is '+c.critical_inclination_deg+'°, first order J2 estimate from the TLE)'],['Drag decay estimate',c.altitude_loss_m_per_day===null?c.drag_decay_verdict:'losing about '+c.altitude_loss_m_per_day+' m of altitude per day ('+c.altitude_loss_km_per_month+' km per month), period shortening by '+c.period_shortening_s_per_day+' s per day, rough lifetime about '+c.rough_lifetime_years+' years without reboost, '+c.drag_decay_verdict+' (order of magnitude only from the TLE mean motion derivative, assuming a '+c.assumed_scale_height_km+' km density scale height, solar activity and reboosts can change it a lot)'],['Perigee and apogee speed (vis viva estimate)',c.perigee_speed_km_s===null?c.vis_viva_speed_verdict:'fastest '+c.perigee_speed_km_s+' km/s at perigee, slowest '+c.apogee_speed_km_s+' km/s at apogee, swing '+c.speed_swing_m_per_s+' m/s, ratio '+c.perigee_to_apogee_speed_ratio+', '+c.vis_viva_speed_verdict+' (two body estimate from TLE mean elements)'],['Specific angular momentum and areal velocity (Kepler second law estimate)',c.specific_angular_momentum_km2_s===null?c.angular_momentum_verdict:'h '+c.specific_angular_momentum_km2_s.toLocaleString()+' km²/s per kg, areal velocity '+c.areal_velocity_km2_s.toLocaleString()+' km²/s swept by the Earth to satellite line, semi latus rectum '+c.semi_latus_rectum_km.toLocaleString()+' km, ellipse area '+c.orbit_ellipse_area_million_km2.toLocaleString()+' million km², '+c.angular_momentum_verdict+' (two body estimate from TLE mean elements)'],['TLE epoch age and freshness',c.tle_age_hours===null?c.tle_freshness_verdict+' ('+c.tle_freshness_note+')':'epoch '+c.tle_epoch_utc+', age '+c.tle_age_hours+' hours ('+c.tle_freshness_age_days+' days), '+c.tle_freshness_band+', '+c.tle_freshness_verdict+' ('+c.tle_freshness_note+', bands are a rule of thumb: fresh under 24 hours, aging 24 to 72 hours, stale over 72 hours, future dated flagged)'],['TLE integrity check',c.tle_integrity_valid?'passed, both lines 69 characters, catalog '+c.tle_catalog_number_line1+' on both lines, checksums '+c.tle_line1_checksum_actual+' and '+c.tle_line2_checksum_actual+' agree with the line contents':'FAILED: '+c.tle_integrity_problems.join('; ')+' ('+c.tle_integrity_note+')'],['Point on Earth below it',c.subpoint_formatted],['Ground distance to that point',c.ground_distance_to_subpoint_km.toLocaleString()+' km'+(c.nearly_overhead?', nearly overhead':'')]]
 .map(([k,v])=>`<div class="card"><div class="stat">${v}</div>${k}</div>`).join('');
 document.getElementById('passes').innerHTML=data.passes.length?data.passes.map(p=>`<p><b>${new Date(p.start).toLocaleString()}</b> to ${new Date(p.end).toLocaleTimeString()}, peak ${p.max_elevation_deg}° at ${new Date(p.peak).toLocaleTimeString()}, distance at peak elevation sample ${p.peak_slant_range_km.toLocaleString()} km (signal delay there ${p.peak_signal.signal_round_trip_ms} ms round trip), over ${p.peak_subpoint.subpoint_formatted} at peak, ${p.peak_subpoint.ground_distance_to_subpoint_km.toLocaleString()} km away on the ground. Closest approach: ${p.closest_approach_verdict} (${p.closest_approach_note}). Elevation time: ${p.elevation_duration_verdict} (${p.elevation_duration_note}). Mean elevation: ${p.mean_elevation_verdict} (${p.mean_elevation_note}). Elevation rate: ${p.elevation_rate_verdict} (${p.elevation_rate_note}). Azimuth sweep: ${p.azimuth_sweep_verdict} (${p.azimuth_sweep_note}). Azimuth continuity audit: ${p.azimuth_continuity_verdict} (${p.azimuth_continuity_note}). Angular speed across the sky: ${p.angular_speed_verdict} (${p.angular_speed_note}). Culmination symmetry: ${p.symmetry_verdict} (${p.symmetry_note}). Range rate profile: ${p.range_rate_verdict} (${p.range_rate_note}). Crossing timing sensitivity: ${p.crossing_timing_verdict} (${p.crossing_timing_note}). Elevation profile shape: ${p.profile_shape_verdict} (${p.profile_shape_note}). Free space path loss: ${p.path_loss_verdict} (${p.path_loss_note}). Air mass: ${p.air_mass_verdict} (${p.air_mass_note}). Sampled Doppler profile: ${p.doppler_profile_verdict} (${p.doppler_profile_note}). Direction summary: ${p.direction_summary.pass_direction_verdict} (${p.direction_summary.pass_direction_note}). Doppler at ${p.doppler_start.downlink_mhz} MHz swings ${p.doppler_start.doppler_shift_khz} kHz at rise to ${p.doppler_end.doppler_shift_khz} kHz at set. At peak it is ${p.peak_eclipse.eclipse_status}, your sky is ${p.peak_visibility.sky_darkness} with the Sun at ${p.peak_visibility.observer_sun_elevation_deg}°, so the visibility estimate is: ${p.peak_visibility.visibility_verdict}. Peak solar phase: phase angle ${p.peak_solar_phase.solar_phase_angle_deg}°, ${p.peak_solar_phase.solar_phase_illuminated_fraction_pct}% of the visible disk lit, ${p.peak_solar_phase.solar_phase_verdict} (${p.peak_solar_phase.solar_phase_note}). Refraction at peak: geometric ${p.peak_refraction.refraction_geometric_elevation_deg}° appears at ${p.peak_refraction.refraction_apparent_elevation_deg}°, lifted about ${p.peak_refraction.refraction_arcmin} arcminutes, and more near rise and set (${p.peak_refraction.refraction_note}). Equatorial coordinates at peak: ${p.peak_equatorial.look_right_ascension_formatted===null?p.peak_equatorial.look_coordinates_verdict:'RA '+p.peak_equatorial.look_right_ascension_formatted+', Dec '+p.peak_equatorial.look_declination_formatted+', hour angle '+p.peak_equatorial.look_hour_angle_hours+' h, '+p.peak_equatorial.look_coordinates_verdict} (${p.peak_equatorial.look_coordinates_note}). Solar elongation at peak: ${p.peak_solar_elongation.solar_elongation_deg}° from the Sun, ${p.peak_solar_elongation.solar_elongation_side}, ${p.peak_solar_elongation.solar_elongation_verdict} (${p.peak_solar_elongation.solar_elongation_note}). Parallax at peak: ${p.peak_parallax.parallax_deg}° from the geocentric direction, ${p.peak_parallax.parallax_verdict} (${p.peak_parallax.parallax_note}). ${p.refined_start&&p.refined_peak&&p.refined_end?'Refined timing estimate: rises '+new Date(p.refined_start).toLocaleTimeString()+', peaks '+new Date(p.refined_peak).toLocaleTimeString()+' at '+p.refined_max_elevation_deg+'°, sets '+new Date(p.refined_end).toLocaleTimeString()+', above 10 degrees for '+p.refined_duration_minutes+' minutes ('+p.pass_timing_note+').':p.pass_timing_note}</p>`).join(''):'No pass above 10 degrees in the next 24 hours.';
 document.getElementById('source').textContent=data.source+'. TLE epoch field: '+data.tle_epoch;}
load();setInterval(load,60000);
</script>'''
if __name__=='__main__': app.run(host='127.0.0.1',port=5002)
